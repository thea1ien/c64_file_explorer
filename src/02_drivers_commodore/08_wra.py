class WRAFileSystemPlugin(BaseVFSHandler):
	"""Read-only VFS adapter for Commodore 64/128 WRAptor (.WRA and .WR3) archives.
	Supports:
	  - WRA v1/v2 (01=SEQ, 02=PRG, 03=USR, 04=GEOS)
	  - WR3 v3.0 (02=SEQ, 03=PRG, 04=USR/GEOS, 05=REL + 9-byte header: 7B directory slot data, 2B block count)
	  - 4KB sliding-window MSB-first LZSS decompression (8..12 bit)
	  - Native GEOS GSEQ / VLIR detection, converted to standard .CVT for Host OS export and disk injection
	"""

	WRA_FTYPE_MAP = {0x01: "SEQ", 0x02: "PRG", 0x03: "USR", 0x04: "GEOS"}
	WR3_FTYPE_MAP = {0x02: "SEQ", 0x03: "PRG", 0x04: "USR", 0x05: "REL", 0x06: "GEOS"}

	@staticmethod
	def _decompress_lzss(buf, start_off):
		pos, n_buf = start_off, len(buf)
		acc = count = 0 # Bits read from the stream but not used yet
		offset_bits, place = 8, 0
		window = bytearray(4096)
		out = bytearray()

		while True:
			# The longest item is 1 + 12 + 5 bits. Zeros after the end of the data stop at the check below
			while count < 18:
				acc = (acc << 8) | (buf[pos] if pos < n_buf else 0)
				pos += 1
				count += 8
			if not (acc >> (count - 1)) & 1:
				used = 9
				if pos * 8 - count + used > n_buf * 8:
					break
				count -= used
				value = (acc >> count) & 0xFF
				window[place] = value
				out.append(value)
				place = (place + 1) & 0x0FFF
			else:
				used = 1 + offset_bits
				offset = (acc >> (count - used)) & ((1 << offset_bits) - 1)
				used += 5 if offset else 1
				if pos * 8 - count + used > n_buf * 8:
					break
				count -= used
				if not offset:
					if not (acc >> count) & 1:
						break
					offset_bits = min(12, offset_bits + 1)
				else:
					for at in range(offset - 1, offset - 1 + ((acc >> count) & 0x1F)):
						value = window[at & 0x0FFF]
						window[place] = value
						out.append(value)
						place = (place + 1) & 0x0FFF
			acc &= (1 << count) - 1

		# The stream ends at a whole byte, and the checksum follows
		return bytes(out), min(n_buf, pos - count // 8 + 2)

	@staticmethod
	def checksum(data):
		"""CRC-16 as Wraptor calculates it over the unpacked data, including the 9 header bytes of version 3."""
		table = []
		for high in range(256):
			crc = high << 8
			for _ in range(8):
				crc = ((crc << 1) & 0xFFFF) ^ (0xA001 if crc & 0x8000 else 0)
			table.append(crc)
		crc = 0
		for b in data:
			crc = (((crc << 8) & 0xFFFF) | b) ^ table[crc >> 8]
		return crc

	@staticmethod
	def _split_vlir_records(dec_bytes, idx_off):
		"""Splits a VLIR body into (record_no, bytes or None) entries, following Wraptor 3.0's own packer:
		  - the 254B record index is followed by one entry for ALL 127 slots, used or not
		  - each entry is a 16-bit length + data; a length of 0 means the slot is empty
		  - bit 15 set: exactly that many bytes, and the record continues in another length + data segment
		  - bit 15 clear: last segment, whose final byte is junk and must be dropped
		  - Wraptor fills 4096B buffers; if under 4 bytes remain after a segment they are skipped as padding
		"""
		index = dec_bytes[idx_off : idx_off + 254]
		pos = idx_off + 254
		total = len(dec_bytes)
		records = []
		for rec_no in range(127):
			data = bytearray()
			while True:
				if pos % 4096 >= 4093:
					pos += 4096 - (pos % 4096)
				if pos + 2 > total:
					raise ValueError("Wraptor VLIR data is truncated.")
				seg_len = dec_bytes[pos] | (dec_bytes[pos + 1] << 8)
				pos += 2
				more = bool(seg_len & 0x8000)
				seg_len &= 0x7FFF
				if pos + seg_len > total:
					raise ValueError("Wraptor VLIR data is truncated.")
				data.extend(dec_bytes[pos : pos + (seg_len if more else max(0, seg_len - 1))])
				pos += seg_len
				if not more:
					break
			track, marker = index[rec_no * 2], index[rec_no * 2 + 1]
			if track == 0 and data:
				raise ValueError("Wraptor VLIR data does not match its record index.")
			if track or marker:
				records.append((rec_no, bytes(data) if track else None))
		if total - pos > 3:
			raise ValueError("Wraptor VLIR data has unexpected trailing bytes.")
		return records

	@classmethod
	def geos_stream_to_cvt(cls, dec_bytes, raw_name, ftype_id, wr3_layout):
		"""Converts a decompressed Wraptor GEOS stream into a standard .CVT file."""
		if wr3_layout:
			# 7B directory slot data (structure, GEOS type, timestamp) + 2B block count + 254B info block + body
			dir_ent = bytearray(30)
			dir_ent[0] = 0x80 | (ftype_id - 1)
			dir_ent[1:3] = b"\x01\x01"
			dir_ent[3:19] = bytes(raw_name[:16]).ljust(16, b"\xA0")
			dir_ent[19:21] = b"\x01\x02"
			dir_ent[21:30] = dec_bytes[0:9]
			info_blk, body_off = dec_bytes[9:263], 263
		else:
			# Assumed WRA v1/v2 layout: 256B info sector + 30B directory entry + body (no samples to verify against)
			info_blk, dir_ent, body_off = dec_bytes[2:256], dec_bytes[256:286], 286
		payload = cls._split_vlir_records(dec_bytes, body_off) if dir_ent[21] == 0x01 else dec_bytes[body_off:]
		return GEOSEngine.build_cvt(dir_ent, info_blk, payload)

	def _is_wr3_format(self):
		fn = str(getattr(self, "filepath", "") or getattr(self, "filename", "") or getattr(self, "archive_name", "")).upper()
		return fn.endswith(".WR3")

	def mount(self):
		self.default_dir_track = 1
		self.default_dir_sector = 0
		self.max_tracks_limit = 255
		self.no_sector_editor = False
		self.read_only = True
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": ".", "modify_time_str": "  -- -- --  "
		}]

		buf = bytes(self.payload)
		is_wr3 = self._is_wr3_format()
		self.disk_label_msg = '0 "WRAPTOR 3.0 ARCH" W3 2A' if is_wr3 else '0 "WRAPTOR ARCHIVE " WR 2A'
		self.virtual_disk_sectors = []

		idx = 0
		while idx < len(buf):
			chunk = buf[idx : idx + 254]
			if not chunk:
				break
			if len(chunk) < 254:
				chunk = chunk + (b"\x00" * (254 - len(chunk)))
			sb = bytearray(256)
			nxt_s = len(self.virtual_disk_sectors) + 1
			sb[0] = 1
			sb[1] = nxt_s & 0xFF
			sb[2:256] = chunk
			self.virtual_disk_sectors.append(sb)
			idx += 254
		if self.virtual_disk_sectors:
			self.virtual_disk_sectors[-1][0] = 0x00
			self.virtual_disk_sectors[-1][1] = 0xFF

		pos = 0
		while pos + 6 <= len(buf):
			if buf[pos : pos + 4] != b"\xFF\x42\x4C\xFF":
				nxt_sig = buf.find(b"\xFF\x42\x4C\xFF", pos)
				if nxt_sig == -1:
					break
				pos = nxt_sig
			nul = buf.find(b"\x00", pos + 4, pos + 32)
			if nul == -1 or nul + 2 > len(buf):
				break

			raw_name = buf[pos + 4 : nul]
			clean_name = PETSCIIDecoder.decode_name(raw_name).replace("_", " ").strip()
			ftype_id = buf[nul + 1]
			stream_start = nul + 2

			dec_bytes, next_pos = self._decompress_lzss(buf, stream_start)

			has_wr3_hdr = False
			is_geos = False
			wr3_geos_layout = False

			if len(dec_bytes) >= 9:
				# WR3 header byte 1 is the GEOS file type: zero for plain CBM files. In a .WRA archive, also
				# require the usual info block signature before assuming the newer layout.
				if len(dec_bytes) >= 263 and dec_bytes[0] in (0, 1) and dec_bytes[1] != 0 and (is_wr3 or dec_bytes[9:11] == b"\x03\x15"):
					has_wr3_hdr = True
					is_geos = True
					wr3_geos_layout = True
				elif is_wr3 or dec_bytes[0:5] == b"\x00\x00\x00\x00\x00":
					has_wr3_hdr = True
					dec_bytes = dec_bytes[9:]

			if not is_geos and not is_wr3 and ftype_id == 0x04 and len(dec_bytes) >= 286:
				is_geos = True

			if is_geos:
				slot_off = 0 if wr3_geos_layout else 256 + 21
				ftype = "VLIR" if dec_bytes[slot_off] == 0x01 else "GSEQ"
				orig_blks = dec_bytes[slot_off + 7] | (dec_bytes[slot_off + 8] << 8)
				orig_sz = len(dec_bytes)
			else:
				ftype = (self.WR3_FTYPE_MAP if (has_wr3_hdr or is_wr3) else self.WRA_FTYPE_MAP).get(ftype_id, "PRG")
				orig_sz = len(dec_bytes)
				orig_blks = (orig_sz + 253) // 254 if orig_sz > 0 else 1

			self.file_list.append({
				"name": clean_name or "NONAME",
				"is_directory": False,
				"is_virtual_container": False,
				"type_display": ftype,
				"size_display": str(orig_blks),
				"modify_time_str": "  -- -- --  ",
				"vfs_meta": {
					"stream_start": stream_start,
					"raw_name": bytes(raw_name),
					"ftype_id": ftype_id,
					"has_wr3_hdr": has_wr3_hdr,
					"is_geos": is_geos,
					"wr3_geos_layout": wr3_geos_layout,
					"blocks": orig_blks,
					"bytes": orig_sz,
				},
			})
			if next_pos <= pos:
				break
			pos = next_pos

	def read_virtual_sector(self, track, sector):
		if 0 <= sector < len(self.virtual_disk_sectors):
			return bytearray(self.virtual_disk_sectors[sector])
		return bytearray(256)

	def extract_file_bytes(self, vfs_meta_node):
		buf = bytes(self.payload)
		stream_start = int(vfs_meta_node.get("stream_start", 0))
		dec_bytes, next_pos = self._decompress_lzss(buf, stream_start)
		if vfs_meta_node.get("has_wr3_hdr") and self.checksum(dec_bytes) != int.from_bytes(buf[next_pos - 2 : next_pos], "little"):
			raise ValueError("The checksum is wrong: this file is damaged in the archive.")
		if vfs_meta_node.get("is_geos"):
			return self.geos_stream_to_cvt(
				dec_bytes, vfs_meta_node.get("raw_name", b""), int(vfs_meta_node.get("ftype_id", 0x04)),
				bool(vfs_meta_node.get("wr3_geos_layout")),
			)
		if vfs_meta_node.get("has_wr3_hdr") and len(dec_bytes) >= 9:
			dec_bytes = dec_bytes[9:]
		return dec_bytes
