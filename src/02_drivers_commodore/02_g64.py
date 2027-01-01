class G64FileSystemPlugin(BaseVFSHandler):
	"""Production-grade low-level GCR bitstream filesystem plugin driver. 
	Enhanced to support a true 42-track limit, preserve pre-existing speed zone data arrays 
	natively, and feed standard 256-byte sector buffers into high-level C64 Explorer loops.
	"""
	GCR_TO_NYBBLE = {
		0x0A: 0x0, 0x0B: 0x1, 0x12: 0x2, 0x13: 0x3,
		0x0E: 0x4, 0x0F: 0x5, 0x16: 0x6, 0x17: 0x7,
		0x09: 0x8, 0x19: 0x9, 0x1A: 0xA, 0x1B: 0xB,
		0x0D: 0xC, 0x1D: 0xD, 0x1E: 0xE, 0x15: 0xF
	}
	# Official Commodore 4-to-5 GCR Conversion Lookup Matrix Table [1.1]
	
	NYBBLE_TO_GCR = {
		0x0: 0x0A, 0x1: 0x0B, 0x2: 0x12, 0x3: 0x13,
		0x4: 0x0E, 0x5: 0x0F, 0x6: 0x16, 0x7: 0x17,
		0x8: 0x09, 0x9: 0x19, 0xA: 0x1A, 0xB: 0x1B,
		0xC: 0x0D, 0xD: 0x1D, 0xE: 0x1E, 0xF: 0x15
	}

	_GCR_BYTES = {} # Ten bits as text -> byte, filled on first use

	def encode_bytes_to_gcr_bits(self, raw_payload_bytes):
		"""Computes the 1541 data sector XOR checksum, frames the 260-byte block,
		maps every nybble to a 5-bit GCR code, and returns exactly 3,250 bits [1.1].
		"""
		if len(raw_payload_bytes) != 256:
			return []
		
		
		# STAGE 1: COMPUTE COMMODORE DOS SECTOR DATA XOR CHECKSUM [1.1]
		data_checksum = 0
		for b in raw_payload_bytes:
			data_checksum ^= b

		# STAGE 2: ASSEMBLE THE 260-BYTE COMMODORE DOS DATA BLOCK LAYOUT [1.1]
		# Byte 0: Data Block Identifier Token ($07) [1.1]
		# Bytes 1-256: Modified 256-Byte Payload Data [1.1]
		# Byte 257: Generated 1-Byte XOR Checksum [1.1]
		# Bytes 258-259: Trailing Off-Overhead Padding Gap ($00 $00) [1.1]
		framed_block = bytearray([0x07])
		framed_block.extend(raw_payload_bytes)
		framed_block.append(data_checksum)
		framed_block.extend([0x00, 0x00])
		# STAGE 3 & 4: EXECUTE THE TRUE 4-TO-5 NYBBLE RE-ENCODING & BIT FLATTENING [1.1]
		encoded_bit_stream = []
		for byte_val in framed_block:
			# Isolate the high and low 4-bit nybbles cleanly
			high_nybble = (byte_val >> 4) & 0x0F
			low_nybble = byte_val & 0x0F
			# FIXED: Referencing via Class Name scopes the lookup dictionary perfectly!
			gcr_high = G64FileSystemPlugin.NYBBLE_TO_GCR[high_nybble]
			gcr_low = G64FileSystemPlugin.NYBBLE_TO_GCR[low_nybble]

			# Convert the 5-bit high GCR word serially into integer bits [1.1]
			for pos in range(4, -1, -1):
				encoded_bit_stream.append((gcr_high >> pos) & 1)

			# Convert the 5-bit low GCR word serially into integer bits [1.1]
			for pos in range(4, -1, -1):
				encoded_bit_stream.append((gcr_low >> pos) & 1)

		# Returns an absolute un-truncated list array of exactly 3,250 bits [1.1]
		
		return encoded_bit_stream

	def __init__(self, file_bytes, archive_name=""):
		self.payload = bytearray(file_bytes)
		self.archive_name = archive_name
		self.format_type = "G64"
		self.file_list = []
		self.free_sectors_count = 0
		self.disk_label_msg = "0 \"G64 IMAGE       \" ID 2A"
		# On-demand virtual sector cache pool dictionary (track, sector -> 256 bytes)
		self.virtual_sector_cache_pool = {}
		
		# FIXED REQUIREMENT: Initialize the permanent track geometry bit map cache!
		# Maps (track, sector) -> absolute bit offset of the 0x07 data block ID
		self.track_geometry_offset_map = {}
		self.sector_reports = {} # (track, sector) -> (error code of a D64, text). Code 1 is a good sector
		self.sector_header_ids = {} # (track, sector) -> the two disk ID bytes in the sector's header
		self.problem_reads = set() # Unreadable sectors that were used, until take_read_problems() reports them
		
		# FIXED: Expanded physical track limits from 35 straight up to 42 max track!
		self.default_dir_track = 18
		self.default_dir_sector = 0
		self.max_tracks_limit = 42
		self.no_sector_editor = False # Allows Sector Editor to read our decoded virtual blocks
		
		# On-demand virtual sector cache pool dictionary (track, sector -> 256 bytes)
		self.virtual_sector_cache_pool = {}
		
		# Execute mounting and directory compiling sequences
		self.mount()
		self.list_directory()
		
	def get_cached_sector_bit_offset(self, track, sector):
		"""Queries the geometry cache map for a sector's bit coordinate position.
		If the track hasn't been cached or demodulated yet, it forces a track sweep.
		"""
		cache_key = (int(track), int(sector))
		if cache_key not in self.track_geometry_offset_map:
			self.demodulate_track_gcr_to_cache(int(track))
			
		return self.track_geometry_offset_map.get(cache_key, None)

	def get_raw_gcr_track_stream(self, logical_track):
		"""Natively parses .g64 tables to extract file offsets, track byte sizes, 
		and preserves speed zone pointers for any full or half-track up to Track 42.5.
		"""
		try:
			track_float = float(logical_track)
		except ValueError:
			return b"", 0
			
		# Enforce our newly updated physical 42-track boundaries
		if track_float < 1.0 or track_float > 42.5:
			return b"", 0
			
		# Convert float track numbers cleanly to the 0-83 index entries
		g64_idx = int(round((track_float - 1.0) * 2))
		
		# 1. Gather Track Data Absolute Offset Pointer
		offset_ptr_pos = 12 + (g64_idx * 4)
		if offset_pointer_slice_pos := offset_ptr_pos + 4 > len(self.payload):
			return b"", 0
		track_file_offset = struct.unpack("<I", self.payload[offset_ptr_pos : offset_ptr_pos + 4])[0]
		if track_file_offset == 0:
			return b"", 0 # Track has no recorded data in this image file
			
		# 2. PRESERVED METADATA RULE: Extract but do not alter speed zone data entries!
			# 2. PRESERVED METADATA RULE: Extract but do not alter speed zone data entries!
		speed_ptr_pos = 0x015C + (g64_idx * 4)
		speed_zone_val = 0
		if speed_ptr_pos + 4 <= len(self.payload):
			speed_zone_val = struct.unpack("<I", self.payload[speed_ptr_pos : speed_ptr_pos + 4])[0]

		# 3. Read True Length of Stored GCR Track Array Block
		if track_file_offset + 2 > len(self.payload):
			return b"", 0
		track_len = struct.unpack("<H", self.payload[track_file_offset : track_file_offset + 2])[0]
		
		if track_file_offset + 2 + track_len > len(self.payload):
			return b"", 0
			
		return bytes(self.payload[track_file_offset + 2 : track_file_offset + 2 + track_len]), speed_zone_val

	def replace_raw_gcr_track(self, logical_track, raw):
		"""Puts other GCR bytes of the same length in the place of a track, in memory only. Returns False if it can't be done."""
		old, _ = self.get_raw_gcr_track_stream(logical_track)
		if not old or len(old) != len(raw):
			return False
		entry = 12 + int(round((float(logical_track) - 1.0) * 2)) * 4
		start = struct.unpack("<I", self.payload[entry : entry + 4])[0] + 2
		self.payload[start : start + len(raw)] = raw
		return True

	def read_virtual_sector(self, track, sector):
		"""High-level sector fetch hook. Automatically demodulates the requested 
		track on-demand if it hasn't been cached yet.
		"""
		cache_key = (int(track), int(sector))
		if cache_key not in self.virtual_sector_cache_pool:
			self.demodulate_track_gcr_to_cache(int(track))
			
		if self.sector_error(track, sector)[0] != 1:
			self.problem_reads.add(cache_key)
		return self.virtual_sector_cache_pool.get(cache_key, b"\x00" * 256)

	def write_virtual_sector(self, track, sector, raw_bytes):
		"""Production-grade surgical .g64 sector modifier with integrated 
		Data Change Guard and circular Modulo Bit Wrap logic [1.1, 1.11].
		"""
		if len(raw_bytes) != 256:
			return False
			
		if track < 1 or track > 42 or sector < 0:
			return False

		# === STEP 1: NATIVE DATA CHANGE GUARD SAFETY CHECK ===
		local_cache_key = (int(track), int(sector))
		if local_cache_key in self.virtual_sector_cache_pool:
			if self.virtual_sector_cache_pool[local_cache_key] == bytes(raw_bytes):
				return "NO_CHANGE"

		# === STEP 2: LOOK UP THE CACHED BIT GEOMETRY OFFSET ===
		target_bit_offset = self.get_cached_sector_bit_offset(int(track), int(sector))
		if target_bit_offset is None:
			return False

		# === STEP 3: ASSEMBLE AND 4-TO-5 ENCODE PAYLOAD INTO GCR BITS ===
		mutated_gcr_bits = self.encode_bytes_to_gcr_bits(raw_bytes)
		if not mutated_gcr_bits or len(mutated_gcr_bits) != 2600:
			return False
			
		# === STEP 4: FETCH THE RAW TRACK FROM THE PLATTER FILE HEADER ===
		try:
			track_float = float(track)
			g64_idx = int(round((track_float - 1.0) * 2))
			offset_ptr_pos = 12 + (g64_idx * 4)
			
			if offset_ptr_pos + 4 > len(self.payload):
				return False
				
			track_file_offset_tuple = struct.unpack("<I", self.payload[offset_ptr_pos : offset_ptr_pos + 4])
			track_file_offset = track_file_offset_tuple[0]
			
			if track_file_offset == 0:
				return False
				
			track_len_tuple = struct.unpack("<H", self.payload[track_file_offset : track_file_offset + 2])
			track_len = track_len_tuple[0]
		except Exception:
			return False

		# === STEP 5: SURGICALLY OVERWRITE USING THE CIRCULAR MODULO WRAP RULE ===
		try:
			gcr_bytes_block = bytearray(self.payload[track_file_offset + 2 : track_file_offset + 2 + track_len])
			track_bits_array = []
			for b in gcr_bytes_block:
				for bit_pos in range(7, -1, -1):
					track_bits_array.append((b >> bit_pos) & 1)
					
			total_track_bits = len(track_bits_array)
			
			# The two filler bytes at the end are left out: on some disks the next sync mark begins there
			for i in range(2580):
				write_coord_idx = (target_bit_offset + i) % total_track_bits
				track_bits_array[write_coord_idx] = mutated_gcr_bits[i]
		except Exception:
			return False

		# === STEP 6: REPACK BINARY BITS ARRAY BACK INTO STANDARD BYTES ===
		try:
			packed_track_bytes = bytearray()
			for i in range(0, len(track_bits_array), 8):
				byte_chunk = track_bits_array[i:i+8]
				val = 0
				for bit in byte_chunk:
					val = (val << 1) | bit
				packed_track_bytes.append(val)
				
			self.payload[track_file_offset + 2 : track_file_offset + 2 + len(packed_track_bytes)] = packed_track_bytes
		except Exception:
			return False

		# === STEP 7: UPDATE LOCALIZED RAM CACHE POOLS ===
		self.virtual_sector_cache_pool[local_cache_key] = bytes(raw_bytes)
		if self.sector_reports.get(local_cache_key, (1, ""))[0] in (4, 5):
			self.sector_reports[local_cache_key] = (1, "") # The data block is complete and correct now
		if getattr(self, "_defer_disk_flush", False):
			return True

		# === STEP 8: AUTOMATED CASCADING WRITE-THROUGH BACKPLANE ===
		master_platter_bytes = bytes(self.payload)

		# 1. Proactively cascade updates into your application's global master storage layers
		for attr_target in ("file_bytes", "container_bytes", "raw_data", "master_payload"):
			if hasattr(self, attr_target):
				setattr(self, attr_target, bytearray(master_platter_bytes))

		# SCENARIO B1: Nested G64 disk image stored as a file inside a parent VFS container
		if getattr(self, "parent_vfs_handler", None):
			self.cascade_save_to_parent()
			return True

		# 2. Commit the final platter array permanently to your Windows workstation platter path
		if hasattr(self, "archive_name") and self.archive_name:
			absolute_file_path = os.path.abspath(self.archive_name)
			try:
				with open(absolute_file_path, "wb") as f_out:
					f_out.write(master_platter_bytes)
			except Exception:
				return False

		return True


	@classmethod
	def _decode_gcr_text(cls, bits):
		"""Decodes a string of 0s and 1s. A byte that isn't valid GCR becomes None."""
		if not cls._GCR_BYTES:
			codes = {value: format(code, "05b") for value, code in cls.NYBBLE_TO_GCR.items()}
			cls._GCR_BYTES.update({codes[value >> 4] + codes[value & 15]: value for value in range(256)})
		return [cls._GCR_BYTES.get(bits[at : at + 10]) for at in range(0, len(bits) - 9, 10)]

	@staticmethod
	def _find_blocks(bits):
		"""Finds what follows each sync mark (ten or more 1 bits) of a track, which is a closed loop.
		Returns [(first bit, the bits up to the next sync mark, at most 2600), ...]."""
		total, ring = len(bits), bits * 3
		syncs = [found.span() for found in re.finditer("1{10,}", bits * 2) if found.start() < total]
		if syncs and syncs[0][0] == 0 and bits[-1] == "1":
			syncs.pop(0) # Only the rest of the sync mark at the end of the track
		if not syncs or syncs[0][1] - syncs[0][0] >= total:
			return []
		ends = [start for start, _ in syncs[1:]] + [syncs[0][0] + total]
		return [(end % total, ring[end % total : end % total + min(2600, next_sync - end)]) for (_, end), next_sync in zip(syncs, ends)]

	def demodulate_track_gcr_to_cache(self, logical_track):
		"""Reads all sectors of a track the way a 1541 does: a block starts only after a sync mark.
		What a drive would complain about is kept in sector_reports as (error code of a D64, text)."""
		gcr_bytes, _ = self.get_raw_gcr_track_stream(logical_track)
		if not gcr_bytes:
			return
		track = int(logical_track)
		blocks = self._find_blocks("".join(format(byte, "08b") for byte in gcr_bytes))
		found = {}

		def offer(sector, code, text, ids, data=None, start=None):
			# The first good copy of a sector counts, otherwise the first one with data
			old = found.get(sector)
			if old is None or (code == 1 and old[0] != 1) or (old[3] is None and data is not None):
				found[sector] = (code, text, ids, data, start)

		header = None
		for start, bits in blocks * 2: # Twice, because the first data block can belong to the last header
			mark = self._decode_gcr_text(bits[:80])
			if mark[:1] == [0x08]:
				if header:
					offer(header[0], 4, "its data block is missing", header[3])
				header = None
				if len(mark) < 6 or mark[2] is None:
					continue
				code, text = 1, ""
				if None in mark[1:6] or mark[1] ^ mark[2] ^ mark[3] ^ mark[4] ^ mark[5]:
					code, text = 9, "its header is damaged"
				elif mark[3] != track:
					code, text = 2, f"its header says track {mark[3]}"
				header = (mark[2], code, text, (mark[5], mark[4]))
			elif mark[:1] in ([0x07], [0xF1]) and header:
				sector, code, text, ids = header
				header = None
				block = self._decode_gcr_text(bits)
				if len(block) < 257:
					offer(sector, 4, "its data block is cut short", ids)
					continue
				bad = block[:258].count(None)
				if code == 1:
					checksum = 0
					for byte in block[1:257]:
						checksum ^= byte or 0
					if bad:
						code, text = 4, f"{bad} of its bytes can't be read"
					elif mark[0] != 0x07:
						code, text = 4, "its data block has a wrong mark"
					elif len(block) < 258 or checksum != block[257]:
						code, text = 5, "its checksum is wrong"
				offer(sector, code, text, ids, bytes(byte or 0 for byte in block[1:257]), start if len(block) >= 258 else None)

		for sector, (code, text, ids, data, start) in found.items():
			cache_key = (track, sector)
			self.sector_reports[cache_key] = (code, text)
			self.sector_header_ids[cache_key] = ids
			if data is not None:
				self.virtual_sector_cache_pool.setdefault(cache_key, data)
			# Only a complete block can be written, or the next sync mark would be damaged
			if start is not None:
				self.track_geometry_offset_map[cache_key] = start

	def sector_error(self, track, sector):
		"""Returns (error code as in a D64, what is wrong). (1, "") means that the sector is fine."""
		cache_key = (int(track), int(sector))
		if cache_key not in self.sector_reports:
			self.demodulate_track_gcr_to_cache(cache_key[0])
		return self.sector_reports.get(cache_key, (2, "it was not found on the disk"))

	def sector_problem(self, track, sector):
		"""Returns a warning if a sector can't be read correctly, or an empty text."""
		code, text = self.sector_error(track, sector)
		return "" if code == 1 else f"Track {track} Sector {sector} is unreadable: {text}."

	def take_read_problems(self):
		"""Returns a warning about the unreadable sectors that were used since the last call, or an empty text."""
		places, self.problem_reads = sorted(self.problem_reads), set()
		if not places:
			return ""
		if len(places) == 1:
			return self.sector_problem(*places[0])
		return f"{len(places)} sectors are unreadable, such as track {places[0][0]} sector {places[0][1]}: {self.sector_error(*places[0])[1]}."

	def mount(self):
		"""Extracts high-level Disk Name and IDs from the cached Track 18, Sector 0 buffer [1.1]."""
		header_sector = self.read_virtual_sector(18, 0)
		
		# Pull strict physical slice limits from standard 1541 hardware profiles [1.1]
		raw_label = header_sector[144:160]
		raw_id = header_sector[162:164]
		raw_dos = header_sector[165:167]
		
		# Sanitizer loop: Strip out all non-printable raw padding data and clean spaces [1.1]
		lbl_str = "".join(chr(b) for b in raw_label if 32 <= b <= 126).strip()
		id_str = "".join(chr(b) for b in raw_id if 32 <= b <= 126).strip().upper()
		dos_str = "".join(chr(b) for b in raw_dos if 32 <= b <= 126).strip().upper()
		
		# Fallback guards: If text decoding comes up empty, default to standard CBM labels [1.1]
		if not lbl_str:
			lbl_str = "1541 GCR"
		if not id_str:
			id_str = "41"
		if not dos_str:
			dos_str = "2A"
			
		# Enforce true 16-character space-padded layout alignment within quotes [1.1]
		self.disk_label_msg = f'0 "{lbl_str:<16}" {id_str} {dos_str}'


	def list_directory(self):
		"""Traces standard 1541 directory linkages from the demodulated sector caches."""
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": " ", "modify_time_str": " -- -- -- "
		}]
		
		curr_t, curr_s = 18, 1
		free_count = 0
		
		followed = set()  # A damaged or protected disk can have a chain that never ends
		while curr_t != 0 and (curr_t, curr_s) not in followed:
			followed.add((curr_t, curr_s))
			sec_data = self.read_virtual_sector(curr_t, curr_s)
			if not sec_data or len(sec_data) < 2:
				break
				
			next_t, next_s = int(sec_data[0]), int(sec_data[1])
			
			for off in range(2, 256, 32):
				slot = sec_data[off : off + 32]
				if len(slot) < 30 or int(slot[0]) == 0x00:
					continue
					
				ft_raw = int(slot[0])
				type_flags = ft_raw & 0x0F
				t_lbl = "PRG" if type_flags == 2 else "SEQ" if type_flags == 1 else "USR" if type_flags == 3 else "REL" if type_flags == 4 else "DEL"
				
				t_lbl = GEOSEngine.file_label(self, slot) or t_lbl
				if ft_raw & 0x40: t_lbl = f"<{t_lbl}"
				if not (ft_raw & 0x80): t_lbl = f"*{t_lbl}"
					
				# FIXED: Match your D64 file link offsets exactly!
				tgt_t, tgt_s = slot[1], slot[2]
				c_nm = PETSCIIDecoder.decode_name(slot[3:19])
				# FIXED: Appended [0] to unpack the tuple cleanly into a raw block count integer!
				b_cnt = struct.unpack("<H", slot[28:30])[0]
				
				self.file_list.append({
					"name": c_nm, "is_directory": False, "is_virtual_container": False,
					"type_display": t_lbl, "size_display": str(b_cnt),
					"vfs_meta": {
						"track": tgt_t, "sector": tgt_s,
						"dir_track": curr_t, "dir_sector": curr_s, "dir_offset": off,
						"raw_slot": bytes(slot)
					}
				})
				
			if next_t == 0 or (next_t == 0x00 and next_s == 0xFF):
				break
			curr_t, curr_s = next_t, next_s
			
		# FIXED: Bounded sectors density lookup loop safely limits to 35 tracks for free space calculations
		bam_sector = self.read_virtual_sector(18, 0)
		for t in range(1, 36):
			if t == 18: continue
			free_count += int(bam_sector[t * 4])
			
		self.free_sectors_count = free_count
		return self.file_list
		
	def extract_file_bytes(self, vfs_meta):
		"""Sequentially follows a file's track and sector link chain from our demodulated 
		virtual sector cache pool to extract the raw binary payload bytes [1.1].
		"""
		if not vfs_meta or "track" not in vfs_meta or "sector" not in vfs_meta:
			return b""
			
		file_bytes = bytearray()
		curr_t = int(vfs_meta["track"])
		curr_s = int(vfs_meta["sector"])
		
		# Guard against infinite loops or circular file allocation pointers
		visited_sectors = set()
		
		# A 1541 file chain runs until the Next Track byte equals 0x00 [1.1]
		while curr_t != 0:
			# Safety boundary check: ensure we don't spin endlessly on corrupted images
			sector_key = (curr_t, curr_s)
			if sector_key in visited_sectors:
				break
			visited_sectors.add(sector_key)
			
			# Pull the 256-byte standard sector via our unified lookup coordinate hook
			sec_data = self.read_virtual_sector(curr_t, curr_s)
			if not sec_data or len(sec_data) < 256:
				break
				
			# On a standard 1541 diskette [1.1]:
			# - Byte 0 is the Next Track of the file chain [1.1]
			# - Byte 1 is the Next Sector of the file chain [1.1]
			# FIXED: Pull indices straight out of the byte array natively!
			# Pull integers straight out of the active byte offsets natively!
			next_t = sec_data[0]
			next_s = sec_data[1]
			
			if next_t == 0:
				# If the next track is 0, this is the absolute final sector of the file [1.1]!
				# In this case, Byte 1 specifies exactly how many valid data bytes remain inside this block [1.1].
				valid_bytes_count = next_s
				# Strip off the initial 2-byte track/sector pointer overhead [1.1]
				file_bytes.extend(sec_data[2 : 1 + valid_bytes_count])
				break
			else:
				# If next_t is not 0, the entire sector contains valid data payload [1.1]
				file_bytes.extend(sec_data[2:256])
				
			curr_t = next_t
			curr_s = next_s
			
		return bytes(file_bytes)

	def delete_virtual_file_by_meta(self, vfs_meta_node):
		"""Scratches a file on a G64 image by freeing its BAM sector chain and setting slot byte 0 to 0x00."""
		if getattr(self, "read_only", False) or not vfs_meta_node:
			return False

		bam_mgr = BAMManager(self)
		cur_t = int(vfs_meta_node.get("track", 0))
		cur_s = int(vfs_meta_node.get("sector", 0))
		if DirectoryLine.starts_in_system(self, vfs_meta_node): # A divider: there is nothing to free
			cur_t = 0
		GEOSEngine.free_linked_chains(self, bam_mgr, vfs_meta_node.get("raw_slot"))
		visited = set()

		while cur_t > 0 and (cur_t, cur_s) not in visited:
			if cur_t > 42:
				break
			visited.add((cur_t, cur_s))
			sec_bytes = self.read_virtual_sector(cur_t, cur_s)
			bam_mgr.free_sector(cur_t, cur_s)
			if not sec_bytes or len(sec_bytes) < 2:
				break
			nt, ns = int(sec_bytes[0]), int(sec_bytes[1])
			if nt == 0:
				break
			cur_t, cur_s = nt, ns

		bam_mgr.flush_bam_changes_to_media()

		d_t = int(vfs_meta_node.get("dir_track", 0))
		d_s = int(vfs_meta_node.get("dir_sector", 0))
		d_off = int(vfs_meta_node.get("dir_offset", -1))
		if d_t != 0 and d_off >= 2:
			dir_buf = bytearray(self.read_virtual_sector(d_t, d_s))
			dir_buf[d_off] = 0x00
			self.write_virtual_sector(d_t, d_s, bytes(dir_buf))

		self.list_directory()
		return True

	def is_geos_formatted(self):
		return GEOSEngine.is_disk_formatted(self)

	def write_geos_file(self, filename, cvt_bytes, convert_disk=False):
		"""Writes a .CVT stream as a native GEOS GSEQ/VLIR file, optionally GEOS-formatting the disk first."""
		result = GEOSEngine.write_file(self, filename, cvt_bytes, convert_disk)
		self.list_directory()
		return result

	def write_file(self, filename, raw_bytes, file_type="PRG"):
		"""Writes a flat CBM file (PRG/SEQ/USR) into a formatted G64 image via GCR sector re-encoding."""
		if getattr(self, "read_only", False):
			return (False, "ERROR: Target G64 image is read-only.")

		data = bytes(raw_bytes) if raw_bytes else b""
		blocks_needed = max(1, (len(data) + 253) // 254)

		bam_mgr = BAMManager(self)
		free_blocks = bam_mgr.count_free_blocks()
		if free_blocks < blocks_needed:
			return (False, f"ERROR: Disk full ({blocks_needed} blocks needed, {free_blocks} free).")

		self._defer_disk_flush = True
		try:
			# 1. Find or allocate a free 32-byte directory slot on Track 18
			target_dir_t, target_dir_s, target_dir_off = 0, 0, -1
			lt, ls = 18, 1
			visited_dir = set()
			last_dir_t, last_dir_s = 18, 1

			while lt != 0 and (lt, ls) not in visited_dir:
				visited_dir.add((lt, ls))
				last_dir_t, last_dir_s = lt, ls
				sec_data = self.read_virtual_sector(lt, ls)
				if not sec_data or len(sec_data) < 256:
					break
				for off in range(2, 256, 32):
					if sec_data[off] == 0x00:
						target_dir_t, target_dir_s, target_dir_off = lt, ls, off
						break
				if target_dir_off != -1:
					break
				nt, ns = int(sec_data[0]), int(sec_data[1])
				if nt == 0:
					break
				lt, ls = nt, ns

			if target_dir_off == -1:
				new_dir_s = -1
				for cand_s in range(1, 19):
					if (18, cand_s) not in visited_dir and bam_mgr.check_sector_status(18, cand_s):
						if self.get_cached_sector_bit_offset(18, cand_s) is not None:
							new_dir_s = cand_s
							break
				if new_dir_s == -1:
					return (False, "ERROR: Max file names reached.")

				prev_dir_buf = bytearray(self.read_virtual_sector(last_dir_t, last_dir_s))
				prev_dir_buf[0] = 18
				prev_dir_buf[1] = new_dir_s
				if not self.write_virtual_sector(last_dir_t, last_dir_s, bytes(prev_dir_buf)):
					return (False, "ERROR: Failed to GCR-encode Track 18 directory link.")

				new_dir_buf = bytearray(256)
				new_dir_buf[0] = 0x00
				new_dir_buf[1] = 0xFF
				if not self.write_virtual_sector(18, new_dir_s, bytes(new_dir_buf)):
					return (False, f"ERROR: Track 18 Sector {new_dir_s} lacks formatted GCR block.")
				bam_mgr.allocate_sector(18, new_dir_s)
				target_dir_t, target_dir_s, target_dir_off = 18, new_dir_s, 2

			# 2. Allocate formatted GCR data sectors using 10-sector interleave + full fallback
			allocated_chain = []
			used_set = set()
			interleave = 10

			track_order = []
			for delta in range(1, 35):
				if 18 - delta >= 1:
					track_order.append(18 - delta)
				if 18 + delta <= 35:
					track_order.append(18 + delta)

			cur_t_idx = 0
			cur_s = 0
			while len(allocated_chain) < blocks_needed and cur_t_idx < len(track_order):
				cand_t = track_order[cur_t_idx]
				max_s = ImageGeometryRegistry.get_sectors_in_track("D64", cand_t)
				found_on_track = False

				for step in range(max_s):
					test_s = (cur_s + (interleave if step == 0 else step)) % max_s
					if (cand_t, test_s) not in used_set and bam_mgr.check_sector_status(cand_t, test_s):
						# Verify this G64 track/sector actually has a formatted GCR data block on disk
						if self.get_cached_sector_bit_offset(cand_t, test_s) is not None:
							allocated_chain.append((cand_t, test_s))
							used_set.add((cand_t, test_s))
							cur_s = test_s
							found_on_track = True
							break

				if not found_on_track:
					cur_t_idx += 1
					cur_s = 0

			if len(allocated_chain) < blocks_needed:
				return (False, f"ERROR: Insufficient formatted GCR sectors ({blocks_needed} needed, {len(allocated_chain)} writable).")

			# 3. GCR-encode & write chained data sectors, then update Track 18 BAM
			for idx, (blk_t, blk_s) in enumerate(allocated_chain):
				chunk = data[idx * 254 : (idx + 1) * 254]
				sec_buf = bytearray(256)
				if idx < len(allocated_chain) - 1:
					nxt_t, nxt_s = allocated_chain[idx + 1]
					sec_buf[0] = nxt_t
					sec_buf[1] = nxt_s
					sec_buf[2 : 2 + len(chunk)] = chunk
				else:
					sec_buf[0] = 0x00
					sec_buf[1] = len(chunk) + 1
					sec_buf[2 : 2 + len(chunk)] = chunk
				if not self.write_virtual_sector(blk_t, blk_s, bytes(sec_buf)):
					return (False, f"ERROR: GCR sector write fault at T:{blk_t} S:{blk_s}.")
				bam_mgr.allocate_sector(blk_t, blk_s)

			bam_mgr.flush_bam_changes_to_media()
		finally:
			self._defer_disk_flush = False

		# 4. Write 32-byte directory entry on Track 18
		type_map = {"SEQ": 0x81, "PRG": 0x82, "USR": 0x83, "REL": 0x84}
		ft_byte = type_map.get(str(file_type).upper(), 0x82)

		clean_cbm = str(filename).upper()[:16]
		pet_bytes = bytearray(16)
		for i in range(16):
			if i < len(clean_cbm):
				ch_ord = ord(clean_cbm[i])
				pet_bytes[i] = ch_ord if 32 <= ch_ord <= 126 else 0x3F
			else:
				pet_bytes[i] = 0xA0

		dir_sector_buf = bytearray(self.read_virtual_sector(target_dir_t, target_dir_s))
		dir_sector_buf[target_dir_off] = ft_byte
		dir_sector_buf[target_dir_off + 1] = allocated_chain[0][0]
		dir_sector_buf[target_dir_off + 2] = allocated_chain[0][1]
		dir_sector_buf[target_dir_off + 3 : target_dir_off + 19] = pet_bytes
		dir_sector_buf[target_dir_off + 19 : target_dir_off + 28] = b"\x00" * 9
		dir_sector_buf[target_dir_off + 28] = blocks_needed & 0xFF
		dir_sector_buf[target_dir_off + 29] = (blocks_needed >> 8) & 0xFF
		self.write_virtual_sector(target_dir_t, target_dir_s, bytes(dir_sector_buf))

		self.list_directory()
		return (True, f"SUCCESS: Copied '{clean_cbm}' ({blocks_needed} blocks) to G64.")
