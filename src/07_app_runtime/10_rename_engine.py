import os
import struct

class RenameEngine:
	"""Unified file, directory, partition, and disk label/ID rename engine for TUI & Pygame."""

	DISK_HEADER_FORMATS = ("D64", "G64", "D71", "D81", "DNP")

	@classmethod
	def can_rename_disk_header(cls, panel):
		if not panel or not panel.get("is_in_container"):
			return False
		if panel.get("read_only_container", False):
			return False
		h = panel.get("vfs_handler")
		if not h or getattr(h, "read_only", False):
			return False
		return getattr(h, "format_type", "") in cls.DISK_HEADER_FORMATS

	@staticmethod
	def _encode_petscii_16(text_str):
		return PetsciiName.to_bytes(str(text_str or "").strip())

	@staticmethod
	def _encode_petscii_2(id_str, fallback="2A"):
		return PetsciiName.to_bytes(str(id_str or "").strip() or fallback, 2)

	@staticmethod
	def _partition_slot(h, part_info):
		"""Returns where the entry of a CMD partition is in the partition table, or -1."""
		pt_base, max_secs, _, _ = CMDPartitionManager._get_table_geometry(h)
		target_lba = int(part_info.get("start_lba", -1))
		for slot in range(1, max_secs * 8): # Slot 0 is the SYSTEM partition
			off = pt_base + slot * 32
			if off + 32 <= len(h.payload) and h.payload[off + 2] != 0x00 and int.from_bytes(h.payload[off + 21 : off + 24], "big") == target_lba:
				return off
		return -1

	@classmethod
	def stored_name(cls, panel):
		"""Returns the exact bytes of the highlighted name on a Commodore disk, or None."""
		h, item = panel.get("vfs_handler"), panel["file_list"][panel.get("highlight_index", 0)]
		try:
			if getattr(h, "format_type", "") in ("D2M", "D4M", "DHD"):
				off = cls._partition_slot(h, h.partitions_registry[int(item.get("sector", -1))])
				return bytes(h.payload[off + 5 : off + 21]) if off >= 0 else None
			meta = item.get("vfs_meta") or {}
			d_t, d_off = int(meta.get("dir_track", 0)), int(meta.get("dir_offset", -1))
			if d_t and d_off >= 2:
				raw = bytes(h.read_virtual_sector(d_t, int(meta.get("dir_sector", 0))))[d_off + 3 : d_off + 19]
				return raw if len(raw) == 16 else None
		except Exception:
			pass
		return None

	@classmethod
	def stored_header(cls, h):
		"""Returns (disk name, ID) as text that keeps their exact bytes."""
		fmt = getattr(h, "format_type", "D64")
		try:
			if fmt == "D81":
				hdr, at = h.read_virtual_sector(int(getattr(h, "current_dir_track", 40)), 0), 4
			elif fmt == "DNP":
				inner = getattr(h, "dnp_h", h)
				hdr, at = h.read_virtual_sector(int(getattr(inner, "current_track", 1)), int(getattr(inner, "current_sector", 1))), 4
			else:
				hdr, at = h.read_virtual_sector(18, 0), 144
			label, disk_id = PetsciiName.from_bytes(hdr[at : at + 16]), PetsciiName.from_bytes(hdr[at + 18 : at + 20]).upper()
		except Exception:
			label, disk_id = "disk label", ""
		return label, disk_id or {"D81": "81", "DNP": "1H"}.get(fmt, "2A")

	@classmethod
	def rename_selected_item(cls, panel, new_name_raw):
		"""Renames the highlighted file, Host OS folder, DNP subdir, 1581 partition, or CMD partition."""
		files = panel.get("file_list", [])
		h_idx = panel.get("highlight_index", 0)
		if not files or h_idx >= len(files):
			return False, "ALERT: Nothing selected to rename."

		item = files[h_idx]
		old_name = item.get("name", "")
		if old_name == ".." or item.get("type_display") == "SYSTEM":
			return False, "ALERT: Cannot rename system or parent '..' entry."

		new_clean = str(new_name_raw or "").strip()
		if not new_clean:
			return False, "ERROR: New name cannot be empty."

		is_vfs = bool(panel.get("is_in_container") and panel.get("vfs_handler"))
		if not is_vfs:
			cur_dir = panel.get("current_path", os.getcwd())
			old_path = os.path.join(cur_dir, old_name)
			new_path = os.path.join(cur_dir, new_clean)
			if not os.path.exists(old_path):
				return False, f"ERROR: '{old_name}' not found."
			if os.path.exists(new_path):
				return False, f"ERROR: '{new_clean}' already exists."
			try:
				os.rename(old_path, new_path)
				FileCopyEngine._refresh_panel_view(panel)
				return True, f"SUCCESS: Renamed '{old_name}' -> '{new_clean}'."
			except Exception as err:
				return False, f"RENAME ERROR: {err}"

		h = panel["vfs_handler"]
		if getattr(h, "read_only", False) or panel.get("read_only_container", False):
			return False, "ERROR: Container is read-only."

		fmt = getattr(h, "format_type", "")
		if fmt == "CPM":
			result = h.rename_file(item.get("vfs_meta") or {}, new_clean)
			FileCopyEngine._refresh_panel_view(panel)
			return result
		pet16 = cls._encode_petscii_16(new_clean)
		disp_new = PetsciiName.plain(new_clean.upper()[:16])

		# --- CASE A: CMD Partition Table Entry (D2M / D4M / DHD) ---
		if fmt in ("D2M", "D4M", "DHD"):
			part_id = int(item.get("sector", -1))
			part_info = getattr(h, "partitions_registry", {}).get(part_id)
			if not part_info:
				return False, "ERROR: Invalid partition table entry."
			if part_info.get("type_flag") == 0xFF or part_info.get("name") == "SYSTEM":
				return False, "LOCKOUT: Cannot rename the SYSTEM partition."

			if isinstance(h.payload, bytes):
				h.payload = bytearray(h.payload)
			found_off = cls._partition_slot(h, part_info)
			if found_off == -1:
				return False, f"ERROR: Could not locate '{old_name}' in partition table."

			h.payload[found_off + 5 : found_off + 21] = pet16
			h.is_dirty = True
			if hasattr(h, "flush_dhd_to_disk"):
				h.flush_dhd_to_disk()
			if hasattr(h, "mount"):
				h.mount()
			FileCopyEngine._refresh_panel_view(panel)
			return True, f"SUCCESS: Renamed partition '{old_name}' -> '{disp_new}'."


		# --- CASE B: Standard Commodore / CMD Native Directory Slot ---
		meta = item.get("vfs_meta") or {}
		d_t = int(meta.get("dir_track", 0))
		d_s = int(meta.get("dir_sector", 0))
		d_off = int(meta.get("dir_offset", -1))
		if d_t == 0 or d_off < 2 or not hasattr(h, "read_virtual_sector"):
			return False, f"ALERT: Rename not supported for {fmt}."

		dir_buf = bytearray(h.read_virtual_sector(d_t, d_s))
		if len(dir_buf) < d_off + 19:
			return False, "ERROR: Directory sector read failed."

		dir_buf[d_off + 3 : d_off + 19] = pet16
		h.write_virtual_sector(d_t, d_s, bytes(dir_buf))

		# If 1581 CBM sub-partition (core_type == 5), also update its local Track header label at (sub_t, 0)
		ft_raw = int(dir_buf[d_off])
		if fmt == "D81" and (ft_raw & 0x07) == 5:
			sub_t = int(dir_buf[d_off + 1])
			if 1 <= sub_t <= 80:
				hdr_b = bytearray(h.read_virtual_sector(sub_t, 0))
				if len(hdr_b) >= 20:
					hdr_b[4:20] = pet16
					h.write_virtual_sector(sub_t, 0, bytes(hdr_b))

		if fmt == "DNP" and hasattr(h, "dnp_h"):
			SubdirCreatorEngine._flush_dnp_to_parent(h, h.dnp_h)
		FileCopyEngine._refresh_panel_view(panel)
		return True, f"SUCCESS: Renamed '{old_name}' -> '{disp_new}'."

	@staticmethod
	def _clear_id_mismatch_marks(handler):
		"""Clears error 29 (disk ID mismatch) from a .d64's error table and keeps all other errors.
		The marks were made against the old ID, and emulators would go on failing every marked sector."""
		start = {175531: 174848, 197376: 196608}.get(len(handler.payload))
		if start is not None:
			handler.payload[start:] = bytes(handler.payload[start:]).replace(b"\x0B", b"\x01")

	@classmethod
	def rename_disk_header(cls, panel, new_label, new_id):
		"""Updates the 16-char disk/partition label and 2-char ID on the active mounted CBM volume."""
		if not cls.can_rename_disk_header(panel):
			return False, "ERROR: Active disk/partition header cannot be modified."

		h = panel["vfs_handler"]
		fmt = getattr(h, "format_type", "")
		if DiskValidatorEngine.is_cut_short(h):
			return False, f"ERROR: This {fmt} image is cut short. Nothing was changed."
		pet_lbl = cls._encode_petscii_16(new_label)
		pet_id = cls._encode_petscii_2(new_id, "81" if fmt == "D81" else "2A")

		if fmt in ("D64", "G64", "D71"):
			hdr = bytearray(h.read_virtual_sector(18, 0))
			if len(hdr) < 165:
				return False, "ERROR: Track 18 Sector 0 unreadable."
			if fmt == "D64" and hdr[162:164] != pet_id:
				cls._clear_id_mismatch_marks(h)
			hdr[144:160] = pet_lbl
			hdr[162:164] = pet_id
			h.write_virtual_sector(18, 0, bytes(hdr))
		elif fmt == "D81":
			dir_t = int(getattr(h, "current_dir_track", 40))
			hdr = bytearray(h.read_virtual_sector(dir_t, 0))
			if len(hdr) < 25:
				return False, f"ERROR: Track {dir_t} Sector 0 unreadable."
			hdr[4:20] = pet_lbl
			hdr[22:24] = pet_id
			h.write_virtual_sector(dir_t, 0, bytes(hdr))
		elif fmt == "DNP":
			inner = getattr(h, "dnp_h", h)
			cur_t = int(getattr(inner, "current_track", 1))
			cur_s = int(getattr(inner, "current_sector", 1))
			hdr = bytearray(h.read_virtual_sector(cur_t, cur_s))
			if len(hdr) < 25:
				return False, f"ERROR: Track {cur_t} Sector {cur_s} unreadable."
			hdr[4:20] = pet_lbl
			hdr[22:24] = pet_id
			h.write_virtual_sector(cur_t, cur_s, bytes(hdr))
			if hasattr(h, "dnp_h"):
				SubdirCreatorEngine._flush_dnp_to_parent(h, h.dnp_h)

		if hasattr(h, "mount"):
			h.mount()
		FileCopyEngine._refresh_panel_view(panel)
		panel["disk_label_msg"] = getattr(h, "disk_label_msg", panel.get("disk_label_msg", ""))
		return True, f"SUCCESS: Updated {fmt} header to '{PetsciiName.plain(str(new_label).strip().upper()[:16])}' (ID: {PetsciiName.plain(str(new_id).strip().upper()[:2])})."
