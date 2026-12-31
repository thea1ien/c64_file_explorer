class CVTFileSystemPlugin(BaseVFSHandler):
	"""Read-only driver for GEOS Convert files (.cvt, and .g98 as named by GeoConvert 98).
	The single GEOS file inside is listed under its GEOS name. Copying it to a disk image recreates
	the real GEOS file, and copying it to the Host OS writes a .cvt again.
	"""
	def mount(self):
		self.format_type = "CVT"
		self.default_dir_track = 1
		self.default_dir_sector = 0
		self.max_tracks_limit = 1
		self.read_only = True
		self.no_bam_editor = True
		self.free_sectors_count = 0
		self.disk_label_msg = "0 GEOS CONVERT FILE"
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": " ", "modify_time_str": " -- -- -- "
		}]

		parsed = GEOSEngine.parse_cvt(self.payload)
		if not parsed:
			raise ValueError("Not a valid GEOS Convert (.cvt) file.")
		dir_ent, _, is_vlir, _ = parsed
		name = PETSCIIDecoder.decode_name(dir_ent[3:19]).strip()
		blocks = dir_ent[28] | (dir_ent[29] << 8)
		self.file_list.append({
			"name": name or "NONAME",
			"is_directory": False,
			"is_virtual_container": False,
			"type_display": "VLIR" if is_vlir else "GSEQ",
			"size_display": str(blocks),
			"modify_time_str": "  -- -- --  ",
			"vfs_meta": {"is_geos": True, "sector": 0, "blocks": blocks, "bytes": len(self.payload)},
		})

	def read_virtual_sector(self, track, sector):
		"""Presents the stream as linked 254-byte blocks, like the other archive drivers."""
		total = (len(self.payload) + 253) // 254
		if not 0 <= sector < total:
			return bytearray(256)
		chunk = bytes(self.payload[sector * 254 : (sector + 1) * 254])
		link = (1, (sector + 1) & 0xFF) if sector + 1 < total else (0x00, len(chunk) + 1)
		return bytearray(bytes(link) + chunk.ljust(254, b"\x00"))

	def extract_file_bytes(self, vfs_meta_node):
		return bytes(self.payload)


