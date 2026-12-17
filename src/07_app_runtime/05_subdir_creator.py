import os

class SubdirCreatorEngine:
	"""Context-aware subdirectory creation for Host OS, CMD Native (DNP), and 1581 (D81)."""

	@staticmethod
	def get_panel_mkdir_mode(panel):
		"""Returns 'HOST', 'DNP', 'D81', or None if read-only / unsupported."""
		if not panel:
			return None
		if not panel.get("is_in_container"):
			c_path = panel.get("current_path", "")
			if c_path and os.path.isdir(c_path) and os.access(c_path, os.W_OK):
				return "HOST"
			return None
		if panel.get("read_only_container", False):
			return None
		h = panel.get("vfs_handler")
		if not h or getattr(h, "read_only", False):
			return None
		fmt = getattr(h, "format_type", "")
		if fmt in ("DNP", "D81"):
			return fmt
		return None

	@staticmethod
	def create_host_subdir(panel, folder_name):
		clean = str(folder_name or "").strip()
		if not clean or clean in (".", ".."):
			return False, "ERROR: Enter a valid folder name."
		if any(ch in clean for ch in '\\/:*?"<>|'):
			return False, "ERROR: Name cannot contain \\ / : * ? \" < > |"
		base_dir = panel.get("current_path", "")
		if not base_dir or not os.path.isdir(base_dir):
			return False, "ERROR: Destination directory is unavailable."
		target_path = os.path.join(base_dir, clean)
		if os.path.exists(target_path):
			return False, f"ERROR: '{clean}' already exists."
		try:
			os.makedirs(target_path, exist_ok=False)
			return True, f"SUCCESS: Created folder '{clean}'."
		except Exception as err:
			return False, f"ERROR: {str(err)}"

	@staticmethod
	def _dnp_alloc_next_free(handler, dnp_core, exclude_set):
		"""Finds the next free (track, sector) using exact CMD Native BAM offsets ($20 on T1 S2 for Tracks 1-7)."""
		max_tracks = max(1, len(dnp_core.stream.buffer) // 65536) if hasattr(dnp_core, "stream") else 1
		for trk in range(1, max_tracks + 1):
			if trk <= 7:
				dnp_sec = 2
				trk_off = 0x20 + ((trk - 1) * 32)
			else:
				dnp_sec = 3 + ((trk - 8) // 8)
				trk_off = ((trk - 8) % 8) * 32
			bam_buf = bytearray(dnp_core.read_virtual_sector(1, dnp_sec))
			for sec in range(256):
				if trk == 1 and sec < 64:
					continue
				if (trk, sec) in exclude_set:
					continue
				byte_idx = sec // 8
				bit_idx = 7 - (sec % 8)
				if bam_buf[trk_off + byte_idx] & (1 << bit_idx):
					bam_buf[trk_off + byte_idx] &= ~(1 << bit_idx)
					dnp_core.write_virtual_sector(1, dnp_sec, bytes(bam_buf))
					if handler is not dnp_core and hasattr(handler, "write_virtual_sector"):
						handler.write_virtual_sector(1, dnp_sec, bytes(bam_buf))
					exclude_set.add((trk, sec))
					return (trk, sec)
		return None

	@staticmethod
	def _flush_dnp_to_parent(handler, dnp_core):
		"""Persists modified DNP stream bytes back into a parent .dhd/.d2m/.d4m or standalone .dnp file."""
		buf = dnp_core.stream.buffer if hasattr(dnp_core, "stream") else getattr(handler, "payload", None)
		if buf is None:
			return
		if handler is not dnp_core and hasattr(handler, "payload"):
			handler.payload = bytearray(buf)
		parent_dhd = getattr(handler, "parent_dhd_handler", None) or getattr(dnp_core, "parent_dhd_handler", None)
		part_id = getattr(handler, "parent_partition_id", None)
		if part_id is None:
			part_id = getattr(dnp_core, "parent_partition_id", None)
		if parent_dhd and part_id is not None:
			part_info = getattr(parent_dhd, "partitions_registry", {}).get(part_id)
			if part_info:
				b_start = part_info["byte_start"]
				b_len = part_info["byte_length"]
				if isinstance(parent_dhd.payload, bytes):
					parent_dhd.payload = bytearray(parent_dhd.payload)
				if len(parent_dhd.payload) < b_start + b_len:
					parent_dhd.payload.extend(b"\x00" * ((b_start + b_len) - len(parent_dhd.payload)))
				parent_dhd.payload[b_start : b_start + b_len] = buf[:b_len]
				parent_dhd.is_dirty = True
				if hasattr(parent_dhd, "flush_dhd_to_disk"):
					parent_dhd.flush_dhd_to_disk()
				return
		if hasattr(handler, "cascade_save_to_parent") and getattr(handler, "parent_vfs_handler", None):
			handler.cascade_save_to_parent()
			return
		arch_path = getattr(handler, "archive_name", "") or getattr(dnp_core, "archive_name", "")
		if arch_path and os.path.isfile(os.path.abspath(arch_path)):
			with open(os.path.abspath(arch_path), "wb") as f_out:
				f_out.write(bytes(buf))

	@staticmethod
	def create_dnp_subdir(handler, dir_name):
		"""Creates a CMD Native (DNP) subdirectory matching VICE/CMD-HD 3-step structure."""
		if not handler or getattr(handler, "read_only", False):
			return False, "ERROR: Target DNP partition is read-only."

		raw_clean = str(dir_name or "").strip().upper()[:16]
		if not raw_clean:
			return False, "ERROR: Subdirectory name cannot be empty."
		if any(ch in raw_clean for ch in '/*?,"='):
			return False, "ERROR: Invalid CBM character in directory name."

		dnp_core = handler.dnp_h if hasattr(handler, "dnp_h") else handler
		hdr_t = getattr(dnp_core, "current_track", 1)
		hdr_s = getattr(dnp_core, "current_sector", 1)

		existing = dnp_core.list_directory_entries(hdr_t, hdr_s)
		for entry in existing:
			if str(entry.get("name", "")).strip().upper() == raw_clean:
				return False, f"ERROR: '{raw_clean}' already exists in this directory."

		bam_info = dnp_core.get_dnp_bam_matrix()
		if not bam_info or bam_info.get("blocks_free", 0) < 3:
			return False, "ERROR: Partition full (need at least 3 free blocks)."

		if hasattr(handler, "_defer_disk_flush"):
			handler._defer_disk_flush = True

		claimed = set()
		target_dir_t, target_dir_s, target_dir_off = 0, 0, -1
		lt, ls = hdr_t, hdr_s
		visited_dir = set()
		last_dir_t, last_dir_s = hdr_t, hdr_s

		while lt != 0 and (lt, ls) not in visited_dir:
			visited_dir.add((lt, ls))
			last_dir_t, last_dir_s = lt, ls
			sec_data = dnp_core.read_virtual_sector(lt, ls)
			if not sec_data or len(sec_data) < 256:
				break
			if not (lt == hdr_t and ls == hdr_s):
				for off in range(2, 256, 32):
					if sec_data[off] == 0x00:
						target_dir_t, target_dir_s, target_dir_off = lt, ls, off
						break
				if target_dir_off != -1:
					break
			nt, ns = int(sec_data[0]), int(sec_data[1])
			if nt == 0 or (nt == 0x00 and ns == 0xFF):
				break
			lt, ls = nt, ns

		if target_dir_off == -1:
			new_ts = SubdirCreatorEngine._dnp_alloc_next_free(handler, dnp_core, claimed)
			if not new_ts:
				if hasattr(handler, "_defer_disk_flush"):
					handler._defer_disk_flush = False
				return False, "ERROR: No free directory sectors available."
			new_dt, new_ds = new_ts
			prev_buf = bytearray(dnp_core.read_virtual_sector(last_dir_t, last_dir_s))
			prev_buf[0] = new_dt
			prev_buf[1] = new_ds
			dnp_core.write_virtual_sector(last_dir_t, last_dir_s, bytes(prev_buf))

			new_dir_buf = bytearray(256)
			new_dir_buf[0] = 0x00
			new_dir_buf[1] = 0xFF
			dnp_core.write_virtual_sector(new_dt, new_ds, bytes(new_dir_buf))
			target_dir_t, target_dir_s, target_dir_off = new_dt, new_ds, 2

		hdr_ts = SubdirCreatorEngine._dnp_alloc_next_free(handler, dnp_core, claimed)
		if not hdr_ts:
			if hasattr(handler, "_defer_disk_flush"):
				handler._defer_disk_flush = False
			return False, "ERROR: Partition full (no free header sector)."
		sub_hdr_t, sub_hdr_s = hdr_ts

		dir_ts = SubdirCreatorEngine._dnp_alloc_next_free(handler, dnp_core, claimed)
		if not dir_ts:
			if hasattr(handler, "_defer_disk_flush"):
				handler._defer_disk_flush = False
			return False, "ERROR: Partition full (no free directory sector)."
		sub_dir_t, sub_dir_s = dir_ts

		root_hdr = dnp_core.read_virtual_sector(1, 1)
		disk_id = root_hdr[22:24] if root_hdr and len(root_hdr) >= 24 else b"1H"
		pet_name = ImageCreatorEngine._petscii_pad(raw_clean, 16, 0xA0)

		hdr_buf = bytearray(256)
		hdr_buf[0] = sub_dir_t
		hdr_buf[1] = sub_dir_s
		hdr_buf[2] = 0x48  # 'H'
		hdr_buf[4:20] = pet_name
		hdr_buf[20:22] = b"\xA0\xA0"
		hdr_buf[22:24] = disk_id
		hdr_buf[24:29] = b"\xA01H\xA0\xA0"
		hdr_buf[32] = sub_hdr_t
		hdr_buf[33] = sub_hdr_s
		hdr_buf[34] = hdr_t
		hdr_buf[35] = hdr_s
		hdr_buf[36] = target_dir_t
		hdr_buf[37] = target_dir_s
		hdr_buf[38] = target_dir_off
		dnp_core.write_virtual_sector(sub_hdr_t, sub_hdr_s, bytes(hdr_buf))

		dir_init = bytearray(256)
		dir_init[0] = 0x00
		dir_init[1] = 0xFF
		dnp_core.write_virtual_sector(sub_dir_t, sub_dir_s, bytes(dir_init))

		if hasattr(handler, "_defer_disk_flush"):
			handler._defer_disk_flush = False

		p_dir_buf = bytearray(dnp_core.read_virtual_sector(target_dir_t, target_dir_s))
		p_dir_buf[target_dir_off] = 0x86
		p_dir_buf[target_dir_off + 1] = sub_hdr_t
		p_dir_buf[target_dir_off + 2] = sub_hdr_s
		p_dir_buf[target_dir_off + 3 : target_dir_off + 19] = pet_name
		p_dir_buf[target_dir_off + 19 : target_dir_off + 28] = b"\x00" * 9
		p_dir_buf[target_dir_off + 28] = 2
		p_dir_buf[target_dir_off + 29] = 0
		dnp_core.write_virtual_sector(target_dir_t, target_dir_s, bytes(p_dir_buf))

		SubdirCreatorEngine._flush_dnp_to_parent(handler, dnp_core)

		if hasattr(handler, "list_directory"):
			handler.list_directory()
		else:
			handler.file_list = TUIController.mine_dnp_entries(dnp_core, hdr_t, hdr_s)
			updated_bam = dnp_core.get_dnp_bam_matrix()
			if updated_bam and "blocks_free" in updated_bam:
				handler.free_sectors_count = updated_bam["blocks_free"]
		return True, f"SUCCESS: Created Native subdirectory '{raw_clean}'."
