class GEOSEngine:
	"""Shared GEOS file support for every writable CBM disk driver (.d64, .g64, .d71, .d81, .dnp and
	the matching CMD partitions). GEOS files travel between drivers as standard Convert (.CVT) streams:
	  254B signature block (30B directory entry + "PRG formatted GEOS file V1.0")
	  254B info block (without its 00 FF sector link)
	  254B record block, VLIR only: 127 x (sector count, last byte index); 00 FF = empty, 00 00 = unused.
	                   Convert 2.5 handles all 127 slots, so records after an unused slot count too
	  254B high block, only in GeoConvert 98 streams: the high byte of each sector count (then 00), laid out like
	                   the record block. GeoConvert marks these "PRG GeoConvert98-format V2.0" and only writes
	                   them when a record needs 256 or more sectors, which the standard format cannot hold
	  file data, each VLIR record padded to a whole number of 254B blocks
	"""
	CVT_SIGNATURE = b"PRG formatted GEOS file V1.0"
	CVT_LARGE_SIGNATURE = b"PRG GeoConvert98-format V2.0"
	DISK_SIGNATURE = b"GEOS format V1.0"

	# --- FILE FORMAT -----------------------------------------------------------------------------

	@staticmethod
	def slot_label(slot):
		"""Returns 'VLIR' or 'GSEQ' for a GEOS directory slot (starting at its file type byte), else None."""
		if len(slot) < 23 or (slot[0] & 0x0F) not in (0x01, 0x02, 0x03):
			return None
		if slot[19] == 0 or slot[21] not in (0, 1) or slot[22] == 0:
			return None
		return "VLIR" if slot[21] == 1 else "GSEQ"

	@classmethod
	def file_label(cls, handler, slot):
		"""Like slot_label, but confirms the info block of SEQ and PRG entries. Most GEOS files are USR; on the
		other types, stray directory bytes must not turn a plain file into a GEOS file."""
		label = cls.slot_label(slot)
		if label and (slot[0] & 0x0F) != 0x03:
			try:
				if bytes(cls._read_sector(handler, slot[19], slot[20])[2:5]) != b"\x03\x15\xBF":
					return None
			except ValueError:
				return None
		return label

	@classmethod
	def build_cvt(cls, dir_ent, info_blk, payload):
		"""Builds a .CVT stream. payload is bytes (GSEQ) or a list of (record_no, bytes or None) (VLIR).
		Records of 256 or more blocks switch the stream to the GeoConvert 98 format."""
		header = bytearray(254)
		header[0:30] = bytes(dir_ent[0:30])
		header[30 : 30 + len(cls.CVT_SIGNATURE)] = cls.CVT_SIGNATURE
		out = bytearray(header) + bytes(info_blk[0:254]).ljust(254, b"\x00")
		if dir_ent[21] != 0x01:
			return bytes(out + payload)

		index = bytearray(254)
		high = bytearray(254)
		data = bytearray()
		for rec_no, rec in payload:
			if rec is None:
				index[rec_no * 2 + 1] = 0xFF
				continue
			blocks = max(1, (len(rec) + 253) // 254)
			if blocks > 0xFFFF:
				raise ValueError(f"GEOS record {rec_no} is too large for a CVT file.")
			# Pad the previous record only now, so the final record keeps its exact length
			data.extend(b"\x00" * (-len(data) % 254))
			index[rec_no * 2] = blocks & 0xFF
			high[rec_no * 2] = blocks >> 8
			index[rec_no * 2 + 1] = len(rec) - (blocks - 1) * 254 + 1
			data.extend(rec if rec else b"\x00" * 254)
		if any(high):
			out[30 : 30 + len(cls.CVT_LARGE_SIGNATURE)] = cls.CVT_LARGE_SIGNATURE
			index += high
		return bytes(out + index + data)

	@classmethod
	def parse_cvt(cls, cvt):
		"""Splits a .CVT stream into (dir_ent, info_blk, is_vlir, payload), or None if it is not valid."""
		# The first 3 characters vary (PRG or SEQ), so only the rest identifies the format
		signature = bytes(cvt[33:58])
		large = signature == cls.CVT_LARGE_SIGNATURE[3:]
		if len(cvt) < 508 or not (large or signature == cls.CVT_SIGNATURE[3:]):
			return None
		dir_ent, info_blk = bytes(cvt[0:30]), bytes(cvt[254:508])
		if dir_ent[21] != 0x01:
			return dir_ent, info_blk, False, bytes(cvt[508:])
		cursor = 1016 if large else 762
		if len(cvt) < cursor:
			return None
		records = []
		for rec_no in range(127):
			blocks, last = cvt[508 + rec_no * 2], cvt[509 + rec_no * 2]
			if large:
				blocks += cvt[762 + rec_no * 2] << 8
			if blocks == 0:
				if last != 0:
					records.append((rec_no, None))
				continue
			size = (blocks - 1) * 254 + last - 1
			if last == 0 or cursor + size > len(cvt):
				return None
			records.append((rec_no, bytes(cvt[cursor : cursor + size])))
			cursor += blocks * 254
		return dir_ent, info_blk, True, records

	# --- READING ---------------------------------------------------------------------------------

	@staticmethod
	def _read_sector(handler, track, sector):
		"""Reads one sector, raising ValueError for anything that is not a real, readable sector."""
		fmt = getattr(handler, "format_type", "DNP") # The inner DNP directory reader carries no format name
		max_track = {"D71": 70, "D81": 80, "DNP": 255}.get(fmt, 35)
		readable = 1 <= track <= max_track and sector < ImageGeometryRegistry.get_sectors_in_track(fmt, track)
		if readable and fmt == "G64":
			readable = handler.get_cached_sector_bit_offset(track, sector) is not None
		if readable:
			try:
				sec = handler.read_virtual_sector(track, sector)
				if sec and len(sec) >= 256:
					return sec
			except IndexError:
				pass
		raise ValueError(f"damaged GEOS file, bad sector T:{track} S:{sector}")

	@classmethod
	def _read_chain(cls, handler, track, sector):
		"""Reads a linked sector chain. Damage raises ValueError, so a partial file is never copied."""
		data = bytearray()
		visited = set()
		while True:
			if (track, sector) in visited:
				raise ValueError(f"damaged GEOS file, looping chain at T:{track} S:{sector}")
			visited.add((track, sector))
			sec = cls._read_sector(handler, track, sector)
			if sec[0] == 0:
				if sec[1] == 0:
					raise ValueError(f"damaged GEOS file, empty sector at T:{track} S:{sector}")
				data.extend(sec[2 : sec[1] + 1])
				return bytes(data)
			data.extend(sec[2:256])
			track, sector = int(sec[0]), int(sec[1])

	@classmethod
	def read_file(cls, handler, slot):
		"""Reads a GEOS file off a disk image (directory entry, info block, data or VLIR records) as a .CVT stream."""
		info_blk = cls._read_sector(handler, slot[19], slot[20])[2:256]
		if slot[21] != 0x01:
			return cls.build_cvt(slot, info_blk, cls._read_chain(handler, slot[1], slot[2]))
		index = cls._read_sector(handler, slot[1], slot[2])
		records = []
		for rec_no in range(127):
			track, sector = int(index[2 + rec_no * 2]), int(index[3 + rec_no * 2])
			if track == 0 and sector == 0:
				continue # Unused slot: stays 00 00 in the .CVT
			records.append((rec_no, cls._read_chain(handler, track, sector) if track else None))
		return cls.build_cvt(slot, info_blk, records)

	# --- DISK FORMAT -----------------------------------------------------------------------------

	@staticmethod
	def _layout(handler):
		"""Describes where the active directory, disk header and data tracks live for a driver."""
		fmt = handler.format_type
		if fmt in ("D64", "G64", "D71"):
			tracks = []
			for center, low, high in ((18, 1, 35), (53, 36, 70)) if fmt == "D71" else ((18, 1, 35),):
				for delta in range(1, 35):
					tracks.extend(t for t in (center - delta, center + delta) if low <= t <= high)
			return {
				"header": (18, 0), "dir_start": (18, 1), "tracks": tracks,
				"interleave": 6 if fmt == "D71" else 10,
				"dir_candidates": [(18, s) for s in range(1, 19)], "bam": BAMManager(handler),
			}
		if fmt == "D81":
			dir_t = int(getattr(handler, "current_dir_track", 40))
			tracks = []
			for delta in range(1, 80):
				tracks.extend(t for t in (dir_t - delta, dir_t + delta) if 1 <= t <= 80 and t != 40)
			return {
				"header": (dir_t, 0), "dir_start": (dir_t, 3), "tracks": tracks, "interleave": 1,
				"dir_candidates": [(dir_t, s) for s in range(3, 40)],
				"bam": BAMManager(handler, bam_track=dir_t),
			}
		if fmt == "DNP":
			hdr_t = int(getattr(handler.dnp_h, "current_track", 1))
			hdr_s = int(getattr(handler.dnp_h, "current_sector", 1))
			hdr = handler.read_virtual_sector(hdr_t, hdr_s)
			tracks = list(range(1, max(1, len(handler.payload) // 65536) + 1))
			# The root directory grows inside T1 S34..S63 first; subdirectories use any free block
			return {
				"header": (1, 1), "dir_start": (int(hdr[0]), int(hdr[1])), "tracks": tracks, "interleave": 1,
				"dir_candidates": [(1, s) for s in range(34, 64)] if (hdr_t, hdr_s) == (1, 1) else [],
				"dir_anywhere": True, "bam": BAMManager(handler),
			}
		return None

	@staticmethod
	def _is_writable(handler, layout, track, sector):
		if not layout["bam"].check_sector_status(track, sector):
			return False
		# G64 images can only store sectors that already have a formatted GCR data block
		if handler.format_type == "G64":
			return handler.get_cached_sector_bit_offset(track, sector) is not None
		return True

	@classmethod
	def _reserve(cls, handler, layout, count):
		"""Reserves count free data sectors in the in-memory BAM. Returns None if they do not fit."""
		bam = layout["bam"]
		is_dnp = handler.format_type == "DNP"
		chain = []
		cur_s = 0
		while layout["tracks"]:
			track = layout["tracks"][0]
			max_s = bam.params["sector_map"][track]
			for step in range(max_s):
				sector = (cur_s + (layout["interleave"] if step == 0 else step)) % max_s
				if is_dnp and track == 1 and sector < 64:
					continue
				if cls._is_writable(handler, layout, track, sector):
					bam.allocate_sector(track, sector)
					chain.append((track, sector))
					cur_s = sector
					break
			else:
				layout["tracks"].pop(0) # Track is full: never scan it again
				cur_s = 0
				continue
			if len(chain) == count:
				return chain
		return None

	@classmethod
	def _find_dir_slot(cls, handler, layout):
		"""Finds a free directory slot. Returns (track, sector, offset, previous sector when a new one is needed)."""
		cur = layout["dir_start"]
		last = None
		visited = set()
		while cur[0] != 0 and cur not in visited:
			visited.add(cur)
			sec = handler.read_virtual_sector(*cur)
			for off in range(2, 256, 32):
				if sec[off] == 0x00:
					return cur[0], cur[1], off, None
			last = cur
			cur = (int(sec[0]), int(sec[1]))
		if last is None:
			return None
		for cand in layout["dir_candidates"]:
			if cand not in visited and cls._is_writable(handler, layout, *cand):
				layout["bam"].allocate_sector(*cand)
				return cand[0], cand[1], 2, last
		if layout.get("dir_anywhere"):
			chain = cls._reserve(handler, layout, 1)
			if chain:
				return chain[0][0], chain[0][1], 2, last
		return None

	@staticmethod
	def _chain_sectors(chain, data):
		"""Yields (track, sector, 256 raw bytes) for a linked sector chain."""
		for idx, (track, sector) in enumerate(chain):
			chunk = data[idx * 254 : (idx + 1) * 254]
			link = chain[idx + 1] if idx + 1 < len(chain) else (0x00, len(chunk) + 1)
			yield track, sector, bytes(link) + bytes(chunk).ljust(254, b"\x00")

	@classmethod
	def is_disk_formatted(cls, handler):
		"""True if the disk header carries the GEOS ID string at $AD."""
		layout_header = {"D81": (int(getattr(handler, "current_dir_track", 40)), 0), "DNP": (1, 1)}
		header = handler.read_virtual_sector(*layout_header.get(handler.format_type, (18, 0)))
		return bytes(header[173:186]) == cls.DISK_SIGNATURE[:13]

	@classmethod
	def _commit(cls, handler, layout, writes, slot_pos, slot, border=None):
		"""Writes a new file: its sectors, then the BAM, then the directory entry. Returns an error text, or "" if all went well."""
		dir_t, dir_s, dir_off, link_from = slot_pos
		if link_from:
			writes.append((dir_t, dir_s, b"\x00\xFF" + bytes(254)))
		previous_defer = getattr(handler, "_defer_disk_flush", False)
		handler._defer_disk_flush = True
		try:
			for track, sector, raw in writes:
				if not handler.write_virtual_sector(track, sector, raw):
					return f"ERROR: Sector write failed at T:{track} S:{sector}."
			layout["bam"].flush_bam_changes_to_media()
			if border:
				header = bytearray(handler.read_virtual_sector(*layout["header"]))
				header[171:173] = bytes(border[0])
				header[173:189] = cls.DISK_SIGNATURE
				handler.write_virtual_sector(*layout["header"], bytes(header))
			if link_from:
				prev = bytearray(handler.read_virtual_sector(*link_from))
				prev[0:2] = bytes((dir_t, dir_s))
				handler.write_virtual_sector(*link_from, bytes(prev))
		finally:
			handler._defer_disk_flush = previous_defer

		# The directory entry goes last and undeferred, which saves the whole image exactly once
		dir_buf = bytearray(handler.read_virtual_sector(dir_t, dir_s))
		dir_buf[dir_off : dir_off + 30] = slot
		if not handler.write_virtual_sector(dir_t, dir_s, bytes(dir_buf)):
			return f"ERROR: Directory write failed at T:{dir_t} S:{dir_s}."
		return ""

	@classmethod
	def write_file(cls, handler, filename, cvt, convert_disk=False):
		"""Writes a .CVT stream as a native GEOS file. Every sector is reserved before anything is written,
		so a disk that is too full is left untouched."""
		fmt = handler.format_type
		if getattr(handler, "read_only", False):
			return (False, f"ERROR: Target {fmt} image is read-only.")
		parsed = cls.parse_cvt(cvt)
		layout = cls._layout(handler)
		if not parsed or not layout:
			return (False, "ERROR: Invalid GEOS file or unsupported target disk.")
		dir_ent, info_blk, is_vlir, payload = parsed
		add_border = convert_disk and not cls.is_disk_formatted(handler)
		full = (False, "ERROR: Disk full. GEOS file was not copied.")

		# --- STEP 1: RESERVE EVERYTHING IN MEMORY ---
		slot_pos = cls._find_dir_slot(handler, layout)
		if not slot_pos:
			return (False, "ERROR: Directory is full.")

		border = cls._reserve(handler, layout, 1) if add_border else None
		if add_border and not border:
			return full

		writes = []
		total_blocks = 0

		def add_chain(data):
			nonlocal total_blocks
			chain = cls._reserve(handler, layout, max(1, (len(data) + 253) // 254))
			if not chain:
				return None
			total_blocks += len(chain)
			writes.extend(cls._chain_sectors(chain, data))
			return chain[0]

		info_ts = add_chain(info_blk)
		if not info_ts:
			return full
		if is_vlir:
			index = bytearray(254)
			for rec_no, rec in payload:
				rec_ts = (0x00, 0xFF) if rec is None else add_chain(rec)
				if not rec_ts:
					return full
				index[rec_no * 2 : rec_no * 2 + 2] = bytes(rec_ts)
			start_ts = add_chain(index)
		else:
			start_ts = add_chain(payload)
		if not start_ts:
			return full

		# GEOS names are mixed-case ASCII, so keep the original bytes instead of the uppercased CBM name
		name = bytes(dir_ent[3:19])
		if not name.strip(b"\x00\x20\xA0"):
			name = str(filename).upper()[:16].encode("ascii", "replace").ljust(16, b"\xA0")
		slot = bytearray(30)
		slot[0] = dir_ent[0] | 0x80
		slot[1:3] = bytes(start_ts)
		slot[3:19] = name
		slot[19:21] = bytes(info_ts)
		slot[21:28] = dir_ent[21:28]
		slot[28], slot[29] = total_blocks & 0xFF, total_blocks >> 8

		# --- STEP 2: WRITE DATA, THEN BAM, THEN DIRECTORY ---
		if border:
			writes.append((border[0][0], border[0][1], b"\x00\xFF" + bytes(254)))
		failure = cls._commit(handler, layout, writes, slot_pos, slot, border)
		if failure:
			return (False, failure)
		kind = "VLIR" if is_vlir else "GSEQ"
		return (True, f"SUCCESS: Copied GEOS {kind} '{filename}' ({total_blocks} blocks) to {fmt}.")

	@classmethod
	def free_linked_chains(cls, handler, bam_mgr, slot):
		"""Frees a scratched GEOS file's info block and VLIR record chains, or a REL file's side sectors
		(the main chain is freed by the driver)."""
		is_rel = len(slot or b"") > 21 and (slot[0] & 0x0F) == 0x04
		label = cls.file_label(handler, slot or b"")
		if not label and not is_rel:
			return
		starts = [(slot[19], slot[20])]
		if label == "VLIR":
			index = handler.read_virtual_sector(slot[1], slot[2])
			starts.extend((index[off], index[off + 1]) for off in range(2, 256, 2))
		visited = set()
		for track, sector in starts:
			while track in bam_mgr.grid and sector in bam_mgr.grid[track] and (track, sector) not in visited:
				visited.add((track, sector))
				bam_mgr.free_sector(track, sector)
				sec = handler.read_virtual_sector(track, sector)
				track, sector = int(sec[0]), int(sec[1])


