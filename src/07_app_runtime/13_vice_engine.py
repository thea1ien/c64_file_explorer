class ViceEngine:
	"""Finds the VICE emulator and starts programs and disk images in it. Both screen modes use it."""
	# Extension: (drive types that can read it, the one to use if the drive in VICE is set to something else)
	DISKS = {
		".d64": ((1540, 1541, 1542, 1570, 1571, 1573), 1541), ".g64": ((1540, 1541, 1542, 1570, 1571, 1573), 1541),
		".d71": ((1571, 1573), 1571), ".d81": ((1581,), 1581), ".d2m": ((2000, 4000), 2000), ".d4m": ((4000,), 4000), ".dhd": ((4844,), 4844),
	}
	SIZES = {"D64": 174848, "D71": 349696, "D81": 819200}
	START_CHOICES = (
		("C64: attach the disk and start its first program", "x64sc", True),
		("C64: only attach the disk", "x64sc", False),
		("C128: attach the disk and start its first program", "x128", True),
		("C128: only attach the disk", "x128", False),
	)
	_running = [] # (process, temporary folder)

	# ------------------------------------------------------------------ settings

	@staticmethod
	def enabled():
		return bool(ConfigurationManager.load_application_settings().get("vice_support", False))

	@staticmethod
	def clean_path(path):
		return os.path.expanduser(str(path or "").strip().strip('"').strip())

	@classmethod
	def find(cls, path, name):
		"""Returns the full path of an emulator, or "". The path can be its folder, the VICE folder or the program itself."""
		folder = cls.clean_path(path)
		if not folder:
			return ""
		if os.path.isfile(folder):
			folder = os.path.dirname(os.path.abspath(folder))
		exe = name + (".exe" if os.name == "nt" else "")
		places = [(exe,), ("bin", exe)]
		if sys.platform == "darwin": # Each emulator is an application there, next to or inside the others
			for start in ((), ("..", "..", "..")):
				places.append((*start, f"{name}.app", "Contents", "MacOS", name))
				places.append((*start, "bin", name))
			places.append(("..", "bin", name)) # x64sc.app itself was picked: in VICE 3.10 the real program is next to it
			places += [("Contents", "MacOS", name), ("Contents", "Resources", "bin", name), ("VICE.app", "Contents", "Resources", "bin", name)]
		for place in places:
			full = os.path.normpath(os.path.join(folder, *place))
			if os.path.isfile(full) and (os.name == "nt" or os.access(full, os.X_OK)):
				return full
		return ""

	@classmethod
	def status(cls, path):
		"""Says in one line what is at the path in the settings. Returns (all right, text)."""
		if not cls.clean_path(path):
			return False, "No path set. Type it, or browse to x64sc."
		if not cls.find(path, "x64sc"):
			return False, "x64sc was not found there."
		return True, "x64sc and x128 found." if cls.find(path, "x128") else "x64sc found, but no x128."

	@classmethod
	def browse_start(cls, path):
		"""Returns the folder where browsing begins."""
		folder = cls.clean_path(path)
		if os.path.isfile(folder):
			folder = os.path.dirname(folder)
		if os.path.isdir(folder):
			return os.path.abspath(folder)
		installed = shutil.which("x64sc")
		if installed:
			return os.path.dirname(os.path.abspath(installed))
		if os.name == "nt":
			return "DRIVES://"
		return "/Applications" if sys.platform == "darwin" else os.path.expanduser("~")

	# ------------------------------------------------------------------ what can be started

	@staticmethod
	def _highlighted(panel):
		files, at = panel.get("file_list", []), panel.get("highlight_index", 0)
		return files[at] if 0 <= at < len(files) else None

	@staticmethod
	def _host_image(handler):
		"""Returns the path of the file on the computer that a mounted image was read from, or ""."""
		if getattr(handler, "parent_vfs_handler", None) or getattr(handler, "parent_dhd_handler", None):
			return ""
		path = str(getattr(handler, "archive_name", "") or "")
		return os.path.abspath(path) if path and os.path.isfile(path) else ""

	@classmethod
	def mounted_disk(cls, panel):
		"""Returns the disk that a panel is in: name, extension, and path or bytes. None if VICE can't use it."""
		handler = panel.get("vfs_handler") if panel.get("is_in_container") else None
		handler = getattr(handler, "cbm_handler", handler) # In CP/M mode, the disk itself
		while handler is not None:
			path, kind = cls._host_image(handler), str(getattr(handler, "format_type", "")).upper()
			ext = os.path.splitext(path)[1].lower()
			if path and ext in cls.DISKS:
				return {"name": os.path.basename(path), "ext": ext, "path": path}
			data = getattr(handler, "payload", b"") or b""
			if kind == "G64" and bytes(data[:8]) == b"GCR-1541" or kind in cls.SIZES and len(data) >= cls.SIZES[kind]:
				name = str(getattr(handler, "parent_vfs_name", "") or panel.get("current_path", "")).replace("\\", "/").rstrip("/").split("/")[-1]
				return {"name": name or "disk", "ext": "." + kind.lower(), "data": handler}
			# VICE has no drive for a native partition alone, but may have one for the image around it
			handler = getattr(handler, "parent_dhd_handler", None) or getattr(handler, "parent_vfs_handler", None)
		return None

	@classmethod
	def highlighted_disk(cls, panel):
		"""Returns the highlighted disk image in the same way, or None."""
		item = cls._highlighted(panel)
		if not item or item.get("is_directory"):
			return None
		name = str(item.get("name", ""))
		ext = os.path.splitext(name)[1].lower()
		if ext not in cls.DISKS:
			return None
		if panel.get("is_in_container"):
			return {"name": name, "ext": ext, "item": (panel["vfs_handler"], item.get("vfs_meta") or {})}
		return {"name": name, "ext": ext, "path": os.path.abspath(os.path.join(panel["current_path"], name))}

	# ------------------------------------------------------------------ starting VICE

	@classmethod
	def _emulator(cls, name):
		"""Returns the full path of the emulator. Raises ValueError with what the user can do about it."""
		path = ConfigurationManager.load_application_settings().get("vice_path", "")
		found = cls.find(path, name)
		if not found:
			raise ValueError(f"{name} was not found. Set the VICE path in Options > Settings.")
		return found

	@classmethod
	def _temp_file(cls, name, ext, data):
		"""Writes a copy for VICE. Returns (path, folder). It is deleted once VICE was closed."""
		import tempfile
		folder = tempfile.mkdtemp(prefix="c64_file_explorer_vice_")
		stem = re.sub(r"[^A-Za-z0-9 ._-]", "_", os.path.splitext(name)[0]).strip(" .") or "file"
		path = os.path.join(folder, stem[:40] + ext)
		with open(path, "wb") as f_out:
			f_out.write(data)
		return path, folder

	@classmethod
	def clean_up(cls):
		"""Deletes the copies made for emulators that were closed since."""
		for entry in list(cls._running):
			if entry[0].poll() is not None:
				if entry[1]:
					shutil.rmtree(entry[1], ignore_errors=True)
				cls._running.remove(entry)

	@classmethod
	def _launch(cls, emulator, options, folder=""):
		"""Starts VICE on its own, so that it stays open when this program ends."""
		cls.clean_up()
		if not getattr(cls, "_undo_at_exit", False):
			import atexit
			cls._undo_at_exit = True
			atexit.register(cls.clean_up)
		env = dict(os.environ)
		if getattr(sys, "frozen", False): # VICE must not use the libraries inside the standalone program
			for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
				if env.get(key + "_ORIG"):
					env[key] = env[key + "_ORIG"]
				else:
					env.pop(key, None)
		how = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
		try:
			# With +saveres, options such as the drive type do not end up in the user's own VICE settings
			process = subprocess.Popen(
				[emulator, "+saveres", *options], cwd=os.path.dirname(emulator), env=env,
				stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **how,
			)
		except OSError as err:
			if folder:
				shutil.rmtree(folder, ignore_errors=True)
			raise ValueError(f"VICE could not be started: {err.strerror or err}") from None
		cls._running.append((process, folder))
		try:
			code = process.wait(0.5)
		except subprocess.TimeoutExpired:
			return
		if code:
			raise ValueError("VICE stopped right away. Try to start it by itself to see why.")

	@staticmethod
	def _drive_type(machine):
		"""Reads which drive 8 the user has in VICE. Their settings are only looked at, never changed."""
		section, default = ("C64SC", 1542) if machine == "x64sc" else ("C128", 1571)
		if os.name == "nt":
			places = [os.path.join(os.environ.get("APPDATA", ""), "vice", "vice.ini")]
		else:
			config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
			places = [os.path.join(config, "vice", "vicerc"), os.path.expanduser("~/Library/Application Support/vice/vicerc")]
		for place in places:
			try:
				with open(place, "r", encoding="utf-8", errors="replace") as f_in:
					text = f_in.read()
			except OSError:
				continue
			part = re.search(r"^\[" + section + r"\]\s*$(.*?)(?=^\[|\Z)", text, re.MULTILINE | re.DOTALL)
			value = re.search(r"^Drive8Type=(\d+)", part.group(1), re.MULTILINE) if part else None
			return int(value.group(1)) if value else default
		return default

	@classmethod
	def _drive_options(cls, machine, ext):
		usable, best = cls.DISKS[ext]
		return [] if cls._drive_type(machine) in usable else ["-drive8type", str(best)]

	@classmethod
	def _close_panels(cls, app_state, path):
		"""Steps out of an image that VICE may write to. A panel would keep showing, and saving, the old content."""
		closed = False
		for side in ("left", "right"):
			panel = app_state[side]
			root = panel.get("vfs_handler") if panel.get("is_in_container") else None
			while root is not None:
				outer = getattr(root, "parent_dhd_handler", None) or getattr(root, "parent_vfs_handler", None)
				if outer is None:
					break
				root = outer
			used = cls._host_image(root) if root is not None else ""
			if not used or not os.path.samefile(used, path):
				continue
			folder = os.path.dirname(used)
			panel.update(
				current_path=folder, backed_host_path=folder, is_in_container=False, read_only_container=False, no_sector_editor=False,
				vfs_handler=None, disk_label_msg=None, active_partition_prefix="", top_visible_row=0,
				file_list=HostSystemScanner.scan_directory(folder), free_space_msg=TUIController.get_host_free_space_string(folder),
			)
			names = [item.get("name") for item in panel["file_list"]]
			panel["highlight_index"] = names.index(os.path.basename(used)) if os.path.basename(used) in names else 0
			closed = True
		return closed

	@classmethod
	def disk_notes(cls, app_state, disk):
		"""Returns what the user should know before the disk is started, for the pop-up."""
		if "path" not in disk:
			return "VICE gets a copy of this disk, because it is inside another file. Changes made in VICE are not kept."
		if any(app_state[side].get("is_in_container") for side in ("left", "right")):
			return "VICE can write to this disk. If it is open in a panel, it is closed there first."
		return "VICE can write to this disk. Close VICE before you change the disk here."

	@classmethod
	def open_disk(cls, app_state, disk, machine, start):
		"""Starts VICE with a disk in drive 8. Returns a message."""
		try:
			emulator, folder, note = cls._emulator(machine), "", ""
			if "path" in disk:
				path = disk["path"]
				if cls._close_panels(app_state, path):
					note = " The disk was closed here, so that VICE can use it."
			else:
				if "item" in disk:
					data = disk["item"][0].extract_file_bytes(disk["item"][1])
				else:
					data = disk["data"].payload
				path, folder = cls._temp_file(disk["name"], disk["ext"], bytes(data))
				note = " It is a copy, changes are not kept."
			cls._launch(emulator, cls._drive_options(machine, disk["ext"]) + ["-attach8rw", "-autostart" if start else "-8", path], folder)
		except (OSError, ValueError) as err:
			return f"ERROR: {err}"
		return f"SUCCESS: Opened '{disk['name']}' in {machine}.{note}"

	@classmethod
	def run_file(cls, app_state, side):
		"""Runs the highlighted program. Returns a message."""
		panel = app_state[side]
		item = cls._highlighted(panel)
		if not item or item.get("is_directory") or item.get("name") in ("..", "SYSTEM"):
			return "ALERT: Highlight a program or a disk image first."
		name, inside = str(item.get("name", "")), bool(panel.get("is_in_container"))
		ext = os.path.splitext(name)[1].lower()
		try:
			if not inside:
				path = os.path.abspath(os.path.join(panel["current_path"], name))
				if ext in (".t64", ".tap", ".crt"):
					cls._launch(cls._emulator("x64sc"), ["-cartcrt" if ext == ".crt" else "-autostart", path])
					return f"SUCCESS: Started '{name}' in x64sc."
				if os.path.getsize(path) > 0x10100:
					return "ALERT: This file is not a program that VICE can run."
				with open(path, "rb") as f_in:
					data = f_in.read()
				if ext not in (".prg", ".p00") and BasicProgram.find(data)["kind"] == "NONE":
					return "ALERT: This file is not a program that VICE can run."
			else:
				kind = re.sub(r"[^A-Z]", "", str(item.get("type_display", "")).upper())
				if kind and kind != "PRG":
					return "ALERT: Only PRG files can be run."
				data = bytes(panel["vfs_handler"].extract_file_bytes(item.get("vfs_meta") or {}))
				if len(data) < 3 or len(data) > 0x10002:
					return "ALERT: This file is not a program that VICE can run."
			found = BasicProgram.find(data)
			machine = "x128" if found["load"] in (0x1C01, 0x4001) else "x64sc"
			emulator, options, folder, note = cls._emulator(machine), [], "", ""
			if not inside:
				if ext not in (".prg", ".p00"): # VICE goes by the extension
					path, folder = cls._temp_file(name, ".prg", data)
				options = ["-autostart", path]
			else:
				handler = panel["vfs_handler"]
				image = cls._host_image(handler)
				disk_ext = os.path.splitext(image)[1].lower()
				if disk_ext in (".d64", ".g64", ".d71", ".d81"):
					# The disk stays open here, so VICE must not write to it
					options = cls._drive_options(machine, disk_ext) + ["-attach8ro"]
					note = " Its disk is in drive 8, write-protected."
					slot = bytes((item.get("vfs_meta") or {}).get("raw_slot") or b"")
					raw_name = slot[3:19].split(b"\xa0")[0]
					if re.fullmatch(rb"[A-Z0-9 .+!#&'()/-]+", raw_name) and not getattr(handler, "directory_history_stack", None):
						options += ["-autostart", f"{image}:{raw_name.decode('ascii').lower()}"]
					else: # A name that can't be typed in: put the program into memory, with the disk in the drive
						path, folder = cls._temp_file(name, ".prg", data)
						options += ["-8", image, "-autostartprgmode", "1", "-autostart", path]
				else:
					path, folder = cls._temp_file(name, ".prg", data)
					options = ["-autostart", path]
			if found["kind"] == "NONE":
				note += f" It has no BASIC line to start it, and loads at ${found['load']:04X}."
			cls._launch(emulator, options, folder)
		except (OSError, ValueError) as err:
			return f"ERROR: {err}"
		return f"SUCCESS: Started '{name}' in {machine}.{note}"


class ViceBrowser:
	"""The list of folders in which the user looks for x64sc."""
	def __init__(self, path):
		self.entries, self.at = [], 0
		self.go(path)

	def go(self, path, highlight=""):
		"""Shows a folder. Returns a message if it can't be read."""
		entries, message = [], ""
		if path == "DRIVES://":
			entries = [(item["name"], "FOLDER", item["name"]) for item in HostSystemScanner.list_windows_drives()]
		else:
			try:
				names = sorted(os.listdir(path), key=str.lower)
			except OSError as err:
				return f"Can't open this folder: {err.strerror or err}"
			if ViceEngine.find(path, "x64sc"):
				entries.append(("[ Use this folder, x64sc is here ]", "USE", path))
			parent = os.path.dirname(path)
			if parent != path or os.name == "nt":
				entries.append(("..", "FOLDER", parent if parent != path else "DRIVES://"))
			for name in names:
				full = os.path.join(path, name)
				if re.fullmatch(r"x(64sc|128)(\.exe|\.app)?", name, re.IGNORECASE):
					entries.append((name, "USE", path))
				elif os.path.isdir(full) and not name.startswith((".", "$")):
					entries.append((name + os.sep, "FOLDER", full))
		self.path, self.entries = path, entries
		self.at = next((at for at, entry in enumerate(entries) if highlight and entry[2] == highlight), 0)
		return message

	def move(self, step):
		self.at = max(0, min(len(self.entries) - 1, self.at + step))

	def title(self, width):
		path = "This computer" if self.path == "DRIVES://" else self.path
		return path if len(path) <= width else "..." + path[3 - width:]

	def visible(self, height):
		"""Returns the first entry on the screen, and the entries that fit."""
		top = max(0, min(self.at - height // 2, len(self.entries) - height))
		return top, self.entries[top : top + height]

	def choose(self):
		"""Opens the highlighted folder, or picks it. Returns (picked path or "", message)."""
		if not self.entries:
			return "", ""
		label, kind, path = self.entries[self.at]
		if kind == "USE":
			return path, "" if ViceEngine.find(path, "x64sc") else "x64sc is not in this folder."
		return "", self.go(path, self.path if label == ".." else "")

	def up(self):
		if self.path != "DRIVES://":
			parent = os.path.dirname(self.path)
			if parent != self.path or os.name == "nt":
				return self.go(parent if parent != self.path else "DRIVES://", self.path)
		return ""
