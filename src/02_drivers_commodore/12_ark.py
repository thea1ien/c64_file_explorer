class ARKFileSystemPlugin(BaseVFSHandler):
	"""Read-only driver for ARKive archives (.ark), as made by Arkive 2.0 by Edward Rohr.
	Layout: the number of files, then 29 bytes for every file, filled up to whole 254-byte blocks:
	  0 file type as in the directory ($82 = PRG)    1 place of the last byte in the last block    2-17 name
	  18 record length    19-24 unused directory bytes    25 number of side sectors    26 like 1, for the side sectors
	  27-28 number of blocks, side sectors included
	The files follow uncompressed, each starting in a new block. A REL file's side sectors come after its data.
	"""
	ENTRY_SIZE = 29
	TYPE_NAMES = ("DEL", "SEQ", "PRG", "USR", "REL")

	def _read_directory(self):
		"""Returns [(raw name, type, offset, size, blocks, record length), ...]."""
		data = bytes(self.payload)
		count = data[0] if data else 0
		header_size = 1 + count * self.ENTRY_SIZE
		if not count or len(data) < header_size:
			raise ValueError("Not a valid ARKive (.ark) archive.")
		entries, offset = [], (header_size + 253) // 254 * 254
		for pos in range(1, header_size, self.ENTRY_SIZE):
			entry = data[pos : pos + self.ENTRY_SIZE]
			kind, blocks = entry[0] & 0x0F, entry[27] | (entry[28] << 8)
			data_blocks = blocks - (entry[25] if kind == 4 else 0)
			if kind >= len(self.TYPE_NAMES) or entry[0] & 0x10 or data_blocks < 0 or (data_blocks and not entry[1]):
				raise ValueError("Not a valid ARKive (.ark) archive.")
			size = (data_blocks - 1) * 254 + entry[1] - 1 if data_blocks else 0
			entries.append((entry[2:18], self.TYPE_NAMES[kind], offset, size, blocks, entry[18] if kind == 4 else 0))
			offset += blocks * 254
		return entries

	def mount(self):
		self.format_type = "ARK"
		self.default_dir_track = 1
		self.default_dir_sector = 0
		self.max_tracks_limit = 1
		self.read_only = True
		self.no_bam_editor = True
		self.free_sectors_count = 0
		self.disk_label_msg = '0 "ARKIVE ARCHIVE  " AK 2A'
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": " ", "modify_time_str": " -- -- -- "
		}]

		for raw_name, type_name, offset, size, blocks, record_len in self._read_directory():
			raw_name = raw_name.rstrip(b"\xa0")
			self.file_list.append({
				"name": PETSCIIDecoder.decode_name(raw_name).replace("_", " ").strip() or "NONAME",
				"is_directory": False,
				"is_virtual_container": False,
				"type_display": type_name,
				"size_display": str(blocks),
				"modify_time_str": "  -- -- --  ",
				"vfs_meta": {"offset": offset, "raw_name": raw_name, "sector": offset // 254, "blocks": blocks, "bytes": size, "record_len": record_len},
			})

	# Presents the stream as linked 254-byte blocks, like the other archive drivers
	read_virtual_sector = CVTFileSystemPlugin.read_virtual_sector

	def extract_file_bytes(self, vfs_meta_node):
		start, size = vfs_meta_node["offset"], vfs_meta_node["bytes"]
		if start + size > len(self.payload):
			raise ValueError("The archive is cut short: this file is not complete.")
		return bytes(self.payload[start : start + size])
