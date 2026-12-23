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

		ext_map = {"PRG": ".prg", "SEQ": ".seq", "USR": ".usr", "REL": ".rel"}
		target_ext = ext_map.get(str(file_type).upper(), ".prg")
		if respect_ext and not clean.lower().endswith(tuple(ext_map.values())):
			clean += target_ext
		return clean

	@staticmethod
	def sanitize_for_cbm_vfs(host_name, respect_ext=True, default_type="PRG"):
		"""Converts a host filename into a 16-char PETSCII-safe CBM filename + file type."""
		base = os.path.basename(str(host_name)).strip()
		ftype = str(default_type).upper() if str(default_type).upper() in ("PRG", "SEQ", "USR") else "PRG"

		lower_b = base.lower()
		ext_types = {".prg": "PRG", ".seq": "SEQ", ".usr": "USR", ".rel": "REL"}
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
	def is_geos_or_unsupported_file(item):
		"""Checks if a VFS entry is a REL file or a GEOS USR file (Info Block / VLIR)."""
		ftype = str(item.get("type_display", "")).upper()
		if ftype == "REL":
			return (True, "REL files require a container (.LNX/.WRA) and cannot be copied flat.")

		vfs_meta = item.get("vfs_meta") or {}
		raw_slot = vfs_meta.get("raw_slot")
		if ftype == "USR" and raw_slot and len(raw_slot) >= 24:
			# Directory slot bytes 21-22 = Info Block T/S, byte 23 = GEOS file structure (0=Seq, 1=VLIR), byte 24 = GEOS type
			info_t, info_s = raw_slot[21], raw_slot[22]
			geos_type = raw_slot[24]
			if info_t != 0 and geos_type != 0:
				return (True, "GEOS USR files require a container (.CVT/.WRA) to preserve Info/VLIR blocks.")
		return (False, "")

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
	def execute_copy(app_state, prompt_overwrite_fn=None, progress_fn=None):
		"""Copies the highlighted/selected file(s) from the active panel to the opposite panel.
		prompt_overwrite_fn(filename) should return 'REPLACE', 'SKIP', or 'CANCEL'.
		"""
		src_side = app_state.get("active_side", "left")
		dst_side = "right" if src_side == "left" else "left"
		src_panel = app_state[src_side]
		dst_panel = app_state[dst_side]

		files = src_panel.get("file_list", [])
		h_idx = src_panel.get("highlight_index", 0)
		if not files or h_idx >= len(files):
			app_state["command_buffer"] = "ALERT: No file selected to copy."
			return False

		# Support multi-selected items if marked, otherwise copy current highlighted item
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

		if dst_is_vfs:
			if getattr(dst_handler, "read_only", False) or dst_panel.get("read_only_container", False):
				app_state["command_buffer"] = "ERROR: Destination disk/archive is read-only."
				return False
			if not hasattr(dst_handler, "write_file"):
				fmt = getattr(dst_handler, "format_type", "UNKNOWN")
				app_state["command_buffer"] = f"ALERT: Write support for {fmt} is coming in Phase 2."
				return False

		copied_count = 0
		last_status = ""

		total_items = len(selected_items)
		for idx_item, item in enumerate(selected_items):
			item_name = item.get("name", "UNTITLED")
			if progress_fn:
				try:
					progress_fn(idx_item + 1, total_items, item_name)
				except Exception:
					pass

			# 1. Extract source bytes & file type
			if src_is_vfs:
				blocked, reason = FileCopyEngine.is_geos_or_unsupported_file(item)
				if blocked:
					last_status = f"SKIPPED '{item_name}': {reason}"
					continue
				try:
					raw_bytes = src_handler.extract_file_bytes(item.get("vfs_meta", {}))
				except Exception as err:
					last_status = f"READ ERROR '{item_name}': {err}"
					continue
				src_ftype = str(item.get("type_display", "PRG")).upper()
			else:
				src_full_path = os.path.join(src_panel["current_path"], item_name)
				if not os.path.isfile(src_full_path):
					continue
				try:
					with open(src_full_path, "rb") as f_in:
						raw_bytes = f_in.read()
				except Exception as err:
					last_status = f"READ ERROR '{item_name}': {err}"
					continue
				src_ftype = default_type

			# 2. Write to Destination (VFS or Host OS)
			if dst_is_vfs:
				if src_is_vfs:
					cbm_name, cbm_type = FileCopyEngine.sanitize_for_cbm_vfs(item_name, False, src_ftype)
					cbm_type = src_ftype if src_ftype in ("PRG", "SEQ", "USR") else "PRG"
				else:
					cbm_name, cbm_type = FileCopyEngine.sanitize_for_cbm_vfs(item_name, respect_ext, default_type)

				dup_check = dst_handler.check_target_for_duplicate_filename(cbm_name, force_replace=False)
				if dup_check.get("exists"):
					choice = prompt_overwrite_fn(cbm_name) if prompt_overwrite_fn else "SKIP"
					if choice == "CANCEL":
						last_status = "Copy operation cancelled by user."
						break
					elif choice == "SKIP":
						last_status = f"Skipped existing file '{cbm_name}'."
						continue
					elif choice == "REPLACE":
						dst_handler.check_target_for_duplicate_filename(cbm_name, force_replace=True)

				ok, msg = dst_handler.write_file(cbm_name, raw_bytes, cbm_type)
				last_status = msg
				if ok:
					copied_count += 1
				else:
					break
			else:
				host_out_name = FileCopyEngine.sanitize_for_host_os(item_name, src_ftype, respect_ext)
				dst_full_path = os.path.join(dst_panel["current_path"], host_out_name)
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
		return copied_count > 0
