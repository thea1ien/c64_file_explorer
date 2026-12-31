import io
import zipfile
import zlib


class ZipLegacyDecoder:
	"""Unpacks the PKZIP 0.9x/1.x methods that Python's zipfile module lacks: Shrink, Reduce and Implode.
	Every result is checked against the CRC in the archive, so a wrong or damaged file is never passed on.
	"""
	METHOD_NAMES = {1: "Shrink", 2: "Reduce 1", 3: "Reduce 2", 4: "Reduce 3", 5: "Reduce 4", 6: "Implode"}

	class _BitReader:
		"""Reads bits from the lowest bit of each byte upwards."""
		def __init__(self, data):
			self.data = data
			self.pos = 0
			self.acc = 0
			self.cnt = 0

		def peek(self, n):
			while self.cnt < n:
				if self.pos >= len(self.data) + 4:
					raise ValueError("the packed data ends too early")
				self.acc |= (self.data[self.pos] if self.pos < len(self.data) else 0) << self.cnt
				self.pos += 1
				self.cnt += 8
			return self.acc & ((1 << n) - 1)

		def skip(self, n):
			self.acc >>= n
			self.cnt -= n

		def read(self, n):
			val = self.peek(n)
			self.skip(n)
			return val

	@classmethod
	def unpack(cls, method, flags, packed, size, crc):
		"""Returns the unpacked bytes, or raises ValueError."""
		if method == 1:
			attempts = [lambda: cls._unshrink(packed, size)]
		elif 2 <= method <= 5:
			# The documentation leaves open how many bits select from a set with one entry: 1 is usual, 0 the literal reading
			attempts = [lambda: cls._expand(packed, size, method - 1, 1), lambda: cls._expand(packed, size, method - 1, 0)]
		elif method == 6:
			# PKZIP 1.01 and 1.02 took the shortest match length from the wrong flag, so that is tried second
			big_window, literal_tree = bool(flags & 2), bool(flags & 4)
			attempts = [lambda: cls._explode(packed, size, big_window, literal_tree, 3 if literal_tree else 2)]
			if big_window != literal_tree:
				attempts.append(lambda: cls._explode(packed, size, big_window, literal_tree, 3 if big_window else 2))
		else:
			raise ValueError("unknown packing method")

		for attempt in attempts:
			try:
				out = attempt()
			except (ValueError, IndexError):
				continue
			if len(out) == size and zlib.crc32(out) & 0xFFFFFFFF == crc:
				return bytes(out)
		raise ValueError("the file is damaged (checksum error)")

	@staticmethod
	def _copy_match(out, distance, length):
		"""Repeats earlier output. Anything before the start of the file counts as zeros."""
		start = len(out) - distance
		if start < 0:
			zeros = min(-start, length)
			out.extend(bytes(zeros))
			start += zeros
			length -= zeros
		if length <= distance:
			out.extend(out[start : start + length])
		else:
			for i in range(start, start + length):
				out.append(out[i])

	@classmethod
	def _unshrink(cls, packed, size):
		"""LZW with 9 to 13 bit codes. Code 256 is a command: 1 = longer codes, 2 = drop all codes no other code builds on."""
		out = bytearray()
		if not size:
			return out
		bits = cls._BitReader(packed)
		free = -1
		parent = [free] * 8192
		last_byte = [0] * 8192
		for i in range(256):
			parent[i] = 256
			last_byte[i] = i
		width, next_code = 9, 257
		prev_code = bits.read(width)
		if prev_code > 255:
			raise ValueError("bad first code")
		prev_text = bytes([prev_code])
		out += prev_text

		while len(out) < size:
			code = bits.read(width)
			if code == 256:
				command = bits.read(width)
				if command == 1 and width < 13:
					width += 1
				elif command == 2:
					in_use = {parent[c] for c in range(257, 8192) if parent[c] != free}
					for c in range(257, 8192):
						if c not in in_use:
							parent[c] = free
					next_code = 257
				elif command != 1:
					raise ValueError("bad command code")
				continue

			if parent[code] == free:
				# The code being defined right now: the previous text plus its own first byte
				text = prev_text + prev_text[:1]
			else:
				chars = bytearray()
				c = code
				while c != 256:
					if parent[c] == free or len(chars) > 8192:
						raise ValueError("bad code")
					chars.append(last_byte[c])
					c = parent[c]
				chars.reverse()
				text = bytes(chars)
			out += text

			while next_code < 8192 and parent[next_code] != free:
				next_code += 1
			if next_code < 8192:
				parent[next_code] = prev_code
				last_byte[next_code] = text[0]
			prev_code, prev_text = code, text
		return out[:size]

	@classmethod
	def _expand(cls, packed, size, factor, single_bits):
		"""Reduce: every byte is picked from a short list of likely followers of the byte before it.
		The result holds repeats, marked by byte 144."""
		bits = cls._BitReader(packed)
		followers = [()] * 256
		for ch in range(255, -1, -1):
			followers[ch] = [bits.read(8) for _ in range(bits.read(6))]
		index_bits = [0, single_bits] + [(n - 1).bit_length() for n in range(2, 64)]

		out = bytearray()
		len_mask = (1 << (8 - factor)) - 1
		last = state = first = length = 0
		while len(out) < size:
			choices = followers[last]
			if not choices or bits.read(1):
				last = bits.read(8)
			else:
				last = choices[bits.read(index_bits[len(choices)])]

			if state == 0:
				if last == 144:
					state = 1
				else:
					out.append(last)
			elif state == 1:
				if last == 0:
					out.append(144)
					state = 0
				else:
					first = last
					length = first & len_mask
					state = 2 if length == len_mask else 3
			elif state == 2:
				length += last
				state = 3
			else:
				cls._copy_match(out, (first >> (8 - factor)) * 256 + last + 1, length + 3)
				state = 0
		return out[:size]

	@staticmethod
	def _read_implode_tree(bits, count):
		"""Reads the code lengths and returns (longest length, table giving (symbol, length) for the next bits)."""
		lengths = []
		for _ in range(bits.read(8) + 1):
			val = bits.read(8)
			lengths += [(val & 15) + 1] * ((val >> 4) + 1)
		if len(lengths) != count:
			raise ValueError("bad tree")
		longest = max(lengths)
		table = [None] * (1 << longest)
		code = step = last_len = 0
		for sym in sorted(range(count), key=lambda s: (lengths[s], s), reverse=True):
			code += step
			if lengths[sym] != last_len:
				last_len = lengths[sym]
				step = 1 << (16 - last_len)
			if code > 0xFFFF:
				raise ValueError("bad tree")
			start = int(f"{code:016b}"[::-1], 2) & ((1 << last_len) - 1)
			for i in range(start, len(table), 1 << last_len):
				table[i] = (sym, last_len)
		return longest, table

	@classmethod
	def _explode(cls, packed, size, big_window, literal_tree, min_length):
		"""Implode: single bytes and repeats, with Shannon-Fano codes."""
		bits = cls._BitReader(packed)

		def next_symbol(tree):
			found = tree[1][bits.peek(tree[0])]
			if found is None:
				raise ValueError("bad code")
			bits.skip(found[1])
			return found[0]

		literals = cls._read_implode_tree(bits, 256) if literal_tree else None
		lengths = cls._read_implode_tree(bits, 64)
		distances = cls._read_implode_tree(bits, 64)
		low_bits = 7 if big_window else 6
		out = bytearray()
		while len(out) < size:
			if bits.read(1):
				out.append(next_symbol(literals) if literals else bits.read(8))
				continue
			distance = bits.read(low_bits)
			distance |= next_symbol(distances) << low_bits
			length = next_symbol(lengths)
			if length == 63:
				length += bits.read(8)
			cls._copy_match(out, distance + 1, length + min_length)
		return out[:size]


class ZIPFileSystemPlugin(BaseVFSHandler):
	"""Read-only driver for .zip archives. Folders inside the archive can be opened.
	The files have real PC names, so they are copied like files from a PC folder.
	"""
	has_pc_names = True
	folder = ()

	@staticmethod
	def _split_path(filename):
		"""Splits a stored path into safe names. A "..", which could lead outside the target folder, is made harmless."""
		parts = [p for p in filename.replace("\\", "/").split("/") if p not in ("", ".")]
		return tuple("__" if p == ".." else p for p in parts)

	def mount(self):
		self.format_type = "ZIP"
		self.default_dir_track = 1
		self.default_dir_sector = 0
		self.max_tracks_limit = 1
		self.read_only = True
		self.no_sector_editor = True
		self.no_bam_editor = True
		self.free_sectors_count = 0
		if self.archive_name:
			self.zip_name = os.path.basename(self.archive_name)
		try:
			self.archive = zipfile.ZipFile(io.BytesIO(self.payload))
		except (zipfile.BadZipFile, NotImplementedError, ValueError, struct.error) as err:
			raise ValueError(f"Not a valid ZIP archive ({err}).")
		self.entries = [(self._split_path(info.filename), info) for info in self.archive.infolist()]
		self.list_directory()

	def list_directory(self):
		"""Lists the folder that is open now."""
		depth = len(self.folder)
		folders, files = {}, []
		for idx, (path, info) in enumerate(self.entries):
			if path[:depth] != self.folder or len(path) <= depth:
				continue
			name = path[depth]
			if len(path) > depth + 1 or info.filename.endswith(("/", "\\")):
				folders.setdefault(name, info)
			else:
				files.append((name, idx, info))

		self.disk_label_msg = "0 ZIP ARCHIVE"
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": " ", "modify_time_str": " -- -- -- "
		}]
		for name in sorted(folders, key=str.lower):
			self.file_list.append({
				"name": name,
				"is_directory": True,
				"is_virtual_container": False,
				"type_display": "DIR",
				"size_display": " ",
				"modify_time_str": "  -- -- --  ",
				"vfs_meta": {"zip_folder": name},
			})
		for name, idx, info in sorted(files, key=lambda f: f[0].lower()):
			blocks = (info.file_size + 253) // 254
			ext = os.path.splitext(name)[1].upper().lstrip(".")
			self.file_list.append({
				"name": name,
				"is_directory": False,
				"is_virtual_container": False,
				"type_display": ext if ext in ("PRG", "SEQ", "USR") else "FILE",
				"size_display": str(blocks) if blocks < 10000 else f"{info.file_size >> 20}M",
				"modify_time_str": "  -- -- --  ",
				"vfs_meta": {"zip_index": idx, "sector": 0, "blocks": blocks, "bytes": info.file_size},
			})
		return self.file_list

	def panel_path(self):
		return "\\".join((f"VFS://{getattr(self, 'zip_name', 'ZIP')}",) + self.folder)

	def change_folder(self, item):
		"""Opens the chosen folder, or goes back up one. Returns False if the item is not a folder to go to."""
		if item.get("name") == "..":
			if not self.folder:
				return False
			self.folder = self.folder[:-1]
		elif (item.get("vfs_meta") or {}).get("zip_folder"):
			self.folder += (item["vfs_meta"]["zip_folder"],)
		else:
			return False
		self.list_directory()
		return True

	def extract_file_bytes(self, vfs_meta_node):
		if "zip_index" not in vfs_meta_node:
			raise ValueError("This is a folder. Open it to copy the files inside.")
		info = self.entries[vfs_meta_node["zip_index"]][1]
		if info.flag_bits & 0x01:
			raise ValueError("This file is protected with a password.")
		if info.compress_type in ZipLegacyDecoder.METHOD_NAMES:
			packed = self._read_packed_bytes(info)
			try:
				return ZipLegacyDecoder.unpack(info.compress_type, info.flag_bits, packed, info.file_size, info.CRC)
			except ValueError as err:
				raise ValueError(f"{ZipLegacyDecoder.METHOD_NAMES[info.compress_type]}: {err}.")
		try:
			return self.archive.read(info)
		except (NotImplementedError, RuntimeError):
			name = zipfile.compressor_names.get(info.compress_type, "unknown")
			raise ValueError(f"Packing method {info.compress_type} ({name}) is not supported here.")
		except (zipfile.BadZipFile, zlib.error, EOFError, OSError, ValueError) as err:
			raise ValueError(f"The file is damaged ({err}).")

	def _read_packed_bytes(self, info):
		start = info.header_offset
		header = bytes(self.payload[start : start + 30])
		if len(header) < 30 or header[:4] != b"PK\x03\x04":
			raise ValueError("The archive is damaged: this file could not be found in it.")
		start += 30 + int.from_bytes(header[26:28], "little") + int.from_bytes(header[28:30], "little")
		packed = bytes(self.payload[start : start + info.compress_size])
		if len(packed) != info.compress_size:
			raise ValueError("The archive is cut short: this file is not complete.")
		return packed
