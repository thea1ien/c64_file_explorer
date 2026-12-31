class CPMUnpacker:
	"""Unpacks single files packed on CP/M, and the packing methods of the ARC archives of CP/M and MS-DOS.
	A packed file starts with $76 and the method: $FF squeezed (?Q? endings), $FE crunched (?Z?), $FD LZH (?Y?).
	Then comes its original name. Every result is checked against the checksum in the file.
	"""
	METHOD_NAMES = {0xFF: "SQZ", 0xFE: "CRU", 0xFD: "LZH"}

	class _Bits:
		"""Reads bits from the highest bit of each byte down, or with low_first from the lowest bit up."""
		def __init__(self, data, pos, low_first=False):
			self.data, self.pos, self.low_first = data, pos, low_first
			self.held = self.count = 0

		def read(self, n):
			while self.count < n:
				if self.pos >= len(self.data):
					raise ValueError("the packed data ends too early")
				byte = self.data[self.pos]
				self.pos += 1
				self.held = self.held | byte << self.count if self.low_first else self.held << 8 | byte
				self.count += 8
			self.count -= n
			if self.low_first:
				value = self.held & ((1 << n) - 1)
				self.held >>= n
			else:
				value = self.held >> self.count
				self.held &= (1 << self.count) - 1
			return value

	@classmethod
	def packing(cls, data):
		"""Returns the short name of the method a file is packed with, or "" if it isn't packed."""
		if len(data) < 8 or data[0] != 0x76 or data[1] not in cls.METHOD_NAMES:
			return ""
		start = 4 if data[1] == 0xFF else 2
		name = bytes(data[start : start + 80]).split(b"\0")[0]
		return cls.METHOD_NAMES[data[1]] if name and all(32 <= byte & 0x7F < 127 for byte in name) else ""

	@classmethod
	def original_name(cls, data):
		"""The name of a packed file before it was packed. Crunched files can have a comment in brackets behind it."""
		start = 4 if data[1] == 0xFF else 2
		name = bytes(byte & 0x7F for byte in bytes(data[start : start + 80]).split(b"\0")[0]).decode("ascii")
		base, _, ending = name.split("[")[0].partition(".")
		return CPMArchivePlugin.clean_name(base, ending[:3])

	@classmethod
	def unpack(cls, data):
		"""Returns the unpacked bytes of a packed file, or raises ValueError."""
		data = bytes(data)
		start = data.index(0, 4 if data[1] == 0xFF else 2) + 1
		try:
			if data[1] == 0xFF:
				out, checksum = cls.unsqueeze(data, start), int.from_bytes(data[2:4], "little")
			else:
				# Program version, version needed to unpack it, 0 if there is a checksum, and an unused byte
				needed, unchecked = data[start + 1], data[start + 2]
				if data[1] == 0xFE:
					if needed < 0x20:
						raise ValueError("it was packed with an old CRUNCH 1, which is not supported")
					out, end = cls._uncrunch(data, start + 4)
				else:
					out, end = cls._unpack_lzh(data, start + 4)
				if unchecked:
					return out
				checksum = int.from_bytes(data[end : end + 2], "little")
		except IndexError:
			raise ValueError("the packed data is wrong")
		if sum(out) & 0xFFFF != checksum:
			raise ValueError("checksum error")
		return out

	@staticmethod
	def expand_repeats(data):
		"""$90 and a number repeat the byte before it, so that it is there that many times. $90 and 0 is a real $90."""
		pieces = bytes(data).split(b"\x90")
		out, pos = bytearray(pieces[0]), 1
		while pos < len(pieces):
			piece = pieces[pos]
			if not piece: # The number is a $90 itself, or the data ends here
				if pos + 1 >= len(pieces):
					break
				out += out[-1:] * 0x8F
				pos += 1
				out += pieces[pos]
			else:
				out += b"\x90" if piece[0] == 0 else out[-1:] * (piece[0] - 1)
				out += piece[1:]
			pos += 1
		return bytes(out)

	@classmethod
	def unsqueeze(cls, data, pos):
		"""Huffman codes with the tree in front, then repeats."""
		count = int.from_bytes(data[pos : pos + 2], "little")
		if not count:
			return b""
		if count > 256 or pos + 2 + count * 4 > len(data):
			raise ValueError("the packed data is wrong")
		links = struct.unpack_from(f"<{count * 2}h", data, pos + 2)
		out = bytearray()
		node = 0
		for byte in data[pos + 2 + count * 4 :]:
			for bit in range(8):
				node = links[node * 2 + (byte >> bit & 1)]
				if node < 0:
					if node == -257:
						return cls.expand_repeats(out)
					out.append(-node - 1)
					node = 0
		raise ValueError("the packed data ends too early")

	@classmethod
	def _uncrunch(cls, data, pos):
		"""LZW as made by CRUNCH 2: codes of 9 to 12 bits, then repeats. Once all 4096 codes are taken, codes that were
		never used get a new meaning. Which one depends on the hash table of CRUNCH, so that is rebuilt here exactly."""
		SLOTS, FREE, ROOT = 5003, -1, 0xFFFF
		read = cls._Bits(data, pos)
		out = bytearray()
		before, last, used, slots = [], [], [], []
		width = 9

		def hash_places(prev, char):
			step = ((prev >> 4 & 0xFF ^ char) | (prev & 15) << 8) + 1
			place = step
			while True:
				if place: # The first place is never used
					yield place
				place = (place + step) % SLOTS

		def add(prev, char, is_used):
			nonlocal width
			for place in hash_places(prev, char):
				if slots[place] == FREE:
					slots[place] = len(before)
					break
			before.append(prev)
			last.append(char)
			used.append(is_used)
			if len(before) + 1 == 1 << width and width < 12:
				width += 1

		def reuse(prev, char):
			for place in hash_places(prev, char):
				code = slots[place]
				if code == FREE:
					return
				if not used[code]:
					before[code], last[code] = prev, char
					return

		def start_over():
			nonlocal width
			before.clear()
			last.clear()
			used.clear()
			slots[:] = [FREE] * SLOTS
			width = 9
			for char in range(256):
				add(ROOT, char, True)
			for _ in range(4): # The codes 256 to 259 are commands
				add(0x7FFF, 0, True)

		start_over()
		prev, first, skip = ROOT, 0, True
		while True:
			code = read.read(width)
			if 0x100 <= code < 0x104:
				if code == 0x100:
					return cls.expand_repeats(out), read.pos
				if code == 0x101:
					start_over()
					prev, skip = ROOT, True
				continue
			if code >= len(before):
				if prev == ROOT or code > len(before):
					raise ValueError("the packed data is wrong")
				add(prev, first, True) # The code being defined right now
				skip = True
			used[code] = True
			text, node = bytearray(), code
			while before[node] != ROOT:
				text.append(last[node])
				node = before[node]
				if len(text) > 4096:
					raise ValueError("the packed data is wrong")
			first = last[node]
			text.append(first)
			text.reverse()
			out += text
			if skip:
				skip = False
			elif len(before) < 4096:
				add(prev, first, False)
			else:
				reuse(prev, first)
			prev = code

	@classmethod
	def _unpack_lzh(cls, data, pos):
		"""LZH as made by CRLZH: like -lh1- of LHA, but with a window of 2 KB and a code for the end."""
		CHARS, END = 315, 256
		son, _, update, tree_size, high_bits, code_lengths = ARCFileSystemPlugin._lh1_codec(CHARS)
		bits = cls._Bits(data, pos)
		read = bits.read
		out = bytearray(b" " * 4096) # What a repeat can find in front of the file
		while True:
			node = son[tree_size - 1]
			while node < tree_size:
				node = son[node + read(1)]
			symbol = node - tree_size
			update(symbol)
			if symbol < 256:
				out.append(symbol)
			elif symbol == END:
				return bytes(out[4096:]), bits.pos
			else:
				value = read(8)
				high, more = high_bits[value], code_lengths[value] - 2
				value = value << more | read(more)
				start = len(out) - (high << 6 | value & 63) - 1
				for place in range(start, start + symbol - 254):
					out.append(out[place])

	@staticmethod
	def _arc_lzw(data, longest):
		"""LZW of ARC: 9 bit codes and up, which come in groups of 8. Code 256 starts over."""
		out = bytearray()
		start = [bytes([value]) for value in range(256)] + [b""]
		table, width, prev = start[:], 9, b""
		pos = index = 0 # Where the group of codes starts, and the next code in it
		while True:
			bit = index * width
			at = pos + (bit >> 3)
			if at * 8 + (bit & 7) + width > len(data) * 8:
				return bytes(out)
			code = int.from_bytes(data[at : at + 4], "little") >> (bit & 7) & ((1 << width) - 1)
			index += 1
			if index == 8:
				pos, index = pos + width, 0
			if code == 256:
				if index:
					pos, index = pos + width, 0
				table, width, prev = start[:], 9, b""
				continue
			if code < len(table):
				text = table[code]
			elif code == len(table) and prev:
				text = prev + prev[:1]
			else:
				raise ValueError("the packed data is wrong")
			out += text
			if prev and len(table) < 1 << longest:
				table.append(prev + text[:1])
				if len(table) == 1 << width and width < longest:
					if index:
						pos, index = pos + width, 0
					width += 1
			prev = text

	@classmethod
	def unpack_arc(cls, method, packed, size, crc):
		"""Unpacks a file from an ARC archive, or raises ValueError."""
		if method in (1, 2):
			out = packed
		elif method == 3:
			out = cls.expand_repeats(packed)
		elif method == 4:
			out = cls.unsqueeze(packed, 0)
		elif method == 8:
			out = cls.expand_repeats(cls._arc_lzw(packed[1:], 12)) if packed[:1] == b"\x0c" else b""
		elif method == 9:
			out = cls._arc_lzw(packed, 13)
		else:
			raise ValueError(f"packing method {method} is not supported")
		if len(out) != size or ARCFileSystemPlugin.lha_crc(out) != crc:
			raise ValueError("checksum error")
		return out


class CPMArchivePlugin(BaseVFSHandler):
	"""Read-only driver for what CP/M programs pack files into. The C64 has other formats with the same endings,
	so these are recognized by what is in them:
	  .lbr       library of NULU and LU. Its directory has 32 bytes for every file, and the first one is the directory itself:
	             status (0 = in use), name 8+3, start and length in sectors of 128 bytes, CRC, dates, unused bytes in the last sector
	  .arc .ark  archive of ARC on MS-DOS and ARK on CP/M
	  ?Q? ?Z? ?Y?  a single packed file, see CPMUnpacker. Libraries mostly contain these
	Packed files are shown with their original name and are unpacked when they are read.
	"""
	has_pc_names = True
	size_heading = "Size"
	ENDINGS = (".lbr", ".arc", ".ark")
	ARC_METHODS = {1: "ARC", 2: "ARC", 3: "PAK", 4: "SQZ", 8: "CRU", 9: "SQU"}

	@staticmethod
	def recognize(data):
		"""Returns "LBR", "ARC", "FILE" (a single packed file) or ""."""
		if data[:12] == b"\0" + b" " * 11 and data[12:14] == b"\0\0" and data[14:16] != b"\0\0":
			return "LBR"
		if len(data) >= 29 and data[0] == 0x1A and 1 <= data[1] <= 9:
			name = bytes(data[2:15]).split(b"\0")[0]
			if 1 <= len(name) <= 12 and all(32 < byte < 127 for byte in name):
				return "ARC"
		return "FILE" if CPMUnpacker.packing(data) else ""

	@classmethod
	def handles(cls, filename, data):
		"""True if this driver has to open the file, and not the one for the Commodore format with the same ending."""
		found, ending = cls.recognize(data), os.path.splitext(filename.lower())[1]
		return found == "FILE" and cls._is_packed_ending(ending) or found in ("LBR", "ARC") and ending in cls.ENDINGS

	@staticmethod
	def _is_packed_ending(ending):
		"""Packing changes the middle letter of the ending, or adds it to a short one: .DOC to .DQC, .C to .CQ."""
		return 2 < len(ending) < 5 and ending[2].lower() in "qzy"

	@classmethod
	def is_packed_item(cls, panel, item):
		"""True if an entry of a panel is a single packed file. It is only read if the name looks like one."""
		if item.get("is_directory") or not cls._is_packed_ending(os.path.splitext(item.get("name", ""))[1]):
			return False
		try:
			if panel.get("is_in_container") and panel.get("vfs_handler"):
				data = bytes(panel["vfs_handler"].extract_file_bytes(item.get("vfs_meta") or {})[:128])
			else:
				with open(os.path.join(panel["current_path"], item["name"]), "rb") as f_in:
					data = f_in.read(128)
		except Exception:
			return False
		return cls.recognize(data) == "FILE"

	@staticmethod
	def clean_name(base, ending):
		"""Puts a CP/M name together, without characters that can't be in the name of a file on the computer."""
		clean = lambda text: "".join("_" if char in '/\\:*?"<>|.' or not 32 < ord(char) < 127 else char for char in text.strip())
		base, ending = clean(base) or "NONAME", clean(ending)
		return f"{base}.{ending}" if ending else base

	def mount(self):
		self.archive_kind = self.recognize(self.payload)
		if not self.archive_kind:
			raise ValueError("Not a valid CP/M archive.")
		self.format_type = {"LBR": "CP/M LBR", "ARC": "CP/M ARC", "FILE": "CP/M PACKED"}[self.archive_kind]
		self.default_dir_track = 1
		self.default_dir_sector = 0
		self.max_tracks_limit = 1
		self.read_only = True
		self.no_sector_editor = True
		self.no_bam_editor = True
		self.free_sectors_count = 0
		self.disk_label_msg = {"LBR": "0 CP/M LIBRARY", "ARC": "0 CP/M ARC ARCHIVE", "FILE": "0 CP/M PACKED FILE"}[self.archive_kind]
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": " ", "modify_time_str": " -- -- -- "
		}]
		members = {"LBR": self._read_library, "ARC": self._read_arc, "FILE": self._read_single}[self.archive_kind]()
		taken = {name.upper() for name, *_ in members}
		for name, kind, offset, size, extra in members:
			meta = {"offset": offset, "bytes": size, "sector": 0, "blocks": (size + 253) // 254}
			meta.update(extra)
			shown = size
			if self.archive_kind != "ARC" and kind in CPMUnpacker.METHOD_NAMES.values():
				original = CPMUnpacker.original_name(self.payload[offset : offset + 90])
				# If the unpacked file is in the archive too, this one stays packed
				if self.archive_kind == "FILE" or original.upper() not in taken:
					taken.add(original.upper())
					name, meta["unpack"] = original, True
			elif self.archive_kind == "ARC":
				shown = extra["size"]
			self.file_list.append({
				"name": name,
				"is_directory": False,
				"is_virtual_container": False,
				"type_display": kind,
				"size_display": f"{(shown + 1023) // 1024}K",
				"modify_time_str": "  -- -- --  ",
				"vfs_meta": meta,
			})

	def _read_library(self):
		"""Returns [(name, type, offset, size, more), ...]."""
		data, members = self.payload, []
		for pos in range(32, min(int.from_bytes(data[14:16], "little") * 128, len(data) - 31), 32):
			entry = bytes(data[pos : pos + 32])
			if entry[0] != 0: # $FE is a deleted file, $FF an entry that was never used
				continue
			text = bytes(byte & 0x7F for byte in entry[1:12]).decode("ascii")
			start, length = int.from_bytes(entry[12:14], "little") * 128, int.from_bytes(entry[14:16], "little") * 128
			size = length - (entry[26] if entry[26] < 128 and length else 0)
			kind = CPMUnpacker.packing(data[start : start + 90]) if size else ""
			more = {"crc": int.from_bytes(entry[16:18], "little"), "length": length}
			members.append((self.clean_name(text[:8], text[8:]), kind or "LBR", start, size, more))
		return members

	def _read_arc(self):
		data, members, pos = self.payload, [], 0
		while pos + 25 <= len(data) and data[pos] == 0x1A and data[pos + 1]:
			method = data[pos + 1]
			start = pos + (25 if method == 1 else 29) # The oldest method has no size of the unpacked file
			packed = int.from_bytes(data[pos + 15 : pos + 19], "little")
			size = packed if method == 1 else int.from_bytes(data[pos + 25 : pos + 29], "little")
			base, _, ending = bytes(data[pos + 2 : pos + 15]).split(b"\0")[0].decode("latin-1").partition(".")
			more = {"method": method, "size": size, "crc": int.from_bytes(data[pos + 23 : pos + 25], "little")}
			members.append((self.clean_name(base, ending), self.ARC_METHODS.get(method, "ARC"), start, packed, more))
			pos = start + packed
		return members

	def _read_single(self):
		return [("", CPMUnpacker.packing(self.payload), 0, len(self.payload), {})]

	@staticmethod
	def _library_crc(data):
		crc = 0
		for byte in data:
			crc ^= byte << 8
			for _ in range(8):
				crc = (crc << 1 ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
		return crc

	def extract_file_bytes(self, vfs_meta_node):
		"""Returns a file, unpacked. A damaged one gives an error."""
		start, size = vfs_meta_node["offset"], vfs_meta_node["bytes"]
		stored = bytes(self.payload[start : start + size])
		try:
			if vfs_meta_node.get("unpack"): # Has its own checksum
				return CPMUnpacker.unpack(stored)
			# Without a checksum, a library may lack the end of its last sector, which is only filling after a text
			only_filling = self.archive_kind == "LBR" and not vfs_meta_node["crc"] and size - len(stored) < 128
			if len(stored) != size and not (stored and only_filling):
				raise ValueError("the archive is cut short")
			if self.archive_kind == "ARC":
				return CPMUnpacker.unpack_arc(vfs_meta_node["method"], stored, vfs_meta_node["size"], vfs_meta_node["crc"])
			if vfs_meta_node.get("crc"): # 0 if the program that made the library didn't calculate it
				whole = bytes(self.payload[start : start + vfs_meta_node["length"]])
				if self._library_crc(whole) != vfs_meta_node["crc"]:
					raise ValueError("checksum error")
			return stored
		except ValueError as err:
			reason = "the archive is cut short" if len(stored) < size else err
			raise ValueError(f"This file can't be read: {reason}.")
