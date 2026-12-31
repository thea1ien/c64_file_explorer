class CPMFileSystem(BaseVFSHandler):
	"""The CP/M side of a mounted disk image or partition. It shows and changes the same image as the driver it was made from.

	All CP/M disks have their directory in the first two blocks: 32 bytes for every 16 KB of a file (32 KB on a 1571),
	with the user number (or $E5 if free), the name, the length in records of 128 bytes, and the numbers of the blocks.
	Only the order in which the sectors make up the blocks differs. It was checked against CP/M 2.2 and 3.0.
	"""
	FORMATS = {
		"C64": {"title": "C64 CP/M (1541)", "image": "D64", "block": 1024, "entries": 64, "fold": 1},
		"C128-41": {"title": "C128 CP/M (1541)", "image": "D64", "block": 1024, "entries": 64, "fold": 1},
		"C128-71": {"title": "C128 CP/M (1571)", "image": "D71", "block": 2048, "entries": 128, "fold": 2},
		"C128-81": {"title": "C128 CP/M (1581)", "image": "D81", "block": 2048, "entries": 128, "fold": 1},
	}
	IMAGE_TRACKS = {"D64": 35, "D71": 70, "D81": 80}
	SYSTEM_FILES = ("CPM+.SYS", "CCP.COM")
	NAME_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#$%&'-@^_+"
	# What a disk was mounted from belongs to the driver below
	SHARED = (
		"parent_dhd_handler", "parent_partition_id", "parent_vfs_handler", "parent_vfs_meta", "parent_vfs_name", "parent_vfs_type",
	)
	_maps = {}

	format_type = "CPM"
	has_pc_names = True
	size_heading = "Size"

	def __init__(self, cbm_handler, kind):
		self.cbm_handler = cbm_handler
		self.kind = kind
		self.file_list = []
		self.no_sector_editor = True
		self.no_bam_editor = True
		self.default_dir_track = 1
		self.default_dir_sector = 0
		self.max_tracks_limit = self.IMAGE_TRACKS[self.FORMATS[kind]["image"]]
		self.mount()

	def __getattr__(self, name):
		if name in CPMFileSystem.SHARED:
			return getattr(self.__dict__["cbm_handler"], name)
		raise AttributeError(name)

	@property
	def payload(self):
		return self.cbm_handler.payload

	@property
	def archive_name(self):
		return getattr(self.cbm_handler, "archive_name", "")

	@property
	def read_only(self):
		return bool(getattr(self.cbm_handler, "read_only", False))

	# ------------------------------------------------------------------ where the blocks are

	@classmethod
	def sector_order(cls, kind):
		"""Returns the (track, sector) of all sectors that make up the blocks, from block 0 on."""
		if kind not in cls._maps:
			if kind == "C64":
				order = [(track, sector) for track in range(3, 36) if track != 18 for sector in range(17)]
			elif kind == "C128-81":
				# The first half of track 40 belongs to the 1581
				order = [(track, sector) for track in range(1, 81) for sector in range(40) if track != 40 or sector >= 20]
			else:
				order = []
				for side in range(0, 70 if kind == "C128-71" else 35, 35):
					one_side = []
					for track in range(1, 36):
						count = ImageGeometryRegistry.get_sectors_in_track("D64", track)
						one_side += [(side + track, step * 5 % count) for step in range(count)]
					one_side.remove((side + 18, 0))
					order += one_side[2:] # The first two are boot sectors
			size = cls.FORMATS[kind]["block"] // 256
			cls._maps[kind] = order[: len(order) // size * size]
		return cls._maps[kind]

	@classmethod
	def _block_sectors(cls, kind, number):
		size = cls.FORMATS[kind]["block"] // 256
		return cls.sector_order(kind)[number * size : (number + 1) * size]

	@classmethod
	def _block_count(cls, kind):
		return len(cls.sector_order(kind)) * 256 // cls.FORMATS[kind]["block"]

	@staticmethod
	def _read_sectors(handler, sectors):
		"""Reads sectors from the driver below. Raises ValueError if one is missing."""
		parts = []
		for track, sector in sectors:
			data = handler.read_virtual_sector(track, sector)
			if not data or len(data) != 256:
				raise ValueError(f"Track {track} sector {sector} can't be read.")
			parts.append(bytes(data))
		return b"".join(parts)

	# ------------------------------------------------------------------ recognizing a CP/M disk

	@classmethod
	def _parse_entry(cls, kind, raw):
		"""Returns (user, name, first record group, records, blocks) of a directory entry, or None if it can't be a file's."""
		spec, count = cls.FORMATS[kind], cls._block_count(kind)
		wide = 2 if count > 255 else 1
		letters = bytes(code & 0x7F for code in raw[1:12])
		blocks = [int.from_bytes(raw[pos : pos + wide], "little") for pos in range(16, 32, wide)]
		used = [number for number in blocks if number]
		if raw[0] > 15 or not letters.strip() or any(not 32 <= code < 127 for code in letters):
			return None
		if raw[12] > 31 or raw[14] > 63 or raw[15] > 128 or any(not 2 <= number < count for number in used) or len(set(used)) < len(used):
			return None
		extent = raw[12] + 32 * raw[14]
		records = extent % spec["fold"] * 128 + raw[15]
		if (records * 128 + spec["block"] - 1) // spec["block"] != len(used):
			return None
		name, ending = letters[:8].decode("ascii").rstrip(), letters[8:].decode("ascii").rstrip()
		return raw[0], f"{name}.{ending}" if ending else name, extent // spec["fold"], records, blocks

	@classmethod
	def _is_directory(cls, kind, data):
		"""True if the data is a CP/M directory. One that is slightly damaged is still recognized."""
		files, empty, other, bad, used = 0, 0, 0, 0, set()
		for pos in range(0, len(data), 32):
			raw = data[pos : pos + 32]
			if raw[0] == 0xE5:
				empty += 1
				continue
			if 16 <= raw[0] <= 33: # Passwords, the disk label and time stamps of CP/M 3
				other += 1
				continue
			entry = cls._parse_entry(kind, raw)
			blocks = {number for number in entry[4] if number} if entry else set()
			if not entry or used & blocks:
				bad += 1
			else:
				files += 1
				used |= blocks
		if not files:
			return not bad and not other and empty > 0
		return other <= (files + other + empty) // 2 and bad * 8 <= files + other

	@classmethod
	def identify(cls, handler):
		"""Returns the CP/M format of a mounted disk, or "". The answer is kept until the image changes."""
		import zlib
		image = getattr(handler, "format_type", "")
		if image not in ("D64", "G64", "D71", "D81") or not hasattr(handler, "read_virtual_sector"):
			return ""
		if image == "D81" and int(getattr(handler, "current_dir_track", 40) or 40) != 40:
			return "" # Inside a 1581 partition the whole disk isn't in view
		payload = handler.payload
		stamp = (len(payload), zlib.crc32(payload))
		known = getattr(handler, "_cpm_kind", None)
		if known and known[0] == stamp:
			return known[1]
		kinds = {"D81": ["C128-81"], "D71": ["C64", "C128-41"]}.get(image, ["C64", "C128-41"])
		found = ""
		if image == "G64" or len(payload) >= {"D64": 174848, "D71": 349696, "D81": 819200}[image]:
			try:
				boot = cls._read_sectors(handler, [(1, 0)])
				if boot[:3] == b"CBM":
					kinds.reverse()
				if image == "D71" and boot[255] == 0xFF: # Marks a disk that uses both sides
					kinds.insert(0, "C128-71")
			except (ValueError, TypeError, IndexError):
				pass # A .g64 can lack the boot sector
			for kind in kinds:
				try:
					data = cls._read_sectors(handler, cls._block_sectors(kind, 0) + cls._block_sectors(kind, 1))
				except (ValueError, TypeError, IndexError):
					continue
				if cls._is_directory(kind, data):
					found = kind
					break
		handler._cpm_kind = (stamp, found)
		return found

	# ------------------------------------------------------------------ switching a panel

	@classmethod
	def switch_label(cls, panel):
		"""The menu item that switches between the two views, or "" if the disk has no CP/M side."""
		handler = panel.get("vfs_handler") if panel.get("is_in_container") else None
		if isinstance(handler, cls):
			return " Switch to CBM Mode "
		return " Switch to CP/M Mode " if handler and cls.identify(handler) else ""

	@classmethod
	def switch_panel(cls, panel):
		"""Shows the other side of the disk in a panel. Returns a message."""
		handler = panel.get("vfs_handler") if panel.get("is_in_container") else None
		if isinstance(handler, cls):
			shown, title = handler.cbm_handler, "CBM"
			shown.mount()
			listing = shown.list_directory()
			if isinstance(listing, list):
				shown.file_list = listing
			panel["no_sector_editor"] = getattr(handler, "panel_no_sector_editor", False)
		else:
			kind = cls.identify(handler) if handler else ""
			if not kind:
				return "ALERT: This is not a CP/M disk."
			shown, title = cls(handler, kind), cls.FORMATS[kind]["title"]
			shown.panel_no_sector_editor = panel.get("no_sector_editor", False)
			shown.host_folder = panel.get("backed_host_path", "")
			panel["no_sector_editor"] = True # The sector editor works in CBM mode
		panel["vfs_handler"] = shown
		panel["highlight_index"] = 0
		panel["top_visible_row"] = 0
		panel["file_list"] = shown.file_list
		panel["disk_label_msg"] = getattr(shown, "disk_label_msg", "")
		panel["free_sectors_count"] = getattr(shown, "free_sectors_count", 0)
		return f"SUCCESS: The disk is now shown in {title} mode."

	@classmethod
	def run_copy_system(cls, app_state, side, confirm_fn):
		"""Makes the CP/M disk in a panel start CP/M, with the system of the one in the other panel. Returns a message."""
		source = cls.boot_source(app_state, side)
		if not source:
			return "ALERT: Open a CP/M disk that can start CP/M in the other panel, in the same format."
		if not confirm_fn("Copy the CP/M system from the disk in the other panel? The files on this disk are kept."):
			return "Copying the CP/M system was cancelled."
		_, message = app_state[side]["vfs_handler"].make_bootable(source)
		FileCopyEngine._refresh_panel_view(app_state[side])
		return message

	@staticmethod
	def no_editor_text(app_state):
		"""Why the active panel has no sector editor."""
		panel = app_state[app_state.get("active_side", "left")]
		if panel.get("is_in_container") and isinstance(panel.get("vfs_handler"), CPMFileSystem):
			return "ALERT: Switch to CBM Mode first to open Sector Editor."
		return "ALERT: Mount a disk image first to open Sector Editor."

	@staticmethod
	def free_text(panel):
		return getattr(panel.get("vfs_handler"), "free_label", "") or f"{panel.get('free_sectors_count', 0)} BLOCKS FREE"

	@classmethod
	def mount_note(cls, panel):
		"""Added to the message after mounting a CP/M disk."""
		handler = panel.get("vfs_handler") if panel.get("is_in_container") else None
		kind = "" if handler is None or isinstance(handler, cls) else cls.identify(handler)
		return f"{cls.FORMATS[kind]['title']} disk: see Switch to CP/M Mode in the menu." if kind else ""

	# ------------------------------------------------------------------ reading

	def mount(self):
		"""Reads the directory again."""
		spec = self.FORMATS[self.kind]
		data = self._read_sectors(self.cbm_handler, self._block_sectors(self.kind, 0) + self._block_sectors(self.kind, 1))
		self.slots = [bytearray(data[pos : pos + 32]) for pos in range(0, spec["entries"] * 32, 32)]
		self.used_blocks, files = {0, 1}, {}
		for index, raw in enumerate(self.slots):
			if raw[0] > 15:
				continue
			entry = self._parse_entry(self.kind, raw)
			if not entry:
				self.used_blocks |= self._claimed_blocks(raw) # Never write over what a damaged entry may still hold
				continue
			user, name, group, records, blocks = entry
			self.used_blocks |= {number for number in blocks if number}
			node = files.setdefault((user, name), {"slots": [], "parts": [], "locked": False})
			node["slots"].append(index)
			node["parts"].append((group, records, blocks))
			node["locked"] = node["locked"] or bool(raw[9] & 0x80)
		self.files = files
		self.free_blocks = self._block_count(self.kind) - len(self.used_blocks)
		self.free_entries = sum(raw[0] == 0xE5 for raw in self.slots)
		self.free_sectors_count = self.free_blocks * spec["block"] // 256
		self.free_label = f"{self.free_blocks * spec['block'] // 1024}K, {self.free_entries} ENTRIES FREE"
		self.disk_label_msg = spec["title"]
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": " ", "modify_time_str": " -- -- -- "
		}]
		for (user, name), node in sorted(files.items(), key=lambda pair: pair[0]):
			blocks = sum(1 for part in node["parts"] for number in part[2] if number)
			self.file_list.append({
				"name": name, "is_directory": False, "is_virtual_container": False,
				"type_display": (f"U{user}" if user else "CPM") + ("<" if node["locked"] else ""),
				"size_display": f"{blocks * spec['block'] // 1024}K",
				"modify_time_str": "  -- -- --  ",
				"vfs_meta": {"cpm_user": user, "cpm_name": name},
			})

	def _claimed_blocks(self, raw):
		wide, count = 2 if self._block_count(self.kind) > 255 else 1, self._block_count(self.kind)
		return {number for number in (int.from_bytes(raw[pos : pos + wide], "little") for pos in range(16, 32, wide)) if number < count}

	def extract_file_bytes(self, vfs_meta_node):
		"""Returns a file. Its length is a multiple of 128, as CP/M doesn't store the exact one."""
		node = self.files.get((vfs_meta_node.get("cpm_user"), vfs_meta_node.get("cpm_name")))
		if not node:
			raise ValueError("The file is not on the disk any more.")
		size, per_part = self.FORMATS[self.kind]["block"], 16384 * self.FORMATS[self.kind]["fold"]
		data = bytearray()
		for group, records, blocks in sorted(node["parts"], key=lambda part: part[0]):
			data += bytes(max(0, group * per_part - len(data))) # Files written out of order can have holes
			part = b"".join(self._read_sectors(self.cbm_handler, self._block_sectors(self.kind, number)) if number else bytes(size) for number in blocks)
			data += part[: records * 128]
		return bytes(data)

	# ------------------------------------------------------------------ names and space

	@classmethod
	def make_name(cls, name, file_type="", respect_ext=True, force_type=False):
		"""Turns any file name into a CP/M name of 8 letters and an ending of 3. The file type is used if there is no ending."""
		whole, file_type = str(name).strip().upper(), str(file_type).strip().upper() if respect_ext else ""
		base, dot, ending = whole.rpartition(".")
		if not dot or not base or " " in ending.strip() or force_type and ending != file_type:
			base, ending = whole.strip("."), file_type
		clean = lambda text: "".join(char if char in cls.NAME_CHARS else "_" for char in text.replace(" ", ""))
		base, ending = clean(base)[:8] or "NONAME", clean(ending)[:3]
		return f"{base}.{ending}" if ending else base

	def free_name(self, wanted, taken=()):
		"""Returns the name, or one with a number in it if it is on the disk or in taken."""
		base, _, ending = wanted.partition(".")
		number, name = 0, wanted
		while (0, name) in self.files or name in taken:
			number += 1
			name = f"{base[: 8 - len(str(number))]}{number}" + (f".{ending}" if ending else "")
		return name

	def _needs(self, size):
		"""Returns the blocks and directory entries that a file of this size takes."""
		spec = self.FORMATS[self.kind]
		size = (size + 127) // 128 * 128
		per_entry = 16384 * spec["fold"]
		return (size + spec["block"] - 1) // spec["block"], max(1, (size + per_entry - 1) // per_entry)

	def space_problem(self, files):
		"""Checks if files, given as (name, size), all fit. Files with the same name are replaced. Returns "" or what is missing."""
		blocks, entries, freed, freed_entries = 0, 0, set(), set()
		for name, size in files:
			more_blocks, more_entries = self._needs(size)
			blocks, entries = blocks + more_blocks, entries + more_entries
			old = self.files.get((0, name))
			if old:
				freed |= {number for part in old["parts"] for number in part[2] if number}
				freed_entries |= set(old["slots"])
		unit = self.FORMATS[self.kind]["block"] // 1024
		have_blocks, have_entries = self.free_blocks + len(freed), self.free_entries + len(freed_entries)
		missing = []
		if blocks > have_blocks:
			missing.append(f"{blocks * unit}K needed, {have_blocks * unit}K free")
		if entries > have_entries:
			missing.append(f"{entries} directory entries needed, {have_entries} free")
		return f"Not enough room on the CP/M disk: {' and '.join(missing)}." if missing else ""

	# ------------------------------------------------------------------ writing

	def _commit(self, writes):
		"""Writes sectors, given as {(track, sector): data}, and saves the image. If that fails, the old contents stay."""
		if self.read_only:
			return "The disk is read-only."
		handler, problem = self.cbm_handler, ""
		before = bytes(handler.payload)
		if handler.format_type == "G64":
			handler._defer_disk_flush = True
			try:
				bad = next((place for place, data in writes.items() if not handler.write_virtual_sector(place[0], place[1], data)), None)
			finally:
				handler._defer_disk_flush = False
			if bad:
				problem = f"Track {bad[0]} sector {bad[1]} can't be written."
		else:
			payload = bytearray(before)
			for (track, sector), data in writes.items():
				start = ImageGeometryRegistry.translate_ts_to_block_index(handler.format_type, track, sector) * 256
				payload[start : start + 256] = data
			self._set_payload(payload)
		if not problem:
			try:
				problem = "" if self._save() else "The image could not be saved."
			except OSError as err:
				problem = f"The image could not be saved: {err.strerror or err}."
		if problem:
			self._set_payload(bytearray(before))
		self.mount()
		return problem

	def _set_payload(self, payload):
		handler = self.cbm_handler
		handler.payload = payload
		if hasattr(handler, "virtual_sector_cache_pool"):
			handler.virtual_sector_cache_pool.clear()
		handler.mount()

	def _save(self):
		"""Saves the image where it came from. A partition that could not be saved is put back as it was."""
		handler = self.cbm_handler
		drive = getattr(handler, "parent_dhd_handler", None)
		if not drive:
			return DiskCopyEngine._flush_target_container(handler, {"backed_host_path": getattr(self, "host_folder", "")}) is not False
		part = drive.partitions_registry.get(getattr(handler, "parent_partition_id", None))
		if not part:
			return False
		start, size = part["byte_start"], min(part["byte_length"], len(handler.payload))
		old = bytes(drive.payload[start : start + size])
		DiskCopyEngine._flush_target_container(handler)
		if getattr(drive, "is_dirty", False):
			drive.payload[start : start + size] = old
			return False
		return True

	def cascade_save_to_parent(self):
		return self.cbm_handler.cascade_save_to_parent()

	def _directory_writes(self, slots):
		"""The sectors of the directory that differ from what is on the disk."""
		places = self._block_sectors(self.kind, 0) + self._block_sectors(self.kind, 1)
		old, new = b"".join(self.slots), b"".join(slots)
		return {place: new[pos * 256 : pos * 256 + 256] for pos, place in enumerate(places[: len(new) // 256]) if new[pos * 256 : pos * 256 + 256] != old[pos * 256 : pos * 256 + 256]}

	@staticmethod
	def _free_slots(slots, user, letters, indexes):
		"""Frees entries, together with the password that CP/M 3 may keep for the file."""
		for index in indexes:
			slots[index][0] = 0xE5
		for raw in slots:
			if raw[0] == user + 16 and bytes(code & 0x7F for code in raw[1:12]) == letters:
				raw[0] = 0xE5

	@staticmethod
	def _letters(name):
		base, _, ending = name.partition(".")
		return base.ljust(8).encode("ascii") + ending.ljust(3).encode("ascii")

	def write_file(self, filename, raw_bytes, file_type="PRG"):
		"""Writes a file for user 0, and replaces one with the same name. Returns (ok, message)."""
		name, spec = self.make_name(filename), self.FORMATS[self.kind]
		data = bytes(raw_bytes)
		problem = self.space_problem([(name, len(data))])
		if problem:
			return False, f"ERROR: '{name}': {problem}"
		data += b"\x1A" * (-len(data) % 128) # The end mark of CP/M texts
		slots, letters, used = [bytearray(raw) for raw in self.slots], self._letters(name), set(self.used_blocks)
		old = self.files.get((0, name))
		if old:
			self._free_slots(slots, 0, letters, old["slots"])
			used -= {number for part in old["parts"] for number in part[2] if number}
		count, size = self._block_count(self.kind), spec["block"]
		free = [number for number in range(2, count) if number not in used]
		wide, writes = 2 if count > 255 else 1, {}
		per_entry = 16384 * spec["fold"]
		for start in range(0, max(1, len(data)), per_entry):
			part = data[start : start + per_entry]
			records, blocks = len(part) // 128, []
			for pos in range(0, len(part), size):
				number, chunk = free.pop(0), part[pos : pos + size].ljust(size, b"\xE5")
				blocks.append(number)
				for at, place in enumerate(self._block_sectors(self.kind, number)):
					writes[place] = chunk[at * 256 : at * 256 + 256]
			last = max(0, records - 1) // 128 # The last 16 KB that this entry holds
			extent = start // 16384 + last
			index = next(at for at, raw in enumerate(slots) if raw[0] == 0xE5)
			slots[index][:] = b"\x00" + letters + bytes([extent & 31, 0, extent >> 5, records - last * 128]) + b"".join(number.to_bytes(wide, "little") for number in blocks).ljust(16, b"\x00")
			stamps = slots[index | 3]
			if index & 3 < 3 and stamps[0] == 0x21: # The time stamp of the file that was here before
				stamps[1 + (index & 3) * 10 : 11 + (index & 3) * 10] = bytes(10)
		writes.update(self._directory_writes(slots))
		problem = self._commit(writes)
		if problem:
			return False, f"ERROR: '{name}': {problem}"
		return True, f"SUCCESS: Copied '{name}' ({self._needs(len(data))[0] * size // 1024}K) to the CP/M disk."

	def check_target_for_duplicate_filename(self, target_name, force_replace=False):
		"""Writing replaces a file by itself, so nothing is deleted here."""
		return {"exists": (0, target_name) in self.files, "is_directory": False}

	def delete_virtual_file_by_meta(self, vfs_meta_node):
		key = ((vfs_meta_node or {}).get("cpm_user"), (vfs_meta_node or {}).get("cpm_name"))
		node = self.files.get(key)
		if not node or self.read_only:
			return False
		slots = [bytearray(raw) for raw in self.slots]
		self._free_slots(slots, key[0], self._letters(key[1]), node["slots"])
		return not self._commit(self._directory_writes(slots))

	def rename_file(self, vfs_meta_node, new_name):
		"""Returns (ok, message)."""
		key = (vfs_meta_node.get("cpm_user"), vfs_meta_node.get("cpm_name"))
		node, name = self.files.get(key), self.make_name(new_name)
		if not node:
			return False, "ERROR: The file is not on the disk any more."
		if name == key[1]:
			return True, f"The name is already '{name}'."
		if (key[0], name) in self.files:
			return False, f"ERROR: '{name}' already exists."
		slots, old, letters = [bytearray(raw) for raw in self.slots], self._letters(key[1]), self._letters(name)
		for raw in slots:
			if raw[0] in (key[0], key[0] + 16) and bytes(code & 0x7F for code in raw[1:12]) == old:
				raw[1:12] = bytes(new | was & 0x80 for new, was in zip(letters, raw[1:12])) # Bit 7 holds the attributes
		problem = self._commit(self._directory_writes(slots))
		return (False, f"ERROR: {problem}") if problem else (True, f"SUCCESS: Renamed '{key[1]}' -> '{name}'.")

	# ------------------------------------------------------------------ new disks

	@classmethod
	def build_image(cls, kind):
		"""Returns an empty CP/M disk, laid out like one that CP/M's own FORMAT has made. It holds data and can't boot."""
		image = cls.FORMATS[kind]["image"]
		data = bytearray(b"\xE5" * 819200) if image == "D81" else bytearray({"D64": 174848, "D71": 349696}[image])

		def put(track, sector, content, fill=0):
			start = ImageGeometryRegistry.translate_ts_to_block_index(image, track, sector) * 256
			data[start : start + 256] = bytes(content).ljust(256, bytes([fill]))

		for track, sector in cls._block_sectors(kind, 0) + cls._block_sectors(kind, 1):
			put(track, sector, b"", 0xE5)
		if kind == "C64":
			put(1, 0, b"KMBE", 0xE5)
		elif kind == "C128-81":
			title = b"CP/M PLUS".ljust(16, b"\xA0") + b"\xA0\xA080\xA03D\xA0\xA0"
			for sector in range(10):
				put(40, sector, b"")
			put(40, 0, b"\x28\x03\x44\x00" + title)
			put(40, 1, b"\x28\x02\x44\xBB\x38\x30\x40\x80")
			put(40, 2, b"\x00\xFF\x44\xBB\x38\x30\x40\x80")
			put(40, 3, b"\x00\xFF")
		else:
			# CP/M looks for "CBM" and the last byte. If a C128 starts from the disk, the RTS leads it on to BASIC
			put(1, 0, (b"CBM\x00\x00\x00\x00\x00\x00\x60").ljust(255, b"\x00") + (b"\xFF" if kind == "C128-71" else b"\x00"))
			label = b"CP/M PLUS".ljust(18, b"\xA0") + b"65\xA02A\xA0\xA0\xA0\xA0"
			free = b"\x01\x05\x41\x80".ljust(72, b"\x00") + b"\x11\xFC\xFF\x07" # Only track 18 is left to the drive
			for side in range(0, cls.IMAGE_TRACKS[image], 35):
				put(18 + side, 0, free.ljust(144, b"\x00") + label)
		return bytes(data)

	# ------------------------------------------------------------------ making a disk boot

	def has_system(self):
		"""True if this disk can start CP/M, as far as can be seen."""
		try:
			if self.kind == "C64":
				entry = self._read_sectors(self.cbm_handler, [(18, 1)])
				return any(entry[pos + 2] == 0x82 and entry[pos + 3] in (1, 2, 18) for pos in range(0, 256, 32))
			if any((0, name) not in self.files for name in self.SYSTEM_FILES):
				return False
			boot = self._read_sectors(self.cbm_handler, [(40, 5) if self.kind == "C128-81" else (1, 0)])
			return boot[:3] == b"CBM" and any(boot[16:255])
		except ValueError:
			return False

	@classmethod
	def boot_source(cls, app_state, side):
		"""Returns the CP/M disk in the other panel if its system can be copied to the one in this panel, or None."""
		if not app_state:
			return None
		here, there = app_state[side], app_state["right" if side == "left" else "left"]
		target = here.get("vfs_handler") if here.get("is_in_container") else None
		source = there.get("vfs_handler") if there.get("is_in_container") else None
		if not isinstance(target, cls) or not isinstance(source, cls) or target.read_only or here.get("read_only_container"):
			return None
		same = target.kind == source.kind or {target.kind, source.kind} == {"C128-41", "C128-71"}
		return source if same and target.cbm_handler is not source.cbm_handler and source.has_system() else None

	def make_bootable(self, source):
		"""Copies the system from another CP/M disk. The files on this one stay. Returns (ok, message)."""
		if self.kind == "C64":
			places = [(track, sector) for track in (1, 2, 18) for sector in range(ImageGeometryRegistry.get_sectors_in_track("D64", track))]
		elif self.kind == "C128-81":
			places = [(40, sector) for sector in range(10)]
		else:
			places = [(1, 0), (1, 5)]
		try:
			writes = {place: source._read_sectors(source.cbm_handler, [place]) for place in places}
			files = [] if self.kind == "C64" else [(name, source.extract_file_bytes({"cpm_user": 0, "cpm_name": name})) for name in self.SYSTEM_FILES]
		except ValueError as err:
			return False, f"ERROR: {err}"
		problem = self.space_problem([(name, len(data)) for name, data in files]) if files else ""
		if problem:
			return False, f"ERROR: {problem}"
		for name, data in files:
			ok, message = self.write_file(name, data)
			if not ok:
				return False, message
		if self.kind in ("C128-41", "C128-71"):
			writes[(1, 0)] = writes[(1, 0)][:255] + (b"\xFF" if self.kind == "C128-71" else b"\x00")
		problem = self._commit(writes)
		return (False, f"ERROR: {problem}") if problem else (True, "SUCCESS: The CP/M system was copied. The disk can start CP/M now.")
