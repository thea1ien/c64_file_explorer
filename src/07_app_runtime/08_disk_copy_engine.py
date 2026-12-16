import os

class DiskCopyEngine:
	"""Full-disk image copier between mounted D64 and G64 containers (with G64->D64 error logging & 40-track expansion)."""

	@staticmethod
	def get_disk_copy_menu_state(app_state, side_key):
		"""Returns (show_item:bool, enabled:bool, label:str, warn_g64_to_d64:bool)."""
		if not app_state:
			return False, False, "", False
		src_side = "left" if side_key == "left" else "right"
		dst_side = "right" if side_key == "left" else "left"
		src_panel = app_state.get(src_side, {})
		dst_panel = app_state.get(dst_side, {})

		if not src_panel.get("is_in_container") or not dst_panel.get("is_in_container"):
			return False, False, "", False

		src_h = src_panel.get("vfs_handler")
		dst_h = dst_panel.get("vfs_handler")
		src_fmt = getattr(src_h, "format_type", "") if src_h else ""
		dst_fmt = getattr(dst_h, "format_type", "") if dst_h else ""

		if src_fmt not in ("D64", "G64") or dst_fmt not in ("D64", "G64"):
			return False, False, "", False

		src_label = "Left Panel" if src_side == "left" else "Right Panel"
		dst_label = "Right Panel" if dst_side == "right" else "Left Panel"
		dst_short = "Right" if dst_side == "right" else "Left"

		dst_ro = bool(dst_panel.get("read_only_container", False)) or bool(getattr(dst_h, "read_only", False))
		if dst_ro:
			return True, False, f" Disk copy to {dst_short} unavail - Read only ", False

		warn = (src_fmt == "G64" and dst_fmt == "D64")
		return True, True, f" Disk image copy from {src_label} to {dst_label} ", warn

	@staticmethod
	def _gcr_decode_5_to_4(b0, b1, b2, b3, b4):
		"""Decodes 5 GCR bytes (40 bits) into 4 raw bytes; returns (bytes4, valid_bool)."""
		inv_gcr = {
			0x0A: 0x0, 0x0B: 0x1, 0x12: 0x2, 0x13: 0x3,
			0x0E: 0x4, 0x0F: 0x5, 0x16: 0x6, 0x17: 0x7,
			0x09: 0x8, 0x19: 0x9, 0x1A: 0xA, 0x1B: 0xB,
			0x0D: 0xC, 0x1D: 0xD, 0x1E: 0xE, 0x15: 0xF,
		}
		bits40 = (b0 << 32) | (b1 << 24) | (b2 << 16) | (b3 << 8) | b4
		nibs = []
		ok = True
		for shift in (35, 30, 25, 20, 15, 10, 5, 0):
			code5 = (bits40 >> shift) & 0x1F
			if code5 not in inv_gcr:
				ok = False
				nibs.append(0)
			else:
				nibs.append(inv_gcr[code5])
		out = bytes([
			(nibs[0] << 4) | nibs[1],
			(nibs[2] << 4) | nibs[3],
			(nibs[4] << 4) | nibs[5],
			(nibs[6] << 4) | nibs[7],
		])
		return out, ok

	@classmethod
	def _decode_gcr_slice(cls, gcr_bytes):
		out = bytearray()
		valid = True
		for i in range(0, len(gcr_bytes) - 4, 5):
			chunk4, ok = cls._gcr_decode_5_to_4(
				gcr_bytes[i], gcr_bytes[i + 1], gcr_bytes[i + 2], gcr_bytes[i + 3], gcr_bytes[i + 4]
			)
			if not ok:
				valid = False
			out.extend(chunk4)
		return bytes(out), valid

	@classmethod
	def _extract_g64_sector_with_error(cls, g64_handler, track, sector):
		"""Extracts (256_byte_payload, d64_error_code) from a G64 track stream (Maverick best-effort mode)."""
		raw = bytes(getattr(g64_handler, "payload", b""))
		if len(raw) < 0x0C + 84 * 4:
			return b"\x00" * 256, 0x02

		ht_idx = (int(track) - 1) * 2
		off_pos = 0x0C + (ht_idx * 4)
		if off_pos + 4 > len(raw):
			return b"\x00" * 256, 0x02

		trk_off = int.from_bytes(raw[off_pos : off_pos + 4], "little")
		if trk_off == 0 or trk_off + 2 > len(raw):
			return b"\x00" * 256, 0x02

		trk_len = int.from_bytes(raw[trk_off : trk_off + 2], "little")
		trk_data = raw[trk_off + 2 : trk_off + 2 + trk_len]
		if len(trk_data) < 20 or b"\xFF\xFF" not in trk_data:
			return b"\x00" * 256, 0x02

		master_id1, master_id2 = None, None
		if hasattr(g64_handler, "read_virtual_sector"):
			try:
				t18 = g64_handler.read_virtual_sector(18, 0)
				if t18 and len(t18) >= 0xA4 and (t18[0xA2] != 0 or t18[0xA3] != 0):
					master_id1, master_id2 = int(t18[0xA2]), int(t18[0xA3])
			except Exception:
				pass

		pos = 0
		n_len = len(trk_data)
		found_hdr_err = None

		while pos < n_len - 12:
			if trk_data[pos] == 0xFF and trk_data[pos + 1] == 0xFF:
				while pos < n_len and trk_data[pos] == 0xFF:
					pos += 1
				if pos + 10 > n_len:
					break
				hdr8, hdr_gcr_ok = cls._decode_gcr_slice(trk_data[pos : pos + 10])
				if len(hdr8) >= 6:
					h_desc, h_chk, h_sec, h_trk, h_id2, h_id1 = hdr8[0], hdr8[1], hdr8[2], hdr8[3], hdr8[4], hdr8[5]
					if h_sec == sector and h_trk == track:
						err_code = 0x01
						if h_desc != 0x08 or not hdr_gcr_ok:
							err_code = 0x03
						elif (h_chk ^ h_sec ^ h_trk ^ h_id2 ^ h_id1) != 0:
							err_code = 0x09
						elif master_id1 is not None and (h_id1 != master_id1 or h_id2 != master_id2):
							err_code = 0x0B

						d_pos = pos + 10
						while d_pos < n_len - 1 and not (trk_data[d_pos] == 0xFF and trk_data[d_pos + 1] == 0xFF):
							d_pos += 1
						while d_pos < n_len and trk_data[d_pos] == 0xFF:
							d_pos += 1
						if d_pos + 325 <= n_len:
							dat260, dat_gcr_ok = cls._decode_gcr_slice(trk_data[d_pos : d_pos + 325])
							if len(dat260) >= 258:
								payload256 = dat260[1:257]
								d_desc = dat260[0]
								d_chk = dat260[257]
								calc_chk = 0
								for bv in payload256:
									calc_chk ^= bv
								if err_code == 0x01:
									if d_desc != 0x07 or not dat_gcr_ok:
										err_code = 0x04
									elif d_chk != calc_chk:
										err_code = 0x05
								return payload256, err_code
						found_hdr_err = err_code if err_code != 0x01 else 0x04
			pos += 1

		if hasattr(g64_handler, "read_virtual_sector"):
			try:
				sec_b = g64_handler.read_virtual_sector(track, sector)
				if sec_b and len(sec_b) >= 256:
					return bytes(sec_b[:256]), (found_hdr_err or 0x01)
			except Exception:
				pass
		return b"\x00" * 256, (found_hdr_err or 0x02)
	@staticmethod
	def _flush_target_container(dst_handler, dst_panel=None):
		"""Persists modified target D64/G64 payload back to Host OS file, CMD partition, or parent archive."""
		dst_handler.is_dirty = True
		if hasattr(dst_handler, "parent_dhd_handler") and dst_handler.parent_dhd_handler:
			p_dhd = dst_handler.parent_dhd_handler
			p_id = getattr(dst_handler, "parent_partition_id", None)
			p_info = getattr(p_dhd, "partitions_registry", {}).get(p_id)
			if p_info:
				bs, bl = p_info["byte_start"], p_info["byte_length"]
				if isinstance(p_dhd.payload, bytes):
					p_dhd.payload = bytearray(p_dhd.payload)
				write_n = min(len(dst_handler.payload), bl)
				p_dhd.payload[bs : bs + write_n] = dst_handler.payload[:write_n]
				p_dhd.is_dirty = True
				if hasattr(p_dhd, "flush_dhd_to_disk"):
					p_dhd.flush_dhd_to_disk()
				return True
		if getattr(dst_handler, "parent_vfs_handler", None) and hasattr(dst_handler, "cascade_save_to_parent"):
			return dst_handler.cascade_save_to_parent()

		arch_path = getattr(dst_handler, "archive_name", "")
		candidates = []
		if arch_path:
			candidates.append(arch_path)
			if dst_panel and dst_panel.get("backed_host_path"):
				candidates.append(os.path.join(dst_panel["backed_host_path"], os.path.basename(arch_path)))
		for cand in candidates:
			full_p = os.path.abspath(cand)
			if os.path.isfile(full_p):
				with open(full_p, "wb") as f_out:
					f_out.write(bytes(dst_handler.payload))
				return True
		return False

	@classmethod
	def _commit_and_reload_target(cls, dst_h, dst_panel, new_bytes):
		"""Flushes new_bytes to disk/parent and re-instantiates a fresh VFS handler so all caches reset."""
		mut_buf = bytearray(new_bytes)
		dst_h.payload = mut_buf
		cls._flush_target_container(dst_h, dst_panel)

		arch_name = getattr(dst_h, "archive_name", "")
		fresh_h = VFSDriverRegistry.instantiate_handler(arch_name, bytes(mut_buf))
		if fresh_h:
			fresh_h.archive_name = arch_name
			fresh_h.parent_vfs_handler = getattr(dst_h, "parent_vfs_handler", None)
			fresh_h.parent_vfs_meta = getattr(dst_h, "parent_vfs_meta", None)
			if hasattr(dst_h, "parent_dhd_handler"):
				fresh_h.parent_dhd_handler = dst_h.parent_dhd_handler
			if hasattr(dst_h, "parent_partition_id"):
				fresh_h.parent_partition_id = dst_h.parent_partition_id
			fresh_h.read_only = bool(getattr(dst_h, "read_only", False))
			fresh_h.list_directory()
			dst_panel["vfs_handler"] = fresh_h
			dst_h = fresh_h
		else:
			dst_h.mount()
			dst_h.list_directory()

		dst_panel["file_list"] = getattr(dst_h, "file_list", [])
		dst_panel["free_sectors_count"] = getattr(dst_h, "free_sectors_count", 0)
		dst_panel["disk_label_msg"] = getattr(dst_h, "disk_label_msg", "")
		dst_panel["highlight_index"] = 0
		dst_panel["top_visible_row"] = 0

	@classmethod
	def execute_disk_copy(cls, app_state, src_side, progress_cb=None):
		"""Executes full disk image copy from src_side panel to opposite panel."""
		dst_side = "right" if src_side == "left" else "left"
		src_panel = app_state[src_side]
		dst_panel = app_state[dst_side]
		src_h = src_panel.get("vfs_handler")
		dst_h = dst_panel.get("vfs_handler")

		src_fmt = getattr(src_h, "format_type", "")
		dst_fmt = getattr(dst_h, "format_type", "")
		if src_fmt not in ("D64", "G64") or dst_fmt not in ("D64", "G64"):
			return False, "ERROR: Both panels must have a mounted D64 or G64 image."

		is_cmd_part = bool(getattr(dst_h, "parent_dhd_handler", None))

		src_tracks = 35
		if src_fmt == "D64" and len(src_h.payload) >= 196608:
			src_tracks = 40
		elif src_fmt == "G64":
			raw_g = bytes(src_h.payload)
			for t_chk in range(36, 41):
				off_p = 0x0C + ((t_chk - 1) * 2 * 4)
				if off_p + 4 <= len(raw_g) and int.from_bytes(raw_g[off_p : off_p + 4], "little") > 0:
					src_tracks = 40
					break

		# CASE 1: G64 -> G64 (Direct raw GCR bitstream clone)
		if src_fmt == "G64" and dst_fmt == "G64":
			if progress_cb:
				progress_cb("Cloning G64 bitstream image...")
			cls._commit_and_reload_target(dst_h, dst_panel, bytes(src_h.payload))
			return True, f"SUCCESS: Copied G64 image ({src_tracks} tracks) to {dst_side.upper()} panel."

		# CASE 2: D64 -> D64 (Direct sector & error-byte clone)
		if src_fmt == "D64" and dst_fmt == "D64":
			if progress_cb:
				progress_cb("Copying D64 disk image...")
			target_tracks = 35 if is_cmd_part else src_tracks
			base_bytes = 196608 if target_tracks == 40 else 174848
			new_buf = bytearray(bytes(src_h.payload[:base_bytes]).ljust(base_bytes, b"\x00"))
			src_err_len = len(src_h.payload) - (196608 if src_tracks == 40 else 174848)
			if not is_cmd_part and src_err_len in (683, 768):
				err_slice = src_h.payload[-src_err_len:]
				if any(b != 0x01 for b in err_slice):
					new_buf.extend(err_slice[: (768 if target_tracks == 40 else 683)])
			dst_h.max_tracks_limit = target_tracks
			cls._commit_and_reload_target(dst_h, dst_panel, new_buf)
			return True, f"SUCCESS: Copied D64 image ({target_tracks} tracks) to {dst_side.upper()} panel."

		# CASE 3: D64 -> G64 (Clean GCR track encoding)
		if src_fmt == "D64" and dst_fmt == "G64":
			sector_map = {}
			for trk in range(1, src_tracks + 1):
				if progress_cb:
					progress_cb(f"Encoding Track {trk}/{src_tracks} to G64...")
				sec_cnt = ImageGeometryRegistry.get_sectors_in_track("D64", trk)
				for sec in range(sec_cnt):
					off = ImageCreatorEngine._d64_sector_offset(trk, sec)
					sector_map[(trk, sec)] = bytes(src_h.payload[off : off + 256])
			g64_bytes = ZipCodeEngine.build_g64_from_sector_map(sector_map, max_tracks=src_tracks)
			cls._commit_and_reload_target(dst_h, dst_panel, g64_bytes)
			return True, f"SUCCESS: Converted D64 ({src_tracks} tracks) to G64 on {dst_side.upper()} panel."

		# CASE 4: G64 -> D64 (Maverick Fast-Data-Copier style with 40-track expansion & error logging)
		target_tracks = 35 if is_cmd_part else src_tracks
		base_bytes = 196608 if target_tracks == 40 else 174848
		d64_buf = bytearray(base_bytes)
		err_table = bytearray()
		error_count = 0

		for trk in range(1, target_tracks + 1):
			if progress_cb:
				progress_cb(f"Reading G64 Track {trk}/{target_tracks} -> D64...")
			sec_cnt = ImageGeometryRegistry.get_sectors_in_track("D64", trk)
			for sec in range(sec_cnt):
				sec256, err_code = cls._extract_g64_sector_with_error(src_h, trk, sec)
				off = ImageCreatorEngine._d64_sector_offset(trk, sec)
				d64_buf[off : off + 256] = sec256
				err_table.append(err_code)
				if err_code != 0x01:
					error_count += 1

		if error_count > 0 and not is_cmd_part:
			d64_buf.extend(err_table)

		dst_h.max_tracks_limit = target_tracks
		cls._commit_and_reload_target(dst_h, dst_panel, d64_buf)

		note = ""
		if is_cmd_part and src_tracks > 35:
			note = " (Tracks 36-40 skipped: fixed 35-trk CMD partition)"
		elif error_count > 0:
			note = f" ({error_count} sector error(s) logged in D64)"
		return True, f"SUCCESS: Copied G64 -> D64 ({target_tracks} tracks){note}."
