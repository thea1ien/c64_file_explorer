import os
import re

class ZipCodeEngine:
	"""Decodes Standard 4/5-file DiskPacked ZipCode (1!xxxxxx - 5!xxxxxx) into a read-only .g64 container."""

	PART_TRACK_RANGES = {
		1: (1, 8),
		2: (9, 16),
		3: (17, 25),
		4: (26, 35),
		5: (36, 40),
	}
	SIXPACK_TRACK_RANGES = {
		1: (1, 6),
		2: (7, 12),
		3: (13, 18),
		4: (19, 25),
		5: (26, 32),
		6: (33, 40),
	}

	@staticmethod
	def parse_sixpack_zipcode_name(filename):
		"""Returns (part_num:int, base_name:str) if filename is SixPack 1!!xxxx..6!!xxxx."""
		if not filename:
			return None
		clean = str(filename).strip().strip('"')
		stem = clean[:-4] if clean.lower().endswith(".prg") else clean
		if len(stem) >= 4 and stem[0] in ("1", "2", "3", "4", "5", "6") and stem[1:3] == "!!":
			return int(stem[0]), stem[3:]
		return None

	@classmethod
	def _sixpack_slot_order(cls, sec_count):
		"""Order in which the real six-packer reads the sectors it found on a track: every 8th, then the next unread one.
		It depends on how many sectors were found, so a track with a missing sector has a different order."""
		order = []
		slot = 0
		while slot < sec_count:
			order.append(slot)
			if sec_count < 8:
				slot += 1
				continue
			slot = (slot + 8) % sec_count
			while slot in order and slot < sec_count:
				slot += 1
		return order

	@classmethod
	def decode_sixpack_parts(cls, parts_bytes_dict):
		"""Decodes SixPack {1..6: bytes} into a raw GCR .g64 image preserving low-level GCR headers & errors."""
		for req_p in (1, 2, 3, 4, 5, 6):
			if req_p not in parts_bytes_dict or not parts_bytes_dict[req_p]:
				return None, f"ERROR: Missing SixPack ZipCode part {req_p}!!..."

		max_tracks = 35
		raw_gcr_tracks = {}

		for part_num in (1, 2, 3, 4, 5, 6):
			buf = parts_bytes_dict[part_num]
			if len(buf) < 4:
				return None, f"ERROR: SixPack part {part_num}!! is truncated."

			# Locate 3-byte signature: FF 03 24 (35-trk) or FF 03 29 (40-trk)
			sig_off = -1
			for off in range(0, min(8, len(buf) - 3)):
				if buf[off] == 0xFF and buf[off + 1] == 0x03 and buf[off + 2] in (0x24, 0x29):
					sig_off = off
					if buf[off + 2] == 0x29:
						max_tracks = 40
					break
			if sig_off == -1:
				return None, f"ERROR: Invalid SixPack signature in part {part_num}!! (expected FF 03 24/29)."

			pos = sig_off + 3
			t_start, t_end = cls.SIXPACK_TRACK_RANGES[part_num]
			if part_num == 6 and max_tracks == 35:
				t_end = 35

			for trk in range(t_start, t_end + 1):
				if pos + 256 > len(buf):
					return None, f"ERROR: Truncated track descriptor for Track {trk} in part {part_num}!!."
				desc_blk = buf[pos : pos + 256]
				pos += 256

				sec_count = desc_blk[0xFF]
				if sec_count == 0:
					# Error 21 (No SYNC / unformatted track) — 0 sector blocks follow
					spd = 3 if trk <= 17 else (2 if trk <= 24 else (1 if trk <= 30 else 0))
					raw_gcr_tracks[trk] = b"\x55" * {3: 7692, 2: 7142, 1: 6666, 0: 6250}[spd]
					continue
				if sec_count > 21:
					return None, f"ERROR: Invalid sector count {sec_count} on Track {trk} in part {part_num}!!."

				needed_bytes = sec_count * 326
				if pos + needed_bytes > len(buf):
					return None, f"ERROR: Truncated sector GCR payload on Track {trk} in part {part_num}!!."

				# Extract 10-byte GCR headers in rotational descriptor order (0..sec_count-1)
				gcr_headers = [bytes(desc_blk[i * 10 : (i + 1) * 10]) for i in range(sec_count)]

				# Read 326-byte GCR data blocks in track interleave order and map back to header group index
				gcr_data_by_slot = {}
				for slot_idx in cls._sixpack_slot_order(sec_count):
					blk326 = buf[pos : pos + 326]
					pos += 326
					# Reorder split 1541 overflow buffer: last 70 bytes [0:70] go AFTER first 256 bytes [70:326]
					reordered325 = bytes(blk326[70:326]) + bytes(blk326[0:69])
					gcr_data_by_slot[slot_idx] = reordered325

				# Assemble authentic GCR track stream in rotational order
				trk_stream = bytearray()
				for slot_idx in range(sec_count):
					trk_stream.extend(b"\xFF" * 5)
					trk_stream.extend(gcr_headers[slot_idx])
					trk_stream.extend(b"\x55" * 9)
					trk_stream.extend(b"\xFF" * 5)
					trk_stream.extend(gcr_data_by_slot.get(slot_idx, b"\x55" * 325))
					trk_stream.extend(b"\x55" * 8)

				spd = 3 if trk <= 17 else (2 if trk <= 24 else (1 if trk <= 30 else 0))
				target_tlen = {3: 7692, 2: 7142, 1: 6666, 0: 6250}[spd]
				if len(trk_stream) < target_tlen:
					trk_stream.extend(b"\x55" * (target_tlen - len(trk_stream)))
				raw_gcr_tracks[trk] = bytes(trk_stream)


		# Build .g64 container directly from assembled GCR track streams
		num_half_tracks = 84
		max_trk_len = max((len(v) for v in raw_gcr_tracks.values()), default=7928)
		header = bytearray(0x0C + (num_half_tracks * 4) + (num_half_tracks * 4))
		header[0:8] = b"GCR-1541"
		header[8] = 0x00
		header[9] = num_half_tracks
		header[10:12] = max(7928, max_trk_len).to_bytes(2, "little")

		body = bytearray()
		cur_offset = len(header)
		for trk in range(1, max_tracks + 1):
			spd = 3 if trk <= 17 else (2 if trk <= 24 else (1 if trk <= 30 else 0))
			default_tlen = {3: 7692, 2: 7142, 1: 6666, 0: 6250}[spd]
			t_bytes = raw_gcr_tracks.get(trk, b"\x55" * default_tlen)
			ht_idx = (trk - 1) * 2
			header[0x0C + (ht_idx * 4) : 0x0C + ((ht_idx + 1) * 4)] = cur_offset.to_bytes(4, "little")
			spd_off = 0x0C + (num_half_tracks * 4) + (ht_idx * 4)
			header[spd_off : spd_off + 4] = spd.to_bytes(4, "little")
			body.extend(len(t_bytes).to_bytes(2, "little"))
			body.extend(t_bytes)
			cur_offset += 2 + len(t_bytes)

		return bytes(header + body), f"Mounted SixPack ZipCode (6-part, {max_tracks}-trk GCR) as Read-Only G64."

	@staticmethod
	def parse_standard_zipcode_name(filename):
		"""Returns (part_num:int, base_name:str) if filename is standard 1!xxxx..5!xxxx (never 1!!xxxx)."""
		if not filename:
			return None
		clean = str(filename).strip().strip('"')
		stem = clean[:-4] if clean.lower().endswith(".prg") else clean
		if len(stem) >= 3 and stem[0] in ("1", "2", "3", "4", "5") and stem[1] == "!" and stem[2] != "!":
			return int(stem[0]), stem[2:]
		return None

	@staticmethod
	def is_standard_zipcode_name(filename):
		return ZipCodeEngine.parse_standard_zipcode_name(filename) is not None

	@staticmethod
	def _gcr_encode_4_to_5(b0, b1, b2, b3):
		"""Encodes 4 raw bytes into 5 Commodore GCR bytes (40 bits)."""
		gcr_nibbles = (
			0x0A, 0x0B, 0x12, 0x13, 0x0E, 0x0F, 0x16, 0x17,
			0x09, 0x19, 0x1A, 0x1B, 0x0D, 0x1D, 0x1E, 0x15,
		)
		n = [
			gcr_nibbles[(b0 >> 4) & 0x0F], gcr_nibbles[b0 & 0x0F],
			gcr_nibbles[(b1 >> 4) & 0x0F], gcr_nibbles[b1 & 0x0F],
			gcr_nibbles[(b2 >> 4) & 0x0F], gcr_nibbles[b2 & 0x0F],
			gcr_nibbles[(b3 >> 4) & 0x0F], gcr_nibbles[b3 & 0x0F],
		]
		bits40 = (
			(n[0] << 35) | (n[1] << 30) | (n[2] << 25) | (n[3] << 20)

			| (n[4] << 15) | (n[5] << 10) | (n[6] << 5) | n[7]
		)
		return bytes([
			(bits40 >> 32) & 0xFF,
			(bits40 >> 24) & 0xFF,
			(bits40 >> 16) & 0xFF,
			(bits40 >> 8) & 0xFF,
			bits40 & 0xFF,
		])

	@classmethod
	def _gcr_encode_block(cls, raw_bytes):
		out = bytearray()
		padded = bytes(raw_bytes)
		if len(padded) % 4 != 0:
			padded += b"\x00" * (4 - (len(padded) % 4))
		for i in range(0, len(padded), 4):
			out.extend(cls._gcr_encode_4_to_5(padded[i], padded[i + 1], padded[i + 2], padded[i + 3]))
		return bytes(out)

	@classmethod
	def build_g64_from_sector_map(cls, sector_map, max_tracks=35, disk_id=None):
		"""Builds a complete valid .g64 binary image from decoded {(track, sector): 256-byte sector} data.
		disk_id is the real ID from the sector headers; without it, the ID text in the BAM is used."""
		t18_s0 = sector_map.get((18, 0))
		if disk_id and len(disk_id) >= 2:
			id1, id2 = disk_id[0], disk_id[1]
		elif t18_s0 and len(t18_s0) >= 0xA4 and (t18_s0[0xA2] != 0 or t18_s0[0xA3] != 0):
			id1, id2 = int(t18_s0[0xA2]), int(t18_s0[0xA3])
		else:
			id1, id2 = 0x32, 0x41

		num_half_tracks = 84
		header = bytearray(0x0C + (num_half_tracks * 4) + (num_half_tracks * 4))
		header[0:8] = b"GCR-1541"
		header[8] = 0x00
		header[9] = num_half_tracks
		header[10:12] = (7928).to_bytes(2, "little")

		body = bytearray()
		cur_offset = len(header)

		for trk in range(1, max_tracks + 1):
			sec_cnt = ImageGeometryRegistry.get_sectors_in_track("D64", trk)
			if sec_cnt <= 0:
				continue
			spd = 3 if trk <= 17 else (2 if trk <= 24 else (1 if trk <= 30 else 0))
			target_tlen = {3: 7692, 2: 7142, 1: 6666, 0: 6250}[spd]
			trk_stream = bytearray()

			for sec in range(sec_cnt):
				hdr_csum = sec ^ trk ^ id2 ^ id1
				hdr_raw = bytes([0x08, hdr_csum, sec, trk, id2, id1, 0x0F, 0x0F])
				trk_stream.extend(b"\xFF" * 5)
				trk_stream.extend(cls._gcr_encode_block(hdr_raw))
				trk_stream.extend(b"\x55" * 9)

				sec_payload = bytes(sector_map.get((trk, sec), b"\x00" * 256))[:256].ljust(256, b"\x00")
				data_csum = 0
				for b_val in sec_payload:
					data_csum ^= b_val
				data_raw = b"\x07" + sec_payload + bytes([data_csum, 0x00, 0x00])
				trk_stream.extend(b"\xFF" * 5)
				trk_stream.extend(cls._gcr_encode_block(data_raw))
				trk_stream.extend(b"\x55" * 8)

			if len(trk_stream) < target_tlen:
				trk_stream.extend(b"\x55" * (target_tlen - len(trk_stream)))
			else:
				trk_stream = trk_stream[:target_tlen]

			ht_idx = (trk - 1) * 2
			header[0x0C + (ht_idx * 4) : 0x0C + ((ht_idx + 1) * 4)] = cur_offset.to_bytes(4, "little")
			spd_off = 0x0C + (num_half_tracks * 4) + (ht_idx * 4)
			header[spd_off : spd_off + 4] = spd.to_bytes(4, "little")

			body.extend(len(trk_stream).to_bytes(2, "little"))
			body.extend(trk_stream)
			cur_offset += 2 + len(trk_stream)

		return bytes(header + body)

	@classmethod
	def decode_zipcode_parts(cls, parts_bytes_dict):
		"""Decodes {1: bytes, 2: bytes, 3: bytes, 4: bytes, [5: bytes]} into (g64_bytes, info_msg)."""
		for req_p in (1, 2, 3, 4):
			if req_p not in parts_bytes_dict or not parts_bytes_dict[req_p]:
				return None, f"ERROR: Missing ZipCode archive part {req_p}!..."

		max_tracks = 40 if (5 in parts_bytes_dict and parts_bytes_dict[5]) else 35
		sector_map = {}
		disk_id = None

		for part_num in sorted(parts_bytes_dict.keys()):
			buf = parts_bytes_dict[part_num]
			if len(buf) < 6:
				return None, f"ERROR: ZipCode part {part_num}! file is truncated."

			# Handle both raw ZipCode streams and CBM PRG-wrapped streams (e.g. from .lnx / .dhd)
			if part_num == 1:
				if buf[0:2] == b"\xfe\x03":
					disk_id = bytes(buf[2:4])
					pos = 4
				elif buf[2:4] == b"\xfe\x03":
					disk_id = bytes(buf[4:6])
					pos = 6
				elif buf[0:2] == b"\x00\x04":
					pos = 2
				elif buf[2:4] == b"\x00\x04":
					pos = 4
				else:
					disk_id = bytes(buf[2:4])
					pos = 4
			else:
				if buf[0:2] == b"\x00\x04":
					# Check if wrapped in an extra 2-byte PRG load address (e.g. 00 04 00 04 ...)
					if buf[2:4] == b"\x00\x04" and ((buf[2] & 0x3F) == 0 or ((buf[2] >> 6) & 3) == 3):
						pos = 4
					else:
						pos = 2
				elif buf[2:4] == b"\x00\x04":
					pos = 4
				else:
					pos = 2

			while pos + 2 <= len(buf):
				trk_raw = buf[pos]
				sec_num = buf[pos + 1]
				if trk_raw == 0x00:
					# Trailing zero-padding from .lnx / CBM block alignment
					break
				pos += 2

				comp_mode = (trk_raw >> 6) & 0x03
				trk_num = trk_raw & 0x3F
				if trk_num < 1 or trk_num > 40:
					return None, f"ERROR: Invalid track {trk_num} in ZipCode part {part_num}!."

				if comp_mode == 0:
					if pos + 256 > len(buf):
						return None, f"ERROR: Truncated raw sector T{trk_num}:S{sec_num} in part {part_num}!."
					sector_map[(trk_num, sec_num)] = bytes(buf[pos : pos + 256])
					pos += 256
				elif comp_mode == 1:
					if pos + 1 > len(buf):
						return None, f"ERROR: Truncated fill sector T{trk_num}:S{sec_num} in part {part_num}!."
					fill_b = buf[pos]
					pos += 1
					sector_map[(trk_num, sec_num)] = bytes([fill_b]) * 256
				elif comp_mode == 2:
					if pos + 2 > len(buf):
						return None, f"ERROR: Truncated RLE header T{trk_num}:S{sec_num} in part {part_num}!."
					packed_len = buf[pos]
					rep_code = buf[pos + 1]
					pos += 2
					if pos + packed_len > len(buf):
						return None, f"ERROR: Truncated RLE payload T{trk_num}:S{sec_num} in part {part_num}!."
					end_pos = pos + packed_len
					expanded = bytearray()
					while pos < end_pos:
						b_val = buf[pos]
						pos += 1
						if b_val == rep_code:
							if pos + 2 > end_pos:
								return None, f"ERROR: Corrupt RLE escape in T{trk_num}:S{sec_num}."
							rep_cnt = buf[pos]
							rep_val = buf[pos + 1]
							pos += 2
							expanded.extend(bytes([rep_val]) * rep_cnt)
						else:
							expanded.append(b_val)
					sector_map[(trk_num, sec_num)] = bytes(expanded[:256].ljust(256, b"\x00"))
				else:
					return None, f"ERROR: Unsupported ZipCode compression flag 11 at T{trk_num}:S{sec_num}."

		g64_bytes = cls.build_g64_from_sector_map(sector_map, max_tracks=max_tracks, disk_id=disk_id)
		missing = sum(
			(trk, sec) not in sector_map
			for trk in range(1, max_tracks + 1)
			for sec in range(ImageGeometryRegistry.get_sectors_in_track("D64", trk))
		)
		note = f" WARNING: {missing} sector(s) are missing from the archive and were left empty." if missing else ""
		return g64_bytes, f"Mounted ZipCode ({len(parts_bytes_dict)}-part, {max_tracks}-trk) as Read-Only G64.{note}"

	@classmethod
	def try_mount_zipcode_from_panel(cls, app_state, side_key, progress_cb=None):
		"""Checks if highlighted item is Standard (1!..5!) or SixPack (1!!..6!!) ZipCode and mounts as read-only G64."""
		panel = app_state[side_key]
		fl = panel.get("file_list", [])
		hi = panel.get("highlight_index", 0)
		if not fl or hi >= len(fl):
			return False

		sel_item = fl[hi]
		if sel_item.get("is_directory"):
			return False

		sel_name = sel_item.get("name", "")
		six_parsed = cls.parse_sixpack_zipcode_name(sel_name)
		std_parsed = None if six_parsed else cls.parse_standard_zipcode_name(sel_name)
		if not six_parsed and not std_parsed:
			return False

		is_sixpack = six_parsed is not None
		_, base_name = six_parsed if is_sixpack else std_parsed
		target_base_lower = base_name.lower()
		is_in_vfs = bool(panel.get("is_in_container"))
		cur_path = panel.get("current_path", "")

		part_entries = {}
		for entry in fl:
			if entry.get("is_directory"):
				continue
			ep = cls.parse_sixpack_zipcode_name(entry.get("name", "")) if is_sixpack else cls.parse_standard_zipcode_name(entry.get("name", ""))
			if ep and ep[1].lower() == target_base_lower:
				part_entries[ep[0]] = entry

		req_parts = (1, 2, 3, 4, 5, 6) if is_sixpack else (1, 2, 3, 4)
		bang = "!!" if is_sixpack else "!"
		missing = [p for p in req_parts if p not in part_entries]
		if missing:
			app_state["command_buffer"] = f"ERROR: Incomplete ZipCode '{base_name}' — missing part(s): {', '.join(f'{m}{bang}' for m in missing)}"
			return True

		parts_bytes = {}
		total_parts = len(part_entries)
		for idx_p, p_num in enumerate(sorted(part_entries.keys()), start=1):
			ent = part_entries[p_num]
			if progress_cb:
				progress_cb(f"Unpacking ZipCode {idx_p}/{total_parts}: {ent['name']}")
			try:
				if is_in_vfs and panel.get("vfs_handler"):
					parts_bytes[p_num] = panel["vfs_handler"].extract_file_bytes(ent["vfs_meta"])
				else:
					full_fp = os.path.join(cur_path, ent["name"])
					with open(full_fp, "rb") as f_in:
						parts_bytes[p_num] = f_in.read()
			except Exception as err:
				app_state["command_buffer"] = f"ERROR: Failed reading '{ent['name']}': {err}"
				return True

		if is_sixpack:
			g64_bytes, status_msg = cls.decode_sixpack_parts(parts_bytes)
		else:
			g64_bytes, status_msg = cls.decode_zipcode_parts(parts_bytes)

		if not g64_bytes:
			app_state["command_buffer"] = status_msg
			return True

		g64_label = f"{base_name}.g64"
		parent_handler = panel.get("vfs_handler") if is_in_vfs else None
		g64_handler = VFSDriverRegistry.instantiate_handler(g64_label, g64_bytes)
		if not g64_handler:
			app_state["command_buffer"] = "ERROR: G64 driver unavailable to mount ZipCode image."
			return True
		g64_handler.archive_name = g64_label
		g64_handler.parent_vfs_handler = parent_handler
		g64_handler.parent_vfs_meta = None
		g64_handler.read_only = True
		if not is_sixpack:
			g64_handler.is_zipcode_4pack = True
		g64_handler.list_directory()

		panel["vfs_handler"] = g64_handler
		panel["is_in_container"] = True
		panel["read_only_container"] = True
		panel["no_sector_editor"] = False
		panel["current_path"] = f"{cur_path}/{g64_label}" if is_in_vfs else f"VFS://{g64_label}"
		if not is_in_vfs:
			panel["backed_host_path"] = cur_path
			panel["archive_root"] = g64_label
		panel["file_list"] = g64_handler.file_list
		panel["free_sectors_count"] = getattr(g64_handler, "free_sectors_count", 0)
		panel["disk_label_msg"] = getattr(g64_handler, "disk_label_msg", "")
		panel["highlight_index"] = 0
		panel["top_visible_row"] = 0
		app_state["command_buffer"] = f"SUCCESS: {status_msg}"
		return True
