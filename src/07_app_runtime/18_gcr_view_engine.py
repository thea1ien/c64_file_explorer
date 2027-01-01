class GCRTrack:
	"""One track of a G64 image, taken apart the way a 1541 sees it. Nothing here changes the image.
	Raw holds the bytes of a track that was edited but not saved yet."""
	SYNC = 10 # A 1541 sees a sync mark after ten 1 bits
	DATA_BYTES = 258 # Mark, 256 bytes and checksum
	HEADER_BYTES = 6 # Mark, checksum, sector, track and the two ID characters

	def __init__(self, handler, number, raw=None):
		self.number = number
		stored, speed = handler.get_raw_gcr_track_stream(number)
		self.raw = bytes(stored if raw is None else raw)
		self.has_speed_map = speed > 3
		self.bits = "".join(format(byte, "08b") for byte in self.raw)
		self.density = self._density(handler, speed, len(self.raw))
		self.blocks = self._find_blocks()
		self.sectors = {} # Sector -> (True if good, what is wrong)
		self._name_blocks()

	@staticmethod
	def _density(handler, speed, length):
		"""The speed zones used: one number from 0 to 3, or several if the image has a speed for every byte."""
		if speed <= 3:
			return [speed]
		zones = handler.payload[speed : speed + (length + 3) // 4]
		return sorted({(byte >> shift) & 3 for byte in zones for shift in (0, 2, 4, 6)}) or [0]

	@staticmethod
	def usual_density(track):
		return 3 if track < 18 else 2 if track < 25 else 1 if track < 31 else 0

	@staticmethod
	def usual_sectors(track):
		return ImageGeometryRegistry.get_sectors_in_track("G64", int(track))

	def _find_blocks(self):
		"""Everything between two sync marks is a block. A track is a loop, so the last one can go on at the start."""
		total, blocks = len(self.bits), []
		if not total:
			return blocks
		syncs = [found.span() for found in re.finditer("1{%d,}" % self.SYNC, self.bits * 2) if found.start() < total]
		if syncs and syncs[0][0] == 0 and self.bits[-1] == "1" and len(syncs) > 1:
			syncs.pop(0) # Only the rest of the sync mark at the end of the track
		if not syncs or syncs[0][1] - syncs[0][0] >= total:
			return [{"sync_at": 0, "sync": 0 if not syncs else total, "start": 0, "size": total}]
		ends = [start for start, _ in syncs[1:]] + [syncs[0][0] + total]
		for (start, end), next_sync in zip(syncs, ends):
			blocks.append({"sync_at": start, "sync": end - start, "start": end % total, "size": next_sync - end})
		return blocks

	def block_bits(self, block, count=None):
		size = block["size"] if count is None else min(count, block["size"])
		first = self.bits[block["start"] : block["start"] + size]
		return first + self.bits[: size - len(first)]

	def _name_blocks(self):
		"""Tells headers from data, and which data belongs to which header. The rules are those of the G64 driver."""
		decode = G64FileSystemPlugin._decode_gcr_text
		for block in self.blocks:
			mark = decode(self.block_bits(block, 80))
			block.update(kind="OTHER", sector=None, good=True, note="", used=0, head=mark)
			if block["sync"] and mark[:1] == [0x08]:
				block.update(kind="HEADER", used=min(80, block["size"]))
				if len(mark) < 6 or None in mark[1:6] or mark[1] ^ mark[2] ^ mark[3] ^ mark[4] ^ mark[5]:
					block.update(good=False, note="damaged" if len(mark) < 6 or None in mark[1:6] else "bad checksum")
				elif mark[3] != int(self.number):
					block.update(good=False, note=f"says track {mark[3]}")
				block["sector"] = mark[2] if len(mark) >= 6 else None
			elif block["sync"] and mark[:1] == [0x07]:
				block.update(kind="DATA", used=min(self.DATA_BYTES * 10, block["size"]), note="no header", good=False)
		found = {}
		header = None
		for block in self.blocks * 2: # Twice, because the first data block can belong to the last header
			if block["kind"] == "HEADER":
				if header:
					self._offer(found, header, False, "no data")
				header = block if block["sector"] is not None else None
			elif header and block["head"][:1] in ([0x07], [0xF1]):
				good, note = self._check_data(block)
				block.update(kind="DATA", sector=header["sector"], good=good, note=note, used=min(self.DATA_BYTES * 10, block["size"]))
				self._offer(found, header, good and header["good"], header["note"] and f"header {header['note']}" or note)
				header = None
		self.sectors = found

	@staticmethod
	def _offer(found, header, good, note):
		if header["sector"] not in found or good:
			found[header["sector"]] = (good, "" if good else note)

	def _check_data(self, block):
		data = G64FileSystemPlugin._decode_gcr_text(self.block_bits(block, self.DATA_BYTES * 10))
		if len(data) < self.DATA_BYTES:
			return False, "too short"
		bad, checksum = data.count(None), 0
		if bad:
			return False, f"{bad} bad GCR"
		for byte in data[1:257]:
			checksum ^= byte
		if data[0] != 0x07:
			return False, "wrong mark"
		return (True, "") if checksum == data[257] else (False, "bad checksum")

	def angle(self, sector):
		"""Where the header of a sector starts, right after its sync mark, in degrees from the start of the track, or None."""
		for block in self.blocks:
			if block["kind"] == "HEADER" and block["sector"] == sector:
				return block["start"] * 360 / len(self.bits)
		return None

	def remarks(self):
		"""What stands out on this track, as (text, True if it may be an error, None if it is harmless)."""
		out, usual = [], self.usual_sectors(self.number)
		if all(not block["sync"] for block in self.blocks):
			return [("no sync marks", False)]
		if self.blocks and self.blocks[0]["sync"] == len(self.bits):
			return [("one long sync mark (killer track)", False)]
		bad = [(sector, note) for sector, (good, note) in sorted(self.sectors.items()) if not good]
		if len(bad) > 2:
			out.append((f"{len(bad)} bad sectors, such as {bad[0][0]}: {bad[0][1]}", True))
		else:
			out += [(f"sector {sector}: {note}", True) for sector, note in bad]
		if self.number == int(self.number) and self.number <= 35:
			missing = [sector for sector in range(usual) if sector not in self.sectors]
			if len(self.sectors) != usual and self.sectors:
				out.append((f"usually {usual} sectors", False))
			elif not self.sectors:
				out.append(("no sectors", True))
			elif missing:
				out.append((f"sector {missing[0]} missing", True))
		if self.density != [self.usual_density(self.number)]:
			out.append((f"usual density is {self.usual_density(self.number)}", False))
		others = [block["size"] for block in self.blocks if block["kind"] == "OTHER"]
		if len(others) == 1 and others[0] < 1600: # Usually what was left where the end of a track met its start
			out.append(("1 short extra block", None))
		elif others:
			out.append((f"{len(others)} unknown block{'s' * (len(others) > 1)}", False))
		return out


class GCRViewEngine:
	"""The GCR editor of both interfaces. Changes stay in here until the user writes them to the image.

	screen() gives the lines to draw with a color name for each, and key() handles a key. So text mode and Pygame
	show the same, and each only needs to draw and to pass on its keys and mouse clicks."""
	TITLES = {"TRACKS": "TRACK OVERVIEW", "BLOCKS": "BLOCKS", "BLOCK": "BLOCK", "CODE": "DISASSEMBLY", "MAP": "ALIGNMENT MAP", "RAW": "WHOLE TRACK"}
	MAP_WIDTH = 45

	@classmethod
	def open(cls, panel):
		"""Returns the state of a newly opened editor, for the image that is open in a panel."""
		handler, name = panel["vfs_handler"], panel["current_path"].split("//")[-1]
		tracks = [half / 2 for half in range(2, 86) if handler.get_raw_gcr_track_stream(half / 2)[0]]
		return {
			"vfs_handler": handler, "archive_name": name, "tracks": tracks, "read": {}, "mode": "TRACKS", "track": tracks[0] if tracks else 1.0,
			"block": 0, "sector": 0, "address": 0, "at": {"TRACKS": 0}, "top": {}, "rows": 16, "ask": None, "notice": "",
			"panel": panel, "read_only": GCREdits.is_read_only(panel), "edits": {}, "undo": [], "edit": None,
		}

	# ------------------------------------------------------------------ what is shown

	@classmethod
	def track(cls, ctx, number=None):
		number = ctx["track"] if number is None else number
		if number not in ctx["read"]:
			ctx["read"][number] = GCRTrack(ctx["vfs_handler"], number, ctx["edits"].get(number))
		return ctx["read"][number]

	@staticmethod
	def _measure(bits):
		"""A length in bytes, with the bits that are left over: 325+3"""
		return f"{bits // 8}+{bits % 8}" if bits % 8 else str(bits // 8)

	@staticmethod
	def _hex(values):
		return " ".join("--" if value is None else f"{value:02X}" for value in values)

	@staticmethod
	def _pack(bits):
		return [int(bits[at : at + 8].ljust(8, "0"), 2) for at in range(0, len(bits), 8)]

	@classmethod
	def _track_row(cls, ctx, number):
		track = cls.track(ctx, number)
		good = sum(state[0] for state in track.sectors.values())
		remarks = track.remarks()
		color = "bad" if any(error for _, error in remarks) else "warn" if any(error is False for _, error in remarks) else "good"
		density = str(track.density[0]) if len(track.density) == 1 else "mix"
		syncs = sum(block["sync"] > 0 for block in track.blocks)
		sectors = f"{good}/{len(track.sectors)}" if track.sectors else "-"
		text = "; ".join(text for text, _ in remarks) or "ok"
		return (f"{number:>5g}{'*' if number in ctx['edits'] else ' '} {density:>4}  {len(track.raw):>6}  {syncs:>5}  {sectors:>7}  {text}", color)

	@classmethod
	def _block_label(cls, block):
		if block["kind"] == "OTHER":
			return "?" if block["sync"] else "no sync"
		where = "" if block["sector"] is None else f" {block['sector']:>2}"
		return f"{block['kind']:<6}{where}{',' if where else ''} {block['note'] or 'ok'}"

	@classmethod
	def _block_row(cls, ctx, index):
		track = cls.track(ctx)
		block = track.blocks[index]
		bits = track.block_bits(block, 60)
		gap = cls._measure(block["size"] - block["used"]) if block["used"] else "-"
		color = ("bad" if not block["good"] else "head" if block["kind"] == "HEADER" else "good" if block["kind"] == "DATA" else "warn")
		return (
			f"{block['sync_at']:>6} {block['sync']:>5} {cls._measure(block['size']):>7} {gap:>6}  {cls._hex(cls._pack(bits[:40])):<14}  "
			f"{cls._hex(block['head'][:4]):<11}  {cls._block_label(block)}", color,
		)

	@classmethod
	def _bytes_row(cls, ctx, index):
		"""Ten GCR bytes and the eight bytes they stand for."""
		track = cls.track(ctx)
		block = track.blocks[ctx["block"]]
		bits = track.block_bits(block)[index * 80 : (index + 1) * 80]
		data = G64FileSystemPlugin._decode_gcr_text(bits)
		used = (block["used"] or block["size"]) // 10
		first = index * 8
		inside = data[: max(0, used - first)]
		text = "".join(cls._letter(value) for value in data)
		color = "dim" if first >= used else "bad" if None in inside else "text"
		return (f"${first:03X}  {cls._hex(cls._pack(bits)):<29}  {cls._hex(data):<23}  {text}", color)

	@classmethod
	def _code(cls, ctx):
		"""The disassembled block. For a data block only the 256 bytes of the sector."""
		key = (ctx["track"], ctx["block"], ctx["address"])
		if ctx.get("code_key") != key:
			track = cls.track(ctx)
			block = track.blocks[ctx["block"]]
			data = G64FileSystemPlugin._decode_gcr_text(track.block_bits(block))
			data = data[1:257] if block["kind"] == "DATA" else data[: block["used"] // 10] if block["used"] else data
			ctx["code_key"], ctx["code_bad"] = key, data.count(None)
			ctx["code"] = Disassembler6502.lines(bytes(value or 0 for value in data), ctx["address"])
		return ctx["code"]

	@classmethod
	def _map_row(cls, ctx, index):
		angles = cls._angles(ctx)
		number, angle = angles[index]
		if angle is None:
			return (f"{number:>5g}  {'':>5}  {'':>6}  |{'.' * cls.MAP_WIDTH}|", "dim")
		before = next((old for _, old in reversed(angles[:index]) if old is not None), None)
		step = "" if before is None else f"{round(angle - before) % 360:>+5}"
		spot = min(cls.MAP_WIDTH - 1, int(angle * cls.MAP_WIDTH / 360))
		return (f"{number:>5g}  {angle:>5.1f}  {step:>6}  |{'.' * spot}#{'.' * (cls.MAP_WIDTH - 1 - spot)}|", "text")

	@classmethod
	def _angles(cls, ctx):
		if ctx.get("angle_key") != ctx["sector"]:
			ctx["angle_key"] = ctx["sector"]
			ctx["angles"] = [(number, cls.track(ctx, number).angle(ctx["sector"])) for number in ctx["tracks"] if number == int(number)]
		return ctx["angles"]

	@classmethod
	def _map_summary(cls, ctx):
		"""Tells if the tracks follow a pattern, going by the step from each track to the next."""
		found = [(number, angle) for number, angle in cls._angles(ctx) if angle is not None]
		steps = [(new - old) % 360 for (one, old), (two, new) in zip(found, found[1:]) if two - one == 1]
		if len(steps) < 3:
			return "Too few tracks have this sector to see a pattern."
		apart = lambda one, two: min((one - two) % 360, (two - one) % 360)
		best = max(steps, key=lambda step: sum(apart(step, other) <= 5 for other in steps))
		alike = sum(apart(best, other) <= 5 for other in steps)
		if alike * 2 < len(steps):
			return "No pattern: the step from track to track keeps changing."
		step = "in line with the one before" if apart(best, 0) <= 5 else f"{round(best) % 360} deg after the one before"
		return f"{alike} of {len(steps)} tracks: {step}."

	@staticmethod
	def _letter(value):
		"""One decoded byte as text. Shifted C64 letters are shown as small ones, and ? is not valid GCR."""
		if value is None:
			return "?"
		if 32 <= value <= 126:
			return chr(value)
		return chr((value & 0x7F) + 32) if 193 <= value <= 218 else "."

	@classmethod
	def _raw_text(cls, track):
		"""The text of each row of the whole track. Decoding starts again after every sync mark, as that is where the bytes begin."""
		if not hasattr(track, "raw_text"):
			total, syncs, letters = len(track.bits), set(), []
			for block in track.blocks:
				syncs.update(at // 8 % len(track.raw) for at in range(block["sync_at"], block["sync_at"] + block["sync"]))
				data = G64FileSystemPlugin._decode_gcr_text(track.block_bits(block)) if block["sync"] < total else []
				letters += [((block["start"] + place * 10) % total, cls._letter(value)) for place, value in enumerate(data)]
			rows = [""] * ((len(track.raw) + 15) // 16)
			for at, letter in sorted(letters + [(byte * 8, "=") for byte in syncs]):
				rows[at // 128] += letter
			track.raw_text, track.sync_rows = rows, {byte // 16 for byte in syncs}
		return track.raw_text

	@classmethod
	def _raw_row(cls, ctx, index):
		track = cls.track(ctx)
		text = cls._raw_text(track)[index]
		return (f"${index * 16:04X}  {cls._hex(track.raw[index * 16 : index * 16 + 16]):<47}  {text}", "good" if index in track.sync_rows else "text")

	@classmethod
	def _count(cls, ctx):
		"""How many rows the current list has."""
		mode = ctx["mode"]
		if mode == "TRACKS":
			return len(ctx["tracks"])
		if mode == "MAP":
			return len(cls._angles(ctx))
		if mode == "BLOCKS":
			return len(cls.track(ctx).blocks)
		if mode == "CODE":
			return len(cls._code(ctx))
		if mode == "RAW":
			return (len(cls.track(ctx).raw) + 15) // 16
		blocks = cls.track(ctx).blocks
		return (blocks[ctx["block"]]["size"] + 79) // 80 if blocks else 0

	@classmethod
	def _headings(cls, ctx):
		"""Two lines above the list: what is shown, and the names of the columns."""
		mode, track = ctx["mode"], cls.track(ctx)
		density = "/".join(str(zone) for zone in track.density)
		about = f"TRACK {ctx['track']:g}, density {density}, {len(track.raw)} bytes{', changed' if ctx['track'] in ctx['edits'] else ''}"
		if mode == "TRACKS":
			return f"{len(ctx['tracks'])} tracks with data", "TRACK  DENS   BYTES  SYNCS  SECTORS  REMARKS"
		if mode == "MAP":
			return f"Where SECTOR {ctx['sector']} starts. {cls._map_summary(ctx)}", f"TRACK    DEG    STEP  0{'180':>{cls.MAP_WIDTH // 2 + 2}}{'360':>{cls.MAP_WIDTH // 2}}"
		if mode == "RAW":
			return f"{about}, as stored in the image", "BYTE   GCR AS STORED                                    TEXT (= is SYNC)"
		if mode == "BLOCKS":
			return f"{about}. Position and sync in bits", "    AT  SYNC   BYTES    GAP  GCR             DECODED      BLOCK"
		block = track.blocks[ctx["block"]]
		label = " ".join(cls._block_label(block).split())
		about = f"TRACK {ctx['track']:g}, block {ctx['block'] + 1} of {len(track.blocks)}: {label}"
		if mode == "CODE":
			lines, bad = cls._code(ctx), ctx["code_bad"]
			return about + (f" ({bad} unreadable shown as 00)" if bad else ""), "ADDR   BYTES      CODE"
		return f"{about}, sync {block['sync']} bits, {cls._measure(block['size'])} bytes", "BYTE  GCR                            DECODED                  TEXT"

	FOOTERS = {
		"TRACKS": ("[ENTER] Blocks | [M] Alignment Map | [R] Whole Track | [G] Go to Track", "UP/DOWN = Move | [ESC] Exit | * = Changed, not written yet"),
		"BLOCKS": ("[ENTER] Open Block | [M] Alignment Map | [R] Whole Track | [G] Go to Track", "UP/DOWN = Move | [-] [+] Track | [ESC] Back | [Q] Exit"),
		"BLOCK": ("[D] Disassemble | [R] Whole Track | [G] Go to Track", "UP/DOWN = Scroll | [<] [>] Block | [-] [+] Track | [ESC] Back | [Q] Exit"),
		"CODE": ("[A] Start Address | [D] Bytes | [G] Go to Track", "UP/DOWN = Scroll | [<] [>] Block | [-] [+] Track | [ESC] Back | [Q] Exit"),
		"MAP": ("[<] [>] Sector | [ENTER] Blocks of This Track", "UP/DOWN = Move | [ESC] Back | [Q] Exit"),
		"RAW": ("[B] Blocks | [M] Alignment Map | [G] Go to Track", "UP/DOWN = Scroll | [-] [+] Track | [ESC] Back | [Q] Exit"),
	}

	TOOLS = {
		"TRACKS": "[T] Rotate Track | [U] Undo | [W] Write to Image",
		"BLOCKS": "[S] Start Track Here | [T] Rotate Track | [U] Undo | [W] Write to Image",
		"BLOCK": "[E] Edit | [C] Fix Checksum | [U] Undo | [W] Write to Image",
		"CODE": "[U] Undo | [W] Write to Image",
		"MAP": "[L] Line Up Tracks | [T] Rotate Track | [U] Undo | [W] Write to Image",
		"RAW": "[E] Edit | [T] Rotate Track | [U] Undo | [W] Write to Image",
	}

	@classmethod
	def _footer(cls, ctx):
		"""The three lines with the options. Each of them can be clicked."""
		ask, edit, mode = ctx["ask"], ctx["edit"], ctx["mode"]
		if ask:
			return ("[Y] Yes | [N] No | [ESC] Cancel" if ask.get("yes_no") else "[ENTER] OK | [ESC] Cancel"), "", ""
		if edit:
			how = "Type text" if edit["column"] == "TEXT" else "Type hex digits"
			other = "[TAB] GCR, Decoded or Text | " if mode == "BLOCK" else ""
			undo = "" if edit["column"] == "TEXT" else " | [U] Undo"
			return f"{how} to change the byte | Arrows or a click = Move", f"{other}[ESC] Stop Editing{undo}", "Nothing is written to the image yet"
		return (*cls.FOOTERS[mode], "This image is read-only, so it can only be viewed" if ctx["read_only"] else cls.TOOLS[mode])

	@classmethod
	def _has_cursor(cls, ctx):
		return ctx["mode"] in ("TRACKS", "BLOCKS", "MAP")

	@classmethod
	def screen(cls, ctx, rows):
		"""Returns the title, two heading lines, the visible rows as (text, color, True if highlighted), the place of the edit
		cursor as (row, column) or None, the status line and three lines with options for the bottom."""
		ctx["rows"] = rows = max(1, rows)
		mode = ctx["mode"]
		title = f"GCR EDITOR: {cls.TITLES[mode]} | {ctx['archive_name']}"
		if not ctx["tracks"]:
			return {"title": title, "headings": ("This image has no tracks with data.", ""), "rows": [], "cursor": None, "footer": ("", "[ESC] Exit", ""), "status": ""}
		total, at = cls._count(ctx), ctx["at"].get(mode, 0)
		at = ctx["at"][mode] = max(0, min(at, total - 1))
		top = ctx["top"].get(mode, 0)
		if cls._has_cursor(ctx):
			top = min(max(top, at - rows + 1), at)
		else:
			if ctx["edit"]: # Keep the edited byte in view
				row = ctx["edit"]["at"] // GCREdits.row_size(ctx)
				at = min(max(at, row - rows + 1), row)
			top = at = ctx["at"][mode] = min(at, max(0, total - rows))
		top = ctx["top"][mode] = max(0, min(top, total - rows))
		make = {"TRACKS": lambda row: cls._track_row(ctx, ctx["tracks"][row]), "BLOCKS": lambda row: cls._block_row(ctx, row), "MAP": lambda row: cls._map_row(ctx, row),
			"RAW": lambda row: cls._raw_row(ctx, row), "BLOCK": lambda row: cls._bytes_row(ctx, row), "CODE": lambda row: (cls._code(ctx)[row], "text")}[mode]
		shown = [(*make(row), cls._has_cursor(ctx) and row == at) for row in range(top, min(total, top + rows))]
		ask = ctx["ask"]
		if ask:
			status = ask["title"] if ask.get("yes_no") else f"{ask['title']}: {ask['text']}_"
		else:
			status = ctx["notice"] or f"{top + 1 if total else 0}-{min(total, top + rows)} of {total}"
			if ctx["edits"] and not ctx["notice"]:
				status += f"   {len(ctx['edits'])} changed track{'s' * (len(ctx['edits']) > 1)} not written yet"
		cursor = GCREdits.cursor(ctx)
		return {
			"title": title, "headings": cls._headings(ctx), "rows": shown, "footer": cls._footer(ctx), "status": status,
			"cursor": (cursor[0] - top, cursor[1]) if cursor else None,
		}

	# ------------------------------------------------------------------ keys and mouse

	@classmethod
	def _set_mode(cls, ctx, mode):
		ctx["mode"] = mode
		if mode not in ("TRACKS", "BLOCKS", "MAP"):
			ctx["at"][mode] = 0
		if mode in ("TRACKS", "MAP"): # These lists have the track that was being looked at highlighted
			numbers = ctx["tracks"] if mode == "TRACKS" else [number for number, _ in cls._angles(ctx)]
			if numbers:
				ctx["at"][mode] = min(range(len(numbers)), key=lambda row: abs(numbers[row] - ctx["track"]))
		elif mode == "BLOCKS":
			ctx["at"][mode] = ctx["block"]

	@classmethod
	def _set_track(cls, ctx, number):
		ctx["track"], ctx["block"] = number, 0
		if ctx["mode"] in ("BLOCK", "CODE", "RAW", "BLOCKS"):
			ctx["at"][ctx["mode"]] = 0

	@classmethod
	def _answer(cls, ctx):
		"""Uses what was typed."""
		ask, ctx["ask"] = ctx["ask"], None
		if not ask["text"]:
			return
		if ask["what"] in ("rotate", "line up"):
			(GCREdits.rotate_by if ask["what"] == "rotate" else GCREdits.line_up)(ctx, ask["text"])
			return
		if ask["what"] == "address":
			ctx["address"] = int(ask["text"], 16)
			ctx["at"]["CODE"] = 0
			return
		try:
			number = float(ask["text"])
		except ValueError:
			number = 0
		if number not in ctx["tracks"]:
			ctx["notice"] = f"There is no data for track {ask['text']} in this image."
			return
		cls._set_track(ctx, number)
		if ctx["mode"] in ("TRACKS", "MAP"):
			cls._set_mode(ctx, ctx["mode"])

	@classmethod
	def key(cls, ctx, key):
		"""Handles a key: UP, DOWN, LEFT, RIGHT, PGUP, PGDN, HOME, END, ENTER, ESC, BACK or a character. False closes the viewer."""
		ask, mode = ctx["ask"], ctx["mode"]
		ctx["notice"] = ""
		if ask and ask.get("yes_no"):
			return GCREdits.yes_no(ctx, key.upper())
		if ask:
			if key == "ENTER":
				cls._answer(ctx)
			elif key == "ESC":
				ctx["ask"] = None
			elif key == "BACK":
				ask["text"] = ask["text"][:-1]
			elif len(key) == 1 and key.upper() in ask["allowed"] and len(ask["text"]) < ask.get("room", 4):
				ask["text"] += key.upper()
			return True
		if ctx["edit"]:
			GCREdits.key(ctx, key)
			return True
		key = {"<": "LEFT", ">": "RIGHT"}.get(key, key.upper())
		if key == "Q" or (key == "ESC" and mode == "TRACKS") or (not ctx["tracks"] and key == "ESC"):
			if not ctx["edits"]:
				return False
			ctx["ask"] = {"what": "leave", "yes_no": True, "title": "Write the changes to the image before leaving? No = Lose them"}
			return True
		if not ctx["tracks"]:
			return True
		moves = {"UP": -1, "DOWN": 1, "PGUP": -ctx["rows"], "PGDN": ctx["rows"], "HOME": -10 ** 6, "END": 10 ** 6}
		if key in moves:
			ctx["at"][mode] = max(0, min(ctx["at"].get(mode, 0) + moves[key], cls._count(ctx) - 1))
			cls._follow_cursor(ctx)
		elif key == "ESC":
			cls._set_mode(ctx, "BLOCKS" if mode in ("BLOCK", "CODE") else "TRACKS")
		elif key == "ENTER" and mode in ("TRACKS", "MAP"):
			cls._set_mode(ctx, "BLOCKS")
		elif key == "ENTER" and mode == "BLOCKS":
			cls._set_mode(ctx, "BLOCK")
		elif key == "B" and mode != "BLOCKS":
			cls._set_mode(ctx, "BLOCKS")
		elif key == "M" and mode != "MAP":
			cls._set_mode(ctx, "MAP")
		elif key == "R" and mode != "RAW":
			cls._set_mode(ctx, "RAW")
		elif key == "D" and mode in ("BLOCK", "CODE"):
			cls._set_mode(ctx, "CODE" if mode == "BLOCK" else "BLOCK")
		elif key == "A" and mode == "CODE":
			ctx["ask"] = {"what": "address", "title": "Start address in hex", "text": "", "allowed": "0123456789ABCDEF"}
		elif key == "G":
			ctx["ask"] = {"what": "track", "title": "Go to track (such as 18 or 18.5)", "text": "", "allowed": "0123456789."}
		elif key in ("+", "=", "-", "_") and mode != "MAP":
			row = ctx["tracks"].index(ctx["track"]) + (1 if key in "+=" else -1)
			if 0 <= row < len(ctx["tracks"]):
				cls._set_track(ctx, ctx["tracks"][row])
				if mode == "TRACKS":
					ctx["at"][mode] = row
		elif key in ("LEFT", "RIGHT"):
			step = 1 if key == "RIGHT" else -1
			if mode == "MAP":
				ctx["sector"] = max(0, min(20, ctx["sector"] + step))
			elif mode in ("BLOCK", "CODE"):
				ctx["block"] = (ctx["block"] + step) % len(cls.track(ctx).blocks)
				ctx["at"][mode] = 0
		elif key in tuple("ECSTLUW"):
			GCREdits.command(ctx, key)
		return True

	@classmethod
	def _follow_cursor(cls, ctx):
		row = ctx["at"][ctx["mode"]]
		if ctx["mode"] == "TRACKS":
			cls._pick_track(ctx, ctx["tracks"][row])
		elif ctx["mode"] == "MAP":
			cls._pick_track(ctx, cls._angles(ctx)[row][0])
		elif ctx["mode"] == "BLOCKS":
			ctx["block"] = row

	@staticmethod
	def _pick_track(ctx, number):
		if ctx["track"] != number:
			ctx["track"], ctx["block"] = number, 0

	@classmethod
	def click(cls, ctx, row, column=0):
		"""A click on a row of the list. A second click on the highlighted row opens it. While editing, it moves the cursor."""
		if ctx["edit"] and not ctx["ask"]:
			GCREdits.click(ctx, row + ctx["top"].get(ctx["mode"], 0), column)
			return
		if ctx["ask"] or not ctx["tracks"] or not cls._has_cursor(ctx):
			return
		row += ctx["top"].get(ctx["mode"], 0)
		if not 0 <= row < cls._count(ctx):
			return
		if row == ctx["at"].get(ctx["mode"], 0):
			cls.key(ctx, "ENTER")
		else:
			ctx["at"][ctx["mode"]] = row
			cls._follow_cursor(ctx)

	@classmethod
	def wheel(cls, ctx, step):
		for _ in range(3):
			if not ctx["ask"]:
				cls.key(ctx, "DOWN" if step > 0 else "UP")

	@classmethod
	def line_key(cls, ctx, line, column):
		"""The key for a click on one of the two lines at the bottom, or an empty text."""
		for found in re.finditer(r"\[([-+<>])\]", line): # These share one name, so the key itself must be clicked
			if found.start() <= column < found.end():
				return found.group(1)
		return EditorMouse.label_key(line, column) or ""


class GCREdits:
	"""Changes tracks in the GCR editor: typed bytes, rotating and lining up. A track always keeps its length.

	ctx["edits"] holds the changed tracks, and the image only changes in write()."""
	COLUMNS = {"GCR": (6, 3, 10), "DATA": (37, 3, 8), "TEXT": (62, 1, 8), "RAW": (7, 3, 16)} # First character, characters per byte, bytes per row

	@staticmethod
	def is_read_only(panel):
		return bool(panel.get("read_only_container")) or any(getattr(handler, "read_only", False) for handler in PanelSync._outer_first(panel))

	# ------------------------------------------------------------------ changing and undoing

	@classmethod
	def change(cls, ctx, tracks, undo=True, turned=False):
		"""Takes over the new bytes of one or more tracks, as {track: bytes}. This is one step for undo.
		If a track was turned, undo also goes back to the block that was marked."""
		tracks = {number: bytes(raw) for number, raw in tracks.items() if bytes(raw) != GCRViewEngine.track(ctx, number).raw}
		if not tracks:
			return False
		if undo:
			ctx["undo"].append(({number: GCRViewEngine.track(ctx, number).raw for number in tracks}, ctx["block"] if turned else None))
			del ctx["undo"][:-500]
		for number, raw in tracks.items():
			ctx["edits"][number] = raw
			if raw == bytes(ctx["vfs_handler"].get_raw_gcr_track_stream(number)[0]):
				del ctx["edits"][number]
		cls._forget(ctx, tracks)
		return True

	@staticmethod
	def _forget(ctx, tracks):
		"""Makes the editor read these tracks again, and stay within their blocks."""
		for number in tracks:
			ctx["read"].pop(number, None)
		ctx["angle_key"] = ctx["code_key"] = None
		ctx["block"] = min(ctx["block"], max(0, len(GCRViewEngine.track(ctx).blocks) - 1))

	@classmethod
	def undo(cls, ctx):
		if not ctx["undo"]:
			ctx["notice"] = "There is nothing to undo."
			return
		step, block = ctx["undo"].pop()
		place, edit = cls._place(ctx), ctx["edit"]
		cls.change(ctx, step, undo=False)
		if ctx["track"] in step:
			cls._return_to(ctx, place)
			if block is not None:
				ctx["block"] = block
			if ctx["mode"] == "BLOCKS":
				ctx["at"]["BLOCKS"] = ctx["block"]
		if edit and edit["column"] == "RAW":
			ctx["edit"] = edit
		ctx["notice"] = f"Undone on track {', '.join(f'{number:g}' for number in step)}." if len(step) < 4 else f"Undone on {len(step)} tracks."

	@staticmethod
	def _place(ctx):
		"""The bit where the block being shown starts."""
		blocks = GCRViewEngine.track(ctx).blocks
		return blocks[ctx["block"]]["start"] if blocks else 0

	@staticmethod
	def _return_to(ctx, place):
		"""Shows the block at a place again after its track changed. Returns False if no block starts there now."""
		track = GCRViewEngine.track(ctx)
		for index, block in enumerate(track.blocks):
			if block["start"] == place:
				ctx["block"] = index
				return True
		ctx["block"] = next((index for index, block in enumerate(track.blocks) if (place - block["start"]) % len(track.bits) < block["size"]), 0)
		ctx["edit"] = None
		return False

	# ------------------------------------------------------------------ typing

	@classmethod
	def row_size(cls, ctx):
		return cls.COLUMNS[ctx["edit"]["column"]][2]

	@staticmethod
	def _length(ctx):
		"""How many bytes can be edited in the column with the cursor."""
		column, track = ctx["edit"]["column"], GCRViewEngine.track(ctx)
		return len(track.raw) if column == "RAW" else track.blocks[ctx["block"]]["size"] // (8 if column == "GCR" else 10)

	@classmethod
	def cursor(cls, ctx):
		"""The place of the cursor as (row, character), or None when nothing is being edited."""
		edit = ctx["edit"]
		if not edit:
			return None
		first, width, per_row = cls.COLUMNS[edit["column"]]
		return edit["at"] // per_row, first + edit["at"] % per_row * width + edit["low"]

	@classmethod
	def _move(cls, ctx, at):
		ctx["edit"].update(at=max(0, min(at, cls._length(ctx) - 1)), low=0)

	@classmethod
	def click(cls, ctx, row, column):
		for name in ("RAW",) if ctx["mode"] == "RAW" else ("GCR", "DATA", "TEXT"):
			first, width, per_row = cls.COLUMNS[name]
			if first <= column < first + width * per_row:
				old = dict(ctx["edit"])
				ctx["edit"]["column"] = name
				at = row * per_row + (column - first) // width
				if at < cls._length(ctx):
					cls._move(ctx, at)
				else:
					ctx["edit"].update(old)

	@classmethod
	def key(cls, ctx, key):
		"""Handles a key while bytes are being edited."""
		edit, name = ctx["edit"], key.upper()
		per_row, last = cls.row_size(ctx), cls._length(ctx) - 1
		moves = {"LEFT": -1, "RIGHT": 1, "UP": -per_row, "DOWN": per_row, "PGUP": -per_row * ctx["rows"], "PGDN": per_row * ctx["rows"]}
		if name == "ESC":
			ctx["edit"] = None
		elif name in moves:
			at = edit["at"] + moves[name]
			if 0 <= at <= last or name not in ("UP", "DOWN"): # Stay in the same column at the top and the bottom
				cls._move(ctx, at)
		elif name in ("HOME", "END"):
			cls._move(ctx, 0 if name == "HOME" else last)
		elif name == "BACK":
			cls._move(ctx, edit["at"] - (not edit["low"]))
		elif name == "TAB" and edit["column"] != "RAW":
			bit = edit["at"] * (8 if edit["column"] == "GCR" else 10)
			edit["column"] = {"DATA": "TEXT", "TEXT": "GCR", "GCR": "DATA"}[edit["column"]]
			cls._move(ctx, bit // (8 if edit["column"] == "GCR" else 10))
		elif edit["column"] == "TEXT":
			if len(key) == 1 and 32 <= ord(key) <= 126:
				cls._type(ctx, ord(key) - 97 + 193 if "a" <= key <= "z" else ord(key)) # The same letters that are shown
		elif len(name) == 1 and name in "0123456789ABCDEF":
			cls._type(ctx, int(name, 16))
		elif name == "U":
			cls.undo(ctx)

	@classmethod
	def _type(cls, ctx, value):
		"""Puts a typed character, or one of the two digits of a byte, at the cursor."""
		edit, track = ctx["edit"], GCRViewEngine.track(ctx)
		column, at, second = edit["column"], edit["at"], edit["low"]
		start, size = (0 if column == "RAW" else cls._place(ctx)), 8 if column in ("RAW", "GCR") else 10
		place = (start + at * size) % len(track.bits)
		old = (track.bits * 2)[place : place + size]
		if column != "TEXT":
			before = int(old, 2) if size == 8 else G64FileSystemPlugin._decode_gcr_text(old)[0] or 0
			value = (before & 0xF0) | value if second else (value << 4) | (before & 0x0F)
		shown, length = cls._place(ctx), track.blocks[ctx["block"]]["size"] if track.blocks else 0
		# Both digits of a byte are undone together
		joined = second and edit.get("typed") == (ctx["track"], place, len(ctx["undo"]))
		changed = cls.change(ctx, {ctx["track"]: cls._put(track, place, format(value, "08b") if size == 8 else cls._encode([value]))}, undo=not joined)
		edit["typed"] = (ctx["track"], place, len(ctx["undo"])) if changed else None
		if (not cls._return_to(ctx, shown) or GCRViewEngine.track(ctx).blocks[ctx["block"]]["size"] != length) and column != "RAW":
			ctx["edit"] = None # The next digit would end up in another place
			ctx["notice"] = "That changed a sync mark, and so the blocks. [U] undoes it, [R] edits across blocks."
			GCRViewEngine._set_mode(ctx, "BLOCKS")
			return
		ctx["edit"] = edit
		if column == "TEXT" or second:
			cls._move(ctx, at + 1)
		else:
			edit["low"] = 1

	@staticmethod
	def _encode(values):
		codes = G64FileSystemPlugin.NYBBLE_TO_GCR
		return "".join(format(codes[value >> 4], "05b") + format(codes[value & 15], "05b") for value in values)

	@staticmethod
	def _put(track, place, bits):
		"""The bytes of a track with other bits at a place. They can go on at the start of the track."""
		ring = list(track.bits)
		for index, bit in enumerate(bits):
			ring[(place + index) % len(ring)] = bit
		return bytes(GCRViewEngine._pack("".join(ring)))

	@classmethod
	def fix_checksum(cls, ctx):
		"""Makes the checksum of the block fit its bytes. Only done when asked, as a wrong one can be copy protection."""
		track = GCRViewEngine.track(ctx)
		block = track.blocks[ctx["block"]]
		data = G64FileSystemPlugin._decode_gcr_text(track.block_bits(block, track.DATA_BYTES * 10))
		if data[:1] == [0x08] and len(data) >= 6:
			at, covered = 1, data[2:6]
		elif data[:1] == [0x07] and len(data) >= track.DATA_BYTES:
			at, covered = 257, data[1:257]
		else:
			ctx["notice"] = "This is not a complete header or data block, so it has no checksum."
			return
		if None in covered:
			ctx["notice"] = f"{covered.count(None)} of its bytes are not valid GCR. Change those first."
			return
		checksum = 0
		for byte in covered:
			checksum ^= byte
		if data[at] == checksum:
			ctx["notice"] = f"The checksum is already right (${checksum:02X})."
			return
		old, place = data[at], cls._place(ctx)
		cls.change(ctx, {ctx["track"]: cls._put(track, (place + at * 10) % len(track.bits), cls._encode([checksum]))})
		cls._return_to(ctx, place)
		ctx["notice"] = f"Checksum changed from {'bad GCR' if old is None else f'${old:02X}'} to ${checksum:02X}."

	# ------------------------------------------------------------------ rotating

	@staticmethod
	def _turned(track, count):
		"""The track with everything moved so many bytes later. Whole bytes keep the sync marks at the same bits of a byte."""
		count %= len(track.raw)
		return track.raw[-count:] + track.raw[:-count] if count else track.raw

	@classmethod
	def _rotate(cls, ctx, count, what):
		track = GCRViewEngine.track(ctx)
		if track.has_speed_map:
			ctx["notice"] = "This track has a speed for every byte, so it can't be rotated."
			return
		place = (cls._place(ctx) + count * 8) % len(track.bits)
		if not cls.change(ctx, {ctx["track"]: cls._turned(track, count)}, turned=True):
			ctx["notice"] = "The track is already in that place."
			return
		cls._return_to(ctx, place)
		if ctx["mode"] == "BLOCKS":
			ctx["at"]["BLOCKS"] = ctx["block"]
		ctx["notice"] = f"Track {ctx['track']:g} {what}."

	@classmethod
	def rotate_by(cls, ctx, text):
		size = len(GCRViewEngine.track(ctx).raw)
		try:
			count = round(float(text[:-1]) * size / 360) if text.endswith("D") else int(text)
		except ValueError:
			ctx["notice"] = f"'{text}' is not a number of bytes, or of degrees such as 90D."
			return
		cls._rotate(ctx, count, f"rotated by {count} bytes ({count * 360 / size:.1f} degrees)")

	@classmethod
	def start_here(cls, ctx):
		track = GCRViewEngine.track(ctx)
		cls._rotate(ctx, -(track.blocks[ctx["block"]]["sync_at"] // 8), "now starts with this block")

	@classmethod
	def line_up(cls, ctx, text):
		"""Rotates every track that has the sector, so that it starts at the same step after the track before. The marked track stays."""
		try:
			step = float(text)
		except ValueError:
			ctx["notice"] = f"'{text}' is not a number of degrees."
			return
		angles = {number: angle for number, angle in GCRViewEngine._angles(ctx) if angle is not None}
		if ctx["track"] not in angles:
			ctx["notice"] = f"Track {ctx['track']:g} does not have sector {ctx['sector']}. Pick a track that has it."
			return
		new, left_out = {}, 0
		for number, angle in angles.items():
			track = GCRViewEngine.track(ctx, number)
			if track.has_speed_map:
				left_out += 1
				continue
			away = (angles[ctx["track"]] + step * (number - ctx["track"]) - angle) % 360
			new[number] = cls._turned(track, round(away * len(track.raw) / 360))
		left_out += len(ctx["tracks"]) - len(angles)
		if not cls.change(ctx, new):
			ctx["notice"] = "The tracks are already lined up like that."
			return
		ctx["notice"] = f"{len(ctx['undo'][-1][0])} tracks rotated to line up with track {ctx['track']:g}." + (f" {left_out} left as they were." if left_out else "")

	# ------------------------------------------------------------------ commands and writing

	@classmethod
	def command(cls, ctx, key):
		"""Handles the keys that change something."""
		mode, blocks = ctx["mode"], GCRViewEngine.track(ctx).blocks
		if f"[{key}]" not in GCRViewEngine.TOOLS[mode]:
			return
		if ctx["read_only"]:
			ctx["notice"] = "This image is read-only, so it can't be changed."
		elif key == "E":
			row = ctx["at"][mode]
			ctx["edit"] = {"column": "RAW" if mode == "RAW" else "DATA", "at": 0, "low": 0}
			if cls._length(ctx) < 1:
				ctx["edit"], ctx["notice"] = None, "This block is too short to edit."
			else:
				cls._move(ctx, row * cls.row_size(ctx))
		elif key == "C":
			cls.fix_checksum(ctx)
		elif key == "S" and blocks:
			cls.start_here(ctx)
		elif key == "T":
			ctx["ask"] = {"what": "rotate", "title": f"Rotate track {ctx['track']:g} by bytes, or degrees such as 90D (- = back)", "text": "", "allowed": "-0123456789.D", "room": 7}
		elif key == "L":
			ctx["ask"] = {"what": "line up", "title": f"Sector {ctx['sector']}: degrees after the track before (0 = in line)", "text": "", "allowed": "-0123456789.", "room": 7}
		elif key == "U":
			cls.undo(ctx)
		elif key == "W":
			if not ctx["edits"]:
				ctx["notice"] = "There are no changes to write."
			else:
				count = len(ctx["edits"])
				ctx["ask"] = {"what": "write", "yes_no": True, "title": f"Write {count} changed track{'s' * (count > 1)} to {ctx['archive_name'][:36]}?"}

	@classmethod
	def yes_no(cls, ctx, key):
		"""Handles the answer to a yes or no question. Returns False to close the editor."""
		what = ctx["ask"]["what"]
		if key in ("Y", "N", "ESC"):
			ctx["ask"] = None
		if key == "Y":
			return not (cls.write(ctx) and what == "leave")
		return not (key == "N" and what == "leave")

	@classmethod
	def write(cls, ctx):
		"""Writes the changed tracks to the image, and to the image or file that holds it. Returns True if all went well."""
		panel, handler = ctx["panel"], ctx["vfs_handler"]
		if cls.is_read_only(panel):
			ctx["notice"] = "This image is read-only, so it can't be changed."
			return False
		old = bytes(handler.payload)
		try:
			# Nothing is asked here, so this also stops if another program changed the file
			ok, note = FileCopyEngine.save_pending_changes(panel)
			if ok:
				ok = all([handler.replace_raw_gcr_track(number, raw) for number, raw in ctx["edits"].items()])
				if ok:
					PanelSync._replace(handler, bytes(handler.payload))
					ok, note = FileCopyEngine.save_pending_changes(panel, lambda _: True)
				if not ok:
					PanelSync._replace(handler, old)
					FileCopyEngine.save_pending_changes(panel, lambda _: True)
		except Exception as err:
			ok, note = False, f"NOT SAVED: {err}"
			PanelSync._replace(handler, old)
		if not ok:
			ctx["notice"] = note or "NOT SAVED: a track no longer fits the image."
			return False
		written = list(ctx["edits"])
		ctx["edits"] = {}
		cls._forget(ctx, written)
		PanelSync._reload(panel)
		ctx["notice"] = f"Written to the image: {len(written)} track{'s' * (len(written) > 1)}. [U] can still undo."
		return True
