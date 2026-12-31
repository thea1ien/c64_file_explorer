from datetime import datetime
import heapq
import os
import re

class ArchiveCreateEngine:
	"""Makes archives in one panel from the files (or, for zip-code, the 1541 disk) in the other panel."""

	# key, extension, label, what the user should know about it
	FORMATS = [
		("ARC", ".arc", "ARC", "Packed. Unpack with ARC on the C64 or C128."),
		("LNX", ".lnx", "Lynx", "Not packed. Unpack with Lynx on the C64."),
		("LBR", ".lbr", "Library", "Not packed. Unpack with Library on the C64."),
		("LHA", ".lha", "LHA", "Packed. Unpack with LHA programs."),
		("SFX", ".sfx", "Self-extracting LHA", "Packed. RUN it on a C64, or a C128 in 128 mode, to unpack."),
		("WR3", ".wr3", "Wraptor 3", "Packed. Unpack with Wraptor 3 on the C64."),
		("ZC4", "", "Zip-Code 4-pack (1! to 4!)", "The whole disk in 4 files. Errors and copy protection can't be kept."),
		("ZC6", "", "Zip-Code six-pack (1!! to 6!!)", "The whole disk in 6 files, with its errors."),
	]
	ZIPCODE_PREFIX = {"ZC4": "1!", "ZC6": "1!!"}
	REL_FORMATS = ("ARC", "LNX")
	NEED_IMAGE_NOTE = "Mount the source image in the other panel first (.d64, .g64 or 1541 partition)."
	NEED_FILES_NOTE = "Select the files to archive in the other panel first."
	# The unpacker keeps its tables from $D900 on, and a C128 in 128 mode loads the program at $1C01
	SFX_MAX_BYTES = 2 + 0xD900 - 0x1C01
	LYNX_SIGNATURE = b"*LYNX XV  BY WILL CORLEY"
	LYNX_BASIC = (
		b"\x01\x08\x5b\x08\x0a\x00\x9753280,0:\x9753281,0:\x97646,\xc2(162):\x99\"\x93" + b"\x11" * 8 +
		b"\":\x99\"     USE LYNX TO DISSOLVE THIS FILE\":\x8910\x00\x00\x00\r"
	)

	# ------------------------------------------------------------------ what can be made

	@staticmethod
	def other_side(side):
		return "right" if side == "left" else "left"

	@staticmethod
	def is_1541_source(panel):
		h = panel.get("vfs_handler")
		return bool(panel.get("is_in_container") and h and getattr(h, "format_type", "") in ("D64", "G64"))

	@classmethod
	def get_source_items(cls, app_state, target_side):
		"""The marked files of the other panel, or the highlighted one if none are marked."""
		panel = app_state[cls.other_side(target_side)]
		if CMDPartitionManager.is_cmd_pt_view(panel):
			return []
		files = panel.get("file_list", [])
		items = [f for f in files if f.get("selected") and f.get("name") != ".."]
		h_idx = panel.get("highlight_index", 0)
		if not items and h_idx < len(files) and files[h_idx].get("name") != ".." and not files[h_idx].get("is_directory"):
			items = [files[h_idx]]
		return items

	@staticmethod
	def _item_size(panel, item):
		"""Size of a file in bytes, without unpacking it. For files on a disk image, rounded up to whole blocks."""
		if not panel.get("is_in_container"):
			try:
				return os.path.getsize(os.path.join(panel["current_path"], item["name"]))
			except OSError:
				return 0
		size = (item.get("vfs_meta") or {}).get("bytes")
		if size is not None:
			return int(size)
		digits = re.sub(r"\D", "", str(item.get("size_display", "")))
		return int(digits or 0) * 254

	@staticmethod
	def _is_rel_source(panel, item):
		if panel.get("is_in_container") and not getattr(panel.get("vfs_handler"), "has_pc_names", False):
			return RELEngine.is_rel(item)
		if panel.get("is_in_container") or not re.search(r"\.r\d\d$", item.get("name", "").lower()):
			return False
		try:
			with open(os.path.join(panel["current_path"], item["name"]), "rb") as f_in:
				return RELEngine.parse_r00(item["name"], f_in.read(64)) is not None
		except OSError:
			return False

	@classmethod
	def _items_problem(cls, panel, items):
		if not items:
			return cls.NEED_FILES_NOTE
		for item in items:
			name = item.get("name", "")
			kind = str(item.get("type_display", "")).upper().lstrip("<*").rstrip("<")
			if item.get("is_directory"):
				return f"'{name}' is a folder. Only files can be archived."
			if panel.get("is_in_container") and kind in ("DEL", "CBM", "???"):
				return f"'{name}' is not a normal file."
		return ""

	@classmethod
	def get_dialog(cls, app_state, target_side):
		"""Everything the pop-up shows, the same for both screen modes."""
		target, source = app_state[target_side], app_state[cls.other_side(target_side)]
		items = cls.get_source_items(app_state, target_side)
		problem = cls._items_problem(source, items)
		sizes = [cls._item_size(source, item) for item in items]
		blocks = sum((size + 253) // 254 for size in sizes)
		free = ImageCreatorEngine.get_available_free_bytes(target)
		in_image = bool(target.get("is_in_container"))

		rows = []
		rel_name = next((item.get("name", "") for item in items if cls._is_rel_source(source, item)), "")
		for key, ext, label, note in cls.FORMATS:
			reason = ""
			if key in cls.ZIPCODE_PREFIX:
				if not cls.is_1541_source(source):
					reason = cls.NEED_IMAGE_NOTE
			elif problem:
				reason = problem
			elif rel_name and key not in cls.REL_FORMATS:
				reason = f"'{rel_name}' is a REL file. Only ARC and Lynx can hold these."
			elif key in ("LNX", "LBR"):
				needed = blocks + 1 if key == "LNX" else (sum(sizes) + 253) // 254
				if needed * 254 > free + 254:
					reason = f"Needs {needed} blocks, but only {free // 254} are free."
			if rel_name and key == "LNX":
				note = "Not packed. Unpack REL files with Lynx XV, not Ultimate Lynx 3."
			text = f"{label} ({ext})" if ext else label
			rows.append({"key": key, "label": text, "enabled": not reason, "note": reason or note})

		side = cls.other_side(target_side).upper()
		if items:
			what = f"'{items[0].get('name', '')[:20]}'" if len(items) == 1 else f"{len(items)} files"
			source_text = f"Files from {side} panel: {what}, {blocks} blocks"
		else:
			source_text = f"Files from {side} panel: none selected"
		if in_image:
			free_text = f"Free where the archive goes: {free // 254} blocks"
		else:
			free_text = f"Free where the archive goes: {free / 1048576:,.0f} MB"
		first = next((i for i, row in enumerate(rows) if row["enabled"]), 0)
		return {"rows": rows, "source_text": source_text, "free_text": free_text, "first_row": first, "name": cls._default_name(source, items)}

	@classmethod
	def _default_name(cls, source, items):
		if items:
			base = re.sub(r"\.[A-Za-z0-9]{1,3}$", "", str(items[0].get("name", ""))) if len(items) == 1 else ""
		else:
			base = ""
		if not base and source.get("is_in_container"):
			quoted = re.search(r'"([^"]*)"', str(source.get("disk_label_msg", "")))
			base = quoted.group(1) if quoted else ""
		base = re.sub(r"^[1-6]!!?", "", base)
		clean = "".join(ch for ch in base if cls.is_name_char(ch)).strip()
		return clean.lower()[:12].strip() or "archive"

	@staticmethod
	def is_name_char(ch):
		return 32 <= ord(ch) <= 126 and ch not in '\\/:*?"<>|,=@$#'

	@classmethod
	def max_name_length(cls, key, target_panel):
		if key in cls.ZIPCODE_PREFIX:
			return 16 - len(cls.ZIPCODE_PREFIX[key])
		return 12 if target_panel.get("is_in_container") else 48

	# ------------------------------------------------------------------ reading the source files

	@staticmethod
	def _to_petscii(text):
		return bytes(ord(c) - 32 if "a" <= c <= "z" else ord(c) + 128 if "A" <= c <= "Z" else ord(c) if 32 <= ord(c) <= 126 else 63 for c in text)

	@classmethod
	def _load_files(cls, panel, items, progress_fn=None, native_geos=False, damaged=None):
		"""Returns [(PETSCII name, type letter, data), ...]. Raises ValueError with a message for the user.
		With native_geos, GEOS files (and .cvt files in a PC folder) get the letter G and keep their GEOS name.
		Names of files with unreadable sectors are added to damaged."""
		cfg = ConfigurationManager.load_application_settings()
		respect_ext, default_type = cfg.get("respect_cbm_extensions", True), cfg.get("default_cbm_filetype", "PRG")
		handler = panel.get("vfs_handler") if panel.get("is_in_container") else None
		pc_names = handler is None or getattr(handler, "has_pc_names", False)
		out, seen = [], set()
		for index, item in enumerate(items):
			name = item.get("name", "")
			if progress_fn:
				progress_fn(index + 1, len(items), name)
			if handler and DirectoryLine.is_item(handler, item):
				continue
			geos = FileCopyEngine.get_geos_label(handler, item) if handler else None
			FileCopyEngine.take_read_problems(handler)
			try:
				if handler is None:
					with open(os.path.join(panel["current_path"], name), "rb") as f_in:
						data = f_in.read()
				elif geos and not (item.get("vfs_meta") or {}).get("is_geos"):
					data = GEOSEngine.read_file(handler, item["vfs_meta"]["raw_slot"])
				else:
					data = handler.extract_file_bytes(item.get("vfs_meta") or {})
			except Exception as err:
				raise ValueError(f"Could not read '{name}': {err}") from None
			if FileCopyEngine.take_read_problems(handler) and damaged is not None:
				damaged.append(name)
			if not data:
				raise ValueError(f"'{name}' is empty. Commodore archives can't hold empty files.")

			r00 = RELEngine.parse_r00(name, data) if pc_names else None
			parsed = GEOSEngine.parse_cvt(data) if native_geos and (geos or pc_names) else None
			if parsed:
				raw_name, letter = parsed[0][3:19].split(b"\xa0")[0].split(b"\x00")[0] or b"NONAME", "G"
			elif r00 is not None:
				data, letter = RELEngine.whole_records(r00), "R"
				raw_name = r00.raw_name or cls._to_petscii(FileCopyEngine.sanitize_for_cbm_vfs(name[:-4], False)[0].lower())
			elif pc_names:
				cbm_name, cbm_type = FileCopyEngine.sanitize_for_cbm_vfs(name, respect_ext, default_type)
				raw_name, letter = cls._to_petscii(cbm_name.lower()), cbm_type[0]
			else:
				meta = item.get("vfs_meta") or {}
				slot = meta.get("raw_slot")
				raw_name = bytes(slot[3:19]) if slot else bytes(meta.get("raw_name") or cls._to_petscii(name))
				raw_name = raw_name.split(b"\xa0")[0].replace(b"\r", b"")[:16] or b"NONAME"
				letter = str(item.get("type_display", "PRG")).upper().lstrip("<*")[:1]
				if geos:
					# GEOS files travel in Convert format, and the name says so
					raw_name = (raw_name if raw_name.upper().endswith(b".CVT") else raw_name[:12] + b".CVT")
				if RELEngine.is_rel(item) and handler is not None:
					if not RELEngine.record_length(item):
						raise ValueError(f"The record length of the REL file '{name}' is missing, so it can't be used.")
					data = RELEngine.whole_records(RELData.make(data, RELEngine.record_length(item)))
				elif geos or letter not in "PSU":
					letter = "P"
			if raw_name in seen:
				raise ValueError(f"Two files would both be named '{PETSCIIDecoder.decode_name(raw_name)}' in the archive. Rename one first.")
			seen.add(raw_name)
			out.append((raw_name, letter, data if letter == "R" else bytes(data)))
		if items and not out:
			raise ValueError("Only dividing lines are selected. There is no file to pack.")
		return out

	# ------------------------------------------------------------------ packing methods

	class _LowBitWriter:
		"""Collects bits into bytes, filling each byte from its lowest bit."""
		def __init__(self):
			self.out, self.acc, self.count = bytearray(), 0, 0

		def put(self, bits, count):
			"""The lowest bit of 'bits' goes first."""
			self.acc |= bits << self.count
			self.count += count
			while self.count >= 8:
				self.out.append(self.acc & 0xFF)
				self.acc >>= 8
				self.count -= 8

		def finish(self):
			if self.count:
				self.out.append(self.acc & 0xFF)
			return bytes(self.out)

	class _HighBitWriter:
		"""Collects bits into bytes, filling each byte from its highest bit."""
		def __init__(self):
			self.out, self.acc, self.count = bytearray(), 0, 0

		def put(self, value, count):
			self.acc = (self.acc << count) | value
			self.count += count
			while self.count >= 8:
				self.count -= 8
				self.out.append((self.acc >> self.count) & 0xFF)
			self.acc &= (1 << self.count) - 1

		def finish(self):
			if self.count:
				self.out.append((self.acc << (8 - self.count)) & 0xFF)
			return bytes(self.out)

	@staticmethod
	def _arc_rle(data):
		"""Runs of 4 or more become $FE, count, value. Every $FE in the data is stored that way too."""
		out = bytearray()
		for match in re.finditer(rb"(?s)(.)\1{0,254}", data):
			run = match.group()
			if len(run) > 3 or run[0] == 0xFE:
				out += bytes((0xFE, len(run), run[0]))
			else:
				out += run
		return bytes(out)

	@classmethod
	def _arc_squeeze(cls, data):
		"""Huffman coding with the 256-entry table ARC expects. Codes are kept to 16 bits at most."""
		counts = [0] * 256
		for b in data:
			counts[b] += 1
		while True:
			heap = [(count, sym, None) for sym, count in enumerate(counts) if count]
			heapq.heapify(heap)
			serial = 256
			while len(heap) > 1:
				a, b = heapq.heappop(heap), heapq.heappop(heap)
				heapq.heappush(heap, (a[0] + b[0], serial, (a, b)))
				serial += 1
			codes = {}
			todo = [(heap[0], 0, 0)]
			while todo:
				(_, sym, pair), code, length = todo.pop()
				if pair:
					todo.append((pair[0], code, length + 1))
					todo.append((pair[1], code | (1 << length), length + 1))
				else:
					codes[sym] = (code, max(1, length))
			if max(length for _, length in codes.values()) <= 16:
				break
			counts = [(count + 1) // 2 for count in counts]
		writer = cls._LowBitWriter()
		for sym in range(256):
			code, length = codes.get(sym, (0, 0))
			writer.put(length, 5)
			writer.put(code, length)
		for b in data:
			writer.put(*codes[b])
		return writer.finish()

	@classmethod
	def _arc_crunch(cls, data):
		"""LZW with 9 to 12 bit codes; code 256 ends the data."""
		writer = cls._LowBitWriter()
		reverse = [int(f"{i:012b}"[::-1], 2) for i in range(4096)]
		table = {bytes([i]): i for i in range(256)}
		size, known = 9, 257

		def emit(code):
			nonlocal size, known
			writer.put(reverse[code] >> (12 - size), size)
			known += 1
			if known >= (1 << size) - 1 and size < 12:
				size += 1

		current, next_code = b"", 258
		for i in range(len(data)):
			longer = current + data[i : i + 1]
			if longer in table:
				current = longer
				continue
			emit(table[current])
			if next_code < 4096:
				table[longer] = next_code
				next_code += 1
			current = data[i : i + 1]
		emit(table[current])
		writer.put(reverse[256] >> (12 - size), size)
		return writer.finish()

	@staticmethod
	def _find_matches(data, min_len, max_len, max_dist, source_ok=None):
		"""Splits data into single bytes and repeats. Yields (byte, 0) or (position it was seen before, length)."""
		seen = {}
		pos, total = 0, len(data)
		while pos < total:
			best_len, best_at = 0, 0
			limit = min(max_len, total - pos)
			if limit >= min_len:
				tried = 0
				for at in reversed(seen.get(data[pos : pos + min_len], ())):
					if pos - at > max_dist or tried > 48:
						break
					tried += 1
					if best_len and data[at + best_len : at + best_len + 1] != data[pos + best_len : pos + best_len + 1]:
						continue
					length = min_len
					while length < limit and data[at + length] == data[pos + length]:
						length += 1
					if source_ok:
						length = source_ok(at, pos, length)
					if length > best_len and length >= min_len:
						best_len, best_at = length, at
						if length == limit:
							break
			step = best_len or 1
			yield (best_at, best_len) if best_len else (data[pos], 0)
			for i in range(pos, pos + step):
				seen.setdefault(data[i : i + min_len], []).append(i)
			pos += step

	@classmethod
	def _lha_pack_lh1(cls, data):
		son, prnt, update, t_size, d_code, d_len = ARCFileSystemPlugin._lh1_codec()
		root = t_size - 1
		dist_code = {}
		for index, high in enumerate(d_code):
			dist_code.setdefault(high, (index >> (8 - d_len[index]), d_len[index]))
		writer = cls._HighBitWriter()

		def put_char(char):
			node, code, length = prnt[char + t_size], 0, 0
			while node != root:
				code |= (node & 1) << length
				length += 1
				node = prnt[node]
			writer.put(code, length)
			update(char)

		pos = 0
		for value, length in cls._find_matches(data, 3, 60, 4096 - 60):
			if not length:
				put_char(value)
				pos += 1
				continue
			put_char(256 - 3 + length)
			dist = pos - value - 1
			writer.put(*dist_code[dist >> 6])
			writer.put(dist & 0x3F, 6)
			pos += length
		return writer.finish()

	@classmethod
	def _wr3_pack(cls, data):
		"""Wraptor's packing: repeats of up to 31 bytes, found by their place in a 4096-byte window."""
		writer = cls._HighBitWriter()
		bits = 8

		def usable(at, pos, length):
			"""Shortens a repeat that would cross the end of the window or overlap the bytes being written."""
			return min(length, 4095 - (at & 0x0FFF), pos - at)

		for value, length in cls._find_matches(data, 3, 31, 4096 - 31, usable):
			if not length:
				writer.put(value, 9)
				continue
			offset = (value & 0x0FFF) + 1
			while offset >= 1 << bits:
				writer.put(1, 1)
				writer.put(0, bits)
				writer.put(1, 1)
				bits += 1
			writer.put(1, 1)
			writer.put(offset, bits)
			writer.put(length, 5)
		writer.put(1, 1)
		writer.put(0, bits)
		writer.put(0, 1)
		return writer.finish()

	# ------------------------------------------------------------------ archive formats

	@staticmethod
	def _dos_date_time():
		now = datetime.now()
		return ((now.year - 1980) << 9) | (now.month << 5) | now.day, (now.hour << 11) | (now.minute << 5) | (now.second // 2)

	@classmethod
	def build_arc(cls, files, progress_fn=None):
		date, _ = cls._dos_date_time()
		out = bytearray()
		for index, (name, letter, data) in enumerate(files):
			if progress_fn:
				progress_fn(index + 1, len(files), PETSCIIDecoder.decode_name(name))
			if len(data) > 0xFFFFFF:
				raise ValueError("A file in an ARC archive can't be larger than 16 MB.")
			packed = cls._arc_rle(data)
			choices = [(0, data), (1, b"\xfe" + packed), (2, cls._arc_squeeze(data)), (3, cls._arc_crunch(packed)), (4, cls._arc_squeeze(packed))]
			mode, body = min(choices, key=lambda choice: (len(choice[1]), choice[0]))
			entry_size = 11 + len(name) + 3 + len(body)
			blocks = (entry_size + 253) // 254
			if blocks > 0xFFFF:
				raise ValueError("A file in an ARC archive can't take more than 65535 blocks.")
			out += bytes((2, mode)) + ARCFileSystemPlugin.arc_checksum(data).to_bytes(2, "little") + len(data).to_bytes(3, "little")
			out += blocks.to_bytes(2, "little") + letter.encode("ascii") + bytes((len(name),)) + name + bytes((data.record_len if letter == "R" else 0xFE,)) + date.to_bytes(2, "little") + body
			out += b"\x00" * (blocks * 254 - entry_size)
		return bytes(out)

	@classmethod
	def build_lnx(cls, files):
		entries = b""
		for name, letter, data in files:
			blocks = (len(data) + 253) // 254
			last_used = len(data) - (blocks - 1) * 254 + 1
			if letter == "R" and blocks > 720:
				raise ValueError("A REL file in a Lynx archive can have 720 blocks at most. Try ARC.")
			sides = RELEngine.count_sides(blocks, False) if letter == "R" else 0
			record = f" {data.record_len} \r" if letter == "R" else ""
			entries += name.ljust(16, b"\xa0") + f"\r {blocks + sides} \r{letter}\r{record} {last_used} \r".encode("ascii")
		dir_blocks = 0
		header = b""
		while len(header) > dir_blocks * 254 or not dir_blocks:
			dir_blocks += 1
			header = cls.LYNX_BASIC + f" {dir_blocks}  ".encode("ascii") + cls.LYNX_SIGNATURE + f"\r {len(files)} \r".encode("ascii") + entries
		out = bytearray(header.ljust(dir_blocks * 254, b"\x00"))
		for index, (_, letter, data) in enumerate(files):
			if letter == "R":
				# The index goes first. Its block numbers belong to the old disk: Lynx puts in the new ones when it unpacks
				blocks = (len(data) + 253) // 254
				places = [(1 + n // 17, n % 17) for n in range(blocks + RELEngine.count_sides(blocks, False))]
				for raw in RELEngine.build_sides(places[:blocks], places[blocks:], data.record_len, False):
					out += raw[2:]
			out += data
			if index < len(files) - 1:
				out += b"\x00" * (-len(data) % 254)
		return bytes(out)

	@staticmethod
	def build_lbr(files):
		out = bytearray(LBRFileSystemPlugin.SIGNATURE + f" {len(files)} \r".encode("ascii"))
		for name, letter, data in files:
			out += name + f"\r{letter}\r {len(data)} \r".encode("ascii")
		for _, _, data in files:
			out += data
		return bytes(out)

	@classmethod
	def build_lha(cls, files, progress_fn=None):
		date, time_now = cls._dos_date_time()
		out = bytearray()
		for index, (name, letter, data) in enumerate(files):
			if progress_fn:
				progress_fn(index + 1, len(files), PETSCIIDecoder.decode_name(name))
			method, body = b"-lh1-", cls._lha_pack_lh1(data)
			if len(body) >= len(data):
				method, body = b"-lh0-", data
			ascii_name = bytes(b + 32 if 65 <= b <= 90 else b - 128 if 193 <= b <= 218 else b - 32 if 97 <= b <= 122 else b for b in name) + b"\x00" + letter.encode("ascii")
			header = method + len(body).to_bytes(4, "little") + len(data).to_bytes(4, "little") + time_now.to_bytes(2, "little") + date.to_bytes(2, "little")
			header += b"\x00\x00" + bytes((len(ascii_name),)) + ascii_name + ARCFileSystemPlugin.lha_crc(data).to_bytes(2, "little")
			out += bytes((len(header), sum(header) & 0xFF)) + header + body
		return bytes(out) + b"\x00\x00"

	@classmethod
	def build_sfx(cls, files, progress_fn=None):
		out = ARCFileSystemPlugin.get_sfx_stub_bytes() + cls.build_lha(files, progress_fn)
		if len(out) > cls.SFX_MAX_BYTES:
			raise ValueError(
				f"Too large to run: the .sfx would be {(len(out) + 253) // 254} blocks, and a C128 in 128 mode can use {cls.SFX_MAX_BYTES // 254}. "
				"Choose fewer files or another type."
			)
		return out

	@staticmethod
	def _wr3_geos_body(cvt):
		"""Lays out a GEOS file as Wraptor 3 does before packing. Returns (type id, bytes).
		WRAFileSystemPlugin._split_vlir_records describes the segments of VLIR records."""
		dir_ent, info_blk, is_vlir, payload = GEOSEngine.parse_cvt(cvt)
		out = bytearray(dir_ent[21:30] + info_blk)
		if not is_vlir:
			return (dir_ent[0] & 0x0F) + 1, bytes(out + payload)
		records = dict(payload)
		for rec_no in range(127):
			# The real index holds track and sector. Only "used", "empty" and "unused" matter for unpacking
			out += b"\x00\x00" if rec_no not in records else b"\x00\xff" if records[rec_no] is None else b"\x01\x01"
		for rec_no in range(127):
			rest = records.get(rec_no)
			more = True
			while more:
				if len(out) % 4096 >= 4093:
					out += b"\x00" * (4096 - len(out) % 4096)
				room = 4094 - len(out) % 4096
				more = rest is not None and len(rest) + 1 > room
				if more:
					out += (0x8000 | room).to_bytes(2, "little") + rest[:room]
					rest = rest[room:]
				else:
					out += b"\x00\x00" if rest is None else (len(rest) + 1).to_bytes(2, "little") + rest + b"\x00"
		return (dir_ent[0] & 0x0F) + 1, bytes(out)

	@classmethod
	def build_wr3(cls, files, progress_fn=None):
		type_ids = {"S": 2, "P": 3, "U": 4}
		out = bytearray()
		for index, (name, letter, data) in enumerate(files):
			if progress_fn:
				progress_fn(index + 1, len(files), PETSCIIDecoder.decode_name(name))
			blocks = (len(data) + 253) // 254
			if blocks > 0xFFFF:
				raise ValueError("A file in a Wraptor archive can't be larger than 65535 blocks.")
			if letter == "G":
				type_id, full = cls._wr3_geos_body(data)
			else:
				type_id, full = type_ids[letter], b"\x00" * 7 + blocks.to_bytes(2, "little") + data
			out += b"\xffBL\xff" + name + bytes((0, type_id)) + cls._wr3_pack(full) + WRAFileSystemPlugin.checksum(full).to_bytes(2, "little")
		return bytes(out)

	# ------------------------------------------------------------------ zip-code

	GCR_VALUE = {g: v for v, g in enumerate((10, 11, 18, 19, 14, 15, 22, 23, 9, 25, 26, 27, 13, 29, 30, 21))}

	@classmethod
	def _gcr_decode(cls, bits, pos, count):
		"""Decodes count bytes from a string of bits. A byte that isn't valid GCR becomes None."""
		out = []
		for at in range(pos, pos + count * 10, 10):
			high, low = cls.GCR_VALUE.get(int(bits[at : at + 5] or "0", 2)), cls.GCR_VALUE.get(int(bits[at + 5 : at + 10] or "0", 2))
			out.append(None if high is None or low is None else high * 16 + low)
		return out

	@staticmethod
	def _bits_to_bytes(bits, pos, count):
		return int(bits[pos : pos + count * 8], 2).to_bytes(count, "big")

	@classmethod
	def _read_g64_track(cls, stream):
		"""Reads a track as a 1541 would. Returns a dict with:
		all_sync: nothing but sync; sectors: [(decoded header, 10 header bytes, 326 data bytes, decoded data), ...];
		other: number of other blocks that a standard disk doesn't have."""
		bits = f"{int.from_bytes(stream, 'big'):0{len(stream) * 8}b}" if stream else ""
		if "0" not in bits:
			return {"all_sync": True, "sectors": [], "other": 0, "syncs": 0}
		start = bits.rfind("0") + 1
		bits = bits[start:] + bits[:start]
		twice = bits + bits
		syncs = [match.end() for match in re.finditer("1{10,}", bits)]
		sectors, other = [], 0
		for index, end in enumerate(syncs):
			header = cls._gcr_decode(twice, end, 8)
			if header[0] == 8 or twice[end : end + 8] == "01010010":
				data_at = syncs[(index + 1) % len(syncs)]
				sectors.append((
					header, cls._bits_to_bytes(twice, end, 10),
					cls._bits_to_bytes(twice + bits, data_at, 326), cls._gcr_decode(twice + bits, data_at, 258),
				))
			elif header[0] != 7:
				other += 1
		return {"all_sync": False, "sectors": sectors, "other": other, "syncs": len(syncs)}

	@classmethod
	def _read_disk(cls, handler):
		"""Reads a mounted 1541 disk. Returns {track: result of _read_g64_track}, with half tracks at .5."""
		if handler.format_type == "G64":
			raw = bytes(handler.payload)
			tracks = {}
			for index in range(raw[9]):
				offset = int.from_bytes(raw[12 + index * 4 : 16 + index * 4], "little")
				if offset:
					length = int.from_bytes(raw[offset : offset + 2], "little")
					tracks[index / 2 + 1] = cls._read_g64_track(raw[offset + 2 : offset + 2 + length])
			return tracks

		# A .d64 holds sectors only: write them as the drive would, with the errors from its error table
		raw = bytes(handler.payload)
		track_count = 40 if len(raw) >= 196608 else 35
		spt = lambda trk: 21 if trk < 18 else 19 if trk < 25 else 18 if trk < 31 else 17
		total = sum(spt(trk) for trk in range(1, track_count + 1))
		errors = raw[total * 256 : total * 257] if len(raw) == total * 257 else b"\x01" * total
		bam_at = sum(spt(trk) for trk in range(1, 18)) * 256
		id1, id2 = raw[bam_at + 0xA2], raw[bam_at + 0xA3]
		encode = ZipCodeEngine._gcr_encode_block
		tracks, index = {}, 0
		for trk in range(1, track_count + 1):
			sectors = []
			for sec in range(spt(trk)):
				data, error = raw[index * 256 : index * 256 + 256], errors[index]
				index += 1
				if error in (2, 3):
					continue
				h1, h2 = (id1 ^ 0xFF, id2) if error == 0x0B else (id1, id2)
				header = [8, sec ^ trk ^ h2 ^ h1 ^ (0xFF if error == 9 else 0), sec, trk, h2, h1, 15, 15]
				check = 0
				for b in data:
					check ^= b
				block = [0 if error == 4 else 7, *data, check ^ (0xFF if error == 5 else 0)]
				sectors.append((header, encode(bytes(header)), encode(bytes(block) + b"\x00\x00") + b"\x55", block))
			tracks[float(trk)] = {"all_sync": False, "sectors": sectors, "other": 0, "syncs": len(sectors) * 2}
		return tracks

	@staticmethod
	def _disk_id(tracks):
		for header, *_ in tracks.get(18.0, {"sectors": []})["sectors"]:
			if None not in header[:6]:
				return header[4], header[5]
		return None

	@classmethod
	def _sector_state(cls, sector, track, disk_id):
		"""What a 1541 reports for this sector: "" if it is good, else the reason."""
		header, _, _, block = sector
		if None in header[:6]:
			return "damaged header"
		if header[1] ^ header[2] ^ header[3] ^ header[4] ^ header[5]:
			return "header checksum error 27"
		if header[3] != track:
			return "wrong track number"
		if (header[4], header[5]) != disk_id:
			return "disk ID error 29"
		if block[0] != 7:
			return "data block error 22"
		if None in block:
			return "read error 24"
		check = 0
		for b in block[1:]:
			check ^= b
		return "data checksum error 23" if check else ""

	@classmethod
	def _pack_zipcode_sector(cls, track, sector, data):
		"""One sector of a 4-pack: one repeated byte, runs replaced, or as it is."""
		if data == data[:1] * 256:
			return bytes((track | 0x40, sector, data[0]))
		unused = next((value for value in range(256) if value not in data), None)
		if unused is not None:
			packed = bytearray()
			for match in re.finditer(rb"(?s)(.)\1{0,254}", data):
				run = match.group()
				packed += bytes((unused, len(run), run[0])) if len(run) > 3 else run
			if len(packed) < 252:
				return bytes((track | 0x80, sector, len(packed), unused)) + packed
		return bytes((track, sector)) + data

	@classmethod
	def build_zipcode_4pack(cls, tracks):
		"""Returns ([4 parts], [what gets lost]). Raises ValueError where the real Zip-Code stops with an error."""
		lost = []
		disk_id = cls._disk_id(tracks)
		if not disk_id:
			raise ValueError("The real Zip-Code can't read this disk: no disk ID was found on track 18.")
		parts = []
		for part in (1, 2, 3, 4):
			first, last = ZipCodeEngine.PART_TRACK_RANGES[part]
			out = bytearray(b"\xfe\x03" + bytes((disk_id[1], disk_id[0])) if part == 1 else b"\x00\x04")
			for trk in range(first, last + 1):
				info = tracks.get(float(trk), {"all_sync": False, "sectors": [], "other": 0})
				if info["all_sync"]:
					raise ValueError(f"The real Zip-Code would stop forever on track {trk}, which holds only a sync mark.")
				count = ImageGeometryRegistry.get_sectors_in_track("D64", trk)
				good, reasons = {}, {}
				for sector in info["sectors"]:
					state = cls._sector_state(sector, trk, disk_id)
					number = sector[0][2]
					if state:
						reasons.setdefault(number, state)
					elif number not in good:
						good[number] = bytes(sector[3][1:257])
				for number in range(count):
					if number not in good:
						why = reasons.get(number, "sector not found")
						raise ValueError(f"The real Zip-Code 4-pack would stop at track {trk}, sector {number}: {why}. Try the six-pack.")
				if len(info["sectors"]) > count or info["other"]:
					lost.append(f"extra data on track {trk}")
				step = (count + 1) // 2
				for slot in range(count):
					number = slot // 2 + (step if slot % 2 else 0)
					out += cls._pack_zipcode_sector(trk, number, good[number])
			parts.append(bytes(out))
		for trk, info in tracks.items():
			if trk > 35 or trk % 1:
				if info["sectors"] or info["other"]:
					lost.append(f"track {trk:g}")
		return parts, lost

	@classmethod
	def build_zipcode_sixpack(cls, tracks):
		"""Returns ([6 parts], [what gets lost]). Raises ValueError where the real Zip-Code would never finish."""
		lost = []
		extended = any(35 < trk <= 40 and trk % 1 == 0 and info["sectors"] for trk, info in tracks.items())
		last_track = 40 if extended else 35
		parts = []
		for part in range(1, 7):
			first, last = ZipCodeEngine.SIXPACK_TRACK_RANGES[part]
			out = bytearray(b"\xff\x03" + (b"\x29" if extended else b"\x24"))
			for trk in range(first, min(last, last_track) + 1):
				info = tracks.get(float(trk), {"all_sync": False, "sectors": [], "other": 0})
				if info["all_sync"]:
					raise ValueError(f"The real Zip-Code would stop forever on track {trk}, which holds only a sync mark.")
				limit = ImageGeometryRegistry.get_sectors_in_track("D64", trk) if trk <= 35 else 17
				sectors = info["sectors"][:limit]
				if len(info["sectors"]) > limit or info["other"]:
					lost.append(f"extra data on track {trk}")
				table = b"".join(sector[1] for sector in sectors)
				out += table.ljust(255, b"\x00") + bytes((len(sectors),))
				for slot in ZipCodeEngine._sixpack_slot_order(len(sectors)):
					data = sectors[slot][2]
					# The drive holds the end of the block in front of its beginning
					out += data[256:326] + data[:256]
			parts.append(bytes(out))
		for trk, info in tracks.items():
			if trk % 1 or trk > last_track:
				if info["sectors"] or info["other"]:
					lost.append(f"track {trk:g}")
		return parts, lost

	# ------------------------------------------------------------------ writing the result

	@staticmethod
	def _existing_size(panel, file_name):
		"""Bytes that replacing this file frees, or None if there is no such file."""
		if panel.get("is_in_container"):
			info = panel["vfs_handler"].check_target_for_duplicate_filename(file_name, force_replace=False)
			if info.get("is_directory"):
				raise ValueError(f"A folder named '{file_name}' is already there.")
			if not info.get("exists"):
				return None
			for item in panel["vfs_handler"].file_list:
				if item.get("name", "").replace("_", " ").strip().upper() == file_name.upper():
					return int(re.sub(r"\D", "", str(item.get("size_display", ""))) or 0) * 254
			return 0
		path = os.path.join(panel["current_path"], file_name)
		if os.path.isdir(path):
			raise ValueError(f"A folder named '{file_name}' is already there.")
		return os.path.getsize(path) if os.path.exists(path) else None

	@classmethod
	def _write_outputs(cls, panel, outputs, overwrite_fn):
		"""Writes all files, or none. Returns "" if the user cancelled, else a message. Raises ValueError on failure."""
		in_image = bool(panel.get("is_in_container"))
		freed, replace = 0, set()
		for name, _ in outputs:
			old = cls._existing_size(panel, name)
			if old is not None:
				if not overwrite_fn or overwrite_fn(name) != "REPLACE":
					return ""
				replace.add(name)
				freed += old
		size = lambda data: (len(data) + 253) // 254 * 254 if in_image else len(data)
		needed, free = sum(size(data) for _, data in outputs), ImageCreatorEngine.get_available_free_bytes(panel) + freed
		if needed > free:
			if in_image:
				raise ValueError(f"Not enough room: {needed // 254} blocks needed, {free // 254} free. Nothing was written.")
			raise ValueError(f"Not enough room: {needed:,} bytes needed, {free:,} free. Nothing was written.")

		written = []
		try:
			for name, data in outputs:
				if in_image:
					handler = panel["vfs_handler"]
					if name in replace:
						handler.check_target_for_duplicate_filename(name, force_replace=True)
					ok, message = handler.write_file(name, data, "PRG")
					if not ok:
						raise ValueError(message)
					written.append(name)
				else:
					path = os.path.join(panel["current_path"], name)
					written.append(name)
					with open(path, "wb") as f_out:
						f_out.write(data)
		except (OSError, ValueError) as err:
			for name in written:
				try:
					if in_image:
						panel["vfs_handler"].check_target_for_duplicate_filename(name, force_replace=True)
					else:
						os.remove(os.path.join(panel["current_path"], name))
				except (OSError, ValueError):
					pass
			text = getattr(err, "strerror", None) or str(err)
			raise ValueError(f"Could not write the file: {text}") from None
		names = f"'{outputs[0][0]}'" if len(outputs) == 1 else f"'{outputs[0][0]}' to '{outputs[-1][0]}'"
		total = sum((len(data) + 253) // 254 for _, data in outputs)
		return f"SUCCESS: Created {names} ({total} blocks)."

	@classmethod
	def create(cls, app_state, target_side, key, name, overwrite_fn=None, confirm_fn=None, progress_fn=None):
		"""Makes the archive. Returns (done, message)."""
		target, source = app_state[target_side], app_state[cls.other_side(target_side)]
		name = str(name or "").strip()
		if not name:
			return False, "ERROR: Enter a name for the archive."
		longest = cls.max_name_length(key, target)
		if len(name) > longest:
			return False, f"ERROR: The name can have {longest} characters at most for this type."
		row = next(row for row in cls.get_dialog(app_state, target_side)["rows"] if row["key"] == key)
		if not row["enabled"]:
			return False, f"ERROR: {row['note']}"

		note, damaged = "", []
		try:
			if key in cls.ZIPCODE_PREFIX:
				if progress_fn:
					progress_fn(1, 1, "reading the disk")
				tracks = cls._read_disk(source["vfs_handler"])
				parts, lost = (cls.build_zipcode_4pack if key == "ZC4" else cls.build_zipcode_sixpack)(tracks)
				if lost:
					shown = ", ".join(lost[:6]) + (f" and {len(lost) - 6} more" if len(lost) > 6 else "")
					if not confirm_fn or not confirm_fn(f"Warning: some data might be lost. Zip-Code can't keep: {shown}. Make the archive anyway?"):
						return False, "Create Archive cancelled."
					note = " Some data might be lost."
				bang = cls.ZIPCODE_PREFIX[key][1:]
				outputs = [(f"{index}{bang}{name}", part) for index, part in enumerate(parts, start=1)]
				if not target.get("is_in_container"):
					respect = ConfigurationManager.load_application_settings().get("respect_cbm_extensions", True)
					outputs = [(FileCopyEngine.sanitize_for_host_os(out_name, "PRG", respect), part) for out_name, part in outputs]
			else:
				files = cls._load_files(source, cls.get_source_items(app_state, target_side), progress_fn, native_geos=key == "WR3", damaged=damaged)
				if key == "LNX":
					data = cls.build_lnx(files)
				elif key == "LBR":
					data = cls.build_lbr(files)
				else:
					builder = {"ARC": cls.build_arc, "LHA": cls.build_lha, "SFX": cls.build_sfx, "WR3": cls.build_wr3}[key]
					data = builder(files, progress_fn)
				ext = next(ext for fmt, ext, _, _ in cls.FORMATS if fmt == key)
				outputs = [(name if name.lower().endswith(ext) else name + ext, data)]
			message = cls._write_outputs(target, outputs, overwrite_fn)
		except ValueError as err:
			return False, f"ERROR: {err}"
		if not message:
			return False, "Create Archive cancelled."
		for item in source.get("file_list", []):
			item.pop("selected", None)
		FileCopyEngine.refresh_after_host_change(app_state, target_side)
		if damaged:
			more = f" and {len(damaged) - 1} more" if len(damaged) > 1 else ""
			message = f"WARNING: '{damaged[0]}'{more} damaged on the source disk and may be wrong in the archive. {message}"
		return True, message + note
