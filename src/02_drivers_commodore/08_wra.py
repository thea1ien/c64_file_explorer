class WRAFileSystemPlugin(BaseVFSHandler):
	"""Read-only VFS adapter for Commodore 64/128 WRAptor (.WRA and .WR3) archives.
	Supports:
	  - WRA v1/v2 (01=SEQ, 02=PRG, 03=USR, 04=GEOS)
	  - WR3 v3.0 (02=SEQ, 03=PRG, 04=USR, 05=REL, 06=GEOS + 9-byte CBM metadata header)
	  - Variable-width 8..15 bit MSB-first LZSS decompression (32KB sliding window)
	"""

	WRA_FTYPE_MAP = {0x01: "SEQ", 0x02: "PRG", 0x03: "USR", 0x04: "GEOS"}
	WR3_FTYPE_MAP = {0x02: "SEQ", 0x03: "PRG", 0x04: "USR", 0x05: "REL", 0x06: "GEOS"}

	@staticmethod
	def _decompress_lzss(buf, start_off):
		"""Decompresses a WRAptor LZSS stream starting at start_off and returns (raw_bytes, next_pos)."""
		pos = start_off
		bbuf = 0
		bcnt = 0
		n_buf = len(buf)

		def get_bits(n):
			nonlocal pos, bbuf, bcnt
			while bcnt < n:
				if pos >= n_buf:
					return -1
				bbuf = (bbuf << 8) | buf[pos]
				pos += 1
				bcnt += 8
			val = (bbuf >> (bcnt - n)) & ((1 << n) - 1)
			bcnt -= n
			return val

		read_bitsize = 8
		window = bytearray(4096)
		w_ptr = 0
		out = bytearray()

		while True:
			flag = get_bits(1)
			if flag < 0:
				break
			if flag == 0:
				lit = get_bits(8)
				if lit < 0:
					break
				window[w_ptr] = lit
				out.append(lit)
				w_ptr = (w_ptr + 1) & 0x0FFF
			else:
				dict_off = get_bits(read_bitsize)
				if dict_off < 0:
					break
				if dict_off == 0:
					tmp = get_bits(1)
					if tmp <= 0:
						break
					if read_bitsize < 12:
						read_bitsize += 1
				else:
					rep_len = get_bits(5)
					if rep_len < 0:
						break
					for i in range(rep_len):
						b = window[(dict_off - 1 + i) & 0x0FFF]
						window[w_ptr] = b
						out.append(b)
						w_ptr = (w_ptr + 1) & 0x0FFF

		next_pos = min(n_buf, pos + 2)
		return bytes(out), next_pos

	@staticmethod
	def _reconstruct_geos_cvt(raw_geos):
		"""Converts decompressed WRAptor GEOS payload (InfoBlock + DirEntry + Data) into standard .CVT format."""
		if len(raw_geos) < 286:
			return raw_geos
		info_blk = raw_geos[0:256]
		dir_ent = raw_geos[256:286]
		body = raw_geos[286:]

		cvt_hdr = bytearray(254)
		cvt_hdr[0:30] = dir_ent
		sig = b"PRG formatted GEOS file V1.0"
		cvt_hdr[30 : 30 + len(sig)] = sig
		return bytes(cvt_hdr) + info_blk + body

	def _is_wr3_format(self):
		fn = str(getattr(self, "filepath", "") or getattr(self, "filename", "")).upper()
		return fn.endswith(".WR3")

	def mount(self):
		self.default_dir_track = 1
		self.default_dir_sector = 0
		self.max_tracks_limit = 255
		self.no_sector_editor = False
		self.read_only = True
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": ".", "modify_time_str": "	 -- -- --  "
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

			# Detect WR3 9-byte CBM directory metadata header (7 bytes + 2-byte block count matching payload size)
			has_wr3_hdr = False
			if len(dec_bytes) >= 9:
				blks_le = dec_bytes[7] | (dec_bytes[8] << 8)
				expected_blks = ((len(dec_bytes) - 9) + 253) // 254
				if is_wr3 or (blks_le > 0 and abs(blks_le - expected_blks) <= 1 and dec_bytes[0:5] == b"\x00\x00\x00\x00\x00"):
					has_wr3_hdr = True
					dec_bytes = dec_bytes[9:]

			if has_wr3_hdr or is_wr3:
				ftype = self.WR3_FTYPE_MAP.get(ftype_id, "PRG")
				is_geos = (ftype_id == 0x06)
			else:
				ftype = self.WRA_FTYPE_MAP.get(ftype_id, "PRG")
				is_geos = (ftype_id == 0x04)

			if is_geos:
				dec_bytes = self._reconstruct_geos_cvt(dec_bytes)
				if not clean_name.lower().endswith(".cvt"):
					clean_name = f"{clean_name}.cvt"

			orig_sz = len(dec_bytes)
			orig_blks = (orig_sz + 253) // 254 if orig_sz > 0 else 1
			self.file_list.append({
				"name": clean_name or "NONAME",
				"is_directory": False,
				"is_virtual_container": False,
				"type_display": ftype,
				"size_display": str(orig_blks),
				"modify_time_str": "  -- -- --	",
				"vfs_meta": {
					"stream_start": stream_start,
					"ftype_id": ftype_id,
					"has_wr3_hdr": has_wr3_hdr,
					"is_geos": is_geos,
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
		dec_bytes, _ = self._decompress_lzss(buf, stream_start)
		if vfs_meta_node.get("has_wr3_hdr") and len(dec_bytes) >= 9:
			dec_bytes = dec_bytes[9:]
		if vfs_meta_node.get("is_geos"):
			return self._reconstruct_geos_cvt(dec_bytes)
		return dec_bytes
