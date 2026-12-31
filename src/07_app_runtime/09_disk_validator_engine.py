import struct

class DiskValidatorEngine:
	"""Hardware-accurate, GEOS/REL/VLIR/Subdir-safe CBM disk & partition validator."""

	SUPPORTED_FORMATS = ("D64", "G64", "D71", "D81", "DNP")

	@classmethod
	def can_validate_panel(cls, panel):
		if not panel or not panel.get("is_in_container"):
			return False
		if panel.get("read_only_container", False):
			return False
		h = panel.get("vfs_handler")
		if not h or getattr(h, "read_only", False):
			return False
		return getattr(h, "format_type", "") in cls.SUPPORTED_FORMATS

	@staticmethod
	def is_cut_short(handler):
		"""True if a disk image ends before its last regular sector."""
		return len(handler.payload) < {"D64": 174848, "D71": 349696, "D81": 819200}.get(getattr(handler, "format_type", ""), 0)

	@staticmethod
	def _walk_chain(handler, start_t, start_s, max_t, fmt, allocated_set):
		"""Walks a standard CBM (next_t, next_s) sector chain and adds every valid sector to allocated_set."""
		cur_t, cur_s = int(start_t), int(start_s)
		visited = set()
		while cur_t > 0 and (cur_t, cur_s) not in visited:
			if cur_t > max_t:
				break
			sec_lim = ImageGeometryRegistry.get_sectors_in_track(fmt, cur_t)
			if cur_s < 0 or cur_s >= sec_lim:
				break
			visited.add((cur_t, cur_s))
			allocated_set.add((cur_t, cur_s))
			sec_b = handler.read_virtual_sector(cur_t, cur_s)
			if not sec_b or len(sec_b) < 2:
				break
			nt, ns = int(sec_b[0]), int(sec_b[1])
			if nt == 0:
				break
			cur_t, cur_s = nt, ns
		return len(visited)

	@classmethod
	def _walk_file_and_aux_chains(cls, handler, slot_bytes, max_t, fmt, allocated_set):
		"""Walks primary file chain + REL side-sector chains + GEOS info/VLIR chains without deleting them."""
		if len(slot_bytes) < 30:
			return 0
		ft_raw = int(slot_bytes[0])
		core_type = ft_raw & 0x07
		start_t, start_s = int(slot_bytes[1]), int(slot_bytes[2])
		ss_t, ss_s = int(slot_bytes[19]), int(slot_bytes[20])
		# On REL files slot[21] is the record length, so only other types can be GEOS
		geos_struct = int(slot_bytes[21]) if core_type != 4 else 0
		geos_file_type = int(slot_bytes[22]) if core_type != 4 else 0
		if core_type in (1, 2) and not GEOSEngine.file_label(handler, slot_bytes):
			# Some programs leave stray bytes in the entries of plain files. Following these would block free sectors
			geos_struct = geos_file_type = 0

		blocks = 0
		# REL file (core_type == 4): walk side-sector chain at slot[19:21]
		if core_type == 4 and ss_t > 0:
			blocks += cls._walk_chain(handler, ss_t, ss_s, max_t, fmt, allocated_set)

		# GEOS info block at slot[19:21]
		if (geos_file_type != 0 or geos_struct != 0) and ss_t > 0:
			blocks += cls._walk_chain(handler, ss_t, ss_s, max_t, fmt, allocated_set)

		# GEOS VLIR structure (geos_struct == 1): start_t/start_s is VLIR index sector of 127 (t, s) record pairs
		if geos_struct == 1 and start_t > 0:
			vlir_idx = handler.read_virtual_sector(start_t, start_s)
			if vlir_idx and len(vlir_idx) >= 256:
				for off in range(2, 256, 2):
					rt, rs = int(vlir_idx[off]), int(vlir_idx[off + 1])
					if rt > 0 and rt != 0xFF:
						blocks += cls._walk_chain(handler, rt, rs, max_t, fmt, allocated_set)

		if start_t > 0:
			blocks += cls._walk_chain(handler, start_t, start_s, max_t, fmt, allocated_set)
		return blocks

	@classmethod
	def _walk_dnp_dir_recursive(cls, handler, dir_t, dir_s, max_t, allocated_set, visited_dirs, stats):
		"""Recursively walks DNP/Native directory sectors, scratches splat files, and protects all subdir trees."""
		cur_t, cur_s = int(dir_t), int(dir_s)
		while cur_t > 0 and (cur_t, cur_s) not in visited_dirs:
			if cur_t > max_t or cur_s < 0 or cur_s >= 256:
				break
			visited_dirs.add((cur_t, cur_s))
			allocated_set.add((cur_t, cur_s))
			sec_buf = bytearray(handler.read_virtual_sector(cur_t, cur_s))
			if len(sec_buf) < 256:
				break
			modified_dir = False
			for off in range(2, 256, 32):
				slot = sec_buf[off : off + 32]
				ft_raw = int(slot[0])
				if ft_raw == 0x00:
					continue
				# Scratch unclosed "splat" files (!(ft_raw & 0x80))
				if not (ft_raw & 0x80):
					sec_buf[off] = 0x00
					modified_dir = True
					stats["splats"] += 1
					continue
				core_type = ft_raw & 0x07
				sub_t, sub_s = int(slot[1]), int(slot[2])
				if core_type == 6 and sub_t > 0:
					# CMD Native Subdirectory: sub_t/sub_s is subdir header sector -> bytes[0:2] point to first dir sector
					allocated_set.add((sub_t, sub_s))
					sub_hdr = handler.read_virtual_sector(sub_t, sub_s)
					if sub_hdr and len(sub_hdr) >= 2 and sub_hdr[0] > 0:
						cls._walk_dnp_dir_recursive(handler, sub_hdr[0], sub_hdr[1], max_t, allocated_set, visited_dirs, stats)
					stats["files"] += 1
				else:
					cls._walk_file_and_aux_chains(handler, slot, max_t, "DNP", allocated_set)
					stats["files"] += 1
			if modified_dir:
				handler.write_virtual_sector(cur_t, cur_s, bytes(sec_buf))
			nt, ns = int(sec_buf[0]), int(sec_buf[1])
			if nt == 0:
				break
			cur_t, cur_s = nt, ns

	@staticmethod
	def _repair_dnp_bam_header(handler, max_t):
		"""Restores the BAM header and the unused track bits that HD-DOS expects. Native partitions made by
		older versions of this program lack them, and HD-DOS answers those with 74, DRIVE NOT READY."""
		for sec_no in range(2, 34):
			old = bytes(handler.read_virtual_sector(1, sec_no))
			new = bytearray(old)
			if sec_no == 2:
				new[0:4] = b"\x00\x00\x48\xB7"
				new[8] = max_t
			for idx in range(8):
				if (sec_no - 2) * 8 + idx > max_t:
					new[idx * 32 : idx * 32 + 32] = b"\xFF" * 32
			if bytes(new) != old:
				handler.write_virtual_sector(1, sec_no, bytes(new))

	@classmethod
	def _find_unreadable_link(cls, handler, max_t, fmt):
		"""Follows the directory and all files without changing anything. Returns a warning if a sector on the way is
		unreadable: the rest of that chain would be marked as free."""
		FileCopyEngine.take_read_problems(handler)
		if not hasattr(handler, "take_read_problems"):
			return ""
		handler.read_virtual_sector(18, 0)
		seen, place = set(), (18, 1)
		while place[0] and place not in seen and place[0] <= max_t and place[1] < ImageGeometryRegistry.get_sectors_in_track(fmt, place[0]):
			seen.add(place)
			sector = bytes(handler.read_virtual_sector(*place))
			for offset in range(2, 256, 32):
				if sector[offset] & 0x80:
					cls._walk_file_and_aux_chains(handler, sector[offset : offset + 32], max_t, fmt, set())
			place = (sector[0], sector[1])
		return FileCopyEngine.take_read_problems(handler)

	@classmethod
	def validate_disk(cls, panel):
		"""Validates active mounted CBM disk/partition, removes splat files, and rebuilds accurate BAM."""
		if not cls.can_validate_panel(panel):
			return False, "ERROR: Active panel cannot be validated (Read-Only or unsupported)."

		h = panel["vfs_handler"]
		fmt = getattr(h, "format_type", "")
		stats = {"splats": 0, "files": 0}
		allocated = set()
		if cls.is_cut_short(h):
			return False, f"ERROR: This {fmt} image is cut short. Nothing was changed."

		# --- CASE A: CMD NATIVE PARTITION (DNP / NAT) ---
		if fmt == "DNP":
			bam_mgr = BAMManager(h)
			max_t = bam_mgr.params["max_tracks"]
			# Boot, header and BAM. The rest of S0-S63 stays free for directory growth, as HD-DOS does
			for s in range(34):
				allocated.add((1, s))
			hdr = h.read_virtual_sector(1, 1)
			if hdr and len(hdr) >= 0xAD and hdr[0xAB] > 0 and hdr[0xAB] <= max_t:
				cls._walk_chain(h, hdr[0xAB], hdr[0xAC], max_t, "DNP", allocated)

			cls._walk_dnp_dir_recursive(h, 1, 34, max_t, allocated, set(), stats)

			for t in range(1, max_t + 1):
				for s in range(256):
					if (t, s) in allocated:
						bam_mgr.allocate_sector(t, s)
					else:
						bam_mgr.free_sector(t, s)
			bam_mgr.flush_bam_changes_to_media()
			cls._repair_dnp_bam_header(h, max_t)

		# --- CASE B: HIGH-DENSITY 1581 (D81 ROOT OR NESTED CBM SUB-PARTITION) ---
		elif fmt == "D81":
			dir_t = int(getattr(h, "current_dir_track", 40))
			# A partition's extent comes from its directory entry. Its own BAM cannot tell a full track
			# from one that lies outside the partition.
			own_scope = None
			if dir_t != 40:
				own_scope = h.find_partition_scope(dir_t)
				if not own_scope:
					return False, "ERROR: Partition entry not found in its parent directory. Nothing was changed."
			bam_mgr = BAMManager(h, bam_track=dir_t)

			for s in range(3):
				allocated.add((dir_t, s))
			if GEOSEngine.is_disk_formatted(h):
				hdr = h.read_virtual_sector(dir_t, 0)
				cls._walk_chain(h, hdr[0xAB], hdr[0xAC], 80, "D81", allocated)

			cur_t, cur_s = dir_t, 3
			visited_dirs = set()
			while cur_t > 0 and (cur_t, cur_s) not in visited_dirs:
				if cur_t > 80 or cur_s < 0 or cur_s >= 40:
					break
				visited_dirs.add((cur_t, cur_s))
				allocated.add((cur_t, cur_s))
				sec_buf = bytearray(h.read_virtual_sector(cur_t, cur_s))
				if len(sec_buf) < 256:
					break
				mod_dir = False
				for off in range(2, 256, 32):
					slot = sec_buf[off : off + 32]
					ft_raw = int(slot[0])
					if ft_raw == 0x00:
						continue
					if not (ft_raw & 0x80):
						sec_buf[off] = 0x00
						mod_dir = True
						stats["splats"] += 1
						continue
					core_type = ft_raw & 0x07
					sub_t = int(slot[1])
					if core_type == 5 and sub_t > 0:
						allocated.update(h.get_partition_sectors(slot))
						stats["files"] += 1
					else:
						cls._walk_file_and_aux_chains(h, slot, 80, "D81", allocated)
						stats["files"] += 1
				if mod_dir:
					h.write_virtual_sector(cur_t, cur_s, bytes(sec_buf))
				nt, ns = int(sec_buf[0]), int(sec_buf[1])
				if nt == 0:
					break
				cur_t, cur_s = nt, ns

			for t in range(1, 81):
				for s in range(40):
					# Unused directory track sectors stay free, so the directory can still grow
					if (t, s) in allocated or (own_scope is not None and (t, s) not in own_scope):
						bam_mgr.allocate_sector(t, s)
					else:
						bam_mgr.free_sector(t, s)
			bam_mgr.flush_bam_changes_to_media()

		# --- CASE C: 1541 / 1571 (D64, G64, D71) ---
		else:
			bam_mgr = BAMManager(h)
			max_t = bam_mgr.params["max_tracks"]
			problem = cls._find_unreadable_link(h, max_t, fmt)
			if problem:
				return False, f"ERROR: Nothing was changed, because files could get lost. {problem}"
			allocated.add((18, 0))
			if fmt == "D71":
				allocated.update((53, s) for s in range(19)) # A 1571 keeps this whole track for its second BAM

			hdr = h.read_virtual_sector(18, 0)
			if hdr and len(hdr) >= 0xAD and hdr[0xAB] > 0 and hdr[0xAB] <= max_t:
				cls._walk_chain(h, hdr[0xAB], hdr[0xAC], max_t, fmt, allocated)

			cur_t, cur_s = 18, 1
			visited_dirs = set()
			while cur_t > 0 and (cur_t, cur_s) not in visited_dirs:
				sec_lim = ImageGeometryRegistry.get_sectors_in_track(fmt, cur_t)
				if cur_t > max_t or cur_s < 0 or cur_s >= sec_lim:
					break
				visited_dirs.add((cur_t, cur_s))
				allocated.add((cur_t, cur_s))
				sec_buf = bytearray(h.read_virtual_sector(cur_t, cur_s))
				if len(sec_buf) < 256:
					break
				mod_dir = False
				for off in range(2, 256, 32):
					slot = sec_buf[off : off + 32]
					ft_raw = int(slot[0])
					if ft_raw == 0x00:
						continue
					if not (ft_raw & 0x80):
						sec_buf[off] = 0x00
						mod_dir = True
						stats["splats"] += 1
						continue
					cls._walk_file_and_aux_chains(h, slot, max_t, fmt, allocated)
					stats["files"] += 1
				if mod_dir:
					h.write_virtual_sector(cur_t, cur_s, bytes(sec_buf))
				nt, ns = int(sec_buf[0]), int(sec_buf[1])
				if nt == 0:
					break
				cur_t, cur_s = nt, ns

			for t in range(1, max_t + 1):
				sec_lim = ImageGeometryRegistry.get_sectors_in_track(fmt, t)
				for s in range(sec_lim):
					if (t, s) in allocated:
						bam_mgr.allocate_sector(t, s)
					else:
						bam_mgr.free_sector(t, s)
			bam_mgr.flush_bam_changes_to_media()
		if fmt == "DNP" and hasattr(h, "dnp_h"):
			SubdirCreatorEngine._flush_dnp_to_parent(h, h.dnp_h)
		if hasattr(h, "mount"):
			h.mount()
		res_fl = h.list_directory()
		if isinstance(res_fl, list):
			h.file_list = res_fl
		new_free = bam_mgr.count_free_blocks(use_historical=False)
		h.free_sectors_count = new_free
		panel["file_list"] = getattr(h, "file_list", [])
		panel["free_sectors_count"] = new_free
		panel["disk_label_msg"] = getattr(h, "disk_label_msg", "")
		return True, f"SUCCESS: Validated {fmt} ({stats['files']} entries, {stats['splats']} splat scratched)."


