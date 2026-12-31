class LBRFileSystemPlugin(BaseVFSHandler):
	"""Read-only driver for C64 Library archives (.lbr), as made by the "Library" programs.
	Layout: "DWB", then the number of files, then name, type (P/S/U) and size in bytes for every file.
	All are text ending in a CR, with a space on each side of the numbers. The files follow uncompressed, one after another.
	CP/M programs on the C128 use the same extension for an unrelated format, see CPMArchivePlugin.
	"""
	SIGNATURE = b"DWB"
	TYPE_NAMES = {"P": "PRG", "S": "SEQ", "U": "USR"}

	def _read_directory(self):
		"""Returns ([(raw name, type, size), ...], offset of the first file's data)."""
		data = bytes(self.payload)
		if not data.startswith(self.SIGNATURE):
			raise ValueError("Not a valid C64 Library (.lbr) archive.")
		pos = len(self.SIGNATURE)

		def next_field():
			nonlocal pos
			end = data.find(b"\r", pos)
			if end < 0:
				raise ValueError("The Library (.lbr) directory is damaged.")
			field, pos = data[pos:end], end + 1
			return field

		def next_number():
			text = next_field().strip(b" ")
			if not text.isdigit():
				raise ValueError("The Library (.lbr) directory is damaged.")
			return int(text)

		entries = []
		for _ in range(next_number()):
			raw_name = next_field()
			type_letter = next_field().strip(b" ").decode("latin-1").upper()[:1]
			entries.append((raw_name, self.TYPE_NAMES.get(type_letter, "PRG"), next_number()))
		return entries, pos

	def mount(self):
		self.format_type = "LBR"
		self.default_dir_track = 1
		self.default_dir_sector = 0
		self.max_tracks_limit = 1
		self.read_only = True
		self.no_bam_editor = True
		self.free_sectors_count = 0
		self.disk_label_msg = '0 "LIBRARY ARCHIVE " LB 2A'
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": " ", "modify_time_str": " -- -- -- "
		}]

		entries, offset = self._read_directory()
		for raw_name, type_name, size in entries:
			blocks = max(1, (size + 253) // 254)
			self.file_list.append({
				"name": PETSCIIDecoder.decode_name(raw_name).replace("_", " ").strip() or "NONAME",
				"is_directory": False,
				"is_virtual_container": False,
				"type_display": type_name,
				"size_display": str(blocks),
				"modify_time_str": "  -- -- --  ",
				"vfs_meta": {"offset": offset, "raw_name": raw_name, "sector": 0, "blocks": blocks, "bytes": size},
			})
			offset += size

	# Presents the stream as linked 254-byte blocks, like the other archive drivers
	read_virtual_sector = CVTFileSystemPlugin.read_virtual_sector

	def extract_file_bytes(self, vfs_meta_node):
		start, size = vfs_meta_node["offset"], vfs_meta_node["bytes"]
		if start + size > len(self.payload):
			raise ValueError("The archive is cut short: this file is not complete.")
		return bytes(self.payload[start : start + size])
