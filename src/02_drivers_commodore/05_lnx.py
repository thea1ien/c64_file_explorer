class LNXFileSystemPlugin(BaseVFSHandler):
	"""Read-only driver for Commodore Lynx (.lnx) archives and their self-dissolving form (.sdl).

	Lynx: usually a small BASIC program first, then " DIRBLOCKS  SIGNATURE" and the number of files, then for each file
	its name, number of blocks, type, record length (REL files only) and the bytes used in the last block plus one.
	Each of these ends in a CR. The files follow from block DIRBLOCKS on, each starting in a new 254-byte block.

	SDL (Self Dissolving Lynx, by Will Corley): a program of 878 bytes, then the number of files, then for each file the
	length of its name, the name as "NAME,P,W", and the addresses where it starts and ends in memory, high byte first.
	"""
	TYPE_NAMES = {"P": "PRG", "S": "SEQ", "U": "USR", "R": "REL"}
	SDL_PROGRAM_SIZE = 878
	SDL_LOAD_ADDRESS = 0x0801

	@classmethod
	def _parse_lynx(cls, data):
		"""Returns ([(raw name, type letter, offset, size, blocks, record length), ...], offset of the first file), or None if this is not a Lynx archive."""
		basic_end = data.find(b"\x00\x00\x00\r", 0, 1024)
		pos = basic_end + 4 if basic_end >= 0 else 0

		def next_field():
			nonlocal pos
			end = data.find(b"\r", pos)
			if end < 0:
				raise ValueError
			field, pos = data[pos:end], end + 1
			return field

		def next_number():
			text = next_field().strip(b" ")
			if not text.isdigit():
				raise ValueError
			return int(text)

		try:
			title = next_field().split()
			if len(title) < 2 or not title[0].isdigit():
				return None
			data_start = int(title[0]) * 254
			count = next_number()
		except ValueError:
			return None

		entries, block = [], 0
		try:
			for index in range(count):
				raw_name, blocks = next_field(), next_number()
				type_letter = next_field().strip(b" ").decode("latin-1").upper()[:1]
				record_len = next_number() if type_letter == "R" else 0
				before = pos
				try:
					last_used = next_number()
					if pos > data_start:
						raise ValueError
				except ValueError:
					# Old Lynx versions leave this out for the last file, and Ultimate Lynx 3 for REL files.
					# Ultimate Lynx 3 also ends the archive at a REL file, so files after it are listed but missing.
					if index != count - 1 and type_letter != "R":
						raise
					last_used, pos = 255, before
				# The side sectors of a REL file come first, and the number of blocks includes them
				offset = data_start + block * 254
				sides = RELEngine.sides_in_total(blocks, data[offset : offset + 1]) if record_len and blocks else 0
				size = (blocks - sides - 1) * 254 + last_used - 1 if blocks > sides else 0
				entries.append((raw_name, type_letter, offset + sides * 254, max(0, size), blocks, record_len))
				block += blocks
		except ValueError:
			raise ValueError("The Lynx (.lnx) directory is damaged.") from None
		if pos > data_start:
			raise ValueError("The Lynx (.lnx) directory is damaged.")
		return entries, data_start

	@classmethod
	def _parse_sdl(cls, data):
		"""Same result as _parse_lynx, for the self-dissolving form."""
		pos = cls.SDL_PROGRAM_SIZE
		if data[:2] != b"\x01\x08" or len(data) <= pos:
			return None
		count = data[pos]
		pos += 1
		entries = []
		for _ in range(count):
			name_len = data[pos] if pos < len(data) else 0
			full_name, addresses = data[pos + 1 : pos + 1 + name_len], data[pos + 1 + name_len : pos + 5 + name_len]
			pos += name_len + 5
			raw_name, sep, mode = full_name.rpartition(b",")
			raw_name, sep2, type_part = raw_name.rpartition(b",")
			if len(addresses) < 4 or not sep2 or mode.upper() != b"W" or type_part.upper() not in (b"P", b"S", b"U"):
				return None
			start, end = (addresses[i] * 256 + addresses[i + 1] - cls.SDL_LOAD_ADDRESS + 2 for i in (0, 2))
			if start < 0 or end < start:
				return None
			entries.append((raw_name, type_part.decode("latin-1").upper(), start, end - start, max(1, (end - start + 253) // 254), 0))
		if not entries or entries[0][2] < pos:
			return None
		return entries, entries[0][2]

	def mount(self):
		self.default_dir_track = 1
		self.default_dir_sector = 0
		self.max_tracks_limit = 255
		self.no_sector_editor = False
		self.disk_label_msg = "0 LYNX VIRTUAL DISK"
		self.read_only = True
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": " ", "modify_time_str": " -- -- -- "
		}]

		data = bytes(self.payload)
		parsed = self._parse_lynx(data) or self._parse_sdl(data)
		if not parsed:
			raise ValueError("Not a valid Lynx (.lnx or .sdl) archive.")
		entries, data_start = parsed

		# Present the files as linked 254-byte blocks for the sector viewer
		self.virtual_disk_sectors = []
		for idx in range(data_start, len(data), 254):
			sector = bytearray(256)
			sector[0], sector[1] = 1, (len(self.virtual_disk_sectors) + 1) & 0xFF
			chunk = data[idx : idx + 254]
			sector[2 : 2 + len(chunk)] = chunk
			self.virtual_disk_sectors.append(sector)
		if self.virtual_disk_sectors:
			self.virtual_disk_sectors[-1][0:2] = b"\x00\xff"

		for raw_name, type_letter, offset, size, blocks, record_len in entries:
			self.file_list.append({
				"name": PETSCIIDecoder.decode_name(raw_name).replace("_", " ").strip() or "NONAME",
				"is_directory": False,
				"is_virtual_container": False,
				"type_display": self.TYPE_NAMES.get(type_letter, "PRG"),
				"size_display": str(blocks),
				"vfs_meta": {"sector": (offset - data_start) // 254, "blocks": blocks, "bytes": size, "offset": offset, "raw_name": raw_name, "record_len": record_len},
			})

	def read_virtual_sector(self, track, sector):
		if 0 <= sector < len(self.virtual_disk_sectors):
			return bytearray(self.virtual_disk_sectors[sector])
		return bytearray(256)

	def extract_file_bytes(self, vfs_meta_node):
		start, size = vfs_meta_node["offset"], vfs_meta_node["bytes"]
		if start + size > len(self.payload):
			raise ValueError("The archive is cut short: this file is not complete.")
		return bytes(self.payload[start : start + size])
