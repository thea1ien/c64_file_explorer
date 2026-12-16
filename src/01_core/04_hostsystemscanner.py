class HostSystemScanner:
	"""Natively scans the local host operating system directory path structure."""
	@staticmethod
	def get_formatted_size(byte_count, is_dir):
		if is_dir:
			return "SUB-DIR"
		if byte_count < 1024:
			return f"{byte_count}B"
		elif byte_count < 1024 * 1024:
			return f"{byte_count // 1024}K"
		else:
			return f"{byte_count / (1024 * 1024):.1f}M"

	@staticmethod
	def list_windows_drives():
		"""Returns virtual directory entries for all logical drives on Windows."""
		entries = []
		if os.name != "nt":
			return entries
		try:
			import ctypes
			bitmask = ctypes.windll.kernel32.GetLogicalDrives()
			drive_types = {
				2: "REMOVABLE",
				3: "FIXED",
				4: "NETWORK",
				5: "CD-ROM",
				6: "RAMDISK",
			}
			for i in range(26):
				if bitmask & (1 << i):
					letter = chr(ord("A") + i)
					root_path = f"{letter}:\\"
					dtype = ctypes.windll.kernel32.GetDriveTypeW(root_path)
					type_lbl = drive_types.get(dtype, "DRIVE")
					entries.append({
						"name": root_path,
						"is_directory": True,
						"is_virtual_container": False,
						"size_display": type_lbl,
						"modify_time_str": " -- -- -- "
					})
		except Exception:
			for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
				root_path = f"{letter}:\\"
				if os.path.exists(root_path):
					entries.append({
						"name": root_path,
						"is_directory": True,
						"is_virtual_container": False,
						"size_display": "DRIVE",
						"modify_time_str": " -- -- -- "
					})
		return entries

	@staticmethod
	def scan_directory(target_path):
		if target_path == "DRIVES://":
			return HostSystemScanner.list_windows_drives()
		raw_list = []
		if not os.path.exists(target_path) or not os.path.isdir(target_path):
			target_path = os.getcwd()
		try:
			abs_target = os.path.abspath(target_path)
			parent_dir = os.path.dirname(abs_target)
			if parent_dir != abs_target or (os.name == "nt" and len(abs_target) <= 3 and abs_target.endswith(":\\")):
				raw_list.append({
					"name": "..",
					"is_directory": True,
					"is_virtual_container": False,
					"size_display": "UP-DIR",
					"modify_time_str": " -- -- -- "
				})
			for item in os.listdir(target_path):
				full_item_path = os.path.join(target_path, item)
				try:
					stats = os.stat(full_item_path)
					is_directory = os.path.isdir(full_item_path)
					dt_object = datetime.fromtimestamp(stats.st_mtime)
					time_str = dt_object.strftime("%b %d %H:%M")
					_, file_extension = os.path.splitext(item.lower())
					is_virtual_container = file_extension in [".d64", ".dnp", ".d71", ".d81", ".g64", ".lnx"]
					raw_list.append({
						"name": item,
						"is_directory": is_directory,
						"is_virtual_container": is_virtual_container,
						"size_display": HostSystemScanner.get_formatted_size(stats.st_size, is_directory),
						"modify_time_str": time_str
					})
				except (PermissionError, FileNotFoundError):
					continue
		except Exception:
			pass
		directories_sorted = sorted([x for x in raw_list if x["name"] != ".." and x["is_directory"]], key=lambda k: k["name"].lower())
		files_sorted = sorted([x for x in raw_list if not x["is_directory"]], key=lambda k: k["name"].lower())
		return [x for x in raw_list if x["name"] == ".."] + directories_sorted + files_sorted

