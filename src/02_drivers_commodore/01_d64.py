class D64FileSystemPlugin(BaseVFSHandler):
	"""Dynamic Broker Adapter bridging low-level 1541 DOS handler streams."""
	def mount(self):
		self.format_type = "D64"
		self.default_dir_track = 18
		self.default_dir_sector = 0
		self.max_tracks_limit = 35
		self.payload = bytearray(self.payload)
		mem_stream = PreloadedBufferBlockStream(self.payload)
		# ... (rest of your existing mount logic continues below safely)
		sub_h = D64FileSystemHandler(mem_stream, self.archive_name)
		self.low_level_handler = sub_h  # Listing GEOS files reads sectors too
		b_info = sub_h.get_bam_state()
		
		self.file_list = [{
			"name": "..", "is_directory": True, "is_virtual_container": False,
			"type_display": "UP-DIR", "size_display": " ", "modify_time_str": " -- -- -- "
		}]
		if b_info:
			# Isolate and clean the raw 4-character ID tracking string from your b_info model
			raw_id_block = str(b_info.get("disk_id", "    ")).strip().upper()
			
			# Slice the 4 characters cleanly: first 2 are the ID, last 2 are the DOS version code!
			# For example, if raw_id_block is "412A", this yields id_part="41" and dos_part="2A"
			id_part = raw_id_block[:2]
			dos_part = raw_id_block[2:] if len(raw_id_block) >= 4 else "2A"
			
			# FIXED: Formats header string tightly to include your space-separated capital IDs!
			# Yields -> 0 "copydisk		   " 41 2A
			self.disk_label_msg = f'0 "{b_info["disk_name"]:<16}" {id_part} {dos_part}'
			
			# FIXED: Natively expose the calculated free blocks from the BAM parser to the VFS container state matrix
			self.free_sectors_count = b_info.get("blocks_free", 0)
			
			lt, ls = b_info["next_track"], b_info["next_sector"]
			followed = set()  # A damaged or protected disk can have a chain that never ends
			while lt != 0 and (lt, ls) not in followed:
				followed.add((lt, ls))
				# The directory of a CP/M disk can hold anything: a link to a place that doesn't exist ends it
				sec_data = sub_h.get_raw_block(lt, ls) if ls < ImageGeometryRegistry.get_sectors_in_track("D64", lt) else None
				if not sec_data:
					break
				nt, ns = int(sec_data[0]), int(sec_data[1])
				for off in range(2, 256, 32):
					slot = sec_data[off : off + 32]
					if len(slot) < 30:
						continue
					ft_raw = int(slot[0])
					if ft_raw == 0x00:
						continue
					act_t = ft_raw & 0x0F
					tgt_t, tgt_s = int(slot[1]), int(slot[2])
					c_nm = PETSCIIDecoder.decode_name(slot[3:19])
					b_cnt = struct.unpack("<H", slot[28:30])[0]
					t_lbl = GEOSEngine.file_label(self, slot) or ("PRG" if act_t == 0x02 else "SEQ" if act_t == 0x01 else "USR" if act_t == 0x03 else "REL" if act_t == 0x04 else "DEL" if act_t == 0x00 else "???")
					self.file_list.append({
							"name": c_nm, "is_directory": False, "is_virtual_container": False,
							"type_display": t_lbl, "size_display": f"{b_cnt}B",
							"vfs_meta": {
								"track": tgt_t, "sector": tgt_s,
								"dir_track": lt, "dir_sector": ls, "dir_offset": off,
								"raw_slot": bytes(slot)
							}
						})
				if nt == 0 or (nt == 0x00 and ns == 0xFF):
					break
				lt, ls = nt, ns
	
	def check_sector_free_status(self, track, sector):
		"""Natively checks the raw 1541 allocation bitmask inside Track 18, Sector 0 
		to identify if a target sector block is currently free (True) or used (False) [1.1].
		"""
		# Linear byte offset to the start of Track 18, Sector 0 (357 sectors precede it)
		bam_idx = 18 * 21 * 256
		if bam_idx + 256 <= len(self.payload):
			# Each track uses a strict 4-byte descriptor block layout: [Count, Bit0, Bit1, Bit2] [1.1]
			track_offset = bam_idx + (track * 4)
			
			# Identify which byte and specific bit inside that byte handles this sector index
			b_idx = sector // 8
			b_bit = sector % 8
			
			# Extract the target byte offset position (skipping the initial 1-byte track total count)
			mask_byte = self.payload[track_offset + 1 + b_idx]
			
			# Standard 1541 bitwise rules: 1 means the sector is FREE, 0 means it is USED [1.1]
			# If the bit is set to 1, return True (Free); otherwise return False (Used) [1.1]
			return bool(mask_byte & (1 << b_bit))
			
		# Safe fallback for freshly allocated empty streams
		return True	

		
	def toggle_sector_allocation_status(self, track, sector):
		"""Natively flips the allocation bit mask for a standard 1541 .d64 image 
		at Track 18, Sector 0. 1 (Free) <-> 0 (Used).
		"""
		# Linear offset to Track 18, Sector 0 (357 sectors precede it)
		bam_idx = 18 * 21 * 256
		if bam_idx + 256 <= len(self.payload):
			# Each track uses a 4-byte entry: [Count, Bit0, Bit1, Bit2]
			track_offset = bam_idx + (track * 4)
			
			b_idx = sector // 8
			b_bit = sector % 8
			
			# XOR (^) the exact bit to toggle its state cleanly inside the payload byte
			self.payload[track_offset + 1 + b_idx] ^= (1 << b_bit)

	def extract_file_bytes(self, vfs_meta_node):
		return TUIController.extract_vfs_file_bytes(self.low_level_handler, vfs_meta_node["track"], vfs_meta_node["sector"])
		
	def read_virtual_sector(self, track, sector):
		"""Passes the sector read request straight down to the 1541 DOS engine."""
		try:
			return self.low_level_handler.read_virtual_sector(track, sector)
		except IndexError: # The image is cut short: a missing sector reads as empty, as on the other disk types
			return bytearray(256)
		
	def write_virtual_sector(self, track, sector, raw_bytes):
		"""Production-grade sector modifier with integrated Data Change Guard.
		Calculates the raw linear interleaved offset, checks if changes actually 
		exist, and only flushes to the local file system on true modifications.
		"""
		if len(raw_bytes) != 256:
			return False
			
		if track < 1 or track > 40 or sector < 0:
			return False
			
		def get_d64_linear_sector_offset(t, s):
			if 1 <= t <= 17:   
				base_off = (t - 1) * 21
				max_s = 20
			elif 18 <= t <= 24: 
				base_off = (17 * 21) + (t - 18) * 19
				max_s = 18
			elif 25 <= t <= 30: 
				base_off = (17 * 21) + (7 * 19) + (t - 25) * 18
				max_s = 17
			elif 31 <= t <= 40: 
				base_off = (17 * 21) + (7 * 19) + (6 * 18) + (t - 31) * 17
				max_s = 16
			else: 
				return -1
			
			if s > max_s: 
				return -1
			return (base_off + s) * 256

		file_offset = get_d64_linear_sector_offset(int(track), int(sector))
		if file_offset == -1 or file_offset + 256 > len(self.payload):
			return False
			
		# === STEP 1: NATIVE DATA CHANGE GUARD SAFETY CHECK ===
		existing_sector_bytes = bytes(self.payload[file_offset : file_offset + 256])
		incoming_sector_bytes = bytes(raw_bytes)
		
		if existing_sector_bytes == incoming_sector_bytes:
			# The sector data is already identical! Skip the hard drive write process completely.
			# Returning a unique string keyword signal lets the parent UI know no save was needed
			return "NO_CHANGE"

		# === STEP 2: APPLY DATA MODIFICATIONS IN ACTIVE RAM ===
		self.payload[file_offset : file_offset + 256] = incoming_sector_bytes
		
		# Flush the modified bytes directly into the low-level handler's inner stream cache
		if hasattr(self, "low_level_handler") and self.low_level_handler:
			handler = self.low_level_handler
			active_stream = getattr(handler, "stream", getattr(handler, "_stream", getattr(handler, "payload", None)))
			if active_stream:
				if hasattr(active_stream, "payload"):
					active_stream.payload[file_offset : file_offset + 256] = incoming_sector_bytes
				elif hasattr(active_stream, "buffer"):
					active_stream.buffer[file_offset : file_offset + 256] = incoming_sector_bytes
				elif isinstance(active_stream, (bytearray, list)):
					active_stream[file_offset : file_offset + 256] = incoming_sector_bytes

		# Synchronize auxiliary localized dictionary caches
		cache_key = (int(track), int(sector))
		for attr_name in ("virtual_sector_cache_pool", "virtual_sectors", "sector_cache", "_cache"):
			if hasattr(self, attr_name):
				pool = getattr(self, attr_name)
				if isinstance(pool, dict):
					pool[cache_key] = incoming_sector_bytes

		if getattr(self, "_defer_disk_flush", False):
			return True

		# SCENARIO A: This plugin is running as a NESTED SUB-PARTITION inside a master .dhd container!
		if hasattr(self, "parent_dhd_handler") and self.parent_dhd_handler:
			parent_dhd = self.parent_dhd_handler
			part_id = getattr(self, "parent_partition_id", None)
			part_info = parent_dhd.partitions_registry.get(part_id)

			if part_info:
				b_start = part_info["byte_start"]
				b_len = part_info["byte_length"]

				# Enforce mutable type conformity on the parent payload container stream
				if isinstance(parent_dhd.payload, bytes):
					parent_dhd.payload = bytearray(parent_dhd.payload)

				# Safely patch our modified sub-image buffer right into the parent's layout window!
				patch_bytes = bytes(self.payload[:b_len]).ljust(b_len, b"\x00")
				parent_dhd.payload[b_start : b_start + b_len] = patch_bytes

				# Arm the parent handler's dirty flag and trigger its physical disk save sequence!
				parent_dhd.is_dirty = True
				parent_dhd.flush_dhd_to_disk()
			return True

		# SCENARIO B1: Nested D64 disk image stored as a file inside a parent VFS container
		if getattr(self, "parent_vfs_handler", None):
			self.cascade_save_to_parent()
			return True

		# === STEP 3: PERSIST MODIFICATIONS TO THE WINDOWS FILE SYSTEM ===
		if hasattr(self, "archive_name") and self.archive_name:
			if os.path.exists(self.archive_name) and os.path.isfile(self.archive_name):
				try:
					with open(self.archive_name, "wb") as f_out:
						f_out.write(bytes(self.payload))
				except Exception:
					pass
					
		# SINGLE EXPLICIT RETURN POINT AT THE END OF THE PASS
		return True
	def delete_virtual_file_by_meta(self, vfs_meta_node):
			"""Frees a file's sector chain in the BAM and clears its 32-byte directory slot."""
			if getattr(self, "read_only", False) or not vfs_meta_node:
				return False

			bam_mgr = BAMManager(self)
			cur_t = int(vfs_meta_node.get("track", 0))
			cur_s = int(vfs_meta_node.get("sector", 0))
			if DirectoryLine.starts_in_system(self, vfs_meta_node): # A divider: there is nothing to free
				cur_t = 0
			GEOSEngine.free_linked_chains(self, bam_mgr, vfs_meta_node.get("raw_slot"))
			visited = set()

			while cur_t != 0 and (cur_t, cur_s) not in visited:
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

			# Clear the 32-byte directory slot on Track 18
			d_t = int(vfs_meta_node.get("dir_track", 0))
			d_s = int(vfs_meta_node.get("dir_sector", 0))
			d_off = int(vfs_meta_node.get("dir_offset", -1))
			if d_t != 0 and d_off >= 2:
				dir_buf = bytearray(self.read_virtual_sector(d_t, d_s))
				dir_buf[d_off] = 0x00
				self.write_virtual_sector(d_t, d_s, bytes(dir_buf))

			self.mount()
			return True

	def write_file(self, filename, raw_bytes, file_type="PRG"):
		"""Writes a flat CBM file (PRG/SEQ/USR) into the D64 image with interleave + fallback."""
		if getattr(self, "read_only", False):
			return (False, "ERROR: Target D64 image is read-only.")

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

				# If existing Track 18 directory sectors are full, allocate the next free sector on Track 18
				if target_dir_off == -1:
					new_dir_s = -1
					for cand_s in range(1, 19):
						if (18, cand_s) not in visited_dir and bam_mgr.check_sector_status(18, cand_s):
							new_dir_s = cand_s
							break
					if new_dir_s == -1:
						return (False, "ERROR: Max file names reached.")

					# Link previous last directory sector to new directory sector
					prev_dir_buf = bytearray(self.read_virtual_sector(last_dir_t, last_dir_s))
					prev_dir_buf[0] = 18
					prev_dir_buf[1] = new_dir_s
					self.write_virtual_sector(last_dir_t, last_dir_s, bytes(prev_dir_buf))

					# Initialize new directory sector
					new_dir_buf = bytearray(256)
					new_dir_buf[0] = 0x00
					new_dir_buf[1] = 0xFF
					self.write_virtual_sector(18, new_dir_s, bytes(new_dir_buf))
					bam_mgr.allocate_sector(18, new_dir_s)
					target_dir_t, target_dir_s, target_dir_off = 18, new_dir_s, 2

				# 2. Allocate data sectors using 10-sector interleave with full fallback across free tracks
				allocated_chain = []
				used_set = set()
				interleave = 10

				# Order tracks outward from Track 18 (17, 19, 16, 20...) like standard 1541 DOS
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

					# Try preferred interleave first, then step +1 around the same track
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

				# 3. Write chained data sectors & mark allocated in BAM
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

		self.mount()
		return (True, f"SUCCESS: Copied '{clean_cbm}' ({blocks_needed} blocks) to D64.")

	def is_geos_formatted(self):
		return GEOSEngine.is_disk_formatted(self)

	def write_geos_file(self, filename, cvt_bytes, convert_disk=False):
		"""Writes a .CVT stream as a native GEOS GSEQ/VLIR file, optionally GEOS-formatting the disk first."""
		result = GEOSEngine.write_file(self, filename, cvt_bytes, convert_disk)
		self.mount()
		return result

class D64FileSystemHandler(BaseContainerHandler):
	"""Virtual 1541 DOS driver overlay."""
	def __init__(self, vfs_stream, archive_name):
		super().__init__(vfs_stream)
		self.archive_name = archive_name
		prof = ImageGeometryRegistry.PROFILES["D64"]
		self.start_track = prof["directory_track"]
		self.start_sector = prof["directory_sector"]

	def read_virtual_sector(self, track, sector):
		block_idx = ImageGeometryRegistry.translate_ts_to_block_index("D64", track, sector)
		raw_block_bytes = self.stream.read_block(block_idx)
		return bytearray(raw_block_bytes)

	def get_raw_block(self, track, sector):
		try:
			return self.read_virtual_sector(track, sector)
		except IndexError:
			return None

	def mount(self):
		pass

	def get_bam_state(self):
		"""Pure Data Engine: Computes the 1541 disk environment from the BAM bitmasks."""
		try:
			bam_sector_data = self.read_virtual_sector(self.start_track, self.start_sector)
		except IndexError:
			return None

		next_directory_track = int(bam_sector_data[0])
		next_directory_sector = int(bam_sector_data[1])
		raw_name = PETSCIIDecoder.decode_name(bam_sector_data[144:160])
		disk_name = raw_name.replace("_", " ")
		raw_id = PETSCIIDecoder.decode_name(bam_sector_data[162:167])
		disk_id = raw_id.replace("_", " ").strip()

		blocks_free_tally = 0
		matrix_bit_map = {}

		for track_idx in range(1, 36):
			matrix_bit_map[track_idx] = {}
			bam_offset = 4 + ((track_idx - 1) * 4)
			
			# FIXED: Read byte 0 of the track profile, which acts as the authentic 1541 sector count storage register
			if track_idx != 18:
				blocks_free_tally += int(bam_sector_data[bam_offset])
				
			total_sectors = ImageGeometryRegistry.get_sectors_in_track("D64", track_idx)
			mask_24 = bam_sector_data[bam_offset + 1] | (bam_sector_data[bam_offset + 2] << 8) | (bam_sector_data[bam_offset + 3] << 16)
			for s_idx in range(total_sectors):
				matrix_bit_map[track_idx][s_idx] = ((mask_24 & (1 << s_idx)) != 0)
		

		return {
			"disk_name": disk_name,
			"disk_id": disk_id,
			"blocks_free": blocks_free_tally,
			"next_track": next_directory_track,
			"next_sector": next_directory_sector,
			"bit_matrix": matrix_bit_map
		}


