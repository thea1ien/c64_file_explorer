class RELData(bytes):
	"""The records of a REL file. Behaves like plain bytes, and also carries the record length."""
	record_len = 0
	raw_name = b""

	@classmethod
	def make(cls, data, record_len, raw_name=b""):
		out = cls(data)
		out.record_len, out.raw_name = int(record_len), bytes(raw_name)
		return out


class RELEngine:
	"""Shared REL (relative) file support for every writable CBM disk driver.

	A REL file has a record length in its directory entry, and besides its data a chain of side sectors: an index with the
	place of every data block. One side sector lists 120 blocks, and 6 of them make a group:
	  0-1 link    2 number in the group    3 record length    4-15 places of the group's side sectors    16-255 data blocks
	The 1541 and 1571 allow one group. The 1581 and CMD drives allow 126, all linked into one chain, with a super side
	sector in front:  0-1 first side sector    2 $FE    3-254 first side sector of every group
	On a PC, REL files are kept as .R00 files, the format of the C64 emulators: "C64File", 0, 16 bytes name, 0, record
	length, and then the records.
	"""
	R00_SIGNATURE = b"C64File\x00"
	BLOCKS_PER_SIDE = 120
	SIDES_PER_GROUP = 6

	# --- READING ---------------------------------------------------------------------------------

	@staticmethod
	def is_rel(item):
		return str(item.get("type_display", "")).upper().strip("<*") == "REL"

	@staticmethod
	def record_length(item):
		"""The record length of a REL file in a disk image or archive, or 0 if it is not known."""
		meta = item.get("vfs_meta") or {}
		slot = meta.get("raw_slot") or b""
		length = int(slot[21] if len(slot) > 21 else meta.get("record_len") or 0)
		return length if length <= 254 else 0

	@classmethod
	def parse_r00(cls, file_name, data):
		"""Returns the records of an .R00 to .R99 file as RELData, or None if it is not such a file."""
		if not re.search(r"\.r\d\d$", str(file_name).lower()) or data[:8] != cls.R00_SIGNATURE or len(data) < 26 or not 1 <= data[25] <= 254:
			return None
		return RELData.make(data[26:], data[25], data[8:24].split(b"\x00")[0].rstrip(b"\xa0"))

	@classmethod
	def build_r00(cls, raw_name, data):
		return cls.R00_SIGNATURE + bytes(raw_name[:16]).ljust(16, b"\x00") + bytes((0, data.record_len)) + bytes(data)

	# --- SIDE SECTORS ----------------------------------------------------------------------------

	@classmethod
	def count_sides(cls, data_blocks, with_super):
		return (data_blocks + cls.BLOCKS_PER_SIDE - 1) // cls.BLOCKS_PER_SIDE + (1 if with_super else 0)

	@classmethod
	def sides_in_total(cls, total_blocks, first_block):
		"""How many of a REL file's blocks in a Lynx archive are side sectors. They come first there."""
		with_super = first_block[:1] == b"\xfe"
		return (total_blocks - with_super + cls.BLOCKS_PER_SIDE) // (cls.BLOCKS_PER_SIDE + 1) + with_super

	@classmethod
	def build_sides(cls, data_chain, side_chain, record_len, with_super):
		"""Returns the 256 bytes of every side sector, in the order of side_chain."""
		out = []
		sides = side_chain[1:] if with_super else side_chain
		if with_super:
			groups = b"".join(bytes(ts) for ts in sides[:: cls.SIDES_PER_GROUP])
			out.append((bytes(sides[0]) + b"\xfe" + groups).ljust(256, b"\x00"))
		for index in range(len(sides)):
			blocks = data_chain[index * cls.BLOCKS_PER_SIDE : (index + 1) * cls.BLOCKS_PER_SIDE]
			first = index - index % cls.SIDES_PER_GROUP
			group = b"".join(bytes(ts) for ts in sides[first : first + cls.SIDES_PER_GROUP]).ljust(12, b"\x00")
			link = bytes(sides[index + 1]) if index + 1 < len(sides) else bytes((0, 15 + len(blocks) * 2))
			head = link + bytes((index - first, record_len)) + group
			out.append((head + b"".join(bytes(ts) for ts in blocks)).ljust(256, b"\x00"))
		return out

	@staticmethod
	def whole_records(data):
		"""Fills up a last record that is not complete. A file without any record gets one empty record."""
		if not data:
			return RELData.make(b"\xff".ljust(data.record_len, b"\x00"), data.record_len, data.raw_name)
		missing = -len(data) % data.record_len
		return RELData.make(bytes(data) + bytes(missing), data.record_len, data.raw_name) if missing else data

	# --- WRITING ---------------------------------------------------------------------------------

	@staticmethod
	def has_super(handler):
		return handler.format_type in ("D81", "DNP")

	@classmethod
	def blocks_needed(cls, handler, data):
		blocks = max(1, (len(cls.whole_records(data)) + 253) // 254)
		return blocks + cls.count_sides(blocks, cls.has_super(handler))

	@classmethod
	def size_problem(cls, handler, data):
		"""Says why a REL file can never be stored on this kind of disk, or returns "" if it can."""
		groups = 126 if cls.has_super(handler) else 1
		limit = cls.BLOCKS_PER_SIDE * cls.SIDES_PER_GROUP * groups
		blocks = (len(cls.whole_records(data)) + 253) // 254
		return f"REL files can have {limit} blocks at most on this disk type, and this one has {blocks}." if blocks > limit else ""

	@classmethod
	def write_file(cls, handler, filename, data):
		"""Writes RELData as a REL file. Every sector is reserved before anything is written, so a disk that is
		too full is left untouched."""
		fmt = handler.format_type
		if getattr(handler, "read_only", False):
			return (False, f"ERROR: Target {fmt} image is read-only.")
		problem = cls.size_problem(handler, data)
		if problem:
			return (False, f"ERROR: {problem}")
		layout = GEOSEngine._layout(handler)
		if not layout:
			return (False, "ERROR: REL files can't be written to this disk type.")
		data = cls.whole_records(data)
		needed = cls.blocks_needed(handler, data)
		slot_pos = GEOSEngine._find_dir_slot(handler, layout)
		if not slot_pos:
			return (False, "ERROR: Max file names reached.")
		chain = GEOSEngine._reserve(handler, layout, needed)
		if not chain:
			return (False, f"ERROR: Disk full ({needed} blocks needed). '{filename}' was not copied.")
		with_super = cls.has_super(handler)
		side_count = cls.count_sides((len(data) + 253) // 254, with_super)
		data_chain, side_chain = chain[:-side_count], chain[-side_count:]
		writes = list(GEOSEngine._chain_sectors(data_chain, data))
		writes += [(*ts, raw) for ts, raw in zip(side_chain, cls.build_sides(data_chain, side_chain, data.record_len, with_super))]

		name = str(filename).upper()[:16].encode("ascii", "replace")
		slot = bytearray(30)
		slot[0] = 0x84
		slot[1:3] = bytes(data_chain[0])
		slot[3:19] = name.ljust(16, b"\xA0")
		slot[19:21] = bytes(side_chain[0])
		slot[21] = data.record_len
		slot[28], slot[29] = needed & 0xFF, needed >> 8
		failure = GEOSEngine._commit(handler, layout, writes, slot_pos, slot)
		if fmt == "D64":
			handler.mount()
		else:
			listed = handler.list_directory()
			if isinstance(listed, list):
				handler.file_list = listed
		return (False, failure) if failure else (True, f"SUCCESS: Copied REL '{name.decode('ascii')}' ({needed} blocks) to {fmt}.")
