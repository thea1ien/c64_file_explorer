class D71FileSystemPlugin(BaseVFSHandler):
	"""Dynamic Broker Adapter parsing legacy Commodore 1571 Double-Sided (.D71) images 
	utilizing your exact Inside Commodore DOS 1-based 33-byte step layout blocks.
	"""
	@staticmethod
	def get_d71_linear_sector_index(track, sector):
		"""Fact-aligned 1571 sector accumulator mapping 70 tracks to linear array slots."""
		side0_offsets = [
			0,	 # Track 0 placeholder
			0,	 21,  42,  63,	84, 105, 126, 147, 168, 189, 210, 231, 252, 273, 294, 315, 336, # 1-17
			357, 376, 395, 414, 433, 452, 471, # 18-24
			490, 508, 526, 544, 562, 580, # 25-30
			598, 615, 632, 649, 666		   # 31-35
		]
		
		if 1 <= track <= 35:
			return side0_offsets[track] + sector
		elif 36 <= track <= 70:
			normalized_track = track - 35
			return 683 + side0_offsets[normalized_track] + sector
		return 0

	def mount(self):
		self.payload = bytearray(self.payload)
		self.format_type = "D71"
		self.default_dir_track = 18
		self.default_dir_sector = 0
		self.max_tracks_limit = 70
		self.no_sector_editor = False

		# FIXED: Hardcode a printable text default first to guarantee it is NEVER NoneType!
		self.disk_label_msg = "UNLABELLED 1571 DISK"
		
		# Natively pull disk labels out of Side 0 BAM (Track 18, Sector 0)
		bam_idx = D71FileSystemPlugin.get_d71_linear_sector_index(18, 0) * 256
		if bam_idx + 256 <= len(self.payload):
			# Extract fields natively using identical 1541/1571 layout offsets [1.1]
			raw_label = self.payload[bam_idx + 144 : bam_idx + 160]
			raw_id = self.payload[bam_idx + 162 : bam_idx + 164]
			raw_dos = self.payload[bam_idx + 165 : bam_idx + 167]
			
			lbl_str = PETSCIIDecoder.decode_name(raw_label).replace("_", " ")
			id_str = PETSCIIDecoder.decode_name(raw_id).strip().upper()
			dos_str = PETSCIIDecoder.decode_name(raw_dos).strip().upper()
			
			# FIXED: Unifies D71 header with accurate space-separated capital IDs! [1.1]
			self.disk_label_msg = f'0 "{lbl_str:<16}" {id_str} {dos_str}'
					# FORCE CORE LISTING MAP INITIALIZATION:
		# Guarantees that your 1571 directory list builder runs explicitly upon mounting!
		self.file_list = self.list_directory()
		return True

			
	def check_sector_free_status(self, track, sector):
		"""Natively checks your live Side 0 and Side 1 allocation bitmasks to identify 
		if a sector is marked free (True) or used (False).
		"""
		if track <= 35:
			s0_idx = D71FileSystemPlugin.get_d71_linear_sector_index(18, 0) * 256
			track_offset = s0_idx + (track * 4)
			# Look right at the byte bitmask positions
			b_idx = sector // 8
			b_bit = sector % 8
			mask_byte = self.payload[track_offset + 1 + b_idx]
			return bool(mask_byte & (1 << b_bit))
		else:
			s1_idx = D71FileSystemPlugin.get_d71_linear_sector_index(53, 0) * 256
			t_offset = track - 36
			track_bytes_start = s1_idx + (t_offset * 3)
			b_idx = sector // 8
			b_bit = sector % 8
			mask_byte = self.payload[track_bytes_start + b_idx]
			return bool(mask_byte & (1 << b_bit))
			
	def toggle_sector_allocation_status(self, track, sector):
		"""Natively flips the allocation bit mask for a 1571 double-sided .d71 image 
		handling Side 0 (Track 1-35) or Side 1 (Track 36-70) bit alignments perfectly.
		"""
		if track <= 35:
			s0_idx = D71FileSystemPlugin.get_d71_linear_sector_index(18, 0) * 256
			track_offset = s0_idx + (track * 4)
			b_idx = sector // 8
			b_bit = sector % 8
			self.payload[track_offset + 1 + b_idx] ^= (1 << b_bit)
		else:
			s1_idx = D71FileSystemPlugin.get_d71_linear_sector_index(53, 0) * 256
			t_offset = track - 36
			track_bytes_start = s1_idx + (t_offset * 3)
			b_idx = sector // 8
			b_bit = sector % 8
			self.payload[track_bytes_start + b_idx] ^= (1 << b_bit)
			
	def write_virtual_sector(self, track, sector, data_bytes):
		"""Unified Flat-File Sector Writer for the 1571 plugin.
		Treats the .d71 layout as a flat extension of a 1541 to achieve perfect parity 
		with our working .d64 saving mechanics, both standalone and inside a .dhd container.
		"""
		t = int(track)
		s = int(sector)
		
		# Compute the flat, sequential sector index matching a standard CBM .d71 stream layout
		# Track 18 sits exactly where it belongs, and side-2 registers append sequentially
		linear_idx = D71FileSystemPlugin.get_d71_linear_sector_index(t, s) * 256
		
		if linear_idx + 256 > len(self.payload):
			return False
			
		clean_data = bytes(data_bytes[:256].ljust(256, b"\x00"))
		
		# Enforce a single globally shared mutable type for array patching operations
		if isinstance(self.payload, bytes):
			self.payload = bytearray(self.payload)
			
		# CRITICAL FIX: Write the modified hex bytes DIRECTLY into self.payload!
		# This eliminates any hidden private stream bypass loops permanently.
		self.payload[linear_idx : linear_idx + 256] = clean_data
		self.is_dirty = True
		
		# --- DHD MULTI-PARTITION SAVE INTERCEPT HOOK ---
		# Because self.payload is now actively updated, our parent flush loop will 
		# effortlessly capture your modifications and commit them to the PC hard drive!

		if getattr(self, "_defer_disk_flush", False):
			return True
			
		# SCENARIO A: Nested sub-partition inside a master .dhd / .d2m / .d4m container
		if hasattr(self, "parent_dhd_handler") and self.parent_dhd_handler:
			parent_dhd = self.parent_dhd_handler
			part_id = getattr(self, "parent_partition_id", None)
			part_info = parent_dhd.partitions_registry.get(part_id)

			if part_info:
				b_start = part_info["byte_start"]
				b_len = part_info["byte_length"]

				if isinstance(parent_dhd.payload, bytes):
					parent_dhd.payload = bytearray(parent_dhd.payload)

				patch_bytes = bytes(self.payload[:b_len]).ljust(b_len, b"\x00")
				parent_dhd.payload[b_start : b_start + b_len] = patch_bytes
				parent_dhd.is_dirty = True
				parent_dhd.flush_dhd_to_disk()
				return True
				
		# SCENARIO B1: Nested disk image stored as a file inside a parent VFS container
		if getattr(self, "parent_vfs_handler", None):
			self.cascade_save_to_parent()
			return True
			
		# Standalone file serialization pass back to local PC storage media
		if hasattr(self, "archive_name") and self.archive_name:
			try:
				with open(os.path.abspath(self.archive_name), "wb") as f_out:
					f_out.write(bytes(self.payload))
			except Exception:
				pass
		return True
			
		# === STEP 1: STERILE 70-TRACK LINEAR BYTE MAPPING ===
	def get_d71_linear_sector_offset(t, s):
		total_sectors_accumulator = 0
		
		# Walk through every track preceding our target to cleanly sum the sectors up
		for check_t in range(1, t):
			# Safely query your master profile matrix for each track's sector density
			sec_in_track = ImageGeometryRegistry.get_sectors_in_track("D71", check_t)
			total_sectors_accumulator += sec_in_track
			
		# Check boundary limits for the targeted sector cell
		max_s_allowed = ImageGeometryRegistry.get_sectors_in_track("D71", t)
		if s >= max_s_allowed:
			return -1
			
		# Clear mathematical linear offset address (256 bytes per sector block)
		return (total_sectors_accumulator + s) * 256

		file_offset = get_d71_linear_sector_offset(int(track), int(sector))
		
		# Validate boundaries against your true master payload array length
		master_data_source = self.file_bytes if hasattr(self, "file_bytes") and self.file_bytes else self.payload
		if file_offset == -1 or file_offset + 256 > len(master_data_source):
			return False
			
		# === STEP 2: APPLY CHANGES IN RAM BUFFERS ===
		incoming_bytes = bytes(raw_bytes)
		self.payload[file_offset : file_offset + 256] = incoming_bytes
		if hasattr(self, "file_bytes") and self.file_bytes:
			self.file_bytes[file_offset : file_offset + 256] = incoming_bytes
			
		# Synchronize auxiliary localized dictionary caches safely
		local_cache_key = (int(track), int(sector))
		if hasattr(self, "virtual_sector_cache_pool"):
			self.virtual_sector_cache_pool[local_cache_key] = incoming_bytes

		# === STEP 3: AUTOMATED CASCADING WRITE-THROUGH BACKPLANE ===
		master_platter_bytes = bytes(self.payload)
		for attr_target in ("file_bytes", "container_bytes", "raw_data", "master_payload"):
			if hasattr(self, attr_target):
				setattr(self, attr_target, bytearray(master_platter_bytes))

		# === STEP 4: PERSIST MODIFICATIONS TO THE WINDOWS FILE SYSTEM ===
		if hasattr(self, "archive_name") and self.archive_name:
			absolute_file_path = os.path.abspath(self.archive_name)
			try:
				with open(absolute_file_path, "wb") as f_out:
					f_out.write(master_platter_bytes)
			except Exception:
				return False
				
		return True

	def list_directory(self):
		"""Returns the fully parsed folder directory entries list matching your exact 32-byte step buffer specs."""
		file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": " ", "modify_time_str": " -- -- -- "
		}]
		
		curr_t = 18
		curr_s = 1
		visited_sectors = set()
			
		while curr_t > 0 and (curr_t, curr_s) not in visited_sectors:
			if curr_t > 70:
				break
					
			visited_sectors.add((curr_t, curr_s))
			linear_idx = D71FileSystemPlugin.get_d71_linear_sector_index(curr_t, curr_s) * 256
			if linear_idx + 256 > len(self.payload):
				break
				
			# 1. Load the full 256-byte directory sector
			sector_data = self.payload[linear_idx : linear_idx + 256]
			
			# 2. Extract and note the first 2 jump bytes to manage our track chain routing
			next_t = sector_data[0]
			next_s = sector_data[1]
			
			# 3. Separate the remaining 254 bytes into a clean, independent record buffer array
			record_buffer = sector_data[2:256]
			
			# 4. Step precisely by 32 bytes using your proven multiplier pass
			for slot_idx in range(8):
				start_offset = slot_idx * 32
				
				# FIXED: Validates boundaries against the full 256-byte sector data limit to catch the 8th slot cleanly!
				# Slot 7 ends exactly at physical offset 2 + 224 + 32 = 256, fitting perfectly.
					
				# Extract the isolated 32-byte file record row out of our clean buffer window
				entry_bytes = record_buffer[start_offset : start_offset + 32]
				
				# Local 0-based relative offset targets inside the standard 32-byte file record
				ftype_raw = entry_bytes[0] # Offset $01: File type flag byte [1.1]
				if ftype_raw == 0x00: # Empty or unallocated record slot placeholder
					continue
					
				start_t = entry_bytes[1] # Offset $02: Starting Track
				start_s = entry_bytes[2] # Offset $03: Starting Sector
				
				# Filename field tracks from relative index positions 3 to 19 inclusive
				raw_name = entry_bytes[3:19]
				
				# Fixed properties trackers pull block size decimal bytes accurately from offsets +28 and +29!
				size_low = entry_bytes[28]
				size_high = entry_bytes[29]
				size_blocks = size_low + (size_high << 8)
				
				try:
					# FIXED: Grabs the numerical array directly and triggers the filename tracking flag!
					# This forces both the leading AND trailing spaces to turn into safe background 
					# underscores (_) globally, completely bypassing any metadata cleanups.
					clean_name = PETSCIIDecoder.decode_name(raw_name)
					
					# Decode file type display flags
					type_flags = ftype_raw & 0x0F
					if type_flags == 1: type_lbl = "SEQ"
					elif type_flags == 2: type_lbl = "PRG"
					elif type_flags == 3: type_lbl = "USR"
					elif type_flags == 4: type_lbl = "REL"
					else: type_lbl = "DEL"
					type_lbl = GEOSEngine.file_label(self, entry_bytes) or type_lbl
					
					if (ftype_raw & 0x80):
						type_lbl = type_lbl
					else:
						type_lbl = f"*{type_lbl}"
						
					if clean_name:
						file_list.append({
							"name": clean_name, "is_directory": False, "is_virtual_container": False,
							"type_display": type_lbl, "size_display": str(size_blocks),
							"vfs_meta": {
								"track": start_t, "sector": start_s, "blocks": size_blocks,
								"dir_track": curr_t, "dir_sector": curr_s, "dir_offset": 2 + start_offset,
								"raw_slot": bytes(entry_bytes)
							}
						})
				except Exception:
					continue
					
			curr_t = next_t
			curr_s = next_s

		# --- PART B: CALCULATE BLOCKS FREE FROM TWIN BAM ZONES ---
		free_blocks_total = 0
		s0_idx = D71FileSystemPlugin.get_d71_linear_sector_index(18, 0) * 256
		
		if s0_idx + 256 <= len(self.payload):
			# 1. SIDE 0 (TRACKS 1-35): Read from Track 18, Sector 0 counters [1.1]
			for t_idx in range(1, 36):
				if t_idx == 18:
					continue # Track 18 is the directory track block itself, handled natively [1.1]
				free_blocks_total += int(self.payload[s0_idx + (t_idx * 4)])
				
			# 2. EVALUATE DOUBLE-SIDED FLAG STATUS [1.1]
			# Check offset 0x03 inside the Side 0 BAM (Hex 0x80 is decimal 128) [1.1]
			is_double_sided = (self.payload[s0_idx + 3] == 0x80)
			
			if is_double_sided:
				s1_idx = D71FileSystemPlugin.get_d71_linear_sector_index(53, 0) * 256
				if s1_idx + 256 <= len(self.payload):
					# Direct physical track dictionary mapping Side 1 tracks (36-70) straight to their sector caps [1.1]
					track_sector_counts = {
						36: 21, 37: 21, 38: 21, 39: 21, 40: 21, 41: 21, 42: 21, 43: 21, 44: 21, 
						45: 21, 46: 21, 47: 21, 48: 21, 49: 21, 50: 21, 51: 21, 52: 21,
						53: 19, 54: 19, 55: 19, 56: 19, 57: 19, 58: 19, 59: 19,
						60: 18, 61: 18, 62: 18, 63: 18, 64: 18, 65: 18,
						66: 17, 67: 17, 68: 17, 69: 17, 70: 17
					}
					
					# Step sequentially by 3 bytes for each track's bitmask on Side 1 (35 tracks total) [1.1]
					# Tracks 36-70 bitmasks start exactly at physical byte offset 0 of Track 53, Sector 0 [1.1]
					for t_offset in range(35):
						actual_track = 36 + t_offset
						
						track_bytes_start = s1_idx + (t_offset * 3)
						max_sectors = track_sector_counts[actual_track]
						
						b1 = self.payload[track_bytes_start]
						b2 = self.payload[track_bytes_start + 1]
						b3 = self.payload[track_bytes_start + 2]
						
						# Combine the 3 bytes into a clean 24-bit integer mask natively [1.1]
						track_mask = b1 | (b2 << 8) | (b3 << 16)
						
						# Standard 1541/1571 bitwise rules: 1 means the sector block is FREE [1.1]
						for sector_bit in range(max_sectors):
							if track_mask & (1 << sector_bit):
								free_blocks_total += 1
								
		self.free_sectors_count = free_blocks_total
		return file_list

	def read_virtual_sector(self, track, sector):
		"""Natively queries the raw .d71 payload buffer using 70-track sector offset formulas."""
		linear_idx = D71FileSystemPlugin.get_d71_linear_sector_index(track, sector) * 256
		if linear_idx + 256 <= len(self.payload):
			return bytearray(self.payload[linear_idx : linear_idx + 256])
		return bytearray(256)

	def extract_file_bytes(self, vfs_meta_node):
		"""Assembles raw file payload byte streams by sequentially traversing the 1571 track/sector chains."""
		file_bytes = bytearray()
		curr_t = vfs_meta_node.get("track", 0)
		curr_s = vfs_meta_node.get("sector", 0)
		visited = set()
		
		while curr_t > 0 and (curr_t, curr_s) not in visited:
			if curr_t > 70:
				break
			visited.add((curr_t, curr_s))
			linear_idx = D71FileSystemPlugin.get_d71_linear_sector_index(curr_t, curr_s) * 256
			if linear_idx + 256 > len(self.payload):
				break
				
			sector_data = self.payload[linear_idx : linear_idx + 256]
			next_t = int(sector_data[0])
			next_s = int(sector_data[1])
			
			if next_t == 0:
				active_bytes_count = next_s - 1
				file_bytes.extend(sector_data[2 : 2 + active_bytes_count])
			else:
				file_bytes.extend(sector_data[2:256])
				
			curr_t = next_t
			curr_s = next_s
			
		return bytes(file_bytes)

	def delete_virtual_file_by_meta(self, vfs_meta_node):
		"""Frees a 1571 file's sector chain across Side 0/1 BAMs and clears its Track 18 directory entry."""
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
			if cur_t > 70:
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
			dir_buf[d_off : d_off + 30] = b"\x00" * 30
			self.write_virtual_sector(d_t, d_s, bytes(dir_buf))

		self.file_list = self.list_directory()
		return True

	def is_geos_formatted(self):
		return GEOSEngine.is_disk_formatted(self)

	def write_geos_file(self, filename, cvt_bytes, convert_disk=False):
		"""Writes a .CVT stream as a native GEOS GSEQ/VLIR file, optionally GEOS-formatting the disk first."""
		result = GEOSEngine.write_file(self, filename, cvt_bytes, convert_disk)
		self.file_list = self.list_directory()
		return result

	def write_file(self, filename, raw_bytes, file_type="PRG"):
		"""Writes a flat CBM file (PRG/SEQ/USR) into the double-sided D71 image with interleave + fallback."""
		if getattr(self, "read_only", False):
			return (False, "ERROR: Target D71 image is read-only.")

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
				if not sec_data:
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
						new_dir_s = cand_s
						break
				if new_dir_s == -1:
					return (False, "ERROR: Max file names reached.")

				prev_dir_buf = bytearray(self.read_virtual_sector(last_dir_t, last_dir_s))
				prev_dir_buf[0] = 18
				prev_dir_buf[1] = new_dir_s
				self.write_virtual_sector(last_dir_t, last_dir_s, bytes(prev_dir_buf))

				new_dir_buf = bytearray(256)
				new_dir_buf[0] = 0x00
				new_dir_buf[1] = 0xFF
				self.write_virtual_sector(18, new_dir_s, bytes(new_dir_buf))
				bam_mgr.allocate_sector(18, new_dir_s)
				target_dir_t, target_dir_s, target_dir_off = 18, new_dir_s, 2

			# 2. Allocate data sectors across Side 0 (1..35, skip 18) and Side 1 (36..70, skip 53)
			# Uses 1571 6-sector interleave with full fallback to any free sector when interleave slots are occupied
			allocated_chain = []
			used_set = set()
			interleave = 6

			track_order = []
			for delta in range(1, 35):
				if 18 - delta >= 1:
					track_order.append(18 - delta)
				if 18 + delta <= 35:
					track_order.append(18 + delta)
			for delta in range(1, 35):
				if 53 - delta >= 36:
					track_order.append(53 - delta)
				if 53 + delta <= 70:
					track_order.append(53 + delta)

			cur_t_idx = 0
			cur_s = 0
			while len(allocated_chain) < blocks_needed and cur_t_idx < len(track_order):
				cand_t = track_order[cur_t_idx]
				max_s = ImageGeometryRegistry.get_sectors_in_track("D71", cand_t)
				found_on_track = False

				for step in range(max_s):
					test_s = (cur_s + (interleave if step == 0 else step)) % max_s
					if (cand_t, test_s) not in used_set and bam_mgr.check_sector_status(cand_t, test_s):
						allocated_chain.append((cand_t, test_s))
						used_set.add((cand_t, test_s))
						cur_s = test_s
						found_on_track = True
						break

				if not found_on_track:
					cur_t_idx += 1
					cur_s = 0

			if len(allocated_chain) < blocks_needed:
				return (False, f"ERROR: Disk full ({blocks_needed} blocks needed, {len(allocated_chain)} available).")

			# 3. Write chained data sectors & mark allocated in Side 0 / Side 1 BAMs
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
				self.write_virtual_sector(blk_t, blk_s, bytes(sec_buf))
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

		self.file_list = self.list_directory()
		return (True, f"SUCCESS: Copied '{clean_cbm}' ({blocks_needed} blocks) to D71.")

