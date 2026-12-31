class DirectoryOrder:
	"""Changes the order of the files in a directory. Both screen modes use it.

	The disk is only written when the user saves. The entries then trade places, and nothing else on the disk moves.
	Dividers can be added and removed as well. See DirectoryLine for what they are.
	"""
	TYPES = {0: "DEL", 1: "SEQ", 2: "PRG", 3: "USR", 4: "REL", 5: "CBM", 6: "DIR"}
	WIDTH = 74

	def __init__(self, panel):
		self.panel, self.handler = panel, panel["vfs_handler"]
		self.places, self.entries = DirectoryLine.places(self.handler, True), []
		for track, sector, offset in self.places:
			self.entries.append(self._sector(track, sector)[offset : offset + 30])
		self.before = list(self.entries)
		self.system, self.capacity = DirectoryLine.system_sectors(self.handler), DirectoryLine.capacity(self.handler)
		self.at = self.top = 0
		names = [item.get("vfs_meta") or {} for item in panel["file_list"][panel.get("highlight_index", 0) :][:1]]
		if names and names[0].get("dir_offset") is not None:
			here = (names[0].get("dir_track"), names[0].get("dir_sector"), names[0].get("dir_offset"))
			self.at = self.places.index(here) if here in self.places else 0
		self.carried = self.dragging = False
		self.notice = ""
		self.area, self.feet, self.visible = (0, 0, 1, 1), [], 10

	# --- The directory on the disk ---
	def _sector(self, track, sector):
		return bytes(self.handler.read_virtual_sector(track, sector))

	@classmethod
	def can_reorder(cls, panel):
		if not RenameEngine.can_rename_disk_header(panel) or getattr(panel["vfs_handler"], "format_type", "") not in DirectoryLine.FORMATS:
			return False
		return sum((item.get("vfs_meta") or {}).get("dir_offset") is not None for item in panel.get("file_list", [])) > 0

	@property
	def changed(self):
		return self.entries != self.before

	def save(self):
		"""Writes the new order. Returns (done, message)."""
		if DiskValidatorEngine.is_cut_short(self.handler):
			return False, "ERROR: This image is cut short. Nothing was changed."
		now = [self._sector(track, sector)[offset : offset + 30] for track, sector, offset in DirectoryLine.places(self.handler, True)]
		if now != self.before:
			return False, "ERROR: The directory changed in the meantime. Nothing was changed."
		try:
			done, message = DirectoryLine.saving_once(self.handler, self._write)
		finally:
			FileCopyEngine._refresh_panel_view(self.panel)
		if done:
			self.before, self.capacity = list(self.entries), DirectoryLine.capacity(self.handler)
			self.system = DirectoryLine.system_sectors(self.handler)
		return done, message

	def _write(self):
		handler, sectors = self.handler, {}
		extra = len(self.entries) - len(self.places)
		while len(DirectoryLine.places(handler, False)) < extra:
			if not DirectoryLine.grow(handler):
				return False, "ERROR: Max file names reached. The new order was not saved."
		# New entries use places that are free. Those that are left over after removing some are emptied
		taken = set(self.places) | set(DirectoryLine.places(handler, False)[: max(0, extra)])
		chain = DirectoryLine.chain(handler)
		places = sorted(taken, key=lambda place: (chain.index(place[:2]), place[2]))
		for at, (track, sector, offset) in enumerate(places):
			data = sectors.setdefault((track, sector), bytearray(self._sector(track, sector)))
			data[offset : offset + 30] = self.entries[at] if at < len(self.entries) else bytes(30)
		# A folder on a native partition notes where its own entry is
		if getattr(handler, "format_type", "") == "DNP":
			old_places = {}
			for place, entry in zip(self.places, self.before):
				old_places.setdefault(entry, []).append(place)
			for place, entry in zip(places, self.entries):
				if entry[0] & 0x0F != 6:
					continue
				old_place = old_places[entry].pop(0)
				if place == old_place:
					continue
				head = (entry[1], entry[2])
				data = sectors.setdefault(head, bytearray(self._sector(*head)))
				if tuple(data[36:39]) == old_place:
					data[36:39] = bytes(place)
		for (track, sector), data in sectors.items():
			if bytes(data) != self._sector(track, sector) and handler.write_virtual_sector(track, sector, bytes(data)) is False:
				return False, f"ERROR: Track {track}, sector {sector} could not be written."
		self.places = places[: len(self.entries)]
		return True, "SUCCESS: The new order of the files was saved."

	# --- Changing the order ---
	def move_to(self, index):
		"""Moves the chosen file to this place."""
		index = max(0, min(len(self.entries) - 1, index))
		self.entries.insert(index, self.entries.pop(self.at))
		self.at = index

	@staticmethod
	def sort_key(entry):
		"""Alphabetical, without regard to upper and lower case. Digits come before letters, graphics after them."""
		name = entry[3:19].split(b"\xa0")[0]
		return bytes(code - 0x80 if 0xC1 <= code <= 0xDA else code - 0x20 if 0x61 <= code <= 0x7A else code for code in name)

	def is_divider(self, entry):
		return DirectoryLine.is_line(entry, self.system)

	def sort(self, backwards=False):
		"""Dividers stay where they are, and the files between two of them are sorted on their own."""
		chosen, out, group = self.entries[self.at], [], []
		for entry in self.entries:
			if self.is_divider(entry):
				out += sorted(group, key=self.sort_key, reverse=backwards) + [entry]
				group = []
			else:
				group.append(entry)
		self.entries = out + sorted(group, key=self.sort_key, reverse=backwards)
		self.at = next(at for at, entry in enumerate(self.entries) if entry is chosen)

	def add_divider(self, name=DirectoryLine.DASHES):
		"""Puts a line above the chosen file."""
		self.carried = False
		if len(self.entries) >= self.capacity:
			self.notice = f"The directory is full ({self.capacity} entries)."
			return
		self.entries.insert(self.at, DirectoryLine.make(self.handler, name))
		self.notice = "Divider added. Move it like a file. Not saved yet."

	def remove_divider(self):
		self.carried = False
		if not self.is_divider(self.entries[self.at]):
			self.notice = "This is a file. Only dividers can be removed here."
		elif len(self.entries) == 1:
			self.notice = "The last entry cannot be removed here."
		else:
			del self.entries[self.at]
			self.at = min(self.at, len(self.entries) - 1)
			self.notice = "Divider removed. Not saved yet."

	def own_divider(self, show):
		"""Asks for the text of a divider. show(picker) opens the window."""
		if len(self.entries) >= self.capacity:
			self.add_divider()
			return
		field = TextField("", 16)
		picker = PetsciiPicker(field, "Divider")
		picker.notice = "One character fills the whole line. You can also type a text."
		show(picker)
		name = PetsciiName.to_bytes(field.text, 16).rstrip(b"\xa0")
		if name:
			self.add_divider(name * 16 if len(name) == 1 else name)

	def press(self, name):
		"""Handles a key by name. Returns SAVE or EXIT when the caller has to do something."""
		self.notice, last = "", len(self.entries) - 1
		go = {"UP": self.at - 1, "DOWN": self.at + 1, "PGUP": self.at - self.visible, "PGDN": self.at + self.visible, "HOME": 0, "END": last}
		if name in go:
			if self.carried:
				self.move_to(go[name])
			else:
				self.at = max(0, min(last, go[name]))
		elif name in ("SPACE", "ENTER"):
			self.carried = not self.carried
		elif name in ("U", "N"):
			self.move_to(self.at + (1 if name == "N" else -1))
		elif name == "D":
			self.add_divider()
		elif name == "X":
			self.remove_divider()
		elif name in ("S", "Z"):
			self.carried = False
			self.sort(name == "Z")
			groups = " between the dividers" if any(map(self.is_divider, self.entries)) else ""
			self.notice = f"Sorted from {'Z to A' if name == 'Z' else 'A to Z'}{groups}. Not saved yet."
		elif name == "R":
			self.entries, self.carried = list(self.before), False
			self.at = min(self.at, len(self.entries) - 1)
			self.notice = "Back to the order on the disk."
		elif name == "TAB":
			PetsciiPicker.lowercase = not PetsciiPicker.lowercase
		elif name == "W":
			self.carried = False
			return "SAVE"
		elif name in ("ESC", "Q"):
			if self.carried:
				self.carried = False
			else:
				return "EXIT"
		return None

	def row_at(self, x, y, clamp=False):
		"""Returns the entry at a place on the screen. With clamp also just above or below the list, to scroll."""
		left, top, width, height = self.area
		row = int((y - top) // height)
		if clamp:
			return max(0, min(len(self.entries) - 1, self.top + max(-1, min(self.visible, row))))
		inside = left <= x < left + width and 0 <= row < min(self.visible, len(self.entries) - self.top)
		return self.top + row if inside else None

	def mouse(self, kind, x, y):
		"""Dragging moves a file, the wheel scrolls. Returns the key named in a clicked option, or None."""
		if kind in ("wheel_up", "wheel_down"):
			for _ in range(3):
				self.press("UP" if kind == "wheel_up" else "DOWN")
		elif kind == "press":
			row = self.row_at(x, y)
			if row is not None:
				self.notice = ""
				if self.carried:
					self.move_to(row)
					self.carried = False
				else:
					self.at, self.dragging = row, True
				return None
			for left, top, text, letter_w, char_h in self.feet:
				if top <= y < top + char_h:
					return EditorMouse.label_key(text, (x - left) // letter_w)
		elif self.dragging:
			self.move_to(self.row_at(x, y, True))
			if kind == "release":
				self.dragging = False
		return None

	# --- What is shown ---
	def scroll(self, visible):
		self.visible = visible
		self.top = max(self.at - visible + 1, min(self.top, self.at))
		self.top = max(0, min(self.top, len(self.entries) - visible))

	def heading(self):
		return f"REORDER FILES - {self.at + 1} of {len(self.entries)}{' - not saved yet' if self.changed else ''}"

	def footers(self, text_mode):
		charset = "Uppercase" if PetsciiPicker.lowercase else "Lowercase"
		font = f" | [F3] {'Normal Font' if PetsciiPicker.uses_pro_font() else 'Pro Mono Font'}" if text_mode else ""
		return (
			f" [SPACE] {'Drop' if self.carried else 'Pick Up'} | [U] Up | [N] Down | [S] Sort A-Z | [Z] Sort Z-A ",
			" [D] Divider | [SHIFT+D] Own Divider | [X] Remove Divider ",
			f" [W] Save | [R] Reset | [TAB] {charset}{font} | [ESC] Exit ",
		)

	def status(self):
		if self.notice:
			return self.notice
		return "Arrows move this file. SPACE puts it down." if self.carried else "Drag a file with the mouse, or pick it up and move it."

	def row_parts(self, index):
		"""Returns (text before the name, name as PETSCII codes, text behind it)."""
		entry = self.entries[index]
		kind = GEOSEngine.file_label(self.handler, entry) or self.TYPES.get(entry[0] & 0x0F, "???")
		kind = ("" if entry[0] & 0x80 else "*") + kind + ("<" if entry[0] & 0x40 else "")
		blocks = int.from_bytes(entry[28:30], "little")
		mark = ">" if index == self.at and self.carried else " "
		return f" {mark}{index + 1:>4}  {blocks:>5}  \"", entry[3:19].rstrip(b"\xa0"), f'"{kind:>24}'

	def run_text(self, stdscr, ask):
		"""Shows the mode in text mode until the user leaves it. ask(text) returns True for Yes. Returns a message."""
		keys = {
			27: "ESC", 9: "TAB", 10: "ENTER", 13: "ENTER", 32: "SPACE", curses.KEY_ENTER: "ENTER", curses.KEY_UP: "UP", curses.KEY_DOWN: "DOWN",
			curses.KEY_PPAGE: "PGUP", curses.KEY_NPAGE: "PGDN", curses.KEY_HOME: "HOME", curses.KEY_END: "END", curses.KEY_F0 + 3: "F3",
		}
		message = "The order of the files was not changed."
		EditorMouse.set_text_mouse(True)
		try:
			while True:
				max_y, max_x = stdscr.getmaxyx()
				left, height = max(0, (max_x - self.WIDTH) // 2), max_y - 2
				base, bright = curses.color_pair(4), curses.color_pair(4) | curses.A_BOLD
				self.scroll(max(1, height - 9))
				self.area, self.feet = (left + 1, 4, self.WIDTH - 2, 1), []
				for row in range(height):
					edge = row in (0, height - 1)
					stdscr.addstr(1 + row, left, ("+" + "-" * (self.WIDTH - 2) + "+") if edge else ("|" + " " * (self.WIDTH - 2) + "|"), base)
				stdscr.addstr(2, left + 3, self.heading(), bright)
				stdscr.addstr(3, left + 2, "-" * (self.WIDTH - 4), base)
				for row, index in enumerate(range(self.top, min(len(self.entries), self.top + self.visible))):
					before, codes, behind = self.row_parts(index)
					look = curses.color_pair(3) | (curses.A_BOLD if self.carried else 0) if index == self.at else base
					stdscr.addstr(4 + row, left + 2, f"{before}{' ' * len(codes)}{behind[:1]}{' ' * (16 - len(codes))}{behind[1:]}".ljust(self.WIDTH - 4), look)
					PetsciiName.draw_text(stdscr, 4 + row, left + 2 + len(before), codes, look)
				stdscr.addstr(height - 4, left + 3, self.status()[: self.WIDTH - 6], bright)
				for row, foot in enumerate(self.footers(True)):
					foot_x = left + (self.WIDTH - len(foot)) // 2
					stdscr.addstr(height - 3 + row, foot_x, foot, curses.A_REVERSE)
					self.feet.append((foot_x, height - 3 + row, foot, 1, 1))
				stdscr.refresh()

				key, name = EditorMouse.text_getch(stdscr), None
				if key == getattr(curses, "KEY_MOUSE", 409):
					try:
						_, x, y, _, state = curses.getmouse()
					except Exception:
						continue
					for kind in EditorMouse.text_kinds(state):
						name = self.mouse(kind, x, y) or name
				elif key in keys:
					name = keys[key]
				elif 32 < key < 127:
					name = "SHIFT+D" if key == ord("D") else chr(key).upper()
				if name == "F3":
					PetsciiPicker.switch_pro_font()
				elif name == "SHIFT+D":
					self.own_divider(lambda picker: picker.run_text(stdscr))
				what = self.press(name) if name else None
				if what == "SAVE" and self.changed:
					done, message = self.save()
					self.notice = message
				elif what == "SAVE":
					self.notice = "There is nothing to save."
				elif what == "EXIT" and (not self.changed or ask("Warning: the new order is not saved yet. Leave without saving it?")):
					return message
		finally:
			EditorMouse.set_text_mouse(False)

	def run_pygame(self, screen, font, char_w, char_h, letter_w, ask):
		"""The same in Pygame."""
		keys = {
			pygame.K_ESCAPE: "ESC", pygame.K_TAB: "TAB", pygame.K_RETURN: "ENTER", pygame.K_KP_ENTER: "ENTER", pygame.K_SPACE: "SPACE", pygame.K_UP: "UP",
			pygame.K_DOWN: "DOWN", pygame.K_PAGEUP: "PGUP", pygame.K_PAGEDOWN: "PGDN", pygame.K_HOME: "HOME", pygame.K_END: "END",
		}
		message = "The order of the files was not changed."
		left, top, width, height = char_w * 3, char_h * 4, self.WIDTH * char_w, char_h * 26
		white, pale, blue = (255, 255, 255), (170, 255, 238), (0, 0, 170)
		while True:
			self.scroll(18)
			self.area, self.feet = (left, top + char_h * 5 // 2, width, char_h), []
			pygame.draw.rect(screen, blue, (left, top, width, height))
			pygame.draw.rect(screen, white, (left, top, width, height), 2)
			screen.blit(font.render(f" {self.heading()}", True, (255, 255, 85)), (left + char_w * 2, top + char_h // 2))
			screen.blit(font.render("-" * ((width - char_w * 4) // letter_w), True, pale), (left + char_w * 2, top + char_h * 3 // 2))
			for row, index in enumerate(range(self.top, min(len(self.entries), self.top + self.visible))):
				before, codes, behind = self.row_parts(index)
				y, x, color = self.area[1] + row * char_h, left + char_w * 2, white
				if index == self.at:
					pygame.draw.rect(screen, (255, 255, 85) if self.carried or self.dragging else white, (x, y, width - char_w * 4, char_h))
					color = blue
				screen.blit(font.render(before[:-1], True, color), (x, y))
				x += (len(before) - 1) * letter_w
				PetsciiName.draw_pygame(screen, x, y, b'"' + codes + b'"', color)
				screen.blit(font.render(behind[1:], True, color), (x + 18 * 16, y))
			screen.blit(font.render(f" {self.status()}", True, pale), (left + char_w * 2, top + char_h * 21))
			for row, foot in enumerate(self.footers(False)):
				foot_x, foot_y = left + (width - len(foot) * letter_w) // 2, top + char_h * 45 // 2 + row * char_h
				screen.blit(font.render(foot, True, (170, 255, 255)), (foot_x, foot_y))
				self.feet.append((foot_x, foot_y, foot, letter_w, char_h))
			pygame.display.flip()
			for event in pygame.event.get():
				name = None
				if event.type == pygame.QUIT:
					if self.changed and not ask("Warning: the new order is not saved yet. Leave without saving it?"):
						continue
					pygame.event.post(event)
					return message
				if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
					name = self.mouse("press", *event.pos)
				elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
					self.mouse("release", *event.pos)
				elif event.type == pygame.MOUSEMOTION and event.buttons[0]:
					self.mouse("move", *event.pos)
				elif event.type == pygame.MOUSEWHEEL and event.y:
					self.mouse("wheel_up" if event.y > 0 else "wheel_down", 0, 0)
				elif event.type == pygame.KEYDOWN:
					name = keys.get(event.key) or (event.unicode or "").upper()
					if name == "D" and event.unicode == "D":
						name = "SHIFT+D"
				if name == "SHIFT+D":
					self.own_divider(lambda picker: picker.run_pygame(screen, font, char_w, char_h, letter_w))
				self.scroll(18)
				what = self.press(name) if name else None
				self.scroll(18)
				if what == "SAVE" and self.changed:
					done, message = self.save()
					self.notice = message
				elif what == "SAVE":
					self.notice = "There is nothing to save."
				elif what == "EXIT" and (not self.changed or ask("Warning: the new order is not saved yet. Leave without saving it?")):
					pygame.event.clear()
					return message
			pygame.time.wait(15)
