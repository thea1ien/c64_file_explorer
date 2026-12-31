class TextField:
	"""A line of text that is being typed, with a cursor that can be anywhere in it. Both screen modes use it."""
	TEXT_KEYS = {
		8: "BACKSPACE", 127: "BACKSPACE", 263: "BACKSPACE", 260: "LEFT", 261: "RIGHT", 262: "HOME", 330: "DELETE",
	}

	def __init__(self, text="", limit=16, change=None, allowed=None, wide=False):
		"""change: turns a typed character into the one to use, such as str.upper. allowed: tells if a character
		can be used. wide: letters outside of plain ASCII can be typed in text mode too."""
		self.limit, self.change, self.allowed, self.wide = limit, change, allowed, wide
		self._bytes = b""
		self.text = text

	@property
	def text(self):
		return "".join(self._chars)

	@text.setter
	def text(self, value):
		self._chars = list(value)
		self.at, self.top = len(self._chars), 0

	def set_limit(self, limit):
		"""Changes the longest length, and shortens the text to it."""
		self.limit = limit
		del self._chars[limit:]
		self.at = min(self.at, len(self._chars))

	def insert(self, text):
		for char in text:
			char = self.change(char) if self.change else char
			if len(self._chars) < self.limit and char.isprintable() and (not self.allowed or self.allowed(char)):
				self._chars.insert(self.at, char)
				self.at += 1

	def insert_code(self, code):
		"""Inserts any PETSCII character. Returns False if there is no room."""
		if len(self._chars) >= self.limit:
			return False
		char = PetsciiName.char(code)
		self._chars.insert(self.at, self.change(char) if self.change else char)
		self.at += 1
		return True

	def press(self, key):
		"""Moves the cursor or deletes a character."""
		if key == "LEFT":
			self.at = max(0, self.at - 1)
		elif key == "RIGHT":
			self.at = min(len(self._chars), self.at + 1)
		elif key == "HOME":
			self.at = 0
		elif key == "END":
			self.at = len(self._chars)
		elif key == "BACKSPACE" and self.at:
			self.at -= 1
			del self._chars[self.at]
		elif key == "DELETE":
			del self._chars[self.at : self.at + 1]

	def show(self, width):
		"""Returns the part of the text that fits, followed by one more place for the cursor behind the last character."""
		self.top = max(0, min(self.top, self.at, len(self._chars) - width))
		self.top = max(self.top, self.at - width)
		return "".join(self._chars[self.top : self.top + width + 1]).ljust(width + 1)

	def text_key(self, key):
		"""Handles a key from curses. Returns False if it means nothing in a text field."""
		name = self.TEXT_KEYS.get(key)
		for curses_name, meaning in (("KEY_BACKSPACE", "BACKSPACE"), ("KEY_LEFT", "LEFT"), ("KEY_RIGHT", "RIGHT"), ("KEY_HOME", "HOME"), ("KEY_END", "END"), ("KEY_DC", "DELETE")):
			if key == getattr(curses, curses_name, None):
				name = meaning
		if name:
			self.press(name)
		elif 32 <= key <= 126:
			self.insert(chr(key))
		elif self.wide and os.name == "nt" and 160 <= key <= 255:
			self.insert(chr(key))
		elif self.wide and os.name != "nt" and 128 <= key <= 255: # Letters such as é arrive byte by byte
			self._bytes = (self._bytes + bytes([key]))[-4:]
			try:
				self.insert(self._bytes.decode("utf-8"))
			except UnicodeDecodeError:
				return True
		else:
			return False
		self._bytes = b""
		return True

	def pygame_key(self, event):
		"""Handles a key from Pygame. Returns False if it means nothing in a text field."""
		name = {
			pygame.K_BACKSPACE: "BACKSPACE", pygame.K_DELETE: "DELETE", pygame.K_LEFT: "LEFT",
			pygame.K_RIGHT: "RIGHT", pygame.K_HOME: "HOME", pygame.K_END: "END",
		}.get(event.key)
		if event.key == pygame.K_v and getattr(event, "mod", 0) & (pygame.KMOD_CTRL | pygame.KMOD_META):
			try: # Pasting, as every terminal can do in text mode
				self.insert(pygame.scrap.get_text())
			except Exception:
				pass
		elif event.unicode and event.unicode.isprintable(): # First, as the number pad gives digits with these keys
			self.insert(event.unicode)
		elif name:
			self.press(name)
		else:
			return False
		return True


class FieldForm:
	"""Remembers where the lines of a pop-up are, so that they can be clicked. Both screen modes use it.
	Columns and rows are counted in characters in text mode, and in pixels in Pygame."""
	c64_font = None # The built-in C64 font, once Pygame has started

	def __init__(self):
		self.start(0, 0)

	def start(self, left, right):
		"""Call this before the lines are drawn again."""
		self.left, self.right, self.lines, self.foot = left, right, [], None

	def put_text(self, stdscr, row, x, y, text, attr, field=None, active=False):
		"""Draws a line in text mode. row: what a click on it gives, or None. A field is shown behind "[ "."""
		special = [(at, PetsciiName.code_of(char)) for at, char in enumerate(text) if field and PetsciiName.code_of(char) is not None]
		for at, _ in special:
			text = text[:at] + " " + text[at + 1 :]
		stdscr.addstr(y, x, text, attr)
		for at, code in special:
			PetsciiName.draw_text(stdscr, y, x + at, [code], attr)
		start = text.index("[ ") + 2 if field else 0
		if row is not None:
			self.lines.append((row, x, y, text, field, start))
		if field and active:
			at = start + field.at - field.top
			if at < len(text):
				stdscr.addstr(y, x + at, text[at], curses.color_pair(4) | curses.A_BOLD)
				if at in dict(special):
					PetsciiName.draw_text(stdscr, y, x + at, [dict(special)[at]], curses.color_pair(4) | curses.A_BOLD)

	def put_pygame(self, screen, font, row, x, y, text, color, letter_w, char_h, field=None, active=False):
		"""Draws a line in Pygame."""
		special = [(at, PetsciiName.code_of(char)) for at, char in enumerate(text) if field and PetsciiName.code_of(char) is not None]
		for at, _ in special:
			text = text[:at] + " " + text[at + 1 :]
		screen.blit(font.render(text, True, color), (x, y))
		for at, code in special:
			PetsciiName.draw_pygame(screen, x + at * letter_w, y, [code], color, letter_w)
		start = text.index("[ ") + 2 if field else 0
		if row is not None:
			self.lines.append((row, x, y, text, field, start))
		if field and active:
			at = start + field.at - field.top
			if at < len(text):
				pygame.draw.rect(screen, (0, 0, 170), (x + at * letter_w, y, letter_w, char_h))
				screen.blit(font.render(text[at], True, (255, 255, 255)), (x + at * letter_w, y))
				if at in dict(special):
					PetsciiName.draw_pygame(screen, x + at * letter_w, y, [dict(special)[at]], (255, 255, 255), letter_w)

	def footer(self, x, y, text):
		self.foot = (x, y, text)

	def click(self, x, y, letter_w=1, char_h=1):
		"""Puts the cursor where a field was clicked. Returns (row or None, key or None) for the pop-up."""
		if not self.left <= x < self.right:
			return None, None
		if self.foot and self.foot[1] <= y < self.foot[1] + char_h:
			return None, EditorMouse.label_key(self.foot[2], (x - self.foot[0]) // letter_w)
		for row, left, top, text, field, start in self.lines:
			if not top <= y < top + char_h:
				continue
			column = (x - left) // letter_w
			if field:
				if start <= column <= text.rindex("]"):
					field.at = min(len(field.text), field.top + column - start)
			elif "< " in text and " >" in text: # The arrows around a choice
				if abs(column - text.index("< ")) <= 1:
					return row, "LEFT"
				if abs(column - text.rindex(" >") - 1) <= 1:
					return row, "RIGHT"
			return row, None
		return None, None

	def read_text(self, stdscr):
		"""Waits for a key in text mode. Returns (key or -1, clicked row or None)."""
		key = EditorMouse.text_getch(stdscr)
		if key != getattr(curses, "KEY_MOUSE", 409):
			return key, None
		place = EditorMouse.text_click()
		if not place:
			return -1, None
		row, label = self.click(*place)
		return {"ESC": 27, "ENTER": 10, "TAB": 9, "F2": curses.KEY_F0 + 2, "LEFT": curses.KEY_LEFT, "RIGHT": curses.KEY_RIGHT}.get(label, -1), row

	def read_pygame(self, event, letter_w, char_h):
		"""Turns a click into a key event if it means one. Returns (event, clicked row or None)."""
		if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
			return event, None
		row, label = self.click(*event.pos, letter_w, char_h)
		key = {"ESC": pygame.K_ESCAPE, "ENTER": pygame.K_RETURN, "TAB": pygame.K_TAB, "F2": pygame.K_F2, "LEFT": pygame.K_LEFT, "RIGHT": pygame.K_RIGHT}.get(label)
		return (pygame.event.Event(pygame.KEYDOWN, key=key, unicode="", mod=0) if key else event), row
