import struct

class CMDPartitionManager:
	"""Create, Delete, and Defrag/Cleanup partitions on .d2m, .d4m, and .dhd containers."""

	FD_TYPES = [
		{"code": 0x01, "short": "NAT", "label": "CMD Native (NAT)",	 "fixed_cbm": None},
		{"code": 0x02, "short": "41",  "label": "1541 Emulation",	 "fixed_cbm": 684},
		{"code": 0x03, "short": "71",  "label": "1571 Emulation",	 "fixed_cbm": 1368},
		{"code": 0x04, "short": "81",  "label": "1581 Emulation",	 "fixed_cbm": 3200},
	]

	HD_TYPES = FD_TYPES + [
		{"code": 0x05, "short": "C81", "label": "CP/M 1581 (C81)",	 "fixed_cbm": 3200},
		{"code": 0x06, "short": "PRN", "label": "Printer Buffer",	 "fixed_cbm": None},
		{"code": 0x07, "short": "FOR", "label": "Foreign Partition", "fixed_cbm": None},
	]

	# Partition types the drive can start in (not SYSTEM, printer buffer or foreign)
	DEFAULT_CAPABLE_TYPES = (0x01, 0x02, 0x03, 0x04, 0x05)

	@staticmethod
	def is_cmd_pt_view(panel):
		if not panel or not panel.get("is_in_container"):
			return False
		if panel.get("read_only_container", False):
			return False
		h = panel.get("vfs_handler")
		if not h or getattr(h, "read_only", False):
			return False
		return getattr(h, "format_type", "") in ("D2M", "D4M", "DHD")

	@staticmethod
	def get_allowed_types(handler):
		fmt = getattr(handler, "format_type", "")
		return CMDPartitionManager.HD_TYPES if fmt == "DHD" else CMDPartitionManager.FD_TYPES

	@staticmethod
	def _get_table_geometry(handler):
		"""Returns (pt_base_offset, max_pt_sectors, usable_lba_start, usable_lba_end)."""
		fmt = getattr(handler, "format_type", "")
		raw = bytes(handler.payload)
		if fmt in ("D2M", "D4M"):
			t81 = 0x190000 if fmt == "D2M" else 0x320000
			max_lba = 3200 if fmt == "D2M" else 6400
			return t81 + 0x0800, 4, 0, max_lba

		# DHD: locate config_base_offset + part_table_lba_offset
		sig_idx = raw.find(b"CMD HD")
		cfg_base = (sig_idx - 0x1F0) if sig_idx >= 0x1F0 else 0x000400
		pt_rel_sec = struct.unpack(">H", raw[cfg_base + 0x1E6 : cfg_base + 0x1E8])[0]
		pt_base = (cfg_base - 0x400) + (pt_rel_sec * 256)
		sys_start = (cfg_base - 0x400) // 512
		sys_end = sys_start + 0x90
		max_lba = getattr(handler, "free_sectors_count", 0) // 2
		for p in getattr(handler, "partitions_registry", {}).values():
			if p.get("type_flag") not in (0x00, 0xFF):
				max_lba += int(p.get("blocks_count", 0))
		max_lba = max(max_lba, len(raw) // 512)
		return pt_base, 32, sys_end, max_lba

	@staticmethod
	def mark_default_partition(handler, device_block):
		"""Called on mount: finds the partition the drive starts in and flags its row in the listing.
		The device block stores that partition's number twice, at $E2 and $E3."""
		handler.device_block_offset = device_block
		stored = handler.payload[device_block + 0xE2]
		handler.default_partition_id = None
		for part_id, part in handler.partitions_registry.items():
			if part["number"] == stored and part["type_flag"] in CMDPartitionManager.DEFAULT_CAPABLE_TYPES:
				handler.default_partition_id = part_id
		for item in handler.file_list:
			item["is_default_partition"] = (
				handler.default_partition_id is not None and bool(item.get("is_virtual_container"))
				and item.get("sector") == handler.default_partition_id
			)

	@staticmethod
	def _store_default_number(handler, number):
		if isinstance(handler.payload, bytes):
			handler.payload = bytearray(handler.payload)
		dev = handler.device_block_offset
		handler.payload[dev + 0xE2] = number
		handler.payload[dev + 0xE3] = number

	@staticmethod
	def get_default_label(handler, room=99):
		"""Text for the bottom of a partition table panel, at most this long; empty for any other view."""
		if getattr(handler, "format_type", "") not in ("D2M", "D4M", "DHD") or not hasattr(handler, "default_partition_id"):
			return ""
		part = handler.partitions_registry.get(handler.default_partition_id)
		number = part["number"] if part else "NONE"
		device = CMDPartitionManager.get_device_number(handler)
		labels = [f"DEV: {device} >DEFAULT: {number}", f"DEV:{device} >DEF:{number}", f"DEV:{device} >{number}"] if device is not None else []
		return next((label for label in labels + [f">DEFAULT: {number}"] if len(label) <= room), "")

	# ------------------------------------------------------------------ the device number of a CMD HD

	DEVICE_NOTES = (
		"The number a real CMD HD has when it is switched on.",
		"The SWAP buttons on the drive only change it until the next reset.",
		"VICE ignores this: there it is the number you attach the image to.",
	)

	@staticmethod
	def parse_device_number(text):
		"""Returns the number that was typed, or None if it is outside of what CMD's HD-TOOLS allows."""
		return int(text) if text.isdigit() and 8 <= int(text) <= 29 else None

	@staticmethod
	def get_device_number(handler):
		"""Returns the device number a CMD HD starts with, or None for all else. (An FD drive has switches for it.)
		It is stored at $E1. A number with the high bit set at $E4 goes before it: a drive that stays swapped to 8 or 9."""
		if getattr(handler, "format_type", "") != "DHD" or not hasattr(handler, "device_block_offset"):
			return None
		block = bytes(handler.payload[handler.device_block_offset : handler.device_block_offset + 256])
		if block[0xF0:0xF8] != b"CMD HD  ":
			return None
		return block[0xE4] & 0x1F if block[0xE4] & 0x80 else block[0xE1]

	@staticmethod
	def set_device_number(handler, number):
		"""Changes the device number a CMD HD starts with, and flushes to disk."""
		if CMDPartitionManager.get_device_number(handler) is None or not 8 <= number <= 29:
			return False, "ERROR: The device number cannot be changed here."
		if isinstance(handler.payload, bytes):
			handler.payload = bytearray(handler.payload)
		for at in (0xE1, 0xE4):
			handler.payload[handler.device_block_offset + at] = number
		handler.is_dirty = True
		saved = handler.flush_dhd_to_disk()
		handler.mount()
		if not saved:
			return False, "ERROR: Could not save the new device number."
		return True, f"SUCCESS: The drive will start as device {number}."

	@staticmethod
	def get_default_choices(handler, exclude_id=None):
		"""Lists (part_id, text) for every partition the drive can start in, in table order."""
		choices = []
		for part_id, part in getattr(handler, "partitions_registry", {}).items():
			if part["type_flag"] not in CMDPartitionManager.DEFAULT_CAPABLE_TYPES or part_id == exclude_id:
				continue
			mark = ">" if part_id == getattr(handler, "default_partition_id", None) else " "
			choices.append((part_id, f"{mark}{part['number']:>3}  {part['name']:<16}  {part['type_string']:<4} {part['blocks_count'] * 2:>8} blocks"))
		return choices

	@staticmethod
	def set_default_partition(handler, part_id):
		"""Makes an existing partition the one the drive starts in, and flushes to disk."""
		part = getattr(handler, "partitions_registry", {}).get(part_id)
		if not part or part["type_flag"] not in CMDPartitionManager.DEFAULT_CAPABLE_TYPES:
			return False, "ERROR: That partition cannot be the default."
		CMDPartitionManager._store_default_number(handler, part["number"])
		handler.is_dirty = True
		saved = handler.flush_dhd_to_disk()
		handler.mount()
		if not saved:
			return False, "ERROR: Could not save the new default partition."
		return True, f"SUCCESS: Default partition is now {part['number']} '{part['name']}'."

	@staticmethod
	def needs_new_default(handler, part_id):
		"""True if deleting this partition removes the default while others could take its place."""
		return (
			part_id == getattr(handler, "default_partition_id", None)
			and bool(CMDPartitionManager.get_default_choices(handler, exclude_id=part_id))
		)

	@staticmethod
	def get_free_space_summary(handler):
		"""Returns (total_free_blocks, largest_contiguous_gap_blocks)."""
		pt_base, _, lba_min, lba_max = CMDPartitionManager._get_table_geometry(handler)
		fmt = getattr(handler, "format_type", "")
		occupied = []
		if fmt == "DHD" and lba_min > 0:
			occupied.append((0, lba_min))
		for p in getattr(handler, "partitions_registry", {}).values():
			tf = p.get("type_flag", 0)
			if tf in (0x00, 0xFF):
				continue
			s = int(p.get("start_lba", 0))
			ln = int(p.get("blocks_count", 0))
			if ln > 0:
				occupied.append((s, s + ln))
		occupied.sort()

		cursor = 0 if fmt == "DHD" else lba_min
		total_free = 0
		max_gap = 0
		for s, e in occupied:
			if s > cursor:
				gap = s - cursor
				total_free += gap
				if gap > max_gap:
					max_gap = gap
			cursor = max(cursor, e)
		if lba_max > cursor:
			gap = lba_max - cursor
			total_free += gap
			if gap > max_gap:
				max_gap = gap
		return total_free * 2, max_gap * 2

	@staticmethod
	def _find_contiguous_lba(handler, needed_blocks):
		"""Finds the lowest start_lba where needed_blocks fit without overlapping active partitions."""
		_, _, lba_min, lba_max = CMDPartitionManager._get_table_geometry(handler)
		fmt = getattr(handler, "format_type", "")
		occupied = []
		if fmt == "DHD" and lba_min > 0:
			occupied.append((0, lba_min))
		for p in getattr(handler, "partitions_registry", {}).values():
			tf = p.get("type_flag", 0)
			if tf in (0x00, 0xFF):
				continue
			s = int(p.get("start_lba", 0))
			ln = int(p.get("blocks_count", 0))
			if ln > 0:
				occupied.append((s, s + ln))
		occupied.sort()

		cursor = 0 if fmt == "DHD" else lba_min
		for s, e in occupied:
			if s - cursor >= needed_blocks:
				return cursor
			cursor = max(cursor, e)
		if lba_max - cursor >= needed_blocks:
			return cursor
		return -1
	@staticmethod

	def _format_partition_payload(type_short, part_name, blocks_count):
		"""Initializes valid Commodore filesystem structures inside newly allocated partition bytes."""
		lbl = (part_name or "NEW PART")[:16]
		if type_short == "41":
			return ImageCreatorEngine.build_d64_bytes(lbl, "2A")
		if type_short == "71":
			return ImageCreatorEngine.build_d71_bytes(lbl, "2A")
		if type_short in ("81", "C81"):
			return ImageCreatorEngine.build_d81_bytes(lbl, "3D")
		if type_short == "NAT":
			trks = max(2, min(255, int(blocks_count) // 128))
			return ImageCreatorEngine.build_dnp_bytes(lbl, "1H", trks)
		return b"\x00" * (int(blocks_count) * 512)

	@staticmethod
	def create_partition(handler, type_short, part_name, cbm_blocks_count):
		"""Creates a new partition in the first free slot & contiguous LBA gap, formats it, and flushes."""
		clean_name = str(part_name or "").strip().upper()[:16]
		if not clean_name:
			return False, "ERROR: Partition name cannot be empty."

		cbm_blks = int(cbm_blocks_count)
		if type_short == "NAT":
			# Native partitions align to 256-CBM-block (64KB / 128-LBA) tracks, min 512 CBM blocks (2 tracks)
			cbm_blks = max(512, min(65280, (cbm_blks // 256) * 256))
			blocks = cbm_blks // 2
		elif cbm_blks < 2:
			return False, "ERROR: Partition size must be >= 2 CBM blocks."
		else:
			blocks = (cbm_blks + 1) // 2

		start_lba = CMDPartitionManager._find_contiguous_lba(handler, blocks)
		if start_lba < 0:
			return False, f"ERROR: Not enough contiguous free blocks ({blocks * 2} CBM blocks needed)."

		pt_base, max_secs, _, _ = CMDPartitionManager._get_table_geometry(handler)
		if isinstance(handler.payload, bytes):
			handler.payload = bytearray(handler.payload)

		# Find first free slot (sec_i == 0, slot 0 is SYSTEM; all other slots with byte +2 == 0x00 are free)
		target_off = -1
		for sec_i in range(max_secs):
			for slot_i in range(8):
				if sec_i == 0 and slot_i == 0:
					continue
				off = pt_base + (sec_i * 256) + (slot_i * 32)
				if off + 32 <= len(handler.payload) and handler.payload[off + 2] == 0x00:
					target_off = off
					break
			if target_off != -1:
				break

		if target_off == -1:
			return False, "ERROR: Partition table is full (no free slots)."

		type_map = {t["short"]: t["code"] for t in CMDPartitionManager.HD_TYPES}
		p_code = type_map.get(type_short, 0x01)

		# The first usable partition in the table becomes the default
		if p_code in CMDPartitionManager.DEFAULT_CAPABLE_TYPES and not CMDPartitionManager.get_default_choices(handler):
			CMDPartitionManager._store_default_number(handler, (target_off - pt_base) // 32)

		# Extend dynamic DHD payload if new partition extends past current physical EOF
		end_byte = (start_lba + blocks) * 512
		if end_byte > len(handler.payload):
			handler.payload.extend(b"\x00" * (end_byte - len(handler.payload)))

		# Format and write partition data
		fmt_bytes = CMDPartitionManager._format_partition_payload(type_short, clean_name, blocks)
		b_start = start_lba * 512
		write_len = min(len(fmt_bytes), blocks * 512)
		handler.payload[b_start : b_start + write_len] = fmt_bytes[:write_len]

		# Stamp 32-byte partition table entry (keep bytes +0..+1 untouched so sector T/S links stay valid!)
		handler.payload[target_off + 2] = p_code
		handler.payload[target_off + 3 : target_off + 5] = b"\x00\x00"
		handler.payload[target_off + 5 : target_off + 21] = ImageCreatorEngine._petscii_pad(clean_name, 16, 0xA0)
		handler.payload[target_off + 21 : target_off + 24] = bytes([(start_lba >> 16) & 0xFF, (start_lba >> 8) & 0xFF, start_lba & 0xFF])
		handler.payload[target_off + 24 : target_off + 29] = b"\x00" * 5
		handler.payload[target_off + 29 : target_off + 32] = bytes([(blocks >> 16) & 0xFF, (blocks >> 8) & 0xFF, blocks & 0xFF])

		handler.is_dirty = True
		handler.flush_dhd_to_disk()
		handler.mount()
		return True, f"SUCCESS: Created {type_short} partition '{clean_name}' ({blocks * 2} CBM blocks)."

	@staticmethod
	def delete_partition(handler, part_id, new_default_id=None):
		"""Marks partition slot p_type = 0x00 (CMD scratch) and flushes to disk.
		Deleting the default partition needs new_default_id, unless no other partition can be the default."""
		part_info = getattr(handler, "partitions_registry", {}).get(int(part_id))
		if not part_info:
			return False, "ERROR: Invalid partition selection."
		if part_info.get("type_flag") == 0xFF or part_info.get("name") == "SYSTEM":
			return False, "LOCKOUT: Cannot delete the SYSTEM partition."

		was_default = int(part_id) == getattr(handler, "default_partition_id", None)
		new_default = None
		if CMDPartitionManager.needs_new_default(handler, int(part_id)):
			valid_ids = [c[0] for c in CMDPartitionManager.get_default_choices(handler, exclude_id=int(part_id))]
			if new_default_id not in valid_ids:
				return False, "ALERT: Choose a new default partition before deleting this one."
			new_default = handler.partitions_registry[new_default_id]

		pt_base, max_secs, _, _ = CMDPartitionManager._get_table_geometry(handler)
		if isinstance(handler.payload, bytes):
			handler.payload = bytearray(handler.payload)

		target_lba = int(part_info.get("start_lba", -1))
		target_name = part_info.get("name", "")
		found_off = -1
		for sec_i in range(max_secs):
			for slot_i in range(8):
				if sec_i == 0 and slot_i == 0:
					continue
				off = pt_base + (sec_i * 256) + (slot_i * 32)
				if off + 32 > len(handler.payload):
					continue
				p_type = handler.payload[off + 2]
				s_lba = (handler.payload[off + 21] << 16) | (handler.payload[off + 22] << 8) | handler.payload[off + 23]
				if p_type != 0x00 and s_lba == target_lba:
					found_off = off
					break
			if found_off != -1:
				break

		if found_off == -1:
			return False, f"ERROR: Could not locate '{target_name}' in partition table."

		handler.payload[found_off + 2] = 0x00
		if was_default:
			# With nothing left to start in, go back to 1, as on a newly made image
			CMDPartitionManager._store_default_number(handler, new_default["number"] if new_default else 1)
		handler.is_dirty = True
		handler.flush_dhd_to_disk()
		handler.mount()
		if new_default:
			return True, f"Deleted partition '{target_name}'. Default is now {new_default['number']} '{new_default['name']}'."
		return True, f"Deleted partition '{target_name}'."

	@staticmethod
	def _remap_default_partition(handler, new_numbers):
		"""Keeps the drive starting in the same partition after a renumber. The device block stores that
		number twice, at $E2 and $E3. If the partition no longer exists, the drive starts in partition 1."""
		if not new_numbers:
			return
		dev_block = handler.device_block_offset
		for off in (dev_block + 0xE2, dev_block + 0xE3):
			if handler.payload[off] != 0:
				handler.payload[off] = new_numbers.get(handler.payload[off], 1)

	@staticmethod
	def _repair_fd_signature(handler, pt_base):
		"""Older versions of this program wrote a TAB in the "CMD FD SERIES" signature of new D2M/D4M images,
		which makes a real FD drive answer 74 DRIVE NOT READY. Only that exact mistake is corrected."""
		if getattr(handler, "format_type", "") not in ("D2M", "D4M"):
			return False
		sig = pt_base - 0x300 + 0xF0
		if bytes(handler.payload[sig : sig + 16]) != b"CMD FD SERIES\x09  ":
			return False
		handler.payload[sig : sig + 16] = b"CMD FD SERIES   "
		return True

	@staticmethod
	def cleanup_partitions(handler):
		"""Compacts active user partitions into contiguous LBA space and rewrites the partition table.
		They are renumbered in disk order, as if they had just been created one after the other."""
		pt_base, max_secs, lba_min, _ = CMDPartitionManager._get_table_geometry(handler)
		if isinstance(handler.payload, bytes):
			handler.payload = bytearray(handler.payload)

		active_parts = []
		for sec_i in range(max_secs):
			for slot_i in range(8):
				if sec_i == 0 and slot_i == 0:
					continue
				off = pt_base + (sec_i * 256) + (slot_i * 32)
				if off + 32 > len(handler.payload):
					continue
				p_type = handler.payload[off + 2]
				if p_type in (0x00, 0xFF):
					continue
				raw_entry = bytearray(handler.payload[off : off + 32])
				s_lba = (raw_entry[21] << 16) | (raw_entry[22] << 8) | raw_entry[23]
				blks = (raw_entry[29] << 16) | (raw_entry[30] << 8) | raw_entry[31]
				if blks > 0:
					active_parts.append((s_lba, blks, raw_entry, sec_i * 8 + slot_i))

		active_parts.sort(key=lambda x: x[0])

		# Pack partitions sequentially from lowest available LBA (forward order guarantees safe non-overlapping shift)
		cursor_lba = lba_min
		moved_count = 0
		compacted_entries = []
		new_numbers = {} # Old partition number -> new one
		for old_lba, blks, raw_entry, old_number in active_parts:
			byte_len = blks * 512
			if old_lba != cursor_lba:
				src_b = old_lba * 512
				dst_b = cursor_lba * 512
				chunk = bytes(handler.payload[src_b : src_b + byte_len])
				handler.payload[dst_b : dst_b + byte_len] = chunk
				moved_count += 1
			raw_entry[21] = (cursor_lba >> 16) & 0xFF
			raw_entry[22] = (cursor_lba >> 8) & 0xFF
			raw_entry[23] = cursor_lba & 0xFF
			compacted_entries.append(raw_entry)
			new_numbers[old_number] = len(compacted_entries)
			cursor_lba += blks

		# Rewrite partition table slots cleanly while preserving sector T/S links (bytes +0..+1)
		entry_idx = 0
		for sec_i in range(max_secs):
			for slot_i in range(8):
				if sec_i == 0 and slot_i == 0:
					continue
				off = pt_base + (sec_i * 256) + (slot_i * 32)
				if off + 32 > len(handler.payload):
					continue
				if entry_idx < len(compacted_entries):
					handler.payload[off + 2 : off + 32] = compacted_entries[entry_idx][2:32]
					entry_idx += 1
				else:
					handler.payload[off + 2 : off + 32] = b"\x00" * 30
		CMDPartitionManager._remap_default_partition(handler, new_numbers)
		sig_note = " FD drive signature repaired." if CMDPartitionManager._repair_fd_signature(handler, pt_base) else ""

		handler.is_dirty = True
		handler.flush_dhd_to_disk()
		handler.mount()
		return True, f"Partition Cleanup complete ({moved_count} partition(s) compacted).{sig_note}"
