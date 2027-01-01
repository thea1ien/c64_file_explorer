class PanelSync:
	"""Keeps both panels up to date when they show the same folder or the same disk image.

	Each panel holds its own copy of a mounted image. If one was changed and the other was not told, the other would
	not only show old files, but also save its old copy over the changed image the next time something is written there."""

	@staticmethod
	def _outer_first(panel):
		"""The images a panel has open, from the file on the computer to the innermost one."""
		chain = [panel["vfs_handler"]]
		while True:
			parent = getattr(chain[0], "parent_dhd_handler", None) or getattr(chain[0], "parent_vfs_handler", None)
			if not parent or parent in chain:
				return chain
			chain.insert(0, parent)

	@staticmethod
	def _image_path(panel):
		"""The file on the computer that holds the image open in a panel, or an empty text."""
		if not (panel.get("is_in_container") and panel.get("vfs_handler")):
			return ""
		name = getattr(PanelSync._outer_first(panel)[0], "archive_name", "") or ""
		if name and not os.path.isabs(name):
			name = os.path.join(panel.get("backed_host_path", ""), os.path.basename(name))
		return os.path.normcase(os.path.abspath(name)) if name else ""

	@staticmethod
	def _stamp(path):
		try:
			info = os.stat(path)
			return (info.st_mtime_ns, info.st_size)
		except OSError:
			return None

	@staticmethod
	def run(app_state):
		"""Called before each redraw. Looks for a change in one panel that the other one must show too."""
		left, right = app_state["left"], app_state["right"]
		seen = app_state.setdefault("_panel_sync", {})
		try:
			PanelSync._sync_images(left, right, seen)
			for panel, other, key in ((left, right, "left"), (right, left, "right")):
				# A new list means that the panel was just read again
				if panel.get("file_list") is not seen.get(key) and not panel.get("is_in_container"):
					PanelSync._sync_folder(app_state, panel, other, seen)
		except Exception as err: # Never lose the program over this: the panels can still be rescanned by hand
			app_state["command_buffer"] = f"ALERT: The other panel could not be refreshed ({err}). Rescan it before changing anything there."
		seen["left"], seen["right"] = left.get("file_list"), right.get("file_list")
		for key, panel in (("left_image", left), ("right_image", right)):
			path = PanelSync._image_path(panel)
			if seen.get(key, ("",))[0] != path:
				seen[key] = (path, bool(path) and os.path.isfile(path))

	# ------------------------------------------------------------------ folders on the computer

	@staticmethod
	def _reload(panel):
		"""Reads a panel again, but keeps the highlighted row and the selected files."""
		files, row = panel.get("file_list") or [], panel.get("highlight_index", 0)
		current = files[row].get("name") if 0 <= row < len(files) else None
		selected = {item.get("name") for item in files if item.get("selected")}
		FileCopyEngine._refresh_panel_view(panel)
		names = [item.get("name") for item in panel["file_list"]]
		for item in panel["file_list"]:
			if item.get("name") in selected:
				item["selected"] = True
		if not (row < len(names) and names[row] == current):
			row = names.index(current) if current in names else max(0, min(row, len(names) - 1))
		panel["highlight_index"] = row
		panel["top_visible_row"] = min(panel.get("top_visible_row", 0), row)
		panel.pop("_sel_anchor", None)

	@staticmethod
	def _nearest_folder(path):
		while path and not os.path.isdir(path) and os.path.dirname(path) != path:
			path = os.path.dirname(path)
		return path

	@staticmethod
	def _sync_folder(app_state, panel, other, seen):
		here = panel.get("current_path", "")
		if other.get("is_in_container"):
			path, was_there = seen.get("left_image" if other is app_state["left"] else "right_image", ("", False))
			if was_there and path == PanelSync._image_path(other) and not os.path.isfile(path):
				# Its image was deleted, renamed or moved. Saving from that panel would bring the old file back
				other["backed_host_path"] = PanelSync._nearest_folder(other.get("backed_host_path", ""))
				SharedVFSController.leave_container(other)
				app_state["command_buffer"] = f"{app_state.get('command_buffer', '')} The other panel closed '{os.path.basename(path)}', which is gone."
			return
		there = other.get("current_path", "")
		if there != "DRIVES://" and not os.path.isdir(there):
			other["current_path"] = other["backed_host_path"] = there = PanelSync._nearest_folder(there)
			PanelSync._reload(other)
		elif os.path.isdir(here) and os.path.isdir(there) and os.path.samefile(here, there) and other.get("file_list") is seen.get("left" if other is app_state["left"] else "right"):
			PanelSync._reload(other)

	# ------------------------------------------------------------------ the same image in both panels

	@staticmethod
	def _sync_images(left, right, seen):
		path = PanelSync._image_path(left)
		if not path or path != PanelSync._image_path(right):
			seen["shared"] = None
			return
		shared = (path, PanelSync._stamp(path))
		if shared == seen.get("shared") or shared[1] is None:
			return
		seen["shared"] = shared
		mine, yours = (FileCopyEngine._handler_bytes(PanelSync._outer_first(panel)[0]) for panel in (left, right))
		if mine is yours or mine is None or yours is None or mine == yours:
			return
		# The file tells which panel made the change. If neither copy matches it, another program wrote the file
		if FileCopyEngine._host_file_matches(path, mine):
			PanelSync._take_over(right, mine)
		elif FileCopyEngine._host_file_matches(path, yours):
			PanelSync._take_over(left, yours)

	@staticmethod
	def _replace(handler, data):
		"""Gives an open image new contents, without leaving the folder it shows."""
		handler = getattr(handler, "cbm_handler", handler)
		if isinstance(handler.payload, bytearray):
			handler.payload[:] = data
		else:
			handler.payload = bytearray(data)
		for name in ("virtual_sector_cache_pool", "track_geometry_offset_map", "sector_reports", "sector_header_ids", "problem_reads"):
			if hasattr(handler, name):
				getattr(handler, name).clear()
		handler.mount()
		PanelSync._leave_deleted_folder(handler)
		files = handler.list_directory()
		if isinstance(files, list):
			handler.file_list = files

	@staticmethod
	def _leave_deleted_folder(handler):
		"""Goes back up if the subdirectory or 1581 partition being shown was deleted in the other panel."""
		inner = getattr(handler, "dnp_h", None)
		if inner is not None:
			place, visited = (inner.current_track, inner.current_sector), set()
			while place != (1, 1) and place not in visited:
				visited.add(place)
				header = inner.read_virtual_sector(*place)
				parent = (header[34], header[35]) if header and len(header) > 35 else (0, 0)
				entries = TUIController.mine_dnp_entries(inner, *parent) if parent[0] else []
				if not any(
					item.get("is_directory") and item.get("name") != ".."
					and ((item.get("vfs_meta") or {}).get("track"), (item.get("vfs_meta") or {}).get("sector")) == place for item in entries
				):
					inner.current_track = inner.current_sector = 1
					inner.current_path = ""
					inner.history_stack = []
					handler.mount()
					return
				place = parent
		elif getattr(handler, "directory_history_stack", None):
			places = handler.directory_history_stack + [handler.current_dir_track]
			for depth in range(len(places) - 1):
				handler.current_dir_track = places[depth]
				if not any(
					(item.get("vfs_meta") or {}).get("is_1581_partition") and item["vfs_meta"].get("track") == places[depth + 1]
					for item in handler.list_directory()
				):
					handler.directory_history_stack = places[:depth]
					return
			handler.current_dir_track = places[-1]

	@staticmethod
	def _contents_in_parent(handler, parent):
		"""The bytes of a nested image in its changed parent, or None if it is no longer there."""
		if getattr(handler, "parent_dhd_handler", None) is parent:
			part = parent.partitions_registry.get(getattr(handler, "parent_partition_id", None))
			if not part:
				return None
			# The image types with a fixed size can be a little smaller than their partition
			inner = getattr(handler, "cbm_handler", handler)
			size = part["byte_length"] if hasattr(inner, "dnp_h") else len(FileCopyEngine._handler_bytes(inner))
			return bytes(parent.payload[part["byte_start"] : part["byte_start"] + size]).ljust(size, b"\x00")
		name = str(getattr(handler, "parent_vfs_name", "")).strip().upper()
		# Saving a nested image writes it as a new file, so it can start somewhere else now
		for item in getattr(parent, "file_list", None) or []:
			if str(item.get("name", "")).strip().upper() == name and not item.get("is_directory") and item.get("vfs_meta"):
				getattr(handler, "cbm_handler", handler).parent_vfs_meta = item["vfs_meta"]
				return bytes(parent.extract_file_bytes(item["vfs_meta"]))
		return None

	@staticmethod
	def _take_over(panel, data):
		"""Brings a panel's own copies of the open images up to date with the other panel's."""
		chain = PanelSync._outer_first(panel)
		PanelSync._replace(chain[0], data)
		for depth in range(1, len(chain)):
			old_type = getattr(chain[depth], "parent_dhd_handler", None) and chain[depth - 1].partitions_registry.get(getattr(chain[depth], "parent_partition_id", None))
			contents = PanelSync._contents_in_parent(chain[depth], chain[depth - 1])
			if contents is None or (old_type and PanelSync._is_other_type(chain[depth], old_type)):
				PanelSync._go_up_to(panel, chain[depth - 1])
				return
			PanelSync._replace(chain[depth], contents)
		PanelSync._reload(panel)

	@staticmethod
	def _is_other_type(handler, part):
		"""True if a partition number is now used for another kind of partition than the one that is open."""
		wanted = {"NAT": "DNP", "41": "D64", "71": "D71", "81": "D81", "C81": "D81"}.get(str(part.get("type_string", "")).strip())
		shown = getattr(getattr(handler, "cbm_handler", handler), "format_type", "")
		return bool(wanted) and shown != wanted

	@staticmethod
	def _go_up_to(panel, handler):
		"""Leaves an image that is gone, the same way as with the '..' entry."""
		view = {"panel": panel}
		for _ in range(64):
			if panel.get("vfs_handler") is handler or not panel.get("is_in_container"):
				break
			panel["highlight_index"] = 0
			if not (panel.get("file_list") and panel["file_list"][0].get("name") == ".."):
				panel["file_list"] = [{"name": "..", "is_directory": True, "type_display": "UP-DIR"}]
			SharedVFSController._activate_entry(view, "panel")
		if panel.get("vfs_handler") is not handler:
			SharedVFSController.leave_container(panel)
		else:
			PanelSync._reload(panel)
