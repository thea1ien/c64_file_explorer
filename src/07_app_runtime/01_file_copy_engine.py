import os
import re
import shutil

class FileCopyEngine:
	"""Cross-panel file copy orchestrator supporting Host <-> VFS and VFS <-> VFS."""

	@staticmethod
	def sanitize_for_host_os(cbm_name, file_type="PRG", respect_ext=True):
		"""Converts a 16-char CBM filename into a Windows/Linux-safe host filename."""
		clean = str(cbm_name).strip()
		# Restore leading underscores back to spaces, then strip outer whitespace
		clean = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", clean).strip()
		if not clean:
			clean = "UNTITLED"

		ext_map = {"PRG": ".prg", "SEQ": ".seq", "USR": ".usr", "REL": ".r00", "GSEQ": ".cvt", "VLIR": ".cvt"}
		target_ext = ext_map.get(str(file_type).upper(), ".prg")
		if target_ext in (".cvt", ".r00"):
			# GEOS files are always exported in Convert format and REL files as .R00, so the name must say so
			return clean if clean.lower().endswith(target_ext) else clean + target_ext
		if respect_ext and not clean.lower().endswith(tuple(ext_map.values())):
			clean += target_ext
		return clean

	@staticmethod
	def sanitize_for_cbm_vfs(host_name, respect_ext=True, default_type="PRG"):
		"""Converts a host filename into a 16-char PETSCII-safe CBM filename + file type."""
		base = os.path.basename(str(host_name)).strip()
		ftype = str(default_type).upper() if str(default_type).upper() in ("PRG", "SEQ", "USR") else "PRG"

		lower_b = base.lower()
		ext_types = {".prg": "PRG", ".seq": "SEQ", ".usr": "USR"}
		if respect_ext:
			for ext, mapped_t in ext_types.items():
				if lower_b.endswith(ext):
					ftype = mapped_t
					base = base[:-len(ext)]
					break

		# Convert underscores to spaces, replace double quotes with single quotes, clamp ASCII
		base = base.replace("_", " ").replace('"', "'")
		cbm_chars = []
		for ch in base:
			code = ord(ch)
			if 32 <= code <= 126:
				cbm_chars.append(ch.upper())
			else:
				cbm_chars.append("?")
		cbm_name = "".join(cbm_chars)[:16] or "UNTITLED"
		return cbm_name, ftype

	@staticmethod
	def is_unsupported_file(item):
		"""Checks if a VFS entry is a REL file without a record length: its records can't be told apart."""
		if RELEngine.is_rel(item) and not RELEngine.record_length(item):
			return (True, "the record length of this REL file is missing, so it can't be used.")
		return (False, "")

	@staticmethod
	def get_geos_label(handler, item):
		"""Returns 'VLIR' or 'GSEQ' if a VFS entry is a GEOS file (on a disk image or in a Wraptor archive), else None."""
		vfs_meta = item.get("vfs_meta") or {}
		if vfs_meta.get("is_geos"):
			return str(item.get("type_display", "")).upper()
		return GEOSEngine.file_label(handler, vfs_meta.get("raw_slot") or b"")

	@staticmethod
	def _sync_dnp_root_path(panel_dict):
		"""Drops a folder from the panel's path line once its DNP image is back at the root directory."""
		inner = getattr(panel_dict.get("vfs_handler"), "dnp_h", None)
		if inner and (inner.current_track, inner.current_sector) == (1, 1):
			base_path = panel_dict.get("active_partition_prefix") or f"VFS://{panel_dict.get('archive_root', '')}"
			if str(panel_dict.get("current_path", "")).startswith(base_path + "\\"):
				panel_dict["current_path"] = base_path

	@staticmethod
	def _refresh_panel_view(panel_dict):
		"""Refreshes the destination panel's file list and free space counter."""
		if panel_dict.get("is_in_container") and panel_dict.get("vfs_handler"):
			h = panel_dict["vfs_handler"]
			if hasattr(h, "mount"):
				h.mount()
			res_fl = h.list_directory()
			if isinstance(res_fl, list):
				h.file_list = res_fl
			FileCopyEngine._sync_dnp_root_path(panel_dict)
			panel_dict["file_list"] = getattr(h, "file_list", [])
			panel_dict["free_sectors_count"] = getattr(h, "free_sectors_count", 0)
			panel_dict["disk_label_msg"] = getattr(h, "disk_label_msg", panel_dict.get("disk_label_msg", ""))
			if panel_dict["file_list"]:
				for node in panel_dict["file_list"]:
					nm = node.get("name", "")
					if nm.startswith(" "):
						lead = len(nm) - len(nm.lstrip(" "))
						node["name"] = "_" * lead + nm.lstrip(" ")
		else:
			c_path = panel_dict.get("current_path", os.getcwd())
			panel_dict["file_list"] = HostSystemScanner.scan_directory(c_path)
			panel_dict["free_space_msg"] = TUIController.get_host_free_space_string(c_path)

	@staticmethod
	def refresh_after_host_change(app_state, side):
		"""Refreshes the panel, and the other one too if it shows the same folder on the computer."""
		panel, other = app_state[side], app_state["right" if side == "left" else "left"]
		FileCopyEngine._refresh_panel_view(panel)
		if panel.get("is_in_container") or other.get("is_in_container"):
			return
		here, there = panel.get("current_path", ""), other.get("current_path", "")
		if os.path.isdir(here) and os.path.isdir(there) and os.path.samefile(here, there):
			FileCopyEngine._refresh_panel_view(other)

	@staticmethod
	def _handler_bytes(handler):
		"""The image bytes currently held in memory by a mounted image."""
		inner = getattr(handler, "dnp_h", None)
		if inner is not None and hasattr(getattr(inner, "stream", None), "buffer"):
			return inner.stream.buffer
		return getattr(handler, "payload", None)

	@staticmethod
	def _matches_parent_copy(handler):
		"""True if the image (or partition) this one was opened from already holds the same bytes."""
		data = FileCopyEngine._handler_bytes(handler)
		p_dhd = getattr(handler, "parent_dhd_handler", None)
		if p_dhd:
			part = p_dhd.partitions_registry.get(getattr(handler, "parent_partition_id", None))
			if not part:
				return True
			size = min(len(data), part["byte_length"])
			start = part["byte_start"]
			return bytes(p_dhd.payload[start : start + size]) == bytes(data[:size])
		try:
			return bytes(handler.parent_vfs_handler.extract_file_bytes(handler.parent_vfs_meta)) == bytes(data)
		except Exception:
			return False

	@staticmethod
	def _host_file_matches(path, data):
		"""Compares a file on the computer with an image in memory, in pieces, as a .dhd can be very large."""
		if os.path.getsize(path) != len(data):
			return False
		view, pos = memoryview(data), 0
		with open(path, "rb") as f_in:
			while pos < len(data):
				chunk = f_in.read(1 << 20)
				if not chunk or chunk != view[pos : pos + len(chunk)]:
					return False
				pos += len(chunk)
		return True

	@staticmethod
	def _push_to_parent_or_host(handler, panel):
		if getattr(handler, "dnp_h", None) is not None:
			SubdirCreatorEngine._flush_dnp_to_parent(handler, handler.dnp_h)
		elif hasattr(handler, "flush_dhd_to_disk"):
			handler.flush_dhd_to_disk()
		else:
			DiskCopyEngine._flush_target_container(handler, panel)

	@staticmethod
	def save_pending_changes(panel, confirm_fn=None):
		"""Makes sure every image in the open chain, from the innermost out to the file on the computer, is saved.
		Changes are normally saved as they are made, so this usually finds nothing to do.
		Returns (ok, message); the message is empty if everything was already saved."""
		chain = [panel["vfs_handler"]]
		while True:
			parent = getattr(chain[-1], "parent_dhd_handler", None) or getattr(chain[-1], "parent_vfs_handler", None)
			if not parent:
				break
			chain.append(parent)
		if any(getattr(h, "read_only", False) for h in chain) or panel.get("read_only_container"):
			return True, ""

		outer = chain[-1]
		name = getattr(outer, "archive_name", "") or ""
		path = os.path.abspath(name)
		if name and not os.path.isfile(path):
			path = os.path.join(panel.get("backed_host_path", ""), os.path.basename(name))
		if not name or not os.path.isfile(path):
			return False, "NOT SAVED: the image file could not be found."
		label = os.path.basename(path)

		try:
			# If the file differs from what is open here, another program may have changed it: never overwrite it unasked
			outer_differs = not FileCopyEngine._host_file_matches(path, FileCopyEngine._handler_bytes(outer))
			if outer_differs and not (confirm_fn and confirm_fn(
				f"Warning: the file '{label}' is different from what is open here. Another program may have changed it. "
				"Save what is open here over it?"
			)):
				return False, "NOT SAVED. Mount the image again to see the file's contents."

			saved = outer_differs
			for handler in chain[:-1]:
				if not FileCopyEngine._matches_parent_copy(handler):
					FileCopyEngine._push_to_parent_or_host(handler, panel)
					saved = True
					if not FileCopyEngine._matches_parent_copy(handler):
						return False, "ERROR: Could not save into the image that holds this one."
			if saved:
				if not FileCopyEngine._host_file_matches(path, FileCopyEngine._handler_bytes(outer)):
					FileCopyEngine._push_to_parent_or_host(outer, panel)
				if not FileCopyEngine._host_file_matches(path, FileCopyEngine._handler_bytes(outer)):
					return False, f"ERROR: Could not save changes to '{label}'."
				return True, f"Saved changes to '{label}'."
		except OSError as err:
			return False, f"ERROR: Could not save changes to '{label}': {err.strerror}"
		return True, ""

	@staticmethod
	def rescan_panel(panel, side, confirm_fn=None):
		"""Saves anything not yet saved, then reloads the listing without leaving the current place."""
		files = panel.get("file_list", [])
		old_idx = panel.get("highlight_index", 0)
		old_name = files[old_idx].get("name") if old_idx < len(files) else None

		ok, note = True, ""
		if panel.get("is_in_container") and panel.get("vfs_handler"):
			ok, note = FileCopyEngine.save_pending_changes(panel, confirm_fn)
		FileCopyEngine._refresh_panel_view(panel)

		names = [f.get("name") for f in panel["file_list"]]
		same_place = old_idx < len(names) and names[old_idx] == old_name
		if not same_place:
			old_idx = names.index(old_name) if old_name in names else min(old_idx, max(0, len(names) - 1))
		panel["highlight_index"] = old_idx
		panel["top_visible_row"] = min(panel.get("top_visible_row", 0), old_idx)
		return f"Rescanned {side.upper()} panel. {note}".strip() if ok else note

	@staticmethod
	def _prompt_geos_disk_convert(app_state, disk_label="target disk"):
		"""Prompts the user in TUI or Pygame whether to convert a standard CBM disk to GEOS format.
		Returns: 'CONVERT', 'RAW', or 'CANCEL'
		"""
		msg1 = "Target disk is not GEOS-formatted."
		msg2 = "Convert to GEOS format (adds Border sector)?"
		msg3 = "[Y] Convert & Copy   [N] Copy Without Converting   [Esc] Cancel"

		# 1. Pygame Modal Prompt
		if "pygame" in sys.modules:
			pg = sys.modules["pygame"]
			surf = pg.display.get_surface()
			if surf is not None:
				sw, sh = surf.get_size()
				bw, bh = min(640, sw - 40), 170
				bx, by = (sw - bw) // 2, (sh - bh) // 2
				font = pg.font.SysFont("Consolas", 16, bold=True)
				overlay = pg.Surface((sw, sh), pg.SRCALPHA)
				overlay.fill((0, 0, 0, 160))
				surf.blit(overlay, (0, 0))
				pg.draw.rect(surf, (24, 34, 68), (bx, by, bw, bh))
				pg.draw.rect(surf, (130, 190, 255), (bx, by, bw, bh), 2)
				surf.blit(font.render("GEOS DISK CONVERSION", True, (255, 225, 110)), (bx + 20, by + 16))
				surf.blit(font.render(msg1, True, (235, 240, 255)), (bx + 20, by + 52))
				surf.blit(font.render(msg2, True, (235, 240, 255)), (bx + 20, by + 78))
				surf.blit(font.render(msg3, True, (140, 255, 170)), (bx + 20, by + 122))
				pg.display.flip()
				while True:
					ev = pg.event.wait()
					if ev.type == pg.QUIT:
						return "CANCEL"
					if ev.type == pg.MOUSEBUTTONDOWN and ev.button == 1 and by + 122 <= ev.pos[1] < by + 122 + font.get_linesize():
						column = (ev.pos[0] - bx - 20) * len(msg3) // font.size(msg3)[0]
						answer = {ord("y"): "CONVERT", ord("n"): "RAW", 27: "CANCEL"}.get(EditorMouse.choice_at(msg3, column))
						if answer:
							return answer
					if ev.type == pg.KEYDOWN:
						if ev.key in (pg.K_y, pg.K_RETURN):
							return "CONVERT"
						if ev.key == pg.K_n:
							return "RAW"
						if ev.key == pg.K_ESCAPE:
							return "CANCEL"

		# 2. Curses TUI Modal Prompt
		if "curses" in sys.modules:
			cs = sys.modules["curses"]
			try:
				scr = cs.initscr()
				max_y, max_x = scr.getmaxyx()
				bw = min(68, max_x - 4)
				bh = 7
				by, bx = max(1, (max_y - bh) // 2), max(1, (max_x - bw) // 2)
				win = cs.newwin(bh, bw, by, bx)
				win.keypad(True)
				win.box()
				win.addstr(1, 2, " GEOS DISK CONVERSION ", cs.A_BOLD)
				win.addstr(2, 2, msg1[: bw - 4])
				win.addstr(3, 2, msg2[: bw - 4])
				answers = "[Y] Convert  [N] No Convert  [Esc] Cancel"[: bw - 4]
				win.addstr(5, 2, answers, cs.A_BOLD)
				win.refresh()
				while True:
					ch = EditorMouse.text_choice(win, answers, bx + 2, by + 5)
					if ch in (ord("y"), ord("Y"), 10, 13):
						return "CONVERT"
					if ch in (ord("n"), ord("N")):
						return "RAW"
					if ch == 27:
						return "CANCEL"
			except Exception:
				pass

		return "CONVERT"

	@staticmethod
	def take_read_problems(handler):
		"""Returns a warning about unreadable sectors a disk image was read from since the last call, or an empty text."""
		take = getattr(handler, "take_read_problems", None)
		return take() if take else ""

	@staticmethod
	def is_damaged_on_disk(handler, vfs_meta):
		"""True if a file's chain of sectors on a disk image is broken, so that only part of it can be read."""
		fmt = getattr(handler, "format_type", "")
		track, sector = int(vfs_meta.get("track") or 0), int(vfs_meta.get("sector") or 0)
		if fmt not in ("D64", "G64", "D71", "D81", "DNP") or not track:
			return False
		max_track = {"D64": 40 if len(handler.payload) >= 196608 else 35, "G64": 42, "D71": 70, "D81": 80}.get(fmt, 255)
		visited = set()
		while track:
			if (track, sector) in visited or track > max_track or sector >= ImageGeometryRegistry.get_sectors_in_track(fmt, track):
				return True
			visited.add((track, sector))
			if fmt == "G64" and handler.get_cached_sector_bit_offset(track, sector) is None:
				return True
			if fmt != "G64" and (ImageGeometryRegistry.translate_ts_to_block_index(fmt, track, sector) + 1) * 256 > len(handler.payload):
				return True
			link = handler.read_virtual_sector(track, sector)
			track, sector = int(link[0]), int(link[1])
		return False

	@staticmethod
	def _replacement_fits(handler, name, data, as_geos, old_meta=None):
		"""True if data fits on the disk once the file with that name is gone. Checked before deleting the old one."""
		blocks = lambda size: max(1, (size + 253) // 254)
		needed = RELEngine.blocks_needed(handler, data) if isinstance(data, RELData) else blocks(len(data))
		parsed = GEOSEngine.parse_cvt(data) if as_geos else None
		if parsed:
			_, _, is_vlir, payload = parsed
			needed = 1 + (1 + sum(blocks(len(rec)) for _, rec in payload if rec is not None) if is_vlir else blocks(len(payload)))
		old = 0
		for item in handler.file_list:
			if item.get("vfs_meta") == old_meta if old_meta else item.get("name", "").replace("_", " ").rstrip().upper() == name.replace("_", " ").rstrip().upper():
				old = int(re.sub(r"\D", "", str(item.get("size_display", ""))) or 0)
				break
		bam = BAMManager(handler, bam_track=getattr(handler, "current_dir_track", getattr(handler, "default_dir_track", 18)))
		return needed <= bam.count_free_blocks() + old

	@staticmethod
	def _read_source(panel, item, default_type, damaged):
		"""Reads a file from a panel. Returns (data, type, ""), or (None, None, message) if it can't be copied.
		Names of files that are broken on their disk are added to damaged."""
		name = item.get("name", "UNTITLED")
		if not (panel.get("is_in_container") and panel.get("vfs_handler")):
			path = os.path.join(panel["current_path"], name)
			if not os.path.isfile(path):
				return None, None, ""
			try:
				with open(path, "rb") as f_in:
					return f_in.read(), default_type, ""
			except Exception as err:
				return None, None, f"READ ERROR '{name}': {err}"

		handler, vfs_meta = panel["vfs_handler"], item.get("vfs_meta") or {}
		blocked, reason = FileCopyEngine.is_unsupported_file(item)
		if blocked:
			return None, None, f"SKIPPED '{name}': {reason}"
		if DirectoryLine.is_item(handler, item):
			return None, None, f"SKIPPED '{name}': it is only a line in the directory."
		geos_label = FileCopyEngine.get_geos_label(handler, item)
		FileCopyEngine.take_read_problems(handler)
		try:
			if geos_label and not vfs_meta.get("is_geos"):
				raw_bytes = GEOSEngine.read_file(handler, vfs_meta["raw_slot"])
			else:
				raw_bytes = handler.extract_file_bytes(vfs_meta)
				if not geos_label and FileCopyEngine.is_damaged_on_disk(handler, vfs_meta):
					damaged.append(name)
			if FileCopyEngine.take_read_problems(handler) and name not in damaged:
				damaged.append(name)
		except Exception as err:
			return None, None, f"READ ERROR '{name}': {err}"
		if RELEngine.is_rel(item):
			return RELData.make(raw_bytes, RELEngine.record_length(item)), "REL", ""
		if getattr(handler, "has_pc_names", False):
			return raw_bytes, default_type, ""
		# "<" marks locked files and "*" unclosed ones
		return raw_bytes, geos_label or str(item.get("type_display", "PRG")).upper().lstrip("<*"), ""

	@staticmethod
	def _r00_bytes(item, records):
		"""A REL file in the form it has outside of Commodore disks."""
		vfs_meta = item.get("vfs_meta") or {}
		slot = vfs_meta.get("raw_slot")
		raw_name = bytes(slot[3:19]) if slot else bytes(vfs_meta.get("raw_name") or item.get("name", "").upper().encode("ascii", "replace"))
		return RELEngine.build_r00(raw_name.split(b"\xa0")[0], records)

	@staticmethod
	def _copy_to_cpm(app_state, src_panel, dst_panel, items, prompt_overwrite_fn, progress_fn):
		"""Copies files to a CP/M disk. Everything is read and checked first, so if it doesn't fit, the disk isn't changed."""
		cfg = ConfigurationManager.load_application_settings()
		respect_ext, default_type = cfg.get("respect_cbm_extensions", True), cfg.get("default_cbm_filetype", "PRG")
		disk = dst_panel["vfs_handler"]
		pc_names = not src_panel.get("is_in_container") or getattr(src_panel.get("vfs_handler"), "has_pc_names", False)
		ready, taken, damaged, notes = [], set(), [], []

		def show(step, name):
			if progress_fn:
				try:
					progress_fn(step, len(items), name)
				except Exception:
					pass

		for index, item in enumerate(items):
			show(index + 1, item.get("name", ""))
			data, ftype, problem = FileCopyEngine._read_source(src_panel, item, default_type, damaged)
			if data is None:
				notes.append(problem)
				continue
			if ftype == "REL":
				data = FileCopyEngine._r00_bytes(item, data)
			ending = {"REL": "R00", "GSEQ": "CVT", "VLIR": "CVT"}.get(ftype, "")
			name = CPMFileSystem.make_name(item["name"], "" if pc_names else ending or ftype, respect_ext or bool(ending), bool(ending) and not pc_names)
			name = disk.free_name(name, taken) if name in taken else name # Two long names can become the same
			if (0, name) in disk.files:
				choice = prompt_overwrite_fn(name) if prompt_overwrite_fn else "SKIP"
				if choice == "CANCEL":
					app_state["command_buffer"] = "Copy operation cancelled by user."
					return False
				if choice == "SKIP":
					notes.append(f"Skipped existing file '{name}'.")
					continue
			taken.add(name)
			ready.append((name, bytes(data)))

		problem = disk.space_problem([(name, len(data)) for name, data in ready])
		if problem:
			app_state["command_buffer"] = f"ERROR: {problem} Nothing was copied."
			return False
		copied = 0
		for index, (name, data) in enumerate(ready):
			show(index + 1, name)
			ok, message = disk.write_file(name, data)
			notes.append(message)
			if not ok:
				break
			copied += 1
		for node in src_panel.get("file_list", []):
			node.pop("selected", None)
		FileCopyEngine._refresh_panel_view(dst_panel)
		last = next((note for note in reversed(notes) if note), "Nothing to copy.")
		message = last if len(items) == 1 else f"Copied {copied}/{len(items)} file(s). {last}"
		if damaged and copied:
			message = f"WARNING: {len(damaged)} damaged on the source disk and may be incomplete or wrong, such as '{damaged[0]}'. {message}"
		app_state["command_buffer"] = message
		return copied > 0

	@staticmethod
	def execute_copy(app_state, prompt_overwrite_fn=None, progress_fn=None):
		"""Copies the highlighted/selected file(s) from the active panel to the opposite panel."""
		src_side = app_state.get("active_side", "left")
		dst_side = "right" if src_side == "left" else "left"
		src_panel = app_state[src_side]
		dst_panel = app_state[dst_side]

		files = src_panel.get("file_list", [])
		h_idx = src_panel.get("highlight_index", 0)
		if not files or h_idx >= len(files):
			app_state["command_buffer"] = "ALERT: No file selected to copy."
			return False

		selected_items = [f for f in files if f.get("selected") and f.get("name") != ".."]
		if not selected_items:
			cand = files[h_idx]
			if cand.get("name") == ".." or cand.get("is_directory"):
				app_state["command_buffer"] = "ALERT: Select a file (not a directory) to copy."
				return False
			selected_items = [cand]

		cfg = ConfigurationManager.load_application_settings()
		respect_ext = cfg.get("respect_cbm_extensions", True)
		default_type = cfg.get("default_cbm_filetype", "PRG")

		src_is_vfs = bool(src_panel.get("is_in_container") and src_panel.get("vfs_handler"))
		dst_is_vfs = bool(dst_panel.get("is_in_container") and dst_panel.get("vfs_handler"))
		src_handler = src_panel.get("vfs_handler")
		dst_handler = dst_panel.get("vfs_handler")
		src_pc_names = not src_is_vfs or getattr(src_handler, "has_pc_names", False)

		if dst_is_vfs:
			if getattr(dst_handler, "read_only", False) or dst_panel.get("read_only_container", False):
				app_state["command_buffer"] = "ERROR: Destination disk/archive is read-only."
				return False
			if not hasattr(dst_handler, "write_file"):
				fmt = getattr(dst_handler, "format_type", "UNKNOWN")
				app_state["command_buffer"] = f"ALERT: Write support for {fmt} is coming in Phase 2."
				return False

			if isinstance(dst_handler, CPMFileSystem):
				return FileCopyEngine._copy_to_cpm(app_state, src_panel, dst_panel, selected_items, prompt_overwrite_fn, progress_fn)

		# Check if any selected file is GEOS (GSEQ / VLIR) and target disk is not yet GEOS-formatted
		geos_convert_choice = None
		has_geos_item = src_is_vfs and any(FileCopyEngine.get_geos_label(src_handler, it) for it in selected_items)
		if dst_is_vfs and has_geos_item and hasattr(dst_handler, "is_geos_formatted") and not dst_handler.is_geos_formatted():
			geos_convert_choice = FileCopyEngine._prompt_geos_disk_convert(app_state)
			if geos_convert_choice == "CANCEL":
				app_state["command_buffer"] = "Copy operation cancelled by user."
				return False

		copied_count = 0
		damaged = []
		last_status = ""

		total_items = len(selected_items)
		for idx_item, item in enumerate(selected_items):
			item_name = item.get("name", "UNTITLED")
			if progress_fn:
				try:
					progress_fn(idx_item + 1, total_items, item_name)
				except Exception:
					pass

			vfs_meta = item.get("vfs_meta") or {}
			src_full_path = os.path.join(src_panel.get("current_path", ""), item_name)
			if src_is_vfs and dst_is_vfs and DirectoryLine.is_item(src_handler, item):
				ok, last_status = DirectoryLine.copy_to(dst_handler, bytes(vfs_meta["raw_slot"]))
				copied_count += ok
				if not ok and last_status.startswith("ERROR"):
					break
				continue
			raw_bytes, src_ftype, problem = FileCopyEngine._read_source(src_panel, item, default_type, damaged)
			if raw_bytes is None:
				last_status = problem or last_status
				continue

			if dst_is_vfs:
				r00 = RELEngine.parse_r00(item_name, raw_bytes) if src_pc_names else None
				if r00 is not None:
					raw_bytes, src_ftype = r00, "REL"
					stored_name = PETSCIIDecoder.decode_name(r00.raw_name).strip() or os.path.splitext(item_name)[0]
					cbm_name, cbm_type = FileCopyEngine.sanitize_for_cbm_vfs(stored_name, False, "PRG")
				elif not src_pc_names:
					cbm_name, cbm_type = FileCopyEngine.sanitize_for_cbm_vfs(item_name, False, src_ftype)
					cbm_type = src_ftype if src_ftype in ("PRG", "SEQ", "USR") else "PRG"
				else:
					cbm_name, cbm_type = FileCopyEngine.sanitize_for_cbm_vfs(item_name, respect_ext, default_type)

				# From disk to disk a name keeps its exact bytes. GEOS files keep theirs by themselves
				exact = None
				if src_ftype not in ("GSEQ", "VLIR") and all(getattr(disk, "format_type", "") in DirectoryLine.FORMATS for disk in (src_handler, dst_handler)):
					exact = bytes(vfs_meta.get("raw_slot") or b"")[3:19]
					exact = exact if len(exact) == 16 and exact.strip(b"\x00\x20\xA0") else None
				dup_check = dst_handler.check_target_for_duplicate_filename(cbm_name, force_replace=False, raw_name=exact)
				if dup_check.get("is_directory"):
					last_status = f"SKIPPED '{cbm_name}': a directory with that name already exists."
					continue
				if dup_check.get("exists"):
					choice = prompt_overwrite_fn(cbm_name) if prompt_overwrite_fn else "SKIP"
					if choice == "CANCEL":
						last_status = "Copy operation cancelled by user."
						break
					elif choice == "SKIP":
						last_status = f"Skipped existing file '{cbm_name}'."
						continue
					elif choice == "REPLACE":
						problem = RELEngine.size_problem(dst_handler, raw_bytes) if isinstance(raw_bytes, RELData) else ""
						if problem:
							last_status = f"ERROR: {problem} The old file was kept."
							break
						if not FileCopyEngine._replacement_fits(dst_handler, cbm_name, raw_bytes, src_ftype in ("GSEQ", "VLIR"), dup_check.get("meta")):
							last_status = f"ERROR: Not enough room to replace '{cbm_name}'. The old file was kept."
							break
						dst_handler.check_target_for_duplicate_filename(cbm_name, force_replace=True, raw_name=exact)
				used = DirectoryLine.places(dst_handler, True) if exact else []

				if src_ftype in ("GSEQ", "VLIR") and hasattr(dst_handler, "write_geos_file"):
					do_conv = (geos_convert_choice == "CONVERT")
					ok, msg = dst_handler.write_geos_file(cbm_name, raw_bytes, convert_disk=do_conv)
				elif isinstance(raw_bytes, RELData):
					ok, msg = RELEngine.write_file(dst_handler, cbm_name, raw_bytes)
				else:
					ok, msg = dst_handler.write_file(cbm_name, raw_bytes, cbm_type)
				last_status = msg
				if ok:
					copied_count += 1
					if exact:
						DirectoryLine.set_name(dst_handler, used, exact)
				else:
					break
			else:
				if src_is_vfs:
					host_out_name = FileCopyEngine.sanitize_for_host_os(item_name, src_ftype, respect_ext and not src_pc_names)
					if isinstance(raw_bytes, RELData):
						raw_bytes = FileCopyEngine._r00_bytes(item, raw_bytes)
				else:
					host_out_name = item_name
				dst_full_path = os.path.join(dst_panel["current_path"], host_out_name)
				if not src_is_vfs and os.path.exists(dst_full_path) and os.path.samefile(src_full_path, dst_full_path):
					last_status = f"SKIPPED '{item_name}': both panels show the same folder."
					continue
				if os.path.exists(dst_full_path):
					choice = prompt_overwrite_fn(host_out_name) if prompt_overwrite_fn else "SKIP"
					if choice == "CANCEL":
						last_status = "Copy operation cancelled by user."
						break
					elif choice == "SKIP":
						last_status = f"Skipped existing file '{host_out_name}'."
						continue
				try:
					with open(dst_full_path, "wb") as f_out:
						f_out.write(raw_bytes)
					copied_count += 1
					last_status = f"SUCCESS: Exported '{host_out_name}' ({len(raw_bytes)} bytes)."
				except Exception as w_err:
					last_status = f"WRITE ERROR '{host_out_name}': {w_err}"
					break

		for f_clr in src_panel.get("file_list", []):
			f_clr.pop("selected", None)
		FileCopyEngine._refresh_panel_view(dst_panel)
		app_state["command_buffer"] = last_status if len(selected_items) == 1 else f"Copied {copied_count}/{len(selected_items)} file(s). {last_status}"
		if damaged and copied_count:
			names = f"'{damaged[0]}' is" if len(damaged) == 1 else f"'{damaged[0]}' and {len(damaged) - 1} more are"
			app_state["command_buffer"] = f"WARNING: {names} damaged on the source disk and may be incomplete or wrong. {app_state['command_buffer']}"
		return copied_count > 0

