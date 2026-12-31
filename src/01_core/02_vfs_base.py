class SharedVFSController:
	"""Master Operations Engine: Houses the definitive, bug-free disk handling 
	and path manipulation routines shared equally by both TUI and Pygame frontends.
	"""
	@staticmethod
	def run_command_menu(app_state, item_idx, progress_fn=None):
		"""The Command menu of both interfaces: mounts the highlighted archive or disk image."""
		app_state["menu_mode"] = "PANELS"
		if item_idx != 0:
			app_state["command_buffer"] = "Run Script Macro is not available yet."
			return
		side = app_state.get("active_side", "left")
		panel = app_state[side]
		files = panel.get("file_list") or []
		row = panel.get("highlight_index", 0)
		item = files[row] if 0 <= row < len(files) else {}
		name = item.get("name", "")
		mountable = not item.get("is_directory") and name != ".." and (
			VFSDriverRegistry.is_supported(name) or CPMArchivePlugin.is_packed_item(panel, item) or ZipCodeEngine.parse_sixpack_zipcode_name(name) or ZipCodeEngine.parse_standard_zipcode_name(name)
		)
		if mountable:
			SharedVFSController.execute_file_activation(app_state, side, progress_fn)
		else:
			app_state["command_buffer"] = "ERROR: Highlight a disk image or archive first, then choose Mount Archive."

	@staticmethod
	def leave_container(panel):
		"""Takes a panel straight out of all mounted images, back to the folder on this computer."""
		panel["current_path"] = panel.get("backed_host_path", os.getcwd())
		panel["file_list"] = HostSystemScanner.scan_directory(panel["current_path"])
		panel["free_space_msg"] = TUIController.get_host_free_space_string(panel["current_path"])
		panel["is_in_container"] = False
		panel["read_only_container"] = False
		panel["no_sector_editor"] = False
		panel["active_partition_prefix"] = ""
		panel["vfs_handler"] = None
		panel["disk_label_msg"] = None
		panel["highlight_index"] = 0
		panel["top_visible_row"] = 0

	@staticmethod
	def _sync_dnp_header_label(panel, app_state, inner_h):
		hdr_sec = inner_h.read_virtual_sector(inner_h.current_track, inner_h.current_sector)
		if hdr_sec and len(hdr_sec) >= 28:
			lbl_chars = [chr(b) if 32 <= b <= 126 else " " for b in hdr_sec[4:20]]
			id_chars = [chr(b) if 32 <= b <= 126 else " " for b in hdr_sec[22:27]]
			lbl_str = "".join(lbl_chars).ljust(16)[:16]
			id_str = "".join(id_chars).strip() or "1H"
			msg = f'0 "{lbl_str}" {id_str}'
			panel["disk_label_msg"] = msg
			if "active_panel" in app_state and app_state["active_panel"] in app_state:
				app_state[app_state["active_panel"]]["disk_label_msg"] = msg

	@staticmethod
	def execute_file_activation(app_state, side_key, progress_fn=None):
		"""Opens the highlighted entry. If that mounts a CP/M disk, the message says so."""
		panel = app_state[side_key]
		before = panel.get("vfs_handler") if panel.get("is_in_container") else None
		result = SharedVFSController._activate_entry(app_state, side_key, progress_fn)
		handler = panel.get("vfs_handler") if panel.get("is_in_container") else None
		if handler is not None and handler is not before:
			note = CPMFileSystem.mount_note(panel)
			if note:
				app_state["command_buffer"] = note
		return result

	@staticmethod
	def _activate_entry(app_state, side_key, progress_fn=None):
		"""Unified router handling Enter/Return operations across all interface modes."""
		panel = app_state[side_key]
		files = panel.get("file_list", [])
		if not files:
			return False
			
		highlighted_idx = panel.get("highlight_index", 0)
		if highlighted_idx >= len(files):
			return False
			
		sel_item = files[highlighted_idx]
		# === INTERCEPT GATEWAY: DETECT MASTER CMD STORAGE CONTAINER (.DHD/.D2M/.D4M) PARTITIONS ===
		handler = panel.get("vfs_handler")
		if handler and getattr(handler, "format_type", "") in ["DHD", "D2M", "D4M"]:
			
			# SCENARIO A: BACK OUT OF A NESTED PARTITION TO RETURN TO THE MASTER TABLE VIEW
			if sel_item["name"] == "..":
				if hasattr(handler, "parent_dhd_handler") and handler.parent_dhd_handler:
					parent_container = handler.parent_dhd_handler
					
					panel["vfs_handler"] = parent_container
					panel["file_list"] = parent_container.file_list
					panel["disk_label_msg"] = getattr(parent_container, "disk_label_msg", f"12 \"{parent_container.format_type} SYSTEM\"")
					panel["free_sectors_count"] = getattr(parent_container, "free_sectors_count", 0)
					panel["active_partition_prefix"] = ""
					panel["current_path"] = f"VFS://{panel.get('archive_root', '')}"
					if "active_panel" in app_state and app_state["active_panel"] in app_state:
						target_panel_state = app_state[app_state["active_panel"]]
						target_panel_state["vfs_handler"] = parent_container
						target_panel_state["file_list"] = parent_container.file_list
						target_panel_state["disk_label_msg"] = panel["disk_label_msg"]
						target_panel_state["free_sectors_count"] = panel["free_sectors_count"]
						target_panel_state["active_partition_prefix"] = ""
						target_panel_state["current_path"] = panel["current_path"]

					panel["highlight_index"] = 0
					panel["top_visible_row"] = 0
					return True
					
			# SCENARIO B: DIVE FORWARD INTO A VALID PARTITION SLOT (NAT, 41, 71, 81, C81)
			else:
				nested_res = handler.navigate_forward(sel_item["track"], sel_item["sector"], sel_item["name"])
				
				if isinstance(nested_res, str):
					# An explicit lockout warning banner or error string was returned from our gatekeeper bounds rules
					app_state["command_buffer"] = nested_res
					return True
				elif nested_res is not None:
					# SUCCESS: Swap out the panel's active virtual file system driver object with the nested handler
					panel["vfs_handler"] = nested_res
					panel["file_list"] = nested_res.file_list
					panel["disk_label_msg"] = getattr(nested_res, "disk_label_msg", panel.get("disk_label_msg", ""))
					panel["free_sectors_count"] = getattr(nested_res, "free_sectors_count", 0)
					part_num = int(sel_item.get("sector", 0))
					part_clean = str(sel_item.get("name", "")).strip()
					part_prefix = f"VFS://{panel.get('archive_root', '')}/{part_num:03d}-{part_clean}"
					panel["active_partition_prefix"] = part_prefix
					panel["current_path"] = part_prefix
					if "active_panel" in app_state and app_state["active_panel"] in app_state:
						target_panel_state = app_state[app_state["active_panel"]]
						target_panel_state["vfs_handler"] = nested_res
						target_panel_state["file_list"] = nested_res.file_list
						target_panel_state["disk_label_msg"] = panel["disk_label_msg"]
						target_panel_state["free_sectors_count"] = panel["free_sectors_count"]
						target_panel_state["active_partition_prefix"] = part_prefix
						target_panel_state["current_path"] = part_prefix
					panel["highlight_index"] = 0
					panel["top_visible_row"] = 0
					return True

		# === INTERCEPT GATEWAY: DETECT 1581 SUBDIRECTORY PARTITIONS ===
		vfs_meta = sel_item.get("vfs_meta", {})
		# FIXED: Added a NoneType guard to shield against root unmounting rows!
		if (vfs_meta and vfs_meta.get("is_1581_partition")) or sel_item.get("type_display") == "UP-DIR":
			handler = panel.get("vfs_handler")
			if handler and getattr(handler, "format_type", "") == "D81":
				
				# SCENARIO A: User selected the back-out UP-DIR entry hook
				if sel_item["name"] == "..":
					if hasattr(handler, "directory_history_stack") and handler.directory_history_stack:
						# Pop the previous directory track state out of the breadcrumb pool
						previous_t = handler.directory_history_stack.pop()
						handler.current_dir_track = previous_t
						
						# Run directory listing to dynamically compute the parent's file list, labels, and BAM!
						new_file_list = handler.list_directory()
						
						# FORCE SYNCHRONIZATION: Force-feed the fresh data directly into the global UI panel arrays!
						panel["file_list"] = new_file_list
						panel["disk_label_msg"] = getattr(handler, "disk_label_msg", panel.get("disk_label_msg", ""))
						panel["free_sectors_count"] = getattr(handler, "free_sectors_count", 0)
						
						# Sync the mirror tracking keys inside app_state to prevent refresh overrides
						if "active_panel" in app_state and app_state["active_panel"] in app_state:
							target_panel = app_state[app_state["active_panel"]]
							target_panel["file_list"] = new_file_list
							target_panel["disk_label_msg"] = panel["disk_label_msg"]
							target_panel["free_sectors_count"] = panel["free_sectors_count"]
						
						panel["highlight_index"] = 0
						panel["top_visible_row"] = 0
						return True
						
				# SCENARIO B: User selected a nested folder directory entry to jump inside
				else:
					target_t = int(vfs_meta.get("track", 40))
					
					if not hasattr(handler, "directory_history_stack"):
						handler.directory_history_stack = []
						
					# Freeze our current track onto the stack before diving into the subfolder
					handler.directory_history_stack.append(handler.current_dir_track)
					
					# Focus the driver on the partition's starting directory track layout block
					handler.current_dir_track = target_t
					
					# Run directory listing to dynamically compute the partition's file list, labels, and BAM!
					new_file_list = handler.list_directory()
					
					# FORCE SYNCHRONIZATION: Overwrite the static panel states completely with the partition's metrics!
					panel["file_list"] = new_file_list
					panel["disk_label_msg"] = getattr(handler, "disk_label_msg", panel.get("disk_label_msg", ""))
					panel["free_sectors_count"] = getattr(handler, "free_sectors_count", 0)
					
					# Sync the mirror tracking keys inside app_state to protect against background refresh loops
					if "active_panel" in app_state and app_state["active_panel"] in app_state:
						target_panel = app_state[app_state["active_panel"]]
						target_panel["file_list"] = new_file_list
						target_panel["disk_label_msg"] = panel["disk_label_msg"]
						target_panel["free_sectors_count"] = panel["free_sectors_count"]
					
					panel["highlight_index"] = 0
					panel["top_visible_row"] = 0
					return True

		# === INTERCEPT GATEWAY: FOLDERS INSIDE A ZIP ARCHIVE ===
		if handler and getattr(handler, "format_type", "") == "ZIP" and handler.change_folder(sel_item):
			panel["file_list"] = handler.file_list
			panel["current_path"] = handler.panel_path()
			panel["highlight_index"] = 0
			panel["top_visible_row"] = 0
			return True

		# --- ROUTINE 1: UP-DIRECTORY ("..") NAVIGATION CONTROLLER ---
		if sel_item["name"] == "..":
			if panel.get("is_in_container"):
				vfs_obj = panel["vfs_handler"]

				def _pop_to_parent_vfs(child_h):
					p_dhd = getattr(child_h, "parent_dhd_handler", None)
					p_vfs = getattr(child_h, "parent_vfs_handler", None)
					parent_h = p_dhd if p_dhd is not None else p_vfs
					if parent_h is None:
						return False
					if hasattr(parent_h, "list_directory"):
						fl_p = parent_h.list_directory()
						if isinstance(fl_p, list):
							parent_h.file_list = fl_p
					panel["vfs_handler"] = parent_h
					panel["file_list"] = getattr(parent_h, "file_list", [])
					panel["disk_label_msg"] = getattr(parent_h, "disk_label_msg", panel.get("disk_label_msg", ""))
					panel["free_sectors_count"] = getattr(parent_h, "free_sectors_count", 0)
					panel["read_only_container"] = bool(getattr(parent_h, "read_only", False))
					panel["no_sector_editor"] = bool(getattr(parent_h, "no_sector_editor", False) or getattr(parent_h, "format_type", "") in ("D2M", "D4M", "DHD"))
					panel["active_partition_prefix"] = ""
					p_name = getattr(parent_h, "parent_vfs_name", "") or getattr(parent_h, "archive_name", "")
					panel["current_path"] = f"VFS://{os.path.basename(p_name) if p_name else panel.get('archive_root', '')}"
					if hasattr(parent_h, "panel_path"):
						panel["current_path"] = parent_h.panel_path()
					panel["highlight_index"] = 0
					panel["top_visible_row"] = 0
					return True

				# Format-aware verification splits .dnp subdirectories from flat disk images
				if "DNP" in vfs_obj.__class__.__name__ or hasattr(vfs_obj, "dnp_h"):
					inner_h = getattr(vfs_obj, "dnp_h", vfs_obj)
					# If at root of DNP/NAT partition, pop to parent VFS/DHD if nested, else exit to Host OS
					if (inner_h.current_track == 1 and inner_h.current_sector == 1) or inner_h.current_path == "":
						if _pop_to_parent_vfs(vfs_obj) or _pop_to_parent_vfs(inner_h):
							return True
						panel["current_path"] = panel["backed_host_path"]
						panel["file_list"] = HostSystemScanner.scan_directory(panel["backed_host_path"])
						panel["free_space_msg"] = TUIController.get_host_free_space_string(panel["backed_host_path"])
						panel["is_in_container"] = False
						panel["read_only_container"] = False
						panel["no_sector_editor"] = False
						panel["vfs_handler"] = None
						panel["disk_label_msg"] = None
						panel["highlight_index"] = 0
						panel["top_visible_row"] = 0
						return True

					current_blk = inner_h.read_virtual_sector(inner_h.current_track, inner_h.current_sector)
					parent_track = int(current_blk[34])
					parent_sector = int(current_blk[35])
					grandparent_track = int(current_blk[36])
					grandparent_sector = int(current_blk[37])

					if parent_track == grandparent_track and parent_sector == grandparent_sector:
						inner_h.current_track = 1
						inner_h.current_sector = 1
						inner_h.current_path = ""
					else:
						inner_h.current_track = parent_track
						inner_h.current_sector = parent_sector
						path_segments = inner_h.current_path.split("\\")
						inner_h.current_path = "\\".join(path_segments[:-1]) if len(path_segments) > 1 else ""

					base_vfs = panel.get("active_partition_prefix") or f"VFS://{panel['archive_root']}"
					if inner_h.current_path == "" or inner_h.current_path == "\\":
						panel["current_path"] = base_vfs
					else:
						clean_sub_path = inner_h.current_path.lstrip("\\")
						panel["current_path"] = f"{base_vfs}\\{clean_sub_path}"
					panel["file_list"] = TUIController.mine_dnp_entries(inner_h, inner_h.current_track, inner_h.current_sector)
					# Copies look in the driver's list for a file with the same name, so it must be the list of this directory
					vfs_obj.file_list = panel["file_list"]
					SharedVFSController._sync_dnp_header_label(panel, app_state, inner_h)
				else:
					# Non-DNP container (D64, G64, D71, D81, LNX, etc.): pop 1 level if nested, else exit to Host OS
					if _pop_to_parent_vfs(vfs_obj):
						return True
					panel["current_path"] = panel["backed_host_path"]
					panel["file_list"] = HostSystemScanner.scan_directory(panel["backed_host_path"])
					panel["free_space_msg"] = TUIController.get_host_free_space_string(panel["backed_host_path"])
					panel["is_in_container"] = False
					panel["read_only_container"] = False
					panel["no_sector_editor"] = False
					panel["vfs_handler"] = None
					panel["disk_label_msg"] = None
			else:
				# Native workstation local host upward trajectory
				cur_host = panel.get("current_path", os.getcwd())
				if cur_host == "DRIVES://":
					return True
				abs_cur = os.path.abspath(cur_host)
				parent_path = os.path.dirname(abs_cur)
				if os.name == "nt" and parent_path == abs_cur:
					panel["current_path"] = "DRIVES://"
					panel["file_list"] = HostSystemScanner.list_windows_drives()
					panel["free_space_msg"] = "WINDOWS LOGICAL DRIVES"
				else:
					panel["current_path"] = parent_path
					panel["backed_host_path"] = parent_path
					panel["file_list"] = HostSystemScanner.scan_directory(parent_path)
					panel["free_space_msg"] = TUIController.get_host_free_space_string(parent_path)

			panel["highlight_index"] = 0
			panel["top_visible_row"] = 0
			return True

		# --- ROUTINE 2: FORWARD SUB-DIRECTORY ENTRY EXPANSION ---
		elif sel_item.get("is_directory"):
			if panel.get("is_in_container"):
				vfs_obj = panel["vfs_handler"]
				v_meta = sel_item["vfs_meta"]

				# FIXED: Catch baseline ROOT paths natively and clear them out before diving forward
				inner_h = getattr(vfs_obj, "dnp_h", vfs_obj)
				if inner_h.current_path == "ROOT":
					inner_h.current_path = ""

				if vfs_obj.navigate_forward(v_meta["track"], v_meta["sector"], sel_item["name"]):
					# FIXED: If the path variable accidentally retains a leading slash or ROOT marker, normalize it cleanly
					sanitized_path = inner_h.current_path.replace("ROOT\\", "").replace("ROOT", "")
					inner_h.current_path = sanitized_path

					# FIXED: Enforces clear single-backslash separators and strips out rogue duplicate empty nodes completely
					base_vfs = panel.get("active_partition_prefix") or f"VFS://{panel['archive_root']}"
					if inner_h.current_path == "" or inner_h.current_path == "\\":
						panel["current_path"] = base_vfs
					else:
						clean_sub_path = inner_h.current_path.lstrip("\\")
						panel["current_path"] = f"{base_vfs}\\{clean_sub_path}"

					panel["file_list"] = TUIController.mine_dnp_entries(inner_h, inner_h.current_track, inner_h.current_sector)
					# Copies look in the driver's list for a file with the same name, so it must be the list of this directory
					vfs_obj.file_list = panel["file_list"]
					SharedVFSController._sync_dnp_header_label(panel, app_state, inner_h)
			else:
				# Native workstation folder or Windows drive dive forward
				if panel.get("current_path") == "DRIVES://":
					target_folder_path = sel_item["name"]
				else:
					target_folder_path = os.path.join(panel["current_path"], sel_item["name"])
				panel["current_path"] = target_folder_path
				panel["backed_host_path"] = target_folder_path
				panel["file_list"] = HostSystemScanner.scan_directory(target_folder_path)
				panel["free_space_msg"] = TUIController.get_host_free_space_string(target_folder_path)

			panel["highlight_index"] = 0
			panel["top_visible_row"] = 0
			return True


		# --- ROUTINE 2B: STANDARD DISKPACKED ZIPCODE (1!..5!) MOUNT BROKER ---
		elif ZipCodeEngine.try_mount_zipcode_from_panel(app_state, side_key, progress_cb=progress_fn):
			return True

		# --- ROUTINE 3: UNIFIED CONTAINER AUTOMATED MOUNT BROKER ---
		elif VFSDriverRegistry.is_supported(sel_item["name"]) or CPMArchivePlugin.is_packed_item(panel, sel_item):
			full_img_path = os.path.join(panel["current_path"], sel_item["name"])
			try:
				# Track if the parent workspace panel layout is already nested inside a read-only archive
				parent_was_read_only = panel.get("read_only_container", False)
				
				if panel.get("is_in_container") and panel.get("vfs_handler"):
					container_payload_bytes = panel["vfs_handler"].extract_file_bytes(sel_item.get("vfs_meta", {}))
				else:
					f_sz = os.path.getsize(full_img_path)
					if f_sz > 67108864 and progress_fn:
						buf = bytearray(f_sz)
						mv = memoryview(buf)
						pos = 0
						chunk_sz = 16 * 1024 * 1024
						with open(full_img_path, "rb") as host_f:
							while pos < f_sz:
								step = min(chunk_sz, f_sz - pos)
								n = host_f.readinto(mv[pos : pos + step])
								if not n:
									break
								pos += n
								pct = min(100, int((pos * 100) / f_sz))
								progress_fn(f"Mounting large image ({f_sz // 1048576} MB)... {pct}%")
						container_payload_bytes = buf
					else:
						with open(full_img_path, 'rb') as host_f:
							container_payload_bytes = host_f.read()
						
							# FIXED: Combines your panel's current navigation folder string with the item name to preserve absolute paths!
				# FIXED: Uses 'panel' to match the true local variable namespace of this function!
				full_host_folder_path = panel.get("current_path", "")
				
				if full_host_folder_path.startswith("VFS://"):
					full_host_folder_path = panel.get("backed_host_path", "")
					
				absolute_source_file_path = os.path.join(full_host_folder_path, sel_item["name"])
				
				# Pass the absolute path into the handler factory registration loop cleanly!
				driver_instance = VFSDriverRegistry.instantiate_handler(absolute_source_file_path, container_payload_bytes)
				if driver_instance:
					if panel.get("is_in_container") and panel.get("vfs_handler"):
							driver_instance.parent_vfs_handler = panel["vfs_handler"]
							driver_instance.parent_vfs_meta = sel_item.get("vfs_meta")
							driver_instance.parent_vfs_name = sel_item.get("name", "NESTED")
							driver_instance.parent_vfs_type = sel_item.get("type_display", "PRG")
							driver_instance.archive_name = ""
					else:
							panel["backed_host_path"] = panel["current_path"]
						
					# RECURSIVE SAFETY PASS: If the parent archive was read-only, or this new driver requires it, lock write abilities!
					if parent_was_read_only or getattr(driver_instance, "read_only", False):
						driver_instance.read_only = True
						panel["read_only_container"] = True
						panel["no_sector_editor"] = True # Protect sectors by hiding the full-screen interactive sector editor gate
					else:
						panel["read_only_container"] = False
						panel["no_sector_editor"] = getattr(driver_instance, "no_sector_editor", False)

					panel["archive_root"] = sel_item["name"]
					panel["current_path"] = f"VFS://{sel_item['name']}"
					panel["file_list"] = driver_instance.list_directory()				
					# =========================================================================
					# 🚨 GLOBAL CONTAINER SPACE-TO-UNDERLINE TRANSLATION SHIELD 🚨
					# Intercepts the generated directory lists across all virtual CBM drivers
					# (.d64, .d71, .dnp, .lnx). If a filename features true leading space columns, 
					# it swaps them to safe underscores (_) to ensure the host OS can manage, 
					# export, and track them without modern file allocation naming lockouts.
					# =========================================================================
					if panel["file_list"]:
						for file_node in panel["file_list"]:
							node_name = file_node.get("name", "")
							
							# If a file item name contains authentic leading spaces from a CBM disk
							if node_name.startswith(" "):
								# Count the spaces and replace them cleanly with safe underscores
								leading_space_count = len(node_name) - len(node_name.lstrip(' '))
								file_node["name"] = "_" * leading_space_count + node_name.lstrip(' ')
					# =========================================================================

					panel["disk_label_msg"] = driver_instance.disk_label_msg
					panel["free_sectors_count"] = getattr(driver_instance, "free_sectors_count", 664)
					panel["vfs_handler"] = driver_instance
					panel["is_in_container"] = True
					panel["highlight_index"] = 0
					panel["top_visible_row"] = 0
					app_state["command_buffer"] = f"SUCCESS: Unified Core Mounted '{sel_item['name']}'"
					return True
			except Exception as mount_err:
				app_state["command_buffer"] = f"VFS CONTROLLER ERROR: {str(mount_err)}"
				return False


class BaseVFSHandler:
	"""Abstract Base Contract for all C64 Virtual Filesystems."""
	def __init__(self, raw_payload, archive_name=""):
		self.payload = raw_payload
		self.archive_name = archive_name
		self.file_list = []
		self.disk_label_msg = ""
		self.no_sector_editor = False
		self.no_bam_editor = False
		self.read_only = False # FIXED: Absolute baseline write protection flag register
		
		# ARCHITECTURE UPGRADE: Every driver class declares its own structural boundaries natively
		self.default_dir_track = 18
		self.default_dir_sector = 0
		self.max_tracks_limit = 35
	def mount(self):
		raise NotImplementedError

	def list_directory(self):
		return self.file_list
		
	def check_target_for_duplicate_filename(self, target_name, force_replace=False, raw_name=None):
		"""Scans the active directory blocks for a matching filename.
		Supports automated save-with-replace mode (force_replace=True) for nested image 
		saving, and standard verification reporting flags for the file copier loops.
		With raw_name (the bytes on another disk) only a name with the same bytes counts, as on a C64.
		"""
		# Listings show spaces as underscores, so both count as the same character here. Leading ones matter.
		def name_key(name):
			return str(name).replace("_", " ").rstrip().upper()

		target_key = name_key(target_name)
		matches = [
			item for item in (getattr(self, "file_list", None) or [])
			if item.get("name") != ".." and name_key(item.get("name", "")) == target_key
		]
		if raw_name is not None:
			stored = lambda item: bytes(((item.get("vfs_meta") or {}).get("raw_slot") or b"")[3:19]).rstrip(b"\xA0\x00")
			matches = [
				item for item in (getattr(self, "file_list", None) or [])
				if item.get("name") != ".." and stored(item) == bytes(raw_name).rstrip(b"\xA0\x00")
			]
		if not matches:
			return {"exists": False, "meta": None, "cleared": False}

		# Two different names can look alike in a listing: prefer the one with identical bytes on disk
		def is_exact(item):
			raw_slot = (item.get("vfs_meta") or {}).get("raw_slot") or b""
			return bytes(raw_slot[3:19]).rstrip(b"\xA0\x00") == str(target_name).upper().encode("ascii", "replace")

		item = matches[0] if raw_name is not None else next((entry for entry in matches if is_exact(entry)), matches[0])
		result = {
			"exists": True, "meta": item.get("vfs_meta", item.get("raw_meta")),
			"is_directory": bool(item.get("is_directory")), "cleared": False,
		}
		# --- AUTOMATED SAVE WITH REPLACE OVERRIDE (never replaces a directory with a file) ---
		if force_replace and not result["is_directory"]:
			self.file_list.remove(item)
			if hasattr(self, "delete_virtual_file_by_meta"):
				self.delete_virtual_file_by_meta(result["meta"])
			elif hasattr(self, "unlink_file") and callable(self.unlink_file):
				self.unlink_file(str(item.get("name", "")).strip().upper())
			self.is_dirty = True
			result["cleared"] = True
		return result

	def extract_file_bytes(self, vfs_meta_node):
		raise NotImplementedError

	def navigate_forward(self, track, sector, name):
		return False

	def navigate_backward(self):
		return False
		
	def cascade_save_to_parent(self):
		"""Recursively writes modified nested container bytes back into its parent VFS container."""
		parent_h = getattr(self, "parent_vfs_handler", None)
		if not parent_h:
			return False

		if getattr(parent_h, "read_only", False) or not hasattr(parent_h, "write_file"):
			return False

		old_meta = getattr(self, "parent_vfs_meta", None)
		target_name = getattr(self, "parent_vfs_name", "NESTED")
		target_type = getattr(self, "parent_vfs_type", "PRG")

		prev_defer = getattr(parent_h, "_defer_disk_flush", False)
		parent_h._defer_disk_flush = True
		try:
			if old_meta and hasattr(parent_h, "delete_virtual_file_by_meta"):
				parent_h.delete_virtual_file_by_meta(old_meta)
		finally:
			parent_h._defer_disk_flush = prev_defer

		ok, _ = parent_h.write_file(target_name, bytes(self.payload), target_type)
		if ok:
			clean_upper = str(target_name).strip().upper()
			for entry in getattr(parent_h, "file_list", []):
				if str(entry.get("name", "")).strip().upper() == clean_upper and not entry.get("is_directory"):
					self.parent_vfs_meta = entry.get("vfs_meta")
					break
			self.is_dirty = False
		return ok


class VFSBlockStream:
	"""Abstract baseline interface for all 256-byte block storage providers."""
	def read_block(self, block_index): 
		raise NotImplementedError
	def get_total_blocks(self): 
		raise NotImplementedError


class BaseContainerHandler:
	def __init__(self, vfs_stream):
		self.stream = vfs_stream
	def mount(self):
		raise NotImplementedError
	def print_current_directory(self):
		raise NotImplementedError


