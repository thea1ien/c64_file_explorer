import os
import struct

class FileInfoEngine:
	"""Inspects file metadata, assumed C64 load/start/stop addresses, CBM file type/lock flags, and T/S chains."""

	CBM_TYPE_OPTIONS = [
		{"byte": 0x82, "label": "PRG  (Unlocked)"},
		{"byte": 0x81, "label": "SEQ  (Unlocked)"},
		{"byte": 0x83, "label": "USR  (Unlocked)"},
		{"byte": 0x84, "label": "REL  (Unlocked)"},
		{"byte": 0x80, "label": "DEL  (Scratched)"},
		{"byte": 0xC2, "label": ">PRG (Locked)"},
		{"byte": 0xC1, "label": ">SEQ (Locked)"},
		{"byte": 0xC3, "label": ">USR (Locked)"},
		{"byte": 0xC4, "label": ">REL (Locked)"},
		{"byte": 0xC0, "label": ">DEL (Locked)"},
	]

	@staticmethod
	def format_cbm_type_label(raw_byte):
		base_map = {0x00: "DEL", 0x01: "SEQ", 0x02: "PRG", 0x03: "USR", 0x04: "REL", 0x05: "CBM", 0x06: "DIR"}
		b = int(raw_byte) & 0xFF
		t_name = base_map.get(b & 0x0F, f"${b:02X}")
		prefix = ">" if (b & 0x40) else ("*" if not (b & 0x80) else "")
		return f"{prefix}{t_name}"

	@staticmethod
	def _read_sector_any(handler, track, sector):
		if hasattr(handler, "read_virtual_sector"):
			return handler.read_virtual_sector(track, sector)
		if hasattr(handler, "dnp_h") and hasattr(handler.dnp_h, "read_virtual_sector"):
			return handler.dnp_h.read_virtual_sector(track, sector)
		if hasattr(handler, "payload"):
			fmt = getattr(handler, "format_type", "D64")
			if fmt in ("D64", "G64"):
				off = ImageCreatorEngine._d64_sector_offset(track, sector)
				return handler.payload[off : off + 256]
			if fmt == "D71":
				t_off = 0
				for t in range(1, int(track)):
					t_off += ImageGeometryRegistry.get_sectors_in_track("D71", t)
				off = (t_off + int(sector)) * 256
				return handler.payload[off : off + 256]
			if fmt == "D81":
				off = (((int(track) - 1) * 40) + int(sector)) * 256
				return handler.payload[off : off + 256]
		return None

	@staticmethod
	def _write_sector_any(handler, track, sector, data_bytes):
		clean = bytes(data_bytes[:256].ljust(256, b"\x00"))
		if hasattr(handler, "write_virtual_sector"):
			return handler.write_virtual_sector(track, sector, clean)
		if hasattr(handler, "dnp_h") and hasattr(handler.dnp_h, "write_virtual_sector"):
			ok = handler.dnp_h.write_virtual_sector(track, sector, clean)
			if hasattr(handler, "dnp_h"):
				SubdirCreatorEngine._flush_dnp_to_parent(handler, handler.dnp_h)
			return ok
		if hasattr(handler, "payload") and isinstance(handler.payload, bytearray):
			fmt = getattr(handler, "format_type", "D64")
			off = -1
			if fmt in ("D64", "G64"):
				off = ImageCreatorEngine._d64_sector_offset(track, sector)
			elif fmt == "D71":
				t_off = 0
				for t in range(1, int(track)):
					t_off += ImageGeometryRegistry.get_sectors_in_track("D71", t)
				off = (t_off + int(sector)) * 256
			elif fmt == "D81":
				off = (((int(track) - 1) * 40) + int(sector)) * 256
			if 0 <= off and off + 256 <= len(handler.payload):
				handler.payload[off : off + 256] = clean
				handler.is_dirty = True
				if hasattr(handler, "parent_dhd_handler") and handler.parent_dhd_handler:
					p_dhd = handler.parent_dhd_handler
					p_info = p_dhd.partitions_registry.get(getattr(handler, "parent_partition_id", None))
					if p_info:
						bs, bl = p_info["byte_start"], p_info["byte_length"]
						p_dhd.payload[bs : bs + bl] = handler.payload[:bl]
						p_dhd.is_dirty = True
						p_dhd.flush_dhd_to_disk()
				elif getattr(handler, "parent_vfs_handler", None):
					handler.cascade_save_to_parent()
				elif getattr(handler, "archive_name", "") and os.path.isfile(os.path.abspath(handler.archive_name)):
					with open(os.path.abspath(handler.archive_name), "wb") as f_out:
						f_out.write(bytes(handler.payload))
				return True
		return False

	@staticmethod
	def inspect_selected_item(panel):
		"""Builds full metadata dictionary for the currently highlighted item in panel."""
		if not panel:
			return None
		fl = panel.get("file_list", [])
		hi = panel.get("highlight_index", 0)
		if not fl or hi >= len(fl):
			return None

		item = fl[hi]
		name = str(item.get("name", ""))
		if name == "..":
			return None

		is_in_vfs = bool(panel.get("is_in_container"))
		handler = panel.get("vfs_handler") if is_in_vfs else None
		fmt = getattr(handler, "format_type", "") if handler else "HOST"
		vfs_meta = item.get("vfs_meta") or {}
		is_dir = bool(item.get("is_directory"))
		is_cmd_part = fmt in ("D2M", "D4M", "DHD")

		raw_bytes = b""
		byte_size = 0
		cbm_blocks = 0
		raw_type_byte = None
		can_change_type = False
		can_trace_chain = False

		if not is_in_vfs:
			full_p = os.path.join(panel.get("current_path", ""), name)
			if os.path.isfile(full_p):
				byte_size = os.path.getsize(full_p)
				cbm_blocks = max(1, (byte_size + 253) // 254) if byte_size > 0 else 0
				try:
					with open(full_p, "rb") as f_in:
						raw_bytes = f_in.read(65536)
				except Exception:
					raw_bytes = b""
			else:
				is_dir = True
		elif is_cmd_part:
			cbm_blocks = int(item.get("size", 0))
			byte_size = cbm_blocks * 256
			is_dir = True
		else:
			can_trace_chain = (not is_dir) and int(vfs_meta.get("track", 0)) > 0
			raw_slot = vfs_meta.get("raw_slot")
			if raw_slot and len(raw_slot) >= 30:
				raw_type_byte = int(raw_slot[0])
				cbm_blocks = struct.unpack("<H", raw_slot[28:30])[0]
			else:
				d_t = int(vfs_meta.get("dir_track", 0))
				d_s = int(vfs_meta.get("dir_sector", 0))
				d_off = int(vfs_meta.get("dir_offset", -1))
				if d_t > 0 and d_off >= 2 and handler:
					sec_b = FileInfoEngine._read_sector_any(handler, d_t, d_s)
					if sec_b and d_off + 30 <= len(sec_b):
						raw_type_byte = int(sec_b[d_off])
						cbm_blocks = struct.unpack("<H", sec_b[d_off + 28 : d_off + 30])[0]

			is_ro = panel.get("read_only_container", False) or getattr(handler, "read_only", False)
			can_change_type = (
				(not is_ro)
				and (not is_dir)
				and fmt in ("D64", "G64", "D71", "D81", "DNP")
				and int(vfs_meta.get("dir_track", 0)) > 0
				and int(vfs_meta.get("dir_offset", -1)) >= 2
			)

			if handler and DirectoryLine.is_item(handler, item):
				can_trace_chain = False # A divider has no data of its own
			elif not is_dir and handler:
				try:
					raw_bytes = handler.extract_file_bytes(vfs_meta) or b""
					byte_size = len(raw_bytes)
					if cbm_blocks == 0 and byte_size > 0:
						cbm_blocks = max(1, (byte_size + 253) // 254)
				except Exception:
					raw_bytes = b""
					byte_size = cbm_blocks * 254

		# Assumed 16-bit little-endian load address & Start..End memory range
		if fmt.startswith(("CPM", "CP/M")):
			is_program = name.upper().endswith(".COM")
			load_str = "$0100 (256)" if is_program else "N/A (CP/M file)"
			range_str = f"$0100 - ${byte_size + 255:04X} ({byte_size} B)" if is_program and 0 < byte_size < 65280 else "N/A"
		elif not is_dir and len(raw_bytes) >= 2:
			load_addr = raw_bytes[0] | (raw_bytes[1] << 8)
			payload_len = max(0, len(raw_bytes) - 2)
			end_addr = load_addr + max(0, payload_len - 1)
			load_str = f"${load_addr:04X} ({load_addr})"
			if end_addr <= 0xFFFF:
				range_str = f"${load_addr:04X} - ${end_addr:04X} ({payload_len} payload B)"
			else:
				range_str = f"${load_addr:04X} - $FFFF+ (Exceeds 64KB RAM)"
		elif is_dir:
			load_str = "N/A (Directory / Partition)"
			range_str = "N/A"
		else:
			load_str = "N/A (< 2 bytes)"
			range_str = "N/A"

		if raw_type_byte is not None:
			type_str = f"{FileInfoEngine.format_cbm_type_label(raw_type_byte)} (${raw_type_byte:02X})"
		else:
			type_str = str(item.get("type_display", "FILE"))

		return {
			"name": name,
			"format": fmt,
			"is_dir": is_dir,
			"byte_size": byte_size,
			"cbm_blocks": cbm_blocks,
			"load_str": load_str,
			"range_str": range_str,
			"raw_type_byte": raw_type_byte,
			"type_str": type_str,
			"can_change_type": can_change_type,
			"can_trace_chain": can_trace_chain,
			"vfs_meta": vfs_meta,
			"handler": handler,
		}

	@staticmethod
	def change_cbm_file_type(panel, info_dict, new_type_byte):
		"""Updates the directory entry's file-type/lock byte in place and flushes to disk."""
		if not info_dict or not info_dict.get("can_change_type"):
			return False, "ERROR: File type cannot be modified on this media."
		handler = info_dict.get("handler")
		vfs_meta = info_dict.get("vfs_meta") or {}
		d_t = int(vfs_meta.get("dir_track", 0))
		d_s = int(vfs_meta.get("dir_sector", 0))
		d_off = int(vfs_meta.get("dir_offset", -1))
		if d_t <= 0 or d_off < 2 or not handler:
			return False, "ERROR: Directory slot coordinates unavailable."

		sec_b = FileInfoEngine._read_sector_any(handler, d_t, d_s)
		if not sec_b or d_off + 30 > len(sec_b):
			return False, "ERROR: Failed to read directory sector."

		mut_sec = bytearray(sec_b)
		mut_sec[d_off] = int(new_type_byte) & 0xFF
		ok = FileInfoEngine._write_sector_any(handler, d_t, d_s, mut_sec)
		if not ok:
			return False, "ERROR: Failed to write updated file type to disk."

		if hasattr(handler, "dnp_h"):
			SubdirCreatorEngine._flush_dnp_to_parent(handler, handler.dnp_h)
		if hasattr(handler, "list_directory"):
			panel["file_list"] = handler.list_directory()
		elif hasattr(handler, "dnp_h"):
			d_core = handler.dnp_h
			panel["file_list"] = TUIController.mine_dnp_entries(d_core, getattr(d_core, "current_track", 1), getattr(d_core, "current_sector", 1))
		FileCopyEngine._refresh_panel_view(panel)
		lbl = FileInfoEngine.format_cbm_type_label(new_type_byte)
		return True, f"SUCCESS: Changed '{info_dict['name']}' type to {lbl} (${int(new_type_byte):02X})."


	@staticmethod
	def trace_file_chain(info_dict):
		"""Walks the physical (Track, Sector) chain and detects any cyclic loop."""
		if not info_dict or not info_dict.get("can_trace_chain"):
			return [], None
		handler = info_dict.get("handler")
		vfs_meta = info_dict.get("vfs_meta") or {}
		cur_t = int(vfs_meta.get("track", 0))
		cur_s = int(vfs_meta.get("sector", 0))
		if cur_t <= 0 or not handler:
			return [], None

		chain = []
		visited = set()
		loop_ts = None

		while cur_t > 0:
			if (cur_t, cur_s) in visited:
				loop_ts = (cur_t, cur_s)
				break
			visited.add((cur_t, cur_s))
			chain.append((cur_t, cur_s))
			try:
				sec_b = FileInfoEngine._read_sector_any(handler, cur_t, cur_s)
			except Exception:
				break
			if not sec_b or len(sec_b) < 2:
				break
			nxt_t, nxt_s = int(sec_b[0]), int(sec_b[1])
			if nxt_t == 0:
				break
			cur_t, cur_s = nxt_t, nxt_s

		return chain, loop_ts
