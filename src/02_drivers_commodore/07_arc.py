import base64
import zlib

class ARCFileSystemPlugin(BaseVFSHandler):
	"""Read-only VFS adapter for Commodore 64/128 .ARC, .SDA, .SFX, and .LHA/.LZH archives.
	Supports full decompression for:
	  - ARC / SDA modes: 0 (Stored), 1 (Packed RLE), 2 (Squeezed Huffman),
		3 (Crunched LZW), 4 (Squeezed + Packed), 5 (Crunched 1-pass), versions 1 and 2
	  - SFX / LHA methods: -lh0- (Stored), -lh1- (4KB LZSS + Dynamic Adaptive Huffman)
	"""

	SFX_STUB_ZLIB_B64 = (
		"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"
	)

	FTYPE_MAP = {"P": "PRG", "S": "SEQ", "U": "USR", "R": "REL", "L": "DEL"}

	@classmethod
	def get_sfx_stub_bytes(cls):
		return zlib.decompress(base64.b64decode(cls.SFX_STUB_ZLIB_B64))

	_CRC16_TABLE = []
	for _value in range(256):
		for _ in range(8):
			_value = (_value >> 1) ^ 0xA001 if _value & 1 else _value >> 1
		_CRC16_TABLE.append(_value)
	del _value, _

	@staticmethod
	def _read_arc_header(buf, pos):
		"""Reads the entry header at pos. Returns None where no valid entry starts, which is how an archive ends."""
		if pos < 0 or pos + 11 > len(buf):
			return None
		version, mode, name_len = buf[pos], buf[pos + 1], buf[pos + 10]
		type_letter = chr(buf[pos + 9])
		if version not in (1, 2) or mode > (5 if version == 2 else 2) or type_letter not in "PSUR" or not 1 <= name_len <= 16:
			return None
		end = pos + 11 + name_len
		record_len = dos_date = 0
		if version == 2:
			if end + 3 > len(buf):
				return None
			record_len, dos_date = buf[end], buf[end + 1] | (buf[end + 2] << 8)
			end += 3
		escape = 0xFE
		if mode == 1:
			if end >= len(buf):
				return None
			escape = buf[end]
			end += 1
		return {
			"version": version, "mode": mode, "type": type_letter, "raw_name": bytes(buf[pos + 11 : pos + 11 + name_len]),
			"csum": buf[pos + 2] | (buf[pos + 3] << 8), "size": int.from_bytes(buf[pos + 4 : pos + 7], "little"),
			"blocks": buf[pos + 7] | (buf[pos + 8] << 8), "record_len": record_len, "date": dos_date,
			"escape": escape, "data_start": end,
		}

	@staticmethod
	def _read_lha_header(buf, pos):
		"""Reads a level 0 LHA header, the only kind the Commodore programs use. Returns None if there is none here."""
		if pos < 0 or pos + 24 > len(buf) or buf[pos] < 22:
			return None
		header_len, name_len = buf[pos], buf[pos + 21]
		data_start = pos + 2 + header_len
		if buf[pos + 2 : pos + 5] != b"-lh" or buf[pos + 6 : pos + 7] != b"-" or buf[pos + 20] != 0:
			return None
		if data_start > len(buf) or 22 + name_len > header_len or sum(buf[pos + 2 : data_start]) & 0xFF != buf[pos + 1]:
			return None
		crc_at = pos + 22 + name_len
		return {
			"method": buf[pos + 2 : pos + 7].decode("ascii", errors="replace"), "raw_name": bytes(buf[pos + 22 : crc_at]),
			"packed": int.from_bytes(buf[pos + 7 : pos + 11], "little"), "size": int.from_bytes(buf[pos + 11 : pos + 15], "little"),
			"crc": buf[crc_at] | (buf[crc_at + 1] << 8), "data_start": data_start,
		}

	@classmethod
	def detect_archive(cls, buf):
		"""Finds where the first entry starts. Returns (offset, kind), or (-1, "UNKNOWN")."""
		# LHA: at the start of the file, or behind the loader of a self-extracting one
		idx = buf.find(b"-lh", 2, 8192)
		while idx != -1:
			if cls._read_lha_header(buf, idx - 2):
				return idx - 2, "SFX_LHA"
			idx = buf.find(b"-lh", idx + 1, 8192)
		# SDA: a BASIC line "SYS nnnn", whose line number tells how many blocks the loader takes
		if len(buf) > 32 and buf[0] == 1 and buf[6] == 0x9E:
			line = buf[4] | (buf[5] << 8)
			for skip in (line - 6, line - 7):
				if skip > 0 and cls._read_arc_header(buf, skip * 254):
					return skip * 254, "SDA_ARC"
			for skip in range(1, 33):
				if cls._read_arc_header(buf, skip * 254):
					return skip * 254, "SDA_ARC"
		if cls._read_arc_header(buf, 0):
			return 0, "RAW_ARC"
		return -1, "UNKNOWN"

	@staticmethod
	def _arc_unpack_rle(data, rle_esc=0xFE, version=2):
		"""Runs are stored as: escape byte, count, value. A count of 0 means 256 copies (255 in version 1)."""
		out = bytearray()
		i, n = 0, len(data)
		while i < n:
			nxt = data.find(bytes([rle_esc]), i)
			if nxt < 0:
				nxt = n
			out += data[i:nxt]
			if nxt + 2 >= n:
				break
			out += bytes([data[nxt + 2]]) * (data[nxt + 1] or (255 if version == 1 else 256))
			i = nxt + 3
		return bytes(out)

	@staticmethod
	def _arc_bit_reader(data):
		"""Returns a function that reads the next bit, lowest bit of each byte first, or -1 at the end."""
		pos, limit = 0, len(data) * 8
		def read_bit():
			nonlocal pos
			if pos >= limit:
				return -1
			bit = (data[pos >> 3] >> (pos & 7)) & 1
			pos += 1
			return bit
		return read_bit

	@staticmethod
	def _arc_unsqueeze_huffman(data, size=None):
		"""Huffman: for each of the 256 byte values a 5-bit code length and the code, then the coded data."""
		read_bit = ARCFileSystemPlugin._arc_bit_reader(data)
		root = {}
		for sym in range(256):
			blen = 0
			for b in range(5):
				blen |= max(0, read_bit()) << b
			if blen > 24:
				raise ValueError("The archive is damaged.")
			node = root
			for left in range(blen, 0, -1):
				bit = read_bit()
				if left == 1:
					node[bit] = sym
				else:
					node = node.setdefault(bit, {})
					if not isinstance(node, dict):
						raise ValueError("The archive is damaged.")
		out = bytearray()
		while size is None or len(out) < size:
			node = root
			while isinstance(node, dict):
				node = node.get(read_bit())
				if node is None:
					return bytes(out)
			out.append(node)
		return bytes(out)

	@staticmethod
	def _arc_uncrunch_lzw(data):
		"""LZW with 9 to 12 bit codes; 256 ends the data.
		Returns (data, trailer): one-pass crunching puts the checksum and size behind the end code, as they were not known sooner."""
		read_bit = ARCFileSystemPlugin._arc_bit_reader(data)
		used = 0
		def read_code(nbits):
			nonlocal used
			val = 0
			for _ in range(nbits):
				b = read_bit()
				if b < 0:
					return -1
				val = (val << 1) | b
			used += nbits
			return val

		table = [bytes([i]) for i in range(256)] + [None, None]
		code_size = 9
		out = bytearray()
		prev = None
		while True:
			code = read_code(code_size)
			if code == 256:
				csum, size, _ = read_code(16), read_code(24), read_code(16)
				return bytes(out), {"csum": csum, "size": size, "packed": (used + 7) // 8}
			if code < 0 or code == 257:
				return bytes(out), None
			if code < len(table):
				seq = table[code]
			elif code == len(table) and prev is not None and code < 4096:
				seq = prev + prev[:1]
			else:
				raise ValueError("The archive is damaged.")
			out += seq
			if prev is not None and len(table) < 4096:
				table.append(prev + seq[:1])
				if len(table) >= (1 << code_size) - 1 and code_size < 12:
					code_size += 1
			prev = seq

	@staticmethod
	def arc_checksum(data, version=2):
		"""Checksum of the unpacked file. Version 2 mixes in the position, so that swapped bytes are found too."""
		if version == 1:
			return sum(data) & 0xFFFF
		return sum(b ^ ((i + 1) & 0xFF) for i, b in enumerate(data)) & 0xFFFF

	@staticmethod
	def lha_crc(data):
		crc = 0
		table = ARCFileSystemPlugin._CRC16_TABLE
		for b in data:
			crc = (crc >> 8) ^ table[(crc ^ b) & 0xFF]
		return crc

	@staticmethod
	def _lh1_codec(char_count=None):
		"""The parts -lh1- packing and unpacking share: the adaptive Huffman tree and the table for match distances.
		Returns (son, prnt, update, T_SIZE, d_code, d_len)."""
		F = 60
		THRESHOLD = 2
		N_CHAR = char_count or 256 - THRESHOLD + F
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
		return son, prnt, update, T_SIZE, d_code, d_len

	@staticmethod
	def _lha_decompress_lh1(comp_data, orig_size):
		"""Standard LHA -lh1- (4KB sliding window LZSS + Dynamic Adaptive Huffman)."""
		if orig_size <= 0:
			return b""
		N = 4096
		F = 60
		son, _, update, T_SIZE, d_code, d_len = ARCFileSystemPlugin._lh1_codec()
		R_ROOT = T_SIZE - 1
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

	def _build_virtual_sectors(self, buf, start):
		"""Presents the archive as linked 254-byte blocks for the sector viewer."""
		self.virtual_disk_sectors = []
		for idx in range(start, len(buf), 254):
			sb = bytearray(256)
			sb[0], sb[1] = 1, (len(self.virtual_disk_sectors) + 1) & 0xFF
			chunk = buf[idx : idx + 254]
			sb[2 : 2 + len(chunk)] = chunk
			self.virtual_disk_sectors.append(sb)
		if self.virtual_disk_sectors:
			self.virtual_disk_sectors[-1][0:2] = b"\x00\xff"

	def _add_entry(self, raw_name, type_letter, size, modified, meta):
		blocks = max(1, (size + 253) // 254)
		meta.update({"raw_name": raw_name, "blocks": blocks, "bytes": size})
		self.file_list.append({
			"name": PETSCIIDecoder.decode_name(raw_name).replace("_", " ").strip() or "NONAME",
			"is_directory": False,
			"is_virtual_container": False,
			"type_display": self.FTYPE_MAP.get(type_letter, "PRG"),
			"size_display": str(blocks),
			"modify_time_str": modified,
			"vfs_meta": meta,
		})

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
		pos, kind = self.detect_archive(buf)
		if pos < 0:
			raise ValueError("No ARC or LHA archive was found in this file.")
		self.archive_kind = kind
		label_map = {"RAW_ARC": "C64 ARC ARCHIVE", "SDA_ARC": "C64 SDA ARCHIVE", "SFX_LHA": "C64/128 SFX ARCHIVE" if pos else "LHA ARCHIVE"}
		self.disk_label_msg = f'0 "{label_map[kind]:<16}" AR 2A'
		self._build_virtual_sectors(buf, pos)

		if kind == "SFX_LHA":
			while True:
				hdr = self._read_lha_header(buf, pos)
				if not hdr:
					break
				raw_name, _, type_part = hdr["raw_name"].partition(b"\x00")
				# Names are ASCII in LHA: turn the letters into their PETSCII codes
				raw_name = bytes(b - 32 if 97 <= b <= 122 else b + 128 if 65 <= b <= 90 else b for b in raw_name)
				self._add_entry(raw_name, type_part[:1].decode("latin-1").upper(), hdr["size"], "  -- -- --  ", {
					"kind": "LHA", "method": hdr["method"], "crc": hdr["crc"], "orig_bytes": hdr["size"],
					"data_start": hdr["data_start"], "data_end": hdr["data_start"] + hdr["packed"],
				})
				pos = hdr["data_start"] + hdr["packed"]
			return

		while True:
			hdr = self._read_arc_header(buf, pos)
			if not hdr:
				break
			if hdr["mode"] == 5:
				# Only the end of the data tells the size and checksum
				try:
					_, trailer = self._arc_uncrunch_lzw(buf[hdr["data_start"]:])
				except ValueError:
					trailer = None
				if not trailer or trailer["size"] < 0:
					break
				hdr.update(csum=trailer["csum"], size=trailer["size"])
				hdr["blocks"] = (hdr["data_start"] + trailer["packed"] - pos + 253) // 254
			if hdr["blocks"] == 0:
				break
			modified, date = "  -- -- --  ", hdr["date"]
			if date:
				modified = f"{((date >> 9) & 0x7F) + 1980:04d}-{(date >> 5) & 0x0F:02d}-{date & 0x1F:02d}"
			end = pos + hdr["blocks"] * 254
			self._add_entry(hdr["raw_name"], hdr["type"], hdr["size"], modified, {
				"kind": "ARC", "mode": hdr["mode"], "version": hdr["version"], "escape": hdr["escape"], "csum": hdr["csum"],
				"record_len": hdr["record_len"], "orig_bytes": hdr["size"], "data_start": hdr["data_start"], "data_end": end,
			})
			pos = end

	def read_virtual_sector(self, track, sector):
		if 0 <= sector < len(self.virtual_disk_sectors):
			return bytearray(self.virtual_disk_sectors[sector])
		return bytearray(256)

	def extract_file_bytes(self, vfs_meta_node):
		"""Unpacks one file and checks it, so that a damaged archive never gives a wrong file without notice."""
		meta = vfs_meta_node
		size = meta["orig_bytes"]
		packed = bytes(self.payload[meta["data_start"] : meta["data_end"]])

		if meta["kind"] == "LHA":
			if meta["method"] not in ("-lh0-", "-lh1-"):
				raise ValueError(f"LHA method {meta['method']} is not supported. Commodore archives use -lh0- and -lh1-.")
			if len(packed) < meta["data_end"] - meta["data_start"]:
				raise ValueError("The archive is cut short: this file is not complete.")
			data = packed if meta["method"] == "-lh0-" else self._lha_decompress_lh1(packed, size)
			good = self.lha_crc(data) == meta["crc"]
		else:
			mode, version = meta["mode"], meta["version"]
			if mode in (2, 4):
				data = self._arc_unsqueeze_huffman(packed, size if mode == 2 else None)
			elif mode in (3, 5):
				data, _ = self._arc_uncrunch_lzw(packed)
			else:
				data = packed
			if mode not in (0, 2):
				data = self._arc_unpack_rle(data, meta["escape"], version)
			data = data[:size]
			good = self.arc_checksum(data, version) == meta["csum"]
		if len(data) != size or not good:
			raise ValueError("The checksum is wrong: this file is damaged in the archive.")
		return data
