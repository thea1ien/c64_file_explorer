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

		valid_pair = (src_fmt in ("D64", "G64") and dst_fmt in ("D64", "G64")) or (src_fmt == dst_fmt and src_fmt in ("D71", "D81", "DNP"))
		if not valid_pair:
			return False, False, "", False

		src_label = "Left Panel" if src_side == "left" else "Right Panel"
		dst_label = "Right Panel" if dst_side == "right" else "Left Panel"
		dst_short = "Right" if dst_side == "right" else "Left"

		dst_ro = bool(dst_panel.get("read_only_container", False)) or bool(getattr(dst_h, "read_only", False))
		if dst_ro:
			return True, False, f" Disk copy to {dst_short} unavail - Read only ", False

		# A 4-pack holds plain sectors only, so no format data can get lost. Its disk ID is checked separately.
		warn = (src_fmt == "G64" and dst_fmt == "D64" and not getattr(src_h, "is_zipcode_4pack", False))
		return True, True, f" Disk image copy from {src_label} to {dst_label} ", warn

	@classmethod
	def get_zipcode_id_choices(cls, app_state, src_side):
		"""For a mounted 4-pack ZipCode copied to a D64, returns [(id_bytes, text), ...] if its two disk IDs differ:
		the sector header ID (stored at the start of part 1!) and the one in track 18 sector 0.
		Returns an empty list when there is nothing to choose."""
		src_h = app_state[src_side].get("vfs_handler")
		dst_h = app_state["right" if src_side == "left" else "left"].get("vfs_handler")
		if not getattr(src_h, "is_zipcode_4pack", False) or getattr(dst_h, "format_type", "") != "D64":
			return []
		raw = bytes(src_h.payload)
		off_pos = 0x0C + (18 - 1) * 2 * 4
		trk_off = int.from_bytes(raw[off_pos : off_pos + 4], "little")
		hdr8, _ = cls._decode_gcr_slice(raw[trk_off + 7 : trk_off + 17])
		header_id = bytes([hdr8[5], hdr8[4]])
		bam_id = bytes(src_h.read_virtual_sector(18, 0)[0xA2:0xA4])
		if header_id == bam_id:
			return []

		def show(id_b):
			txt = "".join(chr(b) if 0x20 <= b <= 0x5F else "?" for b in id_b)
			return f"'{txt}' (${id_b[0]:02X} ${id_b[1]:02X})"

		return [
			(header_id, f"{show(header_id)}  Sector header ID, from 1!"),
			(bam_id, f"{show(bam_id)}  Directory ID, from track 18 sector 0"),
		]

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
		"""Flushes new_bytes to disk/parent and re-instantiates a fresh VFS handler so all caches reset.
		Returns False if they could not be saved."""
		mut_buf = bytearray(new_bytes)
		dst_h.payload = mut_buf
		saved = cls._flush_target_container(dst_h, dst_panel)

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
		FileCopyEngine._sync_dnp_root_path(dst_panel)
		return saved

	@classmethod
	def execute_disk_copy(cls, app_state, src_side, progress_cb=None, disk_id=None):
		"""Executes full disk image copy from src_side panel to opposite panel.
		disk_id: for G64 -> D64, the ID to write to track 18 sector 0. A D64 has no sector header IDs,
		so this one stands for both and ID mismatch errors no longer apply."""
		dst_side = "right" if src_side == "left" else "left"
		src_panel = app_state[src_side]
		dst_panel = app_state[dst_side]
		src_h = src_panel.get("vfs_handler")
		dst_h = dst_panel.get("vfs_handler")

		src_fmt = getattr(src_h, "format_type", "")
		dst_fmt = getattr(dst_h, "format_type", "")
		valid_pair = (src_fmt in ("D64", "G64") and dst_fmt in ("D64", "G64")) or (src_fmt == dst_fmt and src_fmt in ("D71", "D81", "DNP"))
		if not valid_pair:
			return False, "ERROR: Both panels must have compatible mounted disk images."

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

		if src_fmt in ("D71", "D81", "DNP") and dst_fmt == src_fmt:
			ok_t, out_b, msg_t = cls.transfer_sector_image(
				bytes(src_h.payload), src_fmt, dst_fmt,
				target_bytes_len=(len(dst_h.payload) if src_fmt == "DNP" else None),
				is_cmd_part=is_cmd_part,
				progress_cb=progress_cb
			)
			if not ok_t:
				return False, msg_t
			cls._commit_and_reload_target(dst_h, dst_panel, out_b)
			return True, f"SUCCESS: {msg_t} to {dst_side.upper()} panel."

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
				if disk_id and err_code == 0x0B:
					err_code = 0x01
				off = ImageCreatorEngine._d64_sector_offset(trk, sec)
				d64_buf[off : off + 256] = sec256
				err_table.append(err_code)
				if err_code != 0x01:
					error_count += 1

		if disk_id:
			id_off = ImageCreatorEngine._d64_sector_offset(18, 0) + 0xA2
			d64_buf[id_off : id_off + 2] = disk_id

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

	@classmethod
	def transfer_sector_image(cls, src_bytes, src_ext, dst_ext, target_bytes_len=None, is_cmd_part=False, progress_cb=None):
		"""Generic sector-to-sector image converter/copier across D64, G64, D71, D81, and DNP."""
		s_fmt = str(src_ext or "").upper().lstrip(".")
		d_fmt = str(dst_ext or "").upper().lstrip(".")

		if s_fmt in ("D64", "G64") and d_fmt in ("D64", "G64"):
			class _MemH:
				def __init__(self, fmt, raw_b):
					self.format_type = fmt
					self.payload = bytearray(raw_b)
					self._inner = VFSDriverRegistry.instantiate_handler(f"MEM.{fmt}", bytes(raw_b))
				def read_virtual_sector(self, t, s):
					return self._inner.read_virtual_sector(t, s) if self._inner else b"\x00" * 256

			tmp_src = _MemH(s_fmt, src_bytes)
			src_tracks = 35
			if s_fmt == "D64" and len(src_bytes) >= 196608:
				src_tracks = 40
			elif s_fmt == "G64":
				for t_chk in range(36, 41):
					off_p = 0x0C + ((t_chk - 1) * 2 * 4)
					if off_p + 4 <= len(src_bytes) and int.from_bytes(src_bytes[off_p : off_p + 4], "little") > 0:
						src_tracks = 40
						break

			if s_fmt == "G64" and d_fmt == "G64":
				if progress_cb:
					progress_cb("Cloning G64 bitstream image...")
				return True, bytes(src_bytes), f"Cloned G64 ({src_tracks} tracks)"
			elif s_fmt == "D64" and d_fmt == "D64":
				if progress_cb:
					progress_cb("Copying D64 sector image...")
				tgt_trks = 35 if is_cmd_part else src_tracks
				base_b = 196608 if tgt_trks == 40 else 174848
				out_b = bytearray(bytes(src_bytes[:base_b]).ljust(base_b, b"\x00"))
				err_len = len(src_bytes) - (196608 if src_tracks == 40 else 174848)
				if not is_cmd_part and err_len in (683, 768):
					err_sl = src_bytes[-err_len:]
					if any(b != 0x01 for b in err_sl):
						out_b.extend(err_sl[: (768 if tgt_trks == 40 else 683)])
				return True, bytes(out_b), f"Copied D64 ({tgt_trks} tracks)"
			elif s_fmt == "D64" and d_fmt == "G64":
				s_map = {}
				for trk in range(1, src_tracks + 1):
					if progress_cb:
						progress_cb(f"Encoding Track {trk}/{src_tracks} to G64...")
					sc = ImageGeometryRegistry.get_sectors_in_track("D64", trk)
					for sec in range(sc):
						off = ImageCreatorEngine._d64_sector_offset(trk, sec)
						s_map[(trk, sec)] = bytes(src_bytes[off : off + 256])
				g64_out = ZipCodeEngine.build_g64_from_sector_map(s_map, max_tracks=src_tracks)
				return True, bytes(g64_out), f"Converted D64 ({src_tracks} tracks) -> G64"
			else:
				tgt_trks = 35 if is_cmd_part else src_tracks
				base_b = 196608 if tgt_trks == 40 else 174848
				out_b = bytearray(base_b)
				err_tbl = bytearray()
				err_cnt = 0
				for trk in range(1, tgt_trks + 1):
					if progress_cb:
						progress_cb(f"Decoding G64 Track {trk}/{tgt_trks} -> D64...")
					sc = ImageGeometryRegistry.get_sectors_in_track("D64", trk)
					for sec in range(sc):
						sec256, ec = cls._extract_g64_sector_with_error(tmp_src, trk, sec)
						off = ImageCreatorEngine._d64_sector_offset(trk, sec)
						out_b[off : off + 256] = sec256
						err_tbl.append(ec)
						if ec != 0x01:
							err_cnt += 1
				if err_cnt > 0 and not is_cmd_part:
					out_b.extend(err_tbl)
				note = " (Tracks 36-40 skipped: 35-trk partition)" if (is_cmd_part and src_tracks > 35) else (f" ({err_cnt} sector errors logged)" if err_cnt > 0 else "")
				return True, bytes(out_b), f"Converted G64 -> D64 ({tgt_trks} tracks){note}"

		if s_fmt == "D71" and d_fmt == "D71":
			if progress_cb:
				progress_cb("Copying 70-track D71 sector image...")
			out_b = bytearray(bytes(src_bytes[:349696]).ljust(349696, b"\x00"))
			if not is_cmd_part and len(src_bytes) >= 349696 + 1366:
				err_sl = src_bytes[349696 : 349696 + 1366]
				if any(b != 0x01 for b in err_sl):
					out_b.extend(err_sl)
			return True, bytes(out_b), "Copied D71 (70 tracks)"

		if s_fmt == "D81" and d_fmt == "D81":
			if progress_cb:
				progress_cb("Copying 80-track D81 sector image...")
			out_b = bytearray(bytes(src_bytes[:819200]).ljust(819200, b"\x00"))
			if not is_cmd_part and len(src_bytes) >= 819200 + 3200:
				err_sl = src_bytes[819200 : 819200 + 3200]
				if any(b != 0x01 for b in err_sl):
					out_b.extend(err_sl)
			return True, bytes(out_b), "Copied D81 (80 tracks)"

		if s_fmt == "DNP" and d_fmt == "DNP":
			if progress_cb:
				progress_cb("Copying CMD Native (DNP) sector image...")
			if target_bytes_len is not None:
				if len(src_bytes) > target_bytes_len:
					return False, b"", f"ERROR: Source DNP ({len(src_bytes)//512} blks) exceeds target partition ({target_bytes_len//512} blks)."
				out_b = bytearray(target_bytes_len)
				out_b[:len(src_bytes)] = src_bytes
				tgt_trks = max(2, min(255, target_bytes_len // 65536))
				if len(out_b) >= 34 * 256: # BAM starts at T1 S2
					old_max_t = max(2, min(255, len(src_bytes) // 65536))
					out_b[512 + 8] = tgt_trks
					for extra_t in range(old_max_t + 1, tgt_trks + 1):
						bam_off = 512 + (extra_t * 32)
						if bam_off + 32 <= 34 * 256:
							out_b[bam_off : bam_off + 32] = b"\xFF" * 32
				return True, bytes(out_b), f"Imported DNP into {tgt_trks}-track NAT partition"
			return True, bytes(src_bytes), f"Copied DNP ({max(2, len(src_bytes)//65536)} tracks)"

		return False, b"", f"ERROR: Incompatible formats ({s_fmt} -> {d_fmt})."

	@classmethod
	def export_partition_to_image(cls, app_state, pt_side, export_ext=None, confirm_overwrite_fn=None, progress_cb=None):
		"""Exports the highlighted CMD partition to the opposite panel as a standalone disk image."""
		dst_side = "right" if pt_side == "left" else "left"
		p_panel = app_state[pt_side]
		d_panel = app_state[dst_side]
		h = p_panel.get("vfs_handler")
		if not h or getattr(h, "format_type", "") not in ("D2M", "D4M", "DHD"):
			return False, "ERROR: Active panel is not a CMD partition table."

		fl = p_panel.get("file_list", [])
		hi = p_panel.get("highlight_index", 0)
		if not fl or hi >= len(fl):
			return False, "ALERT: Highlight a valid partition to export."
		sel = fl[hi]
		part_id = int(sel.get("sector", -1))
		p_info = getattr(h, "partitions_registry", {}).get(part_id)
		if not p_info:
			return False, "ERROR: Invalid partition table entry."

		t_str = p_info.get("type_string", "")
		nat_ext = {"41": "D64", "71": "D71", "81": "D81", "C81": "D81", "NAT": "DNP"}.get(t_str)
		if not nat_ext:
			return False, f"ALERT: Cannot export '{t_str}' system/foreign partition."

		tgt_ext = (export_ext or nat_ext).upper().lstrip(".")
		b_start = int(p_info["byte_start"])
		b_len = {"41": 174848, "71": 349696, "81": 819200, "C81": 819200}.get(t_str, int(p_info["byte_length"]))
		raw_part = bytes(h.payload[b_start : b_start + b_len]).ljust(b_len, b"\x00")

		ok, out_bytes, info_msg = cls.transfer_sector_image(raw_part, nat_ext, tgt_ext, progress_cb=progress_cb)
		if not ok:
			return False, info_msg

		base_clean = "".join(c if (c.isalnum() or c in ("-", "_", " ")) else "_" for c in p_info.get("name", "PART")).strip() or "PART"
		out_fname = f"{base_clean}.{tgt_ext.lower()}"

		if d_panel.get("is_in_container") and d_panel.get("vfs_handler"):
			dh = d_panel["vfs_handler"]
			if getattr(dh, "read_only", False) or d_panel.get("read_only_container", False):
				return False, "ERROR: Destination container is read-only."
			cbm_nm, _ = FileCopyEngine.sanitize_for_cbm_vfs(out_fname, False, "PRG")
			if any(it.get("name", "").upper() == cbm_nm.upper() for it in d_panel.get("file_list", [])):
				if confirm_overwrite_fn and confirm_overwrite_fn(cbm_nm) != "REPLACE":
					return False, "Partition export skipped."
				for it in d_panel.get("file_list", []):
					if it.get("name", "").upper() == cbm_nm.upper() and hasattr(dh, "delete_virtual_file_by_meta"):
						dh.delete_virtual_file_by_meta(it.get("vfs_meta"))
						break
			w_ok, w_msg = dh.write_file(cbm_nm, out_bytes, "PRG")
			FileCopyEngine._refresh_panel_view(d_panel)
			return w_ok, f"SUCCESS: Exported '{p_info['name']}' -> '{cbm_nm}' ({info_msg})." if w_ok else w_msg

		out_path = os.path.join(d_panel.get("current_path", os.getcwd()), out_fname)
		if os.path.exists(out_path) and confirm_overwrite_fn:
			if confirm_overwrite_fn(out_fname) != "REPLACE":
				return False, "Partition export skipped."
		try:
			with open(out_path, "wb") as f_out:
				f_out.write(out_bytes)
			FileCopyEngine._refresh_panel_view(d_panel)
			return True, f"SUCCESS: Exported '{p_info['name']}' -> '{out_fname}' ({info_msg})."
		except Exception as err:
			return False, f"EXPORT ERROR: {err}"

	@staticmethod
	def get_partition_xfer_menu_state(app_state, side_key):
		"""Returns (show_export:bool, show_import:bool, imp_ok:bool, imp_label:str)."""
		if not app_state:
			return False, False, False, ""
		this_side = "left" if side_key == "left" else "right"
		other_side = "right" if side_key == "left" else "left"
		this_p = app_state.get(this_side, {})
		other_p = app_state.get(other_side, {})

		# 1. Export Partition: available on THIS panel when a valid user partition is highlighted
		show_export = False
		this_h = this_p.get("vfs_handler")
		if this_p.get("is_in_container") and this_h and getattr(this_h, "format_type", "") in ("D2M", "D4M", "DHD"):
			fl = this_p.get("file_list", [])
			hi = this_p.get("highlight_index", 0)
			if fl and hi < len(fl):
				sel = fl[hi]
				if sel.get("name") != ".." and sel.get("type_display", "") in ("41", "71", "81", "C81", "NAT"):
					show_export = True

		# 2. Import Disk Image as New Partition: available on THIS panel when OTHER panel is a D2M/D4M/DHD partition table
		show_import = False
		imp_ok = False
		imp_label = ""
		other_h = other_p.get("vfs_handler")
		if other_p.get("is_in_container") and other_h and getattr(other_h, "format_type", "") in ("D2M", "D4M", "DHD"):
			show_import = True
			pt_ro = bool(other_p.get("read_only_container", False) or getattr(other_h, "read_only", False))
			s_fl = this_p.get("file_list", [])
			s_hi = this_p.get("highlight_index", 0)
			s_sel = s_fl[s_hi] if (s_fl and s_hi < len(s_fl)) else None
			if pt_ro:
				imp_label = " Import Disk image unavail - Read only "
			elif not s_sel or s_sel.get("is_directory") or s_sel.get("name") == "..":
				imp_label = " Import Disk image unavail - Select image "
			else:
				s_name = s_sel.get("name", "")
				s_ext = os.path.splitext(s_name)[1].upper().lstrip(".")
				if s_ext in ("D64", "G64", "D71", "D81", "DNP"):
					imp_ok = True
					imp_label = f" Import '{s_name[:14]}' as Partition "
				else:
					imp_label = " Import Disk image unavail - Need D64/G64/D71/D81/DNP "

		return show_export, show_import, imp_ok, imp_label

	@staticmethod
	def is_cpm_disk(d81_bytes):
		"""True for a CP/M disk of the C128 in 1581 format: it has a CP/M directory, or the file that makes it boot."""
		data = bytes(d81_bytes)
		return RecoveryCPMVolume.is_directory(data[:4096]) or data[1563 * 256 + 2 : 1563 * 256 + 21] == b"\x83\x28\x04COPYRIGHT CBM 86"

	@classmethod
	def import_image_to_partition(cls, app_state, pt_side, new_part_name=None, progress_cb=None):
		"""Creates a new matching CMD partition on pt_side and imports the opposite panel's disk image into it."""
		src_side = "right" if pt_side == "left" else "left"
		p_panel = app_state[pt_side]
		s_panel = app_state[src_side]
		h = p_panel.get("vfs_handler")
		if not h or getattr(h, "format_type", "") not in ("D2M", "D4M", "DHD"):
			return False, "ERROR: Target panel is not a CMD partition table."
		if getattr(h, "read_only", False) or p_panel.get("read_only_container", False):
			return False, "ERROR: Partition container is read-only."

		s_fl = s_panel.get("file_list", [])
		s_hi = s_panel.get("highlight_index", 0)
		if not s_fl or s_hi >= len(s_fl):
			return False, "ALERT: Highlight a source disk image on the opposite panel."
		s_item = s_fl[s_hi]
		s_name = s_item.get("name", "")
		s_ext = os.path.splitext(s_name)[1].upper().lstrip(".")
		if s_ext not in ("D64", "G64", "D71", "D81", "DNP"):
			return False, "ERROR: Source must be .D64, .G64, .D71, .D81, or .DNP."

		try:
			if s_panel.get("is_in_container") and s_panel.get("vfs_handler") and "vfs_meta" in s_item:
				src_bytes = s_panel["vfs_handler"].extract_file_bytes(s_item["vfs_meta"])
			else:
				with open(os.path.join(s_panel.get("current_path", ""), s_name), "rb") as f_in:
					src_bytes = f_in.read()
		except Exception as err:
			return False, f"READ ERROR: {err}"

		type_short = {"D64": "41", "G64": "41", "D71": "71", "D81": "81", "DNP": "NAT"}[s_ext]
		dst_ext = "D64" if s_ext in ("D64", "G64") else s_ext
		if type_short == "41":
			req_cbm = 684
		elif type_short == "71":
			req_cbm = 1368
		elif type_short == "81":
			req_cbm = 3200
			if h.format_type == "DHD" and cls.is_cpm_disk(src_bytes):
				type_short = "C81" # The hard drive only lets a C128 boot CP/M from this type. The data is the same
		else:
			trks = max(2, min(255, (len(src_bytes) + 65535) // 65536))
			req_cbm = trks * 256

		tot_free, max_gap = CMDPartitionManager.get_free_space_summary(h)
		if req_cbm > max_gap:
			return False, f"ERROR: Needs {req_cbm} contiguous CBM blocks (max gap is {max_gap})."

		clean_p_name = str(new_part_name or os.path.splitext(s_name)[0]).strip().upper()[:16]
		if not clean_p_name:
			return False, "ERROR: Partition name cannot be empty."

		ok, conv_bytes, info_msg = cls.transfer_sector_image(
			src_bytes, s_ext, dst_ext,
			target_bytes_len=(req_cbm * 256 if type_short == "NAT" else None),
			is_cmd_part=True,
			progress_cb=progress_cb
		)
		if not ok:
			return False, info_msg

		c_ok, c_msg = CMDPartitionManager.create_partition(h, type_short, clean_p_name, req_cbm)
		if not c_ok:
			return False, c_msg

		# Locate the newly created partition by name and write converted sector bytes into its LBA span
		target_p = None
		for p_node in getattr(h, "partitions_registry", {}).values():
			if p_node.get("name") == clean_p_name and p_node.get("type_string") == type_short:
				target_p = p_node
		if not target_p:
			return False, "ERROR: Created partition could not be located."

		b_start = int(target_p["byte_start"])
		b_len = int(target_p["byte_length"])
		if isinstance(h.payload, bytes):
			h.payload = bytearray(h.payload)
		if b_start + b_len > len(h.payload):
			h.payload.extend(b"\x00" * (b_start + b_len - len(h.payload)))
		h.payload[b_start : b_start + b_len] = conv_bytes[:b_len].ljust(b_len, b"\x00")
		h.is_dirty = True
		if hasattr(h, "flush_dhd_to_disk"):
			h.flush_dhd_to_disk()
		if hasattr(h, "mount"):
			h.mount()
		FileCopyEngine._refresh_panel_view(p_panel)
		return True, f"SUCCESS: Imported '{s_name}' as {'CP/M' if type_short == 'C81' else type_short} partition '{clean_p_name}' ({info_msg})."
