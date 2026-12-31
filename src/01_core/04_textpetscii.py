class PetsciiName:
	"""Names with any PETSCII character in them, while they are typed or changed.

	Characters that a keyboard has are kept as they are. All others are kept as one private character per code,
	from U+E000 on, so that a name keeps its exact bytes.
	"""
	FIRST = 0xE000

	@classmethod
	def code_of(cls, char):
		"""Returns the PETSCII code of a private character, or None for an ordinary one."""
		code = ord(char) - cls.FIRST if len(char) == 1 else -1
		return code if 0 <= code <= 0xFF else None

	@classmethod
	def char(cls, code):
		if 0x41 <= code <= 0x5A:
			return chr(code + 32)
		return chr(code) if 0x21 <= code <= 0x5B or code == 0x5D else chr(cls.FIRST + code)

	@classmethod
	def from_bytes(cls, raw):
		"""Turns a stored name into text. Spaces at both ends are kept as private characters, as typed ones are cut off."""
		raw = bytes(raw).rstrip(b"\xa0\x00")
		first, last = len(raw) - len(raw.lstrip(b" ")), len(raw.rstrip(b" "))
		return "".join(" " if code == 0x20 and first <= at < last else cls.char(code) for at, code in enumerate(raw))

	@classmethod
	def to_bytes(cls, text, length=16):
		"""Turns text into the bytes to store, padded with $A0."""
		out = bytearray()
		for char in str(text or "").upper()[:length]:
			code = cls.code_of(char)
			out.append(code if code is not None else ord(char) if 32 <= ord(char) <= 126 else 0x3F)
		return bytes(out).ljust(length, b"\xa0")

	@classmethod
	def plain(cls, text):
		"""For messages: shows the special characters the way the panels do."""
		return "".join(char if cls.code_of(char) is None else PETSCIIDecoder.decode_name([cls.code_of(char)]) or "_" for char in text)

	@staticmethod
	def look(code):
		"""Returns (printed code, reversed). Between quotes the C64 shows control codes as reversed characters."""
		return (code + 0x40, True) if code & 0x7F < 0x20 else (code, False)

	@classmethod
	def pygame_char(cls, code):
		"""The character of the built-in C64 font."""
		printed, reverse = cls.look(code)
		return chr((0xE100 if PetsciiPicker.lowercase else 0xE000) + (0x200 if reverse else 0) + printed)

	@classmethod
	def text_cell(cls, code):
		"""Returns (character, colors swapped) for text mode."""
		if PetsciiPicker.uses_pro_font():
			return cls.pygame_char(code), False
		printed, reverse = cls.look(code)
		char, swapped = PETSCIIAnsiMap.cells(printed, PetsciiPicker.lowercase, reverse)[0]
		return (PETSCIIAnsiMap.plain(char) if PETSCIIAnsiMap.needs_plain() else char), swapped

	@classmethod
	def draw_text(cls, stdscr, y, x, codes, attr):
		for at, code in enumerate(codes):
			char, swapped = cls.text_cell(code)
			stdscr.addstr(y, x + at, char, attr ^ curses.A_REVERSE if swapped else attr)

	@classmethod
	def draw_pygame(cls, screen, x, y, codes, color, width=16):
		for at, code in enumerate(codes):
			glyph = FieldForm.c64_font.render(cls.pygame_char(code), True, color)
			screen.blit(pygame.transform.smoothscale(glyph, (width, 16)) if width != 16 else glyph, (x + at * width, y))


class PetsciiPicker:
	"""A window with all PETSCII characters to choose from, like an on-screen keyboard. Both screen modes use it."""
	ROWS = (0x20, 0x40, 0xA0, 0xC0, 0x00, 0x80) # The first code of each row of 32. The other codes only repeat these
	BLOCKED = {
		0x00: "ends the line in a directory", 0x0D: "starts a new line in a directory", 0x14: "deletes a character in a directory",
		0x22: "ends the name in a directory", 0x8D: "starts a new line in a directory", 0xA0: "ends the name on the disk",
	}
	WIDTH, HEIGHT = 74, 17
	lowercase = False # The character set that is shown: the C64 starts with uppercase and graphics
	_pro_font = None

	def __init__(self, field, title):
		self.field, self.title = field, title
		self.row, self.column, self.notice = 0, 1, ""
		self.form, self.grid = FieldForm(), (0, 0, 1, 1)

	@classmethod
	def uses_pro_font(cls):
		"""Text mode only: tells if the user said that the terminal uses the C64 Pro Mono font."""
		if cls._pro_font is None:
			cls._pro_font = bool(ConfigurationManager.load_application_settings().get("petscii_pro_font", False))
		return cls._pro_font

	@classmethod
	def switch_pro_font(cls):
		cls._pro_font = not cls.uses_pro_font()
		config = ConfigurationManager.load_application_settings()
		config["petscii_pro_font"] = cls._pro_font
		ConfigurationManager.save_application_settings(config)

	@property
	def code(self):
		return self.ROWS[self.row] + self.column

	def heading(self):
		return f"PETSCII CHARACTERS - {'Lowercase and uppercase' if PetsciiPicker.lowercase else 'Uppercase and graphics'}"

	def footer(self, text_mode):
		other = "Uppercase Set" if PetsciiPicker.lowercase else "Lowercase Set"
		font = f" | [F3] {'Normal Font' if self.uses_pro_font() else 'Pro Mono Font'}" if text_mode else ""
		return f" [ENTER] Add | [TAB] {other}{font} | [ESC] Done "

	def note(self):
		"""One line about the chosen character."""
		code = self.code
		text = f"${code:02X} ({code})"
		if code in self.BLOCKED:
			return f"{text}  Cannot be used: it {self.BLOCKED[code]}"
		if code == 0x20:
			return f"{text}  Space"
		if code in b"*?:,=":
			return f"{text}  Hard to load: it has a special meaning to the drive"
		return text + ("  Control code, shown reversed in a directory" if self.look_reversed(code) else "")

	@staticmethod
	def look_reversed(code):
		return PetsciiName.look(code)[1]

	def add(self):
		if self.code in self.BLOCKED:
			self.notice = "This character cannot be used in a name."
		elif not self.field.insert_code(self.code):
			self.notice = f"The name is full ({self.field.limit} characters)."

	def click(self, x, y):
		"""Adds the character at this place. Returns False if there is none."""
		left, top, cell_w, cell_h = self.grid
		column, row = (x - left) // cell_w, (y - top) // cell_h
		if not (0 <= column < 32 and 0 <= row < len(self.ROWS)):
			return False
		self.row, self.column, self.notice = int(row), int(column), ""
		self.add()
		return True

	def press(self, name):
		"""Handles a key by name. Returns True when the window is to close."""
		self.notice = ""
		if name == "ESC":
			return True
		if name == "TAB":
			PetsciiPicker.lowercase = not PetsciiPicker.lowercase
		elif name == "ENTER":
			self.add()
		elif name in ("LEFT", "RIGHT"):
			self.column = (self.column + (1 if name == "RIGHT" else -1)) % 32
		elif name in ("UP", "DOWN"):
			self.row = (self.row + (1 if name == "DOWN" else -1)) % len(self.ROWS)
		return False

	def run_text(self, stdscr):
		"""Shows the window in text mode."""
		keys = {
			27: "ESC", 9: "TAB", 10: "ENTER", 13: "ENTER", curses.KEY_ENTER: "ENTER", curses.KEY_LEFT: "LEFT",
			curses.KEY_RIGHT: "RIGHT", curses.KEY_UP: "UP", curses.KEY_DOWN: "DOWN",
		}
		while True:
			max_y, max_x = stdscr.getmaxyx()
			left, top = max(0, (max_x - self.WIDTH) // 2), max(0, (max_y - self.HEIGHT) // 2)
			base, bright = curses.color_pair(4), curses.color_pair(4) | curses.A_BOLD
			self.form.start(left, left + self.WIDTH)
			for row in range(self.HEIGHT):
				edge = row in (0, self.HEIGHT - 1)
				stdscr.addstr(top + row, left, ("+" + "-" * (self.WIDTH - 2) + "+") if edge else ("|" + " " * (self.WIDTH - 2) + "|"), base)
			stdscr.addstr(top + 1, left + 3, self.heading(), bright)
			stdscr.addstr(top + 2, left + 2, "-" * (self.WIDTH - 4), base)
			self.grid = (left + 7, top + 3, 2, 1)
			for row, first in enumerate(self.ROWS):
				stdscr.addstr(top + 3 + row, left + 2, f"${first:02X}", base)
				for column in range(32):
					if first + column not in self.BLOCKED:
						PetsciiName.draw_text(stdscr, top + 3 + row, left + 7 + column * 2, [first + column], bright)
			at_y, at_x = top + 3 + self.row, left + 7 + self.column * 2
			if self.code in self.BLOCKED:
				stdscr.addstr(at_y, at_x, " ", curses.color_pair(3))
			else:
				PetsciiName.draw_text(stdscr, at_y, at_x, [self.code], curses.color_pair(3))
			stdscr.addstr(top + 10, left + 3, self.note(), base)
			self.form.put_text(stdscr, 0, left + 3, top + 12, f" {self.title:<10} : [ {self.field.show(self.field.limit)}] ", curses.color_pair(3), self.field, True)
			self.draw_preview_text(stdscr, top + 13, left + 3, self.field, base)
			if self.notice:
				stdscr.addstr(top + 14, left + 3, self.notice, curses.color_pair(2) | curses.A_BOLD)
			foot = self.footer(True)
			foot_x = left + (self.WIDTH - len(foot)) // 2
			stdscr.addstr(top + 15, foot_x, foot, curses.A_REVERSE)
			self.form.footer(foot_x, top + 15, foot)
			stdscr.refresh()

			key = EditorMouse.text_getch(stdscr)
			if key == getattr(curses, "KEY_MOUSE", 409):
				place = EditorMouse.text_click()
				if not place or self.click(*place):
					continue
				_, label = self.form.click(*place)
				key = {"ESC": 27, "ENTER": 10, "TAB": 9, "F3": curses.KEY_F0 + 3}.get(label, -1)
			if key < 0:
				continue
			if key == curses.KEY_F0 + 3:
				self.switch_pro_font()
			elif key in keys:
				if self.press(keys[key]):
					return
			elif key == 32: # Also kept at both ends of the name, where a typed one is cut off
				self.notice = "" if self.field.insert_code(0x20) else f"The name is full ({self.field.limit} characters)."
			else:
				self.notice = ""
				self.field.text_key(key)

	def run_pygame(self, screen, font, char_w, char_h, letter_w):
		"""Shows the window in Pygame. Returns False if the program is to close."""
		behind = screen.copy()
		keys = {
			pygame.K_ESCAPE: "ESC", pygame.K_TAB: "TAB", pygame.K_RETURN: "ENTER", pygame.K_KP_ENTER: "ENTER", pygame.K_LEFT: "LEFT",
			pygame.K_RIGHT: "RIGHT", pygame.K_UP: "UP", pygame.K_DOWN: "DOWN",
		}
		width, height = self.WIDTH * char_w, self.HEIGHT * char_h
		left, top = char_w * 3, char_h * 7
		white, pale = (255, 255, 255), (170, 255, 238)
		while True:
			self.form.start(left, left + width)
			pygame.draw.rect(screen, (0, 0, 170), (left, top, width, height))
			pygame.draw.rect(screen, white, (left, top, width, height), 2)
			screen.blit(font.render(f" {self.heading()}", True, (255, 255, 85)), (left + char_w * 2, top + char_h // 2))
			screen.blit(font.render("-" * ((width - char_w * 4) // letter_w), True, pale), (left + char_w * 2, top + char_h * 3 // 2))
			self.grid = (left + char_w * 7, top + char_h * 5 // 2, char_w * 2, char_h + 2)
			grid_x, grid_y, cell_w, cell_h = self.grid
			for row, first in enumerate(self.ROWS):
				screen.blit(font.render(f"${first:02X}", True, pale), (left + char_w * 2, grid_y + row * cell_h))
				for column in range(32):
					chosen = (row, column) == (self.row, self.column)
					if chosen:
						pygame.draw.rect(screen, white, (grid_x + column * cell_w, grid_y + row * cell_h, cell_w, cell_h))
					if first + column not in self.BLOCKED:
						PetsciiName.draw_pygame(screen, grid_x + column * cell_w + 2, grid_y + row * cell_h + 1, [first + column], (0, 0, 170) if chosen else white)
			screen.blit(font.render(f" {self.note()}", True, pale), (left + char_w * 2, top + char_h * 10))
			field_y = top + char_h * 12
			pygame.draw.rect(screen, white, (left + char_w * 2, field_y, width - char_w * 4, char_h))
			self.form.put_pygame(screen, font, 0, left + char_w * 2, field_y, f" {self.title:<10} : [ {self.field.show(self.field.limit)}] ", (0, 0, 0), letter_w, char_h, self.field, True)
			self.draw_preview_pygame(screen, font, left + char_w * 2, top + char_h * 13 + 4, self.field, letter_w)
			if self.notice:
				screen.blit(font.render(f" {self.notice}", True, (255, 119, 119)), (left + char_w * 2, top + char_h * 14 + 6))
			foot = self.footer(False)
			foot_x = left + (width - len(foot) * letter_w) // 2
			screen.blit(font.render(foot, True, (170, 255, 255)), (foot_x, top + char_h * 15 + 8))
			self.form.footer(foot_x, top + char_h * 15 + 8, foot)
			pygame.display.flip()
			for event in pygame.event.get():
				if event.type == pygame.QUIT:
					pygame.event.post(event)
					return False
				if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.click(*event.pos):
					continue
				event, _ = self.form.read_pygame(event, letter_w, char_h)
				if event.type != pygame.KEYDOWN:
					continue
				if event.key in keys:
					if self.press(keys[event.key]):
						screen.blit(behind, (0, 0))
						return True
				elif event.key == pygame.K_SPACE:
					self.notice = "" if self.field.insert_code(0x20) else f"The name is full ({self.field.limit} characters)."
				else:
					self.notice = ""
					self.field.pygame_key(event)
			pygame.time.wait(15)

	# --- How the name looks on a C64 ---
	@staticmethod
	def _shown(field):
		return PetsciiName.to_bytes(field.text.strip(), field.limit).rstrip(b"\xa0")

	@classmethod
	def draw_preview_text(cls, stdscr, y, x, field, attr):
		label = ' On the C64 :   "'
		codes = cls._shown(field)
		stdscr.addstr(y, x, label + " " * len(codes) + '"', attr)
		PetsciiName.draw_text(stdscr, y, x + len(label), codes, attr | curses.A_BOLD)

	@classmethod
	def draw_preview_pygame(cls, screen, font, x, y, field, letter_w):
		label = " On the C64 : "
		screen.blit(font.render(label, True, (170, 255, 238)), (x, y))
		PetsciiName.draw_pygame(screen, x + len(label) * letter_w, y, b'"' + cls._shown(field) + b'"', (255, 255, 255))
