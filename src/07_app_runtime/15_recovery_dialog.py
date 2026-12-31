class RecoveryDialog:
	"""The pop-up that repairs a .d2m, .d4m or .dhd image. It knows what to show and what a key does.
	Text mode and Pygame only draw it, so both offer the same. The image itself is never changed."""
	FORMATS = (".d2m", ".d4m", ".dhd")
	WIDTH, HEIGHT = 60, 14 # Characters and lines of the list
	KINDS = {"folder": "folder", "scratched": "deleted file", "chain": "without name"}

	@classmethod
	def can_recover(cls, panel):
		"""True if the highlighted file is an image that can be repaired."""
		disk = ViceEngine.highlighted_disk(panel) if panel else None
		return bool(disk and disk["ext"] in cls.FORMATS)

	def __init__(self, app_state, side):
		self.app_state, self.side = app_state, side
		self.disk = ViceEngine.highlighted_disk(app_state[side])
		self.source = self.disk.get("path", "")
		self.stem, self.ext = os.path.splitext(self.disk["name"])
		self.folder = os.path.dirname(self.source) if self.source else app_state[side].get("backed_host_path", "")
		if not (os.path.isdir(self.folder) and os.access(self.folder, os.W_OK)): # Such as a read-only folder
			other = app_state["right" if side == "left" else "left"]
			self.folder = other.get("backed_host_path" if other.get("is_in_container") else "current_path", "")
		self.data = self.plan = self.found = self.field = None
		self.result = "Recover CMD Image closed. Nothing was written."
		self.closed = self.wrote = False
		self.worker = None
		self._page("", [])
		self._work("Reading the image. It is not changed.", self._read, self._show_menu)

	# ------------------------------------------------------------------ pages

	def _page(self, title, lines, footer="[UP/DN] Move | [ENTER] Choose | [ESC] Back", message="", keys=None, field=None, on_enter=None):
		"""Shows a page. lines: (text, kind, what a choice does or None). kind: text, head, good, bad or item."""
		self.title, self.lines, self.footer, self.message = title, lines, footer, message
		self.keys, self.field, self.on_enter = dict(keys or {}), field, on_enter
		for text, _, action in lines: # The number in front of a choice works as a key
			number = re.match(r" (\d)\. ", text)
			if number and action:
				self.keys[number.group(1)] = action
		self.top = 0
		self.at = next((idx for idx, line in enumerate(lines) if line[2]), None)
		self._scroll_to_cursor()

	def _scroll_to_cursor(self):
		if self.at is not None:
			self.top = max(min(self.top, self.at), self.at - self.HEIGHT + 1)
		self.top = max(0, min(self.top, len(self.lines) - self.HEIGHT))

	def visible(self):
		"""The lines on the screen: (text, kind, True if the cursor is on it)."""
		return [(line[0][:self.WIDTH], line[1], self.top + idx == self.at) for idx, line in enumerate(self.lines[self.top : self.top + self.HEIGHT])]

	def subtitle(self):
		if self.worker:
			return self.disk["name"][:self.WIDTH]
		more = f"   (lines {self.top + 1}-{min(len(self.lines), self.top + self.HEIGHT)} of {len(self.lines)})" if len(self.lines) > self.HEIGHT else ""
		return self.disk["name"][:self.WIDTH - len(more)] + more

	def _wrapped(self, text, kind="text", mark="- "):
		import textwrap
		return [((mark if idx == 0 else " " * len(mark)) + line, kind, None) for idx, line in enumerate(textwrap.wrap(text, self.WIDTH - len(mark)) or [""])]

	# ------------------------------------------------------------------ slow work in the background

	def _work(self, text, function, then):
		"""Runs a function that may take a while, then shows the next page with its result."""
		import threading
		self.busy_text, self.busy_since, self.outcome = text, time.time(), None
		self.message = ""

		def run():
			try:
				self.outcome = (True, function())
			except (RecoveryError, OSError, ValueError, MemoryError) as error:
				self.outcome = (False, str(error) or type(error).__name__)
			except Exception as error: # An image can be damaged in any way: tell it instead of waiting forever
				self.outcome = (False, f"{type(error).__name__}: {error}")

		self.then = then
		self.worker = threading.Thread(target=run, daemon=True)
		self.worker.start()

	def tick(self):
		"""Call this before drawing. It goes on when the work in the background is done."""
		if not self.worker or self.worker.is_alive():
			return
		self.worker = None
		done, result = self.outcome
		if done:
			self.then(result)
		elif self.plan is None:
			self._page("RECOVER CMD IMAGE", self._wrapped(result, "bad", ""), "[ESC] Close")
		else:
			self._show_menu(None, "ERROR: " + result)

	def busy(self):
		"""The lines to show while there is work in the background, or None."""
		if not self.worker:
			return None
		return [self.busy_text, "", f"Please wait... {int(time.time() - self.busy_since)} s"]

	# ------------------------------------------------------------------ reading the image

	def _read(self):
		if self.source:
			self.data = rec_load_image(self.source)
		else:
			handler, meta = self.disk["item"]
			self.data = bytes(handler.extract_file_bytes(meta))
		plan = RecoveryPlan(self.data, None, self.disk["name"])
		if not plan.parts:
			raise RecoveryError("No partitions were found in this image, not even by searching for them. There is nothing that can be repaired.")
		self.repaired, self.missing = plan.summary()
		self.plan = plan
		return None

	def _show_menu(self, _=None, message=""):
		plan = self.plan
		files, bad = sum(part["good"] for part in plan.parts), sum(part["bad"] for part in plan.parts)
		lines = [(f"{plan.mode}, {len(plan.parts)} partitions, {files} files in order, {bad} damaged", "head", None)]
		missing = [text for text in self.missing if not text.startswith("Print buffer")]
		if self.repaired:
			lines.append((f"{len(self.repaired)} thing(s) can be repaired:", "bad", None))
			for text in self.repaired:
				lines += self._wrapped(text)
		else:
			lines.append(("Nothing has to be repaired.", "good", None))
		if missing:
			lines.append((f"{len(missing)} warning(s) about missing data.", "bad", None))
		if len(lines) > 6:
			lines = lines[:5] + [("  ... Choose 2 to read all of it.", "text", None)]
		lines += [("", "text", None)] * (8 - len(lines) - (1 if self._table_files() else 0))
		choices = [
			("Save a repaired copy", self._ask_repaired), ("Show the whole report", self._show_report),
			("Save every partition as a disk image", self._ask_partitions), ("Find lost files and folders", self._find_lost),
			("Save the partition table to a file", self._ask_table),
		]
		if self._table_files():
			choices.append(("Use a saved partition table for a copy", self._pick_table))
		lines += [(f" {idx + 1}. {text}", "item", action) for idx, (text, action) in enumerate(choices)]
		self._page("RECOVER CMD IMAGE", lines, "[UP/DN] Move | [ENTER] Choose | [ESC] Close", message)

	def _show_report(self):
		lines = []
		for number, part in enumerate(self.plan.parts):
			kind = REC_TYPE_NAMES[part["type"]]
			state = f"{part['good']} files" if part["type"] in REC_EXTENSIONS else "not checked"
			lines.append((f"{part['number']:3} {kind:<12} {part['name']:<16} {part['size'] // REC_BLOCK:>7} blocks  {state}", "text" if not part["bad"] else "bad", None))
			for name in part["damaged_files"]:
				lines += self._wrapped(f"damaged: {name}", "bad", "      ")
		for note in self.plan.report().split("\n"):
			if note.startswith("* "):
				lines += self._wrapped(note[2:])
		lines += self._summary_lines(self.repaired, self.missing, "WILL BE REPAIRED IN A COPY:")
		self._page("REPORT", lines, "[UP/DN] Scroll | [ESC] Back")

	def _summary_lines(self, repaired, missing, title="REPAIRED:"):
		lines = [("", "text", None), (title, "head", None)]
		for text in repaired:
			lines += self._wrapped(text, "good")
		lines += [] if repaired else [("  Nothing had to be repaired.", "text", None)]
		lines += [("", "text", None), ("PROBABLY MISSING OR DAMAGED:", "head", None)]
		for text in missing:
			lines += self._wrapped(text, "bad")
		return lines + ([] if missing else [("  Nothing.", "text", None)])

	# ------------------------------------------------------------------ asking for a name

	def _ask_name(self, title, default, extension, action, message=""):
		"""Asks for the name of a file or, without an extension, of a folder."""
		field = TextField(default, 200, allowed=ArchiveCreateEngine.is_name_char, wide=True)

		def chosen():
			name = field.text.strip()
			if extension and name.lower().endswith(extension.lower()):
				name = name[:-len(extension)].rstrip()
			if not name.strip(" ."):
				self.message = "Type a name first."
				return
			target = os.path.join(self.folder, name + extension)
			if extension and self.source and os.path.exists(target) and os.path.samefile(target, self.source):
				self.message = "This is the image itself. It is never changed: choose another name."
			elif os.path.isdir(target) and extension:
				self.message = "There is a folder with this name."
			elif os.path.exists(target) and extension:
				self._page(title, self._wrapped(f"{name + extension} exists already.", "bad", "") + [
					("", "text", None), (" 1. Choose another name", "item", lambda: self._ask_name(title, name, extension, action)),
					(" 2. Replace the file", "item", lambda: action(target)),
				])
			else:
				action(target)

		lines = self._wrapped("It goes to this folder:", "text", "") + self._wrapped(self.folder, "head", "")
		self._page(title, lines, "[ENTER] Save | [ESC] Back", message, field=field, on_enter=chosen)

	def _free_name(self, name, extension=""):
		return os.path.basename(rec_free_path(os.path.join(self.folder, name + extension)))[:-len(extension) or None]

	def _write(self, target, writer):
		"""Writes a file under another name first, so that a full disk can't leave half a file behind."""
		part = target + ".part"
		try:
			writer(part)
			os.replace(part, target)
		finally:
			if os.path.exists(part):
				os.remove(part)

	def _need_space(self, size):
		if shutil.disk_usage(self.folder).free < size + (1 << 20):
			raise RecoveryError(f"There is not enough free space for this. {size // 1024:,} KB are needed.")

	# ------------------------------------------------------------------ what can be done

	def _save_copy(self, target, plan, extra=(), after=None):
		ViceEngine._close_panels(self.app_state, target) if os.path.exists(target) else None

		def write():
			self._need_space(plan.target_length)
			self._write(target, plan.write_image)
			repaired, missing = plan.summary()
			return list(extra) + repaired, missing, plan.check_copy(target)

		def show(result):
			repaired, missing, right = result
			self.wrote = True
			name = os.path.basename(target)
			real = [text for text in missing if not text.startswith("Print buffer")]
			self.result = f"Saved {name}. {len(repaired)} repair(s), {len(real)} warning(s)."
			lines = self._wrapped(f"Saved as {name}", "head", "")
			lines += self._wrapped("The copy was opened again: all partitions are in it.", "good", "") if right else self._wrapped(
				"WARNING: the copy is not as expected. Recover the copy again to see what is wrong with it.", "bad", "")
			lines += self._summary_lines(repaired, missing)
			if after:
				after()
			self._page("SUMMARY OF THE RECOVERY", lines, "[UP/DN] Scroll | [ESC] Back")

		self._work(f"Writing {os.path.basename(target)}", write, show)

	def _ask_repaired(self):
		self._ask_name("SAVE A REPAIRED COPY", self._free_name(self.stem + " repaired", self.ext), self.ext, lambda target: self._save_copy(target, self.plan))

	def _ask_partitions(self):
		def write(target):
			def run():
				self._need_space(sum(part["size"] for part in self.plan.parts))
				return self.plan.extract(target)
			self._work("Writing the partitions", run, lambda files: self._saved_files(files, target, "partition(s)"))
		self._ask_name("SAVE EVERY PARTITION AS A DISK IMAGE", self._free_name(self.stem + " partitions"), "", write)

	def _saved_files(self, files, folder, what):
		self.wrote = True
		self.result = f"{len(files)} {what} saved in {os.path.basename(folder)}."
		lines = self._wrapped(f"{len(files)} {what} saved in the folder {os.path.basename(folder)}", "head", "")
		for path in files:
			lines += self._wrapped(os.path.relpath(path, folder))
		damaged = [text for text in self.missing if not text.startswith("Print buffer")]
		self._page("SUMMARY OF THE RECOVERY", lines + self._summary_lines(self.repaired, damaged)[3 if not self.repaired else 0:], "[UP/DN] Scroll | [ESC] Back")

	def _ask_table(self):
		extension = REC_TABLE_EXTENSIONS[self.plan.mode].lower()

		def save(target):
			def write(path):
				with open(path, "wb") as f_out:
					f_out.write(self.plan.build_table(self.plan.old_table()))
			self._write(target, write)
			self.wrote = True
			self.result = f"Partition table saved as {os.path.basename(target)}."
			self._show_menu(None, self.result)
		self._ask_name("SAVE THE PARTITION TABLE", self._free_name(self.stem, extension), extension, save)

	def _table_files(self):
		extension = REC_TABLE_EXTENSIONS[self.plan.mode].lower()
		try:
			return sorted(name for name in os.listdir(self.folder) if name.lower().endswith(extension))
		except OSError:
			return []

	def _pick_table(self):
		lines = [("Which table is the right one for this image?", "head", None), ("", "text", None)]
		self._page("USE A SAVED PARTITION TABLE", lines + [(f" {name}", "item", lambda name=name: self._use_table(name)) for name in self._table_files()])

	def _use_table(self, name):
		raw = rec_read_table_file(os.path.join(self.folder, name), self.plan.mode)
		plan = RecoveryPlan(self.data, self.plan.mode, self.disk["name"])
		plan.use_table(raw)
		self._ask_name("SAVE A COPY WITH THIS TABLE", self._free_name(self.stem + " new table", self.ext), self.ext, lambda target: self._save_copy(target, plan, [f"The partition table {name} was used."]))

	# ------------------------------------------------------------------ lost files

	def _find_lost(self):
		def search():
			out = []
			for part in self.plan.parts:
				if part["type"] in REC_EXTENSIONS:
					volume = self.plan.volume(part)
					out += [{"part": part, "volume": volume, "item": item, "picked": False} for item in volume.find_lost()]
			return out

		def show(found):
			self.found = found
			if found:
				self._show_lost()
			else:
				self._show_menu(None, "No lost files or folders were found.")
		self._work("Looking for lost files and folders", search, show)

	def _lost_line(self, entry):
		item = entry["item"]
		size = f"{len(item['files'])} files" if item["what"] == "folder" else f"{len(item['sectors'])} blk"
		return f"[{'x' if entry['picked'] else ' '}] {entry['part']['name'][:15]:<15} {self.KINDS[item['what']]:<12} {item['name']:<16} {size}{'' if item['ok'] else ' cut'}"

	def _show_lost(self, at=None, message=""):
		lines = [(self._lost_line(entry), "item", lambda entry=entry: self._toggle(entry)) for entry in self.found]
		self._page(f"{len(self.found)} LOST FILES AND FOLDERS (CUT: END IS MISSING)", lines, "[ENTER] Pick | [A] All | [S] Save picked | [ESC] Back", message,
			{"A": self._toggle_all, "S": self._save_lost, " ": lambda: self._toggle(self.found[self.at])})
		if at is not None:
			self.at = at
			self._scroll_to_cursor()

	def _toggle(self, entry):
		entry["picked"] = not entry["picked"]
		self.lines[self.at] = (self._lost_line(entry),) + self.lines[self.at][1:]

	def _toggle_all(self):
		value = not all(entry["picked"] for entry in self.found)
		for entry in self.found:
			entry["picked"] = value
		self._show_lost(self.at)

	def _save_lost(self):
		picked = [entry for entry in self.found if entry["picked"]]
		if not picked:
			self.message = "Pick at least one with [ENTER], or all with [A]."
			return

		def to_folder(target):
			def run():
				for entry in picked:
					rec_save_lost(entry["volume"], [entry["item"]], os.path.join(target, rec_safe_filename(entry["part"]["name"])))
				return [os.path.join(where, name) for where, _, names in os.walk(target) for name in names]
			self._work("Saving the files", run, lambda files: self._saved_files(files, target, "file(s)"))

		def into_copy(target):
			extra, failed = [], []
			for entry in picked:
				label = f"'{entry['item']['name']}' in partition {entry['part']['number']} '{entry['part']['name']}'"
				try:
					entry["volume"].put_back(entry["item"])
					extra.append(f"{label} was put back.")
				except RecoveryError as error:
					failed.append(f"{label} could not be put back: {error}")
			if not extra:
				self.plan.undo_put_back()
				self._show_menu(None, failed[0])
				return
			self._save_copy(target, self.plan, extra + failed, self.plan.undo_put_back)

		self._page("SAVE LOST FILES", [
			(f"{len(picked)} of {len(self.found)} were picked. Where should they go?", "head", None), ("", "text", None),
			(" 1. To a folder on the computer", "item", lambda: self._ask_name("SAVE LOST FILES", self._free_name(self.stem + " lost files"), "", to_folder)),
			(" 2. Back into a repaired copy of the image", "item", lambda: self._ask_name("PUT LOST FILES BACK", self._free_name(self.stem + " recovered", self.ext), self.ext, into_copy)),
		])

	# ------------------------------------------------------------------ keys

	def press(self, key):
		"""key: UP, DOWN, PGUP, PGDN, HOME, END, ENTER, ESC or a character."""
		if self.worker:
			if key == "ESC" and self.plan is None: # Reading can be left. The thread ends by itself
				self._close()
			return
		self.message = ""
		try:
			if key == "ESC":
				self._close() if self.plan is None or self.title == "RECOVER CMD IMAGE" else self._show_menu()
			elif key == "ENTER":
				if self.on_enter:
					self.on_enter()
				elif self.at is not None:
					self.lines[self.at][2]()
			elif key in self.keys:
				self.keys[key]()
			elif key in ("UP", "DOWN", "PGUP", "PGDN", "HOME", "END"):
				self.move({"UP": -1, "DOWN": 1, "PGUP": -self.HEIGHT, "PGDN": self.HEIGHT, "HOME": -len(self.lines), "END": len(self.lines)}[key])
		except (RecoveryError, OSError) as error:
			self._show_menu(None, f"ERROR: {error}")

	def move(self, step):
		if self.worker:
			return
		if self.at is None:
			self.top += step
		else:
			places = [idx for idx, line in enumerate(self.lines) if line[2]]
			self.at = places[max(0, min(len(places) - 1, places.index(self.at) + step))]
		self._scroll_to_cursor()

	def click(self, row):
		"""A click on a line of the list."""
		if not self.worker and 0 <= row < self.HEIGHT and self.top + row < len(self.lines) and self.lines[self.top + row][2]:
			self.at = self.top + row
			self.press("ENTER")

	def _close(self):
		self.closed = True
		if not self.worker: # Else the thread still reads from it
			rec_close_image(self.data)
		if self.wrote:
			for side in ("left", "right"):
				panel = self.app_state[side]
				if not panel.get("is_in_container"):
					FileCopyEngine.refresh_after_host_change(self.app_state, side)
					break
		self.app_state["command_buffer"] = self.result

def tui_recovery_dialog(stdscr, app_state, side):
	"""Repairs the highlighted .d2m, .d4m or .dhd image, in text mode."""
	dialog, form = RecoveryDialog(app_state, side), FieldForm()
	box_w, box_h = 68, 22
	max_y, max_x = stdscr.getmaxyx()
	sx, sy = max(0, (max_x - box_w) // 2), max(0, (max_y - box_h) // 2)
	names = {27: "ESC", 10: "ENTER", 13: "ENTER", 459: "ENTER", curses.KEY_ENTER: "ENTER", curses.KEY_UP: "UP", curses.KEY_DOWN: "DOWN",
		curses.KEY_PPAGE: "PGUP", curses.KEY_NPAGE: "PGDN", curses.KEY_HOME: "HOME", curses.KEY_END: "END"}
	stdscr.timeout(100)

	def put(row, text, attr):
		# Letters that this terminal can't show must not stop the list
		stdscr.addstr(sy + row, sx + 3, text.encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8", "replace"), attr)

	while not dialog.closed:
		dialog.tick()
		plain, bold = curses.color_pair(4), curses.color_pair(4) | curses.A_BOLD
		looks = {"text": plain, "item": plain, "head": bold, "good": bold, "bad": curses.color_pair(2) | curses.A_BOLD}
		form.start(sx + 1, sx + box_w - 1)
		stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐", plain)
		for r in range(1, box_h - 1):
			stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│", plain)
		stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘", plain)
		stdscr.addstr(sy + 3, sx + 2, "─" * (box_w - 4), plain)
		put(1, dialog.title or "RECOVER CMD IMAGE", bold)
		put(2, dialog.subtitle(), plain)
		busy = dialog.busy()
		if busy:
			for idx, text in enumerate(busy):
				put(6 + idx, text[:62], bold)
			footer = " [ESC] Cancel " if dialog.plan is None else ""
		else:
			for idx, (text, kind, chosen) in enumerate(dialog.visible()):
				put(4 + idx, f" {text:<60} ", curses.color_pair(3) if chosen else looks[kind])
			if dialog.field:
				form.put_text(stdscr, -1, sx + 3, sy + 12, f" Name : [ {dialog.field.show(47)}] ", curses.color_pair(3), dialog.field, True)
			put(18, dialog.message[:62], looks["bad"])
			footer = f" {dialog.footer} "
		if footer:
			stdscr.addstr(sy + 20, sx + (box_w - len(footer)) // 2, footer, curses.A_REVERSE)
			form.footer(sx + (box_w - len(footer)) // 2, sy + 20, footer)
		stdscr.refresh()

		k = EditorMouse.text_getch(stdscr)
		if k == getattr(curses, "KEY_MOUSE", 409):
			try:
				_, x, y, _, bstate = curses.getmouse()
			except Exception:
				continue
			kinds = EditorMouse.text_kinds(bstate)
			if "wheel_up" in kinds or "wheel_down" in kinds:
				dialog.move(-3 if "wheel_up" in kinds else 3)
			elif "press" in kinds:
				_, label = form.click(x, y)
				if label:
					dialog.press(label)
				elif not dialog.field and sx < x < sx + box_w - 1:
					dialog.click(y - sy - 4)
			continue
		if k < 0 or k > 0x1FF:
			continue
		if dialog.field and not busy and k not in (10, 13, 459, 27, curses.KEY_ENTER):
			dialog.message = ""
			dialog.field.text_key(k)
		elif k in names or 32 <= k < 127:
			dialog.press(names.get(k) or chr(k).upper())
	stdscr.erase()
