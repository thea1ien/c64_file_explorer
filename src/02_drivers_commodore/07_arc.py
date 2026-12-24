import base64
import zlib

class ARCFileSystemPlugin(BaseVFSHandler):
	"""Read-only VFS adapter for Commodore 64/128 .ARC, .SDA, .SFX, and .LHA/.LZH archives.
	Supports full decompression for:
	  - ARC / SDA modes: 0 (Stored), 1 (Packed RLE), 2 (Squeezed Huffman),
		3 (Crunched LZW), 4 (Squeezed + Packed), 5 (Crunched 1-pass)
	  - SFX / LHA methods: -lh0- (Stored), -lh1- (4KB LZSS + Dynamic Adaptive Huffman)
	"""

	SFX_STUB_ZLIB_B64 = (
		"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"
	)

	FTYPE_MAP = {"P": "PRG", "S": "SEQ", "U": "USR", "R": "REL", "L": "DEL"}

	@classmethod
	def get_sfx_stub_bytes(cls):
		return zlib.decompress(base64.b64decode(cls.SFX_STUB_ZLIB_B64))

	@staticmethod
	def detect_archive(buf):
		for sig in (b"-lh0-", b"-lh1-", b"-lh5-"):
			idx = buf.find(sig)
			if 2 <= idx < 8192:
				return idx - 2, "SFX_LHA"
		if len(buf) >= 12 and buf[0] in (1, 2) and buf[1] in (0, 1, 2, 3, 4, 5) and 1 <= buf[10] <= 16:
			return 0, "RAW_ARC"
		if len(buf) > 32 and buf[0] == 0x01 and buf[1] in (0x08, 0x1C):
			basic_end = buf.find(b"\x00\x00", 4, 512)
			if basic_end != -1:
				for off in range(basic_end + 2, min(len(buf) - 12, 8192)):
					ver, mode, nlen = buf[off], buf[off + 1], buf[off + 10]
					ftype = buf[off + 9]
					c_blks = buf[off + 7] | (buf[off + 8] << 8)
					if ver in (1, 2) and mode in (0, 1, 2, 3, 4, 5) and 1 <= nlen <= 16 and ftype in (0x50, 0x53, 0x55, 0x52) and 1 <= c_blks <= 4096:
						return off, "SDA_ARC"
		return -1, "UNKNOWN"

	@staticmethod
	def _arc_unpack_rle(data, rle_esc=0xFE):
		out = bytearray()
		i, n = 0, len(data)
		while i < n:
			b = data[i]
			i += 1
			if b == rle_esc:
				if i >= n:
					break
				cnt = data[i]
				i += 1
				if cnt == 0:
					out.append(rle_esc)
				else:
					if i >= n:
						break
					val = data[i]
					i += 1
					out.extend([val] * cnt)
			else:
				out.append(b)
		return bytes(out)

	@staticmethod
	def _arc_unsqueeze_huffman(data, orig_limit=None):
		if not data:
			return b""
		pos, bmask = 0, 0
		def rbit():
			nonlocal pos, bmask
			if bmask == 0:
				bmask = 1
			if pos >= len(data):
				return 0
			bit = 1 if (data[pos] & bmask) else 0
			bmask = (bmask << 1) & 0xFF
			if bmask == 0:
				pos += 1
			return bit

		root = {}
		for sym in range(256):
			blen = 0
			for b in range(5):
				blen |= rbit() << b
			if blen >= 25:
				return b""
			if blen > 0:
				node = root
				for _ in range(blen - 1):
					bit = rbit()
					if bit not in node:
						node[bit] = {}
					node = node[bit]
				node[rbit()] = sym

		out = bytearray()
		while (orig_limit is None or len(out) < orig_limit) and pos < len(data):
			node = root
			while isinstance(node, dict):
				bit = rbit()
				if bit not in node:
					return bytes(out)
				node = node[bit]
			out.append(node)
		return bytes(out)

	@staticmethod
	def _arc_uncrunch_lzw(data, one_pass=False, orig_limit=None):
		if not data:
			return b""
		pos, bmask = 0, 0
		def rbit():
			nonlocal pos, bmask
			if bmask == 0:
				bmask = 1
			if pos >= len(data):
				return -1
			bit = 1 if (data[pos] & bmask) else 0
			bmask = (bmask << 1) & 0xFF
			if bmask == 0:
				pos += 1
			return bit

		def rcode(nbits):
			val = 0
			for _ in range(nbits):
				b = rbit()
				if b < 0:
					return -1
				val = (val << 1) | b
			return val

		MAX_BITS = 12
		CLEAR_CODE = 256
		EOF_CODE = 257
		FIRST_CODE = 258
		code_size = 9
		next_code = FIRST_CODE
		table = {i: bytes([i]) for i in range(256)}
		raw = bytearray()
		prev_seq = None

		while True:
			code = rcode(code_size)
			if code < 0 or code == EOF_CODE:
				break
			if code == CLEAR_CODE:
				code_size = 9
				next_code = FIRST_CODE
				table = {i: bytes([i]) for i in range(256)}
				prev_seq = None
				continue
			if code in table:
				seq = table[code]
			elif code == next_code and prev_seq is not None:
				seq = prev_seq + prev_seq[:1]
			else:
				break
			raw.extend(seq)
			if prev_seq is not None and next_code < (1 << MAX_BITS):
				table[next_code] = prev_seq + seq[:1]
				next_code += 1
				if next_code >= (1 << code_size) - 1 and code_size < MAX_BITS:
					code_size += 1
			prev_seq = seq

		raw_bytes = bytes(raw)
		if one_pass:
			return raw_bytes[:orig_limit] if orig_limit else raw_bytes
		unpacked = ARCFileSystemPlugin._arc_unpack_rle(raw_bytes, rle_esc=0xFE)
		return unpacked[:orig_limit] if orig_limit else unpacked


	@staticmethod
	def _lha_decompress_lh1(comp_data, orig_size):
		"""Standard LHA -lh1- (4KB sliding window LZSS + Dynamic Adaptive Huffman)."""
		if orig_size <= 0:
			return b""
		N = 4096
		F = 60
		THRESHOLD = 2
		N_CHAR = 256 - THRESHOLD + F
		T_SIZE = N_CHAR * 2 - 1
		R_ROOT = T_SIZE - 1
		MAX_FREQ = 0x8000

		freq = [0] * (T_SIZE + 1)
		prnt = [0] * (T_SIZE + N_CHAR)
		son = [0] * T_SIZE

		for i in range(N_CHAR):
			freq[i] = 1
			son[i] = i + T_SIZE
			prnt[i + T_SIZE] = i
		i, j = 0, N_CHAR
		while j <= R_ROOT:
			freq[j] = freq[i] + freq[i + 1]
			son[j] = i
			prnt[i] = prnt[i + 1] = j
			i += 2
			j += 1
		freq[T_SIZE] = 0xFFFF
		prnt[R_ROOT] = 0

		def reconst():
			j_idx = 0
			for idx_i in range(T_SIZE):
				if son[idx_i] >= T_SIZE:
					freq[j_idx] = (freq[idx_i] + 1) // 2
					son[j_idx] = son[idx_i]
					j_idx += 1
			i_idx, j_idx = 0, N_CHAR
			while j_idx < T_SIZE:
				k_idx = i_idx + 1
				f_val = freq[j_idx] = freq[i_idx] + freq[k_idx]
				k_scan = j_idx - 1
				while f_val < freq[k_scan]:
					k_scan -= 1
				k_scan += 1
				l_cnt = j_idx - k_scan
				freq[k_scan + 1 : k_scan + 1 + l_cnt] = freq[k_scan : k_scan + l_cnt]
				freq[k_scan] = f_val
				son[k_scan + 1 : k_scan + 1 + l_cnt] = son[k_scan : k_scan + l_cnt]
				son[k_scan] = i_idx
				i_idx += 2
				j_idx += 1
			for idx_i in range(T_SIZE):
				k_s = son[idx_i]
				if k_s >= T_SIZE:
					prnt[k_s] = idx_i
				else:
					prnt[k_s] = prnt[k_s + 1] = idx_i

		def update(c_code):
			if freq[R_ROOT] == MAX_FREQ:
				reconst()
			c_idx = prnt[c_code + T_SIZE]
			while True:
				freq[c_idx] += 1
				k_f = freq[c_idx]
				l_idx = c_idx + 1
				if k_f > freq[l_idx]:
					while k_f > freq[l_idx + 1]:
						l_idx += 1
					freq[c_idx] = freq[l_idx]
					freq[l_idx] = k_f
					i_s = son[c_idx]
					prnt[i_s] = l_idx
					if i_s < T_SIZE:
						prnt[i_s + 1] = l_idx
					j_s = son[l_idx]
					son[l_idx] = i_s
					prnt[j_s] = c_idx
					if j_s < T_SIZE:
						prnt[j_s + 1] = c_idx
					son[c_idx] = j_s
					c_idx = l_idx
				c_idx = prnt[c_idx]
				if c_idx == 0:
					break

		p_len = [3] * 1 + [4] * 3 + [5] * 8 + [6] * 12 + [7] * 24 + [8] * 16
		d_code = []
		d_len = []
		for idx_p, plen_v in enumerate(p_len):
			rep = 1 << (8 - plen_v)
			d_code.extend([idx_p] * rep)
			d_len.extend([plen_v] * rep)


		pos, bit_buf, bit_cnt = 0, 0, 0
		def get_bits(n_bits):
			nonlocal pos, bit_buf, bit_cnt
			while bit_cnt < n_bits:
				b_val = comp_data[pos] if pos < len(comp_data) else 0
				pos += 1
				bit_buf = ((bit_buf << 8) | b_val) & 0xFFFF
				bit_cnt += 8
			res = (bit_buf >> (bit_cnt - n_bits)) & ((1 << n_bits) - 1)
			bit_cnt -= n_bits
			return res

		ring = bytearray([0x20] * N)
		r_pos = N - F
		out = bytearray()
		while len(out) < orig_size:
			c_node = son[R_ROOT]
			while c_node < T_SIZE:
				c_node = son[c_node + get_bits(1)]
			c_val = c_node - T_SIZE
			update(c_val)
			if c_val < 256:
				out.append(c_val)
				ring[r_pos] = c_val
				r_pos = (r_pos + 1) & (N - 1)
			else:
				match_len = c_val - 256 + 3
				hi8 = get_bits(8)
				hi6 = d_code[hi8] << 6
				extra = d_len[hi8] - 2
				low6 = ((hi8 << extra) | get_bits(extra)) & 0x3F
				dist = hi6 | low6
				src_p = (r_pos - dist - 1) & (N - 1)
				for _ in range(match_len):
					if len(out) >= orig_size:
						break
					b_m = ring[src_p]
					src_p = (src_p + 1) & (N - 1)
					out.append(b_m)
					ring[r_pos] = b_m
					r_pos = (r_pos + 1) & (N - 1)
		return bytes(out[:orig_size])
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
		pos, kind = self.detect_archive(buf)
		self.archive_kind = kind
		label_map = {"RAW_ARC": "C64 ARC ARCHIVE", "SDA_ARC": "C64 SDA ARCHIVE", "SFX_LHA": "C64/128 SFX ARCHIVE"}
		self.disk_label_msg = f'0 "{label_map.get(kind, "C64 ARCHIVE"):<16}" AR 2A'
		if pos < 0:
			return

		self.virtual_disk_sectors = []
		idx = pos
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

		if kind in ("RAW_ARC", "SDA_ARC"):
			while pos + 11 <= len(buf):
				ver = buf[pos]
				if ver in (0x00, 0x1A) or ver not in (1, 2):
					break
				mode = buf[pos + 1]
				csum = buf[pos + 2] | (buf[pos + 3] << 8)
				orig_sz = buf[pos + 4] | (buf[pos + 5] << 8) | (buf[pos + 6] << 16)
				comp_blks = buf[pos + 7] | (buf[pos + 8] << 8)
				ft_ch = chr(buf[pos + 9]).upper() if 32 <= buf[pos + 9] <= 126 else "P"
				ftype = self.FTYPE_MAP.get(ft_ch, "PRG")
				nlen = buf[pos + 10]
				if nlen == 0 or nlen > 16 or pos + 11 + nlen > len(buf) or comp_blks == 0:
					break
				clean_name = PETSCIIDecoder.decode_name(buf[pos + 11 : pos + 11 + nlen]).replace("_", " ").strip()
				hdr_end = pos + 11 + nlen
				dos_date = 0
				if ver == 2:
					if hdr_end + 3 > len(buf):
						break
					dos_date = buf[hdr_end + 1] | (buf[hdr_end + 2] << 8)
					hdr_end += 3

				entry_end = min(len(buf), pos + (comp_blks * 254))
				orig_blks = (orig_sz + 253) // 254 if orig_sz > 0 else comp_blks
				mod_str = "	 -- -- --  "
				if dos_date:
					mod_str = f"{((dos_date >> 9) & 0x7F) + 1980:04d}-{(dos_date >> 5) & 0x0F:02d}-{dos_date & 0x1F:02d}"

				self.file_list.append({
					"name": clean_name or "NONAME",
					"is_directory": False,
					"is_virtual_container": False,
					"type_display": ftype,
					"size_display": str(orig_blks),
					"modify_time_str": mod_str,
					"vfs_meta": {
						"kind": "ARC",
						"mode": mode,
						"data_start": hdr_end,
						"data_end": entry_end,
						"orig_bytes": orig_sz,
						"csum": csum,
						"blocks": orig_blks,
						"bytes": orig_sz,
					},
				})
				pos = entry_end

		elif kind == "SFX_LHA":
			while pos + 22 <= len(buf):
				hdr_len = buf[pos]
				if hdr_len in (0x00, 0x1A):
					break
				method = buf[pos + 2 : pos + 7].decode("ascii", errors="replace")
				if not method.startswith("-lh"):
					break
				comp_sz = int.from_bytes(buf[pos + 7 : pos + 11], "little")
				orig_sz = int.from_bytes(buf[pos + 11 : pos + 15], "little")
				nlen = buf[pos + 21]
				raw_nm = buf[pos + 22 : pos + 22 + nlen]
				if b"\x00" in raw_nm:
					nm_b, ext_b = raw_nm.split(b"\x00", 1)
					clean_name = nm_b.decode("ascii", errors="replace").strip()
					ftype = self.FTYPE_MAP.get(chr(ext_b[0]).upper(), "PRG") if ext_b else "PRG"
				else:
					clean_name = raw_nm.decode("ascii", errors="replace").strip()
					ftype = "PRG"

				data_start = pos + 2 + hdr_len
				data_end = min(len(buf), data_start + comp_sz)
				orig_blks = (orig_sz + 253) // 254 if orig_sz > 0 else 1
				self.file_list.append({
					"name": clean_name or "NONAME",
					"is_directory": False,
					"is_virtual_container": False,
					"type_display": ftype,
					"size_display": str(orig_blks),
					"modify_time_str": "  -- -- --	",
					"vfs_meta": {
						"kind": "LHA",
						"method": method,
						"data_start": data_start,
						"data_end": data_end,
						"orig_bytes": orig_sz,
						"blocks": orig_blks,
						"bytes": orig_sz,
					},
				})
				pos = data_end

	def read_virtual_sector(self, track, sector):
		if 0 <= sector < len(self.virtual_disk_sectors):
			return bytearray(self.virtual_disk_sectors[sector])
		return bytearray(256)

	def extract_file_bytes(self, vfs_meta_node):
		buf = bytes(self.payload)
		kind = vfs_meta_node.get("kind", "ARC")
		d_start = int(vfs_meta_node.get("data_start", 0))
		d_end = int(vfs_meta_node.get("data_end", len(buf)))
		orig_sz = int(vfs_meta_node.get("orig_bytes", 0))
		comp_slice = buf[d_start:d_end]

		if kind == "LHA":
			method = vfs_meta_node.get("method", "-lh0-")
			if method == "-lh0-":
				return comp_slice[:orig_sz] if orig_sz > 0 else comp_slice
			return self._lha_decompress_lh1(comp_slice, orig_sz)

		mode = int(vfs_meta_node.get("mode", 0))
		if mode == 0: # Stored
			return comp_slice[:orig_sz] if orig_sz > 0 else comp_slice
		elif mode == 1: # Packed (RLE 0xFE)
			raw = self._arc_unpack_rle(comp_slice, rle_esc=0xFE)
			return raw[:orig_sz] if orig_sz > 0 else raw
		elif mode == 2: # Squeezed (256 x 5-bit Huffman tree)
			raw = self._arc_unsqueeze_huffman(comp_slice, orig_limit=(orig_sz if orig_sz > 0 else None))
			return raw[:orig_sz] if orig_sz > 0 else raw
		elif mode == 3: # Crunched (Early-change 9..12-bit LZW + RLE 0xFE)
			raw = self._arc_uncrunch_lzw(comp_slice, one_pass=False, orig_limit=(orig_sz if orig_sz > 0 else None))
			return raw[:orig_sz] if orig_sz > 0 else raw
		elif mode == 4: # Squeezed + Packed (Huffman + RLE 0xFE)
			sqz = self._arc_unsqueeze_huffman(comp_slice)
			raw = self._arc_unpack_rle(sqz, rle_esc=0xFE)
			return raw[:orig_sz] if orig_sz > 0 else raw
		elif mode == 5: # Crunched 1-pass (Early-change 9..12-bit LZW without RLE)
			raw = self._arc_uncrunch_lzw(comp_slice, one_pass=True, orig_limit=(orig_sz if orig_sz > 0 else None))
			return raw[:orig_sz] if orig_sz > 0 else raw
		return comp_slice

