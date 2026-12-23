import os
import shutil

class FileDeleteEngine:
	"""Slot-exact C64 scratch + host file/directory delete with non-empty directory warnings."""

	@staticmethod
	def _inspect_vfs_dir_non_empty(handler, item):
		"""Returns True if a 1581 CBM sub-partition or DNP subdirectory has entries besides '..'."""
		fmt = getattr(handler, "format_type", "")
		meta = item.get("vfs_meta") or {}

		if fmt == "D81" and meta.get("is_1581_partition"):
			saved_t = getattr(handler, "current_dir_track", 40)
			try:
				handler.current_dir_track = int(meta.get("track", saved_t))
				entries = [e for e in handler.list_directory() if e.get("name") != ".."]
				return len(entries) > 0
			finally:
				handler.current_dir_track = saved_t
				handler.list_directory()

		if fmt == "DNP" or hasattr(handler, "dnp_h"):
			inner = getattr(handler, "dnp_h", handler)
			t, s = int(meta.get("track", 0)), int(meta.get("sector", 0))
			if t:
				entries = [e for e in TUIController.mine_dnp_entries(inner, t, s) if e.get("name") != ".."]
				return len(entries) > 0

		return False

	@staticmethod
	def _purge_vfs_directory_contents(handler, item):
		"""Recursively scratches nested files/subdirs inside a 1581 CBM partition or DNP folder."""
		fmt = getattr(handler, "format_type", "")
		meta = item.get("vfs_meta") or {}

		if fmt == "D81" and meta.get("is_1581_partition"):
			saved_t = getattr(handler, "current_dir_track", 40)
			try:
				handler.current_dir_track = int(meta.get("track", saved_t))
				children = [e for e in list(handler.list_directory()) if e.get("name") != ".."]
				for child in children:
					if child.get("is_directory"):
						FileDeleteEngine._purge_vfs_directory_contents(handler, child)
					handler.delete_virtual_file_by_meta(child.get("vfs_meta"))
			finally:
				handler.current_dir_track = saved_t
				handler.list_directory()
			return

		if fmt == "DNP" or hasattr(handler, "dnp_h"):
			inner = getattr(handler, "dnp_h", handler)
			t, s = int(meta.get("track", 0)), int(meta.get("sector", 0))
			if t:
				children = [e for e in TUIController.mine_dnp_entries(inner, t, s) if e.get("name") != ".."]
				for child in children:
					if child.get("is_directory"):
						FileDeleteEngine._purge_vfs_directory_contents(handler, child)
					handler.delete_virtual_file_by_meta(child.get("vfs_meta"))

	@staticmethod
	def execute_delete(app_state, confirm_fn=None):
		"""Deletes/scratches the selected or highlighted entries.
		confirm_fn(message_text) should return True for Yes, False for No.
		"""
		side = app_state.get("active_side", "left")
		panel = app_state[side]
		files = panel.get("file_list", [])
		h_idx = panel.get("highlight_index", 0)

		if not files or h_idx >= len(files):
			app_state["command_buffer"] = "ALERT: Nothing selected to delete."
			return False

		selected_items = [f for f in files if f.get("selected") and f.get("name") not in ("..", "SYSTEM")]
		is_batch = len(selected_items) > 0
		if not selected_items:
			cand = files[h_idx]
			if cand.get("name") == ".." or cand.get("type_display") == "SYSTEM":
				app_state["command_buffer"] = "ALERT: Cannot delete parent directory marker '..'."
				return False
			selected_items = [cand]

		cfg = ConfigurationManager.load_application_settings()
		skip_file_prompt = bool(cfg.get("disable_file_delete_warning", False))
		is_vfs = bool(panel.get("is_in_container") and panel.get("vfs_handler"))

		if is_vfs:
			handler = panel["vfs_handler"]
			if getattr(handler, "read_only", False) or panel.get("read_only_container", False):
				app_state["command_buffer"] = "ERROR: Container is read-only."
				return False
			if getattr(handler, "format_type", "") in ("DHD", "D2M", "D4M"):
				app_state["command_buffer"] = "ALERT: Partition table entries cannot be scratched here."
				return False
			if not hasattr(handler, "delete_virtual_file_by_meta"):
				app_state["command_buffer"] = f"ALERT: Scratch not supported for {getattr(handler, 'format_type', 'UNKNOWN')}."
				return False

			if is_batch:
				has_non_empty = any(
					it.get("is_directory") and FileDeleteEngine.inspect_vfs_dir_non_empty(handler, it)
					for it in selected_items
				)
				prompt_m = (
					f"Warning: {len(selected_items)} selected items include non-empty directories. Delete all?"
					if has_non_empty else f"Scratch {len(selected_items)} selected items from disk image?"
				)
				if confirm_fn and not confirm_fn(prompt_m):
					app_state["command_buffer"] = "Batch delete cancelled."
					return False

			deleted_cnt = 0
			for item in selected_items:
				name = item.get("name", "")
				is_dir = bool(item.get("is_directory"))
				if is_dir:
					non_empty = FileDeleteEngine.inspect_vfs_dir_non_empty(handler, item)
					if not is_batch:
						msg = (
							f"Warning, directory '{name}' is not empty. Deleting will lose all files inside. Are you sure?"
							if non_empty else f"Delete directory '{name}'?"
						)
						if confirm_fn and not confirm_fn(msg):
							app_state["command_buffer"] = "Delete cancelled."
							return False
					if non_empty:
						FileDeleteEngine.purge_vfs_directory_contents(handler, item)
				elif not is_batch:
					if not skip_file_prompt and confirm_fn:
						if not confirm_fn(f"Scratch '{name}' from disk image?"):
							app_state["command_buffer"] = "Delete cancelled."
							return False

				if handler.delete_virtual_file_by_meta(item.get("vfs_meta")):
					deleted_cnt += 1
				elif not is_batch:
					app_state["command_buffer"] = f"ERROR: Could not scratch '{name}'."
					return False

			FileCopyEngine._refresh_panel_view(panel)
			panel["highlight_index"] = min(h_idx, max(0, len(panel["file_list"]) - 1))
			app_state["command_buffer"] = (
				f"Scratched '{selected_items[0].get('name', '')}'."
				if not is_batch else f"Scratched {deleted_cnt}/{len(selected_items)} selected item(s)."
			)
			return deleted_cnt > 0

		# Host OS file / directory delete
		if is_batch:
			has_non_empty = False
			for it in selected_items:
				fp = os.path.join(panel.get("current_path", ""), it.get("name", ""))
				if os.path.isdir(fp):
					try:
						if len(os.listdir(fp)) > 0:
							has_non_empty = True
					except OSError:
						has_non_empty = True
			prompt_m = (
				f"Warning: {len(selected_items)} selected items include non-empty folders. Delete all?"
				if has_non_empty else f"Delete {len(selected_items)} selected items?"
			)
			if confirm_fn and not confirm_fn(prompt_m):
				app_state["command_buffer"] = "Batch delete cancelled."
				return False

		deleted_cnt = 0
		for item in selected_items:
			name = item.get("name", "")
			full_path = os.path.join(panel.get("current_path", ""), name)
			if not os.path.exists(full_path):
				if not is_batch:
					app_state["command_buffer"] = f"ERROR: '{name}' not found."
					return False
				continue

			if os.path.isdir(full_path):
				try:
					non_empty = len(os.listdir(full_path)) > 0
				except OSError:
					non_empty = True
				if not is_batch:
					msg = (
						f"Warning, directory '{name}' is not empty. Deleting will lose all files inside. Are you sure?"
						if non_empty else f"Delete directory '{name}'?"
					)
					if confirm_fn and not confirm_fn(msg):
						app_state["command_buffer"] = "Delete cancelled."
						return False
				try:
					shutil.rmtree(full_path) if non_empty else os.rmdir(full_path)
					deleted_cnt += 1
				except Exception as err:
					if not is_batch:
						app_state["command_buffer"] = f"DELETE ERROR: {err}"
						return False
			else:
				if not is_batch and not skip_file_prompt and confirm_fn:
					if not confirm_fn(f"Delete '{name}'?"):
						app_state["command_buffer"] = "Delete cancelled."
						return False
				try:
					os.remove(full_path)
					deleted_cnt += 1
				except Exception as err:
					if not is_batch:
						app_state["command_buffer"] = f"DELETE ERROR: {err}"
						return False

		FileCopyEngine._refresh_panel_view(panel)
		panel["highlight_index"] = min(h_idx, max(0, len(panel["file_list"]) - 1))
		app_state["command_buffer"] = (
			f"Deleted '{selected_items[0].get('name', '')}'."
			if not is_batch else f"Deleted {deleted_cnt}/{len(selected_items)} selected item(s)."
		)
		return deleted_cnt > 0
