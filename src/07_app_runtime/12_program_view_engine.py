class ProgramViewEngine:
	"""The BASIC and machine language views of the file viewer, and the files made from them. Both screen modes use it."""
	MODES = ("BASIC_LIST", "ML_LIST")
	MAX_LISTING = 1024 * 1024
	TEXT_CODES = ("ASCII", "PETSCII", "Screen codes") # Ways to read the bytes next to the machine language as text

	@staticmethod
	def program(v_ctx):
		"""Returns what BasicProgram found in the file being viewed."""
		if "program" not in v_ctx:
			v_ctx["program"] = BasicProgram.find(v_ctx.get("payload", b""))
		return v_ctx["program"]

	@classmethod
	def summary(cls, v_ctx, short=False):
		"""Says in one line if the file has BASIC, machine language after it, or neither."""
		found = cls.program(v_ctx)
		count = len(found["lines"])
		if found["kind"] == "NONE":
			start = f" It would load at ${found['load']:04X}." if found["load"] is not None else ""
			return f"Loads at ${found['load']:04X}, no BASIC" if short and start else f"No BASIC found in this file.{start}"
		text = f"BASIC, {count} line{'s' if count != 1 else ''}, loads at ${found['load']:04X}"
		if short and found["kind"] == "MIX":
			return f"BASIC + M/L, {count} line{'s' if count != 1 else ''}, loads at ${found['load']:04X}"
		if found["kind"] == "MIX":
			text += f", then {len(found['data']) - found['end']:,} bytes of M/L or data"
		return text

	@classmethod
	def open(cls, v_ctx, mode):
		"""Switches the viewer to one of the two views. Returns a message if that is not possible."""
		found = cls.program(v_ctx)
		if mode == "BASIC_LIST":
			if found["kind"] == "NONE":
				return "This file has no BASIC program to show."
		elif found["load"] is None or len(found["data"]) < 3:
			return "This file is too short to hold machine language."
		v_ctx["display_mode"], v_ctx["scroll_row"], v_ctx["scroll_col"] = mode, 0, 0
		return ""

	# ------------------------------------------------------------------ the rows on the screen

	@staticmethod
	def _wrap(line, width):
		"""Breaks a long BASIC line at the edge of the screen, but not inside a name in braces."""
		rows, indent = [], ""
		while len(indent) + len(line) > width:
			cut = width - len(indent)
			opened = line.rfind("{", 0, cut)
			if opened > 0 and "}" not in line[opened:cut] and "}" in line[cut:]:
				cut = opened
			rows.append(indent + line[:cut])
			line, indent = line[cut:], "      "
		return rows + [indent + line]

	@classmethod
	def text_codes(cls, v_ctx, following=False):
		"""Returns the name of the way the text column is shown, or of the one that comes after it."""
		return cls.TEXT_CODES[(v_ctx.get("text_codes", 0) + (1 if following else 0)) % len(cls.TEXT_CODES)]

	@classmethod
	def next_text_codes(cls, v_ctx):
		v_ctx["text_codes"] = (v_ctx.get("text_codes", 0) + 1) % len(cls.TEXT_CODES)

	@classmethod
	def _text_table(cls, codes):
		"""Returns the character to show for each byte. A dot stands for anything that is no letter, digit or sign."""
		table = [chr(byte) if 32 <= byte <= 126 else "." for byte in range(256)]
		if codes != "ASCII": # Both as with the lowercase character set, where unshifted letters are small
			small, capital = "abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
			table = [chr(byte) if 32 <= byte < 64 else "." for byte in range(256)]
			letters = ((0x41, small), (0x61, capital), (0xC1, capital)) if codes == "PETSCII" else ((0x01, small), (0x41, capital))
			for start, names in letters:
				table[start : start + 26] = names
			signs = 0x40 if codes == "PETSCII" else 0x00
			table[signs], table[signs + 0x1B], table[signs + 0x1D] = "@", "[", "]"
			if codes == "PETSCII":
				table[0xA0] = " "
			else:
				table[128:] = table[:128] # The same characters in reverse
		return table

	@classmethod
	def rows(cls, v_ctx, width):
		"""Returns the rows of the view, each as a list of (kind, text). Kinds: N number, B bytes, T text, C comment, A bytes as text."""
		mode, width = v_ctx["display_mode"], max(20, width)
		look = (mode, width, v_ctx.get("magazine", True), v_ctx.get("text_codes", 0))
		if v_ctx.get("program_look") == look: # Kept until something changes, as a large file takes a moment
			return v_ctx["program_rows"]
		found, rows = cls.program(v_ctx), []
		if mode == "BASIC_LIST":
			for line in BasicProgram.to_text(found, v_ctx.get("magazine", True)):
				digits = len(line) - len(line.lstrip(" 0123456789"))
				digits = line.index(" ", len(line) - len(line.lstrip(" "))) if digits else 0
				for at, part in enumerate(cls._wrap(line, width)):
					rows.append([("N", part[:digits]), ("T", part[digits:])] if at == 0 else [("T", part)])
		else:
			if len(found["data"]) > 0x10002: # More than the whole memory of a C64
				found = dict(found, data=found["data"][:0x10002])
				rows.append([("C", "; The file is larger than the memory of a C64. Only the first 64 KB are shown.")])
			table = cls._text_table(cls.text_codes(v_ctx))
			for line in Disassembler6502.list_file(found):
				if line[0] == ";":
					rows.append([("C", line)])
				else:
					text = "".join(table[byte] for byte in bytes.fromhex(line[7:17]))
					rows.append([("N", line[:7]), ("B", line[7:17]), ("T", f"{line[17:]:<18}"), ("A", text)])
		v_ctx["program_look"], v_ctx["program_rows"] = look, rows
		return rows

	@classmethod
	def style_name(cls, v_ctx):
		return "Magazine" if v_ctx.get("magazine", True) else "petcat"

	# ------------------------------------------------------------------ export and import

	@classmethod
	def import_problem(cls, v_ctx):
		"""Returns why the file can't be turned into a BASIC program, or "". Keeps the program if it can."""
		if "import_result" not in v_ctx:
			payload = v_ctx.get("payload", b"")
			v_ctx["import_result"] = (None, "")
			if cls.program(v_ctx)["kind"] != "NONE":
				v_ctx["import_problem"] = "This file already is a BASIC program. Pick a text file with a listing."
			elif len(payload) > cls.MAX_LISTING:
				v_ctx["import_problem"] = "This file is too large to be a BASIC listing."
			else:
				try:
					v_ctx["import_result"], v_ctx["import_problem"] = BasicProgram.from_text(payload), ""
				except ValueError as err:
					v_ctx["import_problem"] = str(err)
		return v_ctx["import_problem"]

	@staticmethod
	def _targets(app_state, export):
		"""Returns the places a file can be written to: (text, panel). Listings only go to folders on the computer."""
		first = app_state.get("active_side", "left")
		targets, folders = [], []

		def add_folder(path, text):
			if path and os.path.isdir(path) and os.access(path, os.W_OK) and not any(os.path.samefile(path, seen) for seen in folders):
				folders.append(path)
				targets.append((text, {"is_in_container": False, "current_path": path}))

		for side in (first, "right" if first == "left" else "left"):
			panel = app_state[side]
			if not panel.get("is_in_container"):
				add_folder(panel.get("current_path", ""), f"{side.upper()} panel")
			elif not export and ImageCreatorEngine.is_panel_writable(panel):
				targets.append((f"{side.upper()} panel", panel))
		for side in (first, "right" if first == "left" else "left"):
			if app_state[side].get("is_in_container"):
				add_folder(app_state[side].get("backed_host_path", ""), "Folder of the disk image")
		return targets

	@classmethod
	def get_dialog(cls, app_state, v_ctx, export):
		"""Everything the pop-up shows that asks for the file name."""
		found = cls.program(v_ctx)
		name = str(v_ctx.get("file_name", "")).replace("_", " ").strip()
		name = re.sub(r"\.(prg|p00|bas|txt|seq|usr|lst|asc)$", "", name, flags=re.IGNORECASE)
		name = "".join(ch for ch in name if ArchiveCreateEngine.is_name_char(ch)).strip().lower() or "program"
		if export:
			title, notes = "EXPORT BASIC LISTING TO A TEXT FILE", [f"{len(found['lines'])} lines, {cls.style_name(v_ctx)} style"]
			if found["kind"] == "MIX":
				notes.append("Note: only the BASIC is exported, not the M/L or data after it.")
		else:
			title, notes = "CONVERT TEXT LISTING TO A BASIC PROGRAM", [v_ctx["import_result"][1]]
		return {"title": title, "notes": notes, "name": name, "targets": cls._targets(app_state, export), "export": export}

	@staticmethod
	def name_limit(target, export):
		return 16 if target[1].get("is_in_container") else 60

	@staticmethod
	def final_name(name, target, export):
		"""Adds .txt or .prg on the computer. In a disk image, a program has no extension."""
		name = name.strip()
		if export:
			return name if re.search(r"\.[A-Za-z0-9]{1,4}$", name) else name + ".txt"
		bare = re.sub(r"\.prg$", "", name, flags=re.IGNORECASE)
		return bare if target[1].get("is_in_container") else bare + ".prg"

	@classmethod
	def target_text(cls, target):
		panel = target[1]
		if panel.get("is_in_container"):
			return f"{target[0]}: disk image, {ImageCreatorEngine.get_available_free_bytes(panel) // 254} blocks free"
		path = panel["current_path"]
		return f"{target[0]}: {path if len(path) <= 34 else '...' + path[-31:]}"

	@classmethod
	def save(cls, app_state, v_ctx, export, name, target, overwrite_fn):
		"""Writes the file. Returns (done, message). An empty message means that it was not to be replaced."""
		if not name.strip():
			return False, "ERROR: Enter a name for the file."
		file_name = cls.final_name(name, target, export)
		if not file_name or file_name.lower() in (".prg", ".txt"):
			return False, "ERROR: Enter a name for the file."
		if len(file_name) > cls.name_limit(target, export) + 4 or target[1].get("is_in_container") and len(file_name) > 16:
			return False, "ERROR: The name is too long for a disk image (16 characters)."
		if export:
			title = str(v_ctx.get("file_name", "")).encode("ascii", "replace").decode("ascii")
			data = BasicProgram.to_file(cls.program(v_ctx), v_ctx.get("magazine", True), title)
		else:
			data = v_ctx["import_result"][0]
		try:
			message = ArchiveCreateEngine._write_outputs(target[1], [(file_name, data)], overwrite_fn)
		except ValueError as err:
			return False, f"ERROR: {err}"
		if not message:
			return False, ""
		for side in ("left", "right"): # Both panels may show the place where the new file is
			panel = app_state[side]
			if panel is target[1] or not panel.get("is_in_container") and not target[1].get("is_in_container") and os.path.isdir(panel.get("current_path", "")) and os.path.samefile(panel["current_path"], target[1]["current_path"]):
				FileCopyEngine._refresh_panel_view(panel)
		if export:
			return True, f"SUCCESS: Exported {len(cls.program(v_ctx)['lines'])} lines to '{file_name}'."
		return True, f"SUCCESS: Created '{file_name}': {v_ctx['import_result'][1]}."
