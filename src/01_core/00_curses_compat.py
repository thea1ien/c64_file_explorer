import os
import sys
import shutil
import ctypes
import time
import unicodedata

try:
	import curses
except ImportError:
	import msvcrt

	def _draw_box(win, rows, cols):
		win.addstr(0, 0, "┌" + "─" * (cols - 2) + "┐")
		for r in range(1, rows - 1):
			win.addstr(r, 0, "│")
			win.addstr(r, cols - 1, "│")
		win.addstr(rows - 1, 0, "└" + "─" * (cols - 2) + "┘")

	class _Win32SubWindow:
		"""A smaller window drawn on top of the main one, as made by curses.newwin."""
		def __init__(self, parent, rows, cols, top, left):
			self._parent, self._rows, self._cols, self._top, self._left = parent, rows, cols, top, left
			for r in range(rows):
				self.addstr(r, 0, " " * cols)

		def getmaxyx(self):
			return (self._rows, self._cols)

		def addstr(self, y, x, text, attr=0):
			if 0 <= y < self._rows:
				self._parent.addstr(self._top + y, self._left + x, str(text)[: max(0, self._cols - x)], attr)

		def box(self):
			_draw_box(self, self._rows, self._cols)

		def keypad(self, flag):
			self._parent.keypad(flag)

		def refresh(self):
			self._parent.refresh()

		def getch(self):
			return self._parent.getch()

		def getch_or_wheel(self, buttons=False):
			return self._parent.getch_or_wheel(buttons)

	class _MouseRecord(ctypes.Structure):
		_fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short), ("buttons", ctypes.c_uint32), ("control", ctypes.c_uint32), ("flags", ctypes.c_uint32)]

	class _InputRecord(ctypes.Structure):
		_fields_ = [("kind", ctypes.c_uint16), ("mouse", _MouseRecord)]

	# An own copy of the library, so that the types set here do not affect other users of ctypes.windll
	_console = ctypes.WinDLL("kernel32")
	_console.GetStdHandle.restype = ctypes.c_void_p
	_console.GetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
	_console.SetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
	_console.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
	for _call in (_console.PeekConsoleInputW, _console.ReadConsoleInputW):
		_call.argtypes = [ctypes.c_void_p, ctypes.POINTER(_InputRecord), ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]

	class _ScreenInfo(ctypes.Structure):
		_fields_ = [(name, ctypes.c_short) for name in ("width", "height", "cursor_x", "cursor_y")] + [("colors", ctypes.c_uint16)] + [
			(name, ctypes.c_short) for name in ("left", "top", "right", "bottom", "max_width", "max_height")
		]

	_console.GetConsoleScreenBufferInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(_ScreenInfo)]

	def _wait_for_key_or_mouse(buttons):
		"""Waits for input. Returns (x, y, state) for the mouse wheel, or None when a key can be read.
		With buttons also for the left button going down or up, and for moving while it is down."""
		handle = _console.GetStdHandle(-10) # STD_INPUT_HANDLE
		old_mode = ctypes.c_uint32()
		if not _console.GetConsoleMode(handle, ctypes.byref(old_mode)):
			return None # The input is not a console
		# Mouse on, quick edit off, and no line editing or Ctrl+C handling: the same as while msvcrt waits for a key
		_console.SetConsoleMode(handle, (old_mode.value | 0x0010 | 0x0080) & ~0x0047)
		record, count = _InputRecord(), ctypes.c_uint32()
		try:
			while not msvcrt.kbhit():
				if _console.WaitForSingleObject(handle, 0xFFFFFFFF) != 0:
					return None
				if not _console.PeekConsoleInputW(handle, ctypes.byref(record), 1, ctypes.byref(count)):
					return None
				if not count.value or msvcrt.kbhit():
					continue
				# Not a key that types something, so nothing is lost by taking it out
				_console.ReadConsoleInputW(handle, ctypes.byref(record), 1, ctypes.byref(count))
				if record.kind != 0x0002: # Not a mouse event
					continue
				mouse, state = record.mouse, 0
				if mouse.flags == 0x0004: # Wheel turned
					state = curses.BUTTON5_PRESSED if mouse.buttons & 0x80000000 else curses.BUTTON4_PRESSED
				elif buttons and mouse.flags == 0x0001: # Moved
					state = curses.REPORT_MOUSE_POSITION if mouse.buttons & 1 else 0
				elif buttons and mouse.flags in (0, 0x0002): # A button changed, or the second press of a double click
					state = curses.BUTTON1_PRESSED if mouse.buttons & 1 else curses.BUTTON1_RELEASED
				if state:
					# The position counts from the start of the scroll-back text, not from the visible part
					screen = _ScreenInfo()
					_console.GetConsoleScreenBufferInfo(_console.GetStdHandle(-11), ctypes.byref(screen))
					return (mouse.x - screen.left, mouse.y - screen.top, state)
			return None
		finally:
			_console.SetConsoleMode(handle, old_mode.value)

	class _Win32CursesWindow:
		"""Double-buffered pure-Python ANSI + msvcrt replacement for curses stdscr."""
		def __init__(self):
			self._attrs = 0
			self._keypad = True
			self._nodelay = False
			self._report_wheel = False
			self._report_buttons = False
			self._color_map = {}
			self._cur_y = 0
			self._cur_x = 0
			self._back_buf = []
			self._front_buf = []
			self._buf_size = (0, 0)
			self._ensure_buffers()

		def _ensure_buffers(self):
			rows, cols = self.getmaxyx()
			if (rows, cols) != self._buf_size:
				self._buf_size = (rows, cols)
				self._back_buf = [[(" ", 0) for _ in range(cols)] for _ in range(rows)]
				self._front_buf = [[None for _ in range(cols)] for _ in range(rows)]

		def keypad(self, flag):
			self._keypad = bool(flag)

		def nodelay(self, flag):
			self._nodelay = bool(flag)

		def timeout(self, ms):
			self._nodelay = (ms == 0)

		def getmaxyx(self):
			cols, rows = shutil.get_terminal_size(fallback=(80, 25))
			return (rows, cols)

		def erase(self):
			self._ensure_buffers()
			rows, cols = self._buf_size
			for r in range(rows):
				self._back_buf[r] = [(" ", 0) for _ in range(cols)]

		def clear(self):
			# Unlike erase, this also repaints everything, in case something else wrote to the screen
			self.force_full_redraw()

		def force_full_redraw(self):
			self.erase()
			rows, cols = self._buf_size
			self._front_buf = [[None for _ in range(cols)] for _ in range(rows)]

		def clrtoeol(self):
			self._ensure_buffers()
			rows, cols = self._buf_size
			if 0 <= self._cur_y < rows:
				for c in range(max(0, self._cur_x), cols):
					self._back_buf[self._cur_y][c] = (" ", self._attrs)

		def clrtobot(self):
			self.clrtoeol()
			rows, cols = self._buf_size
			for r in range(self._cur_y + 1, rows):
				self._back_buf[r] = [(" ", self._attrs) for _ in range(cols)]
				
		def attron(self, attr):
			if attr & 0xFF00:
				self._attrs &= ~0xFF00 # A new color pair replaces the old one
			self._attrs |= attr

		def attroff(self, attr):
			self._attrs &= ~attr

		def attrset(self, attr):
			self._attrs = attr

		def _format_ansi(self, attr):
			codes = ["0"]
			pair_id = (attr >> 8) & 0xFF
			if pair_id in self._color_map:
				fg, bg = self._color_map[pair_id]
				codes.append(str(30 + fg))
				codes.append(str(40 + bg))
			if attr & curses.A_BOLD:
				codes.append("1")
			if attr & curses.A_DIM:
				codes.append("2")
			if attr & curses.A_BLINK:
				codes.append("5")
			if attr & curses.A_REVERSE:
				codes.append("7")
			return f"\033[{';'.join(codes)}m"

		def addstr(self, y, x, text, attr=None):
			self._ensure_buffers()
			rows, cols = self._buf_size
			if y < 0 or y >= rows or x >= cols:
				return
			active_attr = self._attrs if attr is None else attr
			s = str(text)
			col = x
			row = self._back_buf[y]
			for ch in s:
				if unicodedata.combining(ch) or ch in "\ufe0e\ufe0f\u200d":
					if 0 < col <= cols: # Takes no space of its own: belongs to the character before it
						row[col - 1] = (row[col - 1][0] + ch, row[col - 1][1])
					continue
				width = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
				if col + width > cols:
					break
				if col >= 0:
					if row[col][0] == "" and col > 0: # Covering the right half of a wide character
						row[col - 1] = (" ", row[col - 1][1])
					row[col] = (ch, active_attr)
					end = col + width
					if end < cols and row[end][0] == "":
						row[end] = (" ", row[end][1])
					if width == 2:
						row[col + 1] = ("", active_attr)
				col += width
			self._cur_y = y
			self._cur_x = min(cols - 1, max(0, col))

		def addch(self, y, x, ch, attr=None):
			self.addstr(y, x, chr(ch) if isinstance(ch, int) else str(ch), attr)

		def box(self):
			rows, cols = self.getmaxyx()
			_draw_box(self, rows, cols)

		def getkey(self):
			code = self.getch()
			if code < 0:
				raise curses.error("no input")
			if code == 13:
				return "\n"
			for name in dir(curses):
				if name.startswith("KEY_") and getattr(curses, name) == code:
					return name
			return chr(code)

		def getstr(self, y=None, x=None, n=1023):
			"""Reads a line of typed text, showing it as it is typed. Returns bytes, like the real curses."""
			y = self._cur_y if y is None else y
			x = self._cur_x if x is None else x
			typed = ""
			while True:
				self.addstr(y, x, typed + " ")
				self.refresh()
				sys.stdout.write(f"\033[{y + 1};{x + len(typed) + 1}H\033[?25h")
				sys.stdout.flush()
				code = self.getch()
				if code in (10, 13):
					sys.stdout.write("\033[?25l")
					sys.stdout.flush()
					return typed.encode("utf-8")
				if code in (8, 127, curses.KEY_BACKSPACE):
					typed = typed[:-1]
				elif 32 <= code < 256 and code != 127 and len(typed) < n:
					typed += chr(code)

		def move(self, y, x):
			self._cur_y = y
			self._cur_x = x

		def refresh(self):
			if not self._nodelay and msvcrt.kbhit():
				return
			self._ensure_buffers()
			rows, cols = self._buf_size
			out = []
			last_attr = None

			for r in range(rows):
				if self._back_buf[r] == self._front_buf[r]:
					continue
				out.append(f"\033[{r + 1};1H")
				row_cells = self._back_buf[r]
				for c in range(cols):
					ch, attr = row_cells[c]
					if attr != last_attr:
						out.append(self._format_ansi(attr))
						last_attr = attr
					out.append(ch)
				self._front_buf[r] = list(row_cells)

			if out:
				out.append("\033[0m")
				sys.stdout.write("".join(out))
			sys.stdout.flush()

		def getch(self):
			if self._nodelay and not msvcrt.kbhit():
				return -1
			if self._report_wheel and not self._nodelay:
				event = _wait_for_key_or_mouse(self._report_buttons)
				if event:
					curses._last_mouse = (0, event[0], event[1], 0, event[2])
					return curses.KEY_MOUSE
			ch = msvcrt.getwch()
			if ch in ("\x00", "\xe0"):
				ext = msvcrt.getwch()
				scan_map = {
					"H": curses.KEY_UP,
					"P": curses.KEY_DOWN,
					"K": curses.KEY_LEFT,
					"M": curses.KEY_RIGHT,
					"G": curses.KEY_HOME,
					"O": curses.KEY_END,
					"I": curses.KEY_PPAGE,
					"Q": curses.KEY_NPAGE,
					"R": curses.KEY_IC,
					"S": curses.KEY_DC,
					";": curses.KEY_F1,
					"<": curses.KEY_F2,
					"=": curses.KEY_F3,
					">": curses.KEY_F4,
					"?": curses.KEY_F5,
					"@": curses.KEY_F6,
					"A": curses.KEY_F7,
					"B": curses.KEY_F8,
					"C": curses.KEY_F9,
					"D": curses.KEY_F10,
					"\x85": curses.KEY_F11,
					"\x86": curses.KEY_F12,
				}
				return scan_map.get(ext, -1)
			code = ord(ch)
			if code == 8:
				return curses.KEY_BACKSPACE
			return code

		def getch_or_wheel(self, buttons=False):
			"""Like getch, but also gives KEY_MOUSE for the mouse wheel, and with buttons for the left button.
			For callers that know what to do with it."""
			self._report_wheel, self._report_buttons = True, buttons
			try:
				return self.getch()
			finally:
				self._report_wheel = self._report_buttons = False

	class _Win32CursesModule:
		"""Emulates the Python curses module API using native Windows VT100 + msvcrt."""
		COLOR_BLACK = 0
		COLOR_RED = 1
		COLOR_GREEN = 2
		COLOR_YELLOW = 3
		COLOR_BLUE = 4
		COLOR_MAGENTA = 5
		COLOR_CYAN = 6
		COLOR_WHITE = 7

		A_NORMAL = 0
		A_BOLD = 1 << 16
		A_DIM = 1 << 17
		A_REVERSE = 1 << 18
		A_UNDERLINE = 1 << 19
		A_BLINK = 1 << 20

		KEY_DOWN = 258
		KEY_UP = 259
		KEY_LEFT = 260
		KEY_RIGHT = 261
		KEY_HOME = 262
		KEY_BACKSPACE = 263
		KEY_F0 = 264
		KEY_F1 = 265
		KEY_F2 = 266
		KEY_F3 = 267
		KEY_F4 = 268
		KEY_F5 = 269
		KEY_F6 = 270
		KEY_F7 = 271
		KEY_F8 = 272
		KEY_F9 = 273
		KEY_F10 = 274
		KEY_F11 = 275
		KEY_F12 = 276
		KEY_DC = 330
		KEY_IC = 331
		KEY_NPAGE = 338
		KEY_PPAGE = 339
		KEY_END = 360
		KEY_ENTER = 343
		KEY_RESIZE = 410
		KEY_MOUSE = 409
		# Keypad arrows: never sent here, but they need numbers of their own so that "no key" (-1) is not mistaken for them
		KEY_A2 = 450
		KEY_C2 = 456
		ALL_MOUSE_EVENTS = 0x0FFFFFFF
		BUTTON1_RELEASED = 0x0001
		BUTTON1_PRESSED = 0x0002
		BUTTON1_CLICKED = 0x0004
		BUTTON1_DOUBLE_CLICKED = 0x0008
		BUTTON4_PRESSED = 0x00010000 # Wheel up
		BUTTON5_PRESSED = 0x00200000 # Wheel down
		REPORT_MOUSE_POSITION = 0x20000000
		_last_mouse = (0, 0, 0, 0, 0)

		def mousemask(self, newmask):
			return (newmask, 0)

		def getmouse(self):
			return self._last_mouse


		error = Exception

		def __init__(self):
			self._stdscr = _Win32CursesWindow()
			self._ended = False

		def initscr(self):
			return self._stdscr

		def newwin(self, rows, cols, top=0, left=0):
			return _Win32SubWindow(self._stdscr, rows, cols, top, left)

		def napms(self, ms):
			time.sleep(ms / 1000)

		def isendwin(self):
			return self._ended

		def start_color(self):
			pass

		def use_default_colors(self):
			pass

		def curs_set(self, visibility):
			sys.stdout.write("\033[?25h" if visibility else "\033[?25l")
			sys.stdout.flush()

		def noecho(self):
			pass

		def echo(self):
			pass

		def cbreak(self):
			pass

		def nocbreak(self):
			pass

		def init_pair(self, pair_id, fg, bg):
			self._stdscr._color_map[pair_id] = (max(0, fg), max(0, bg))

		def color_pair(self, pair_id):
			return (pair_id & 0xFF) << 8
			
		def def_prog_mode(self):
			pass

		def reset_prog_mode(self):
			self._ended = False
			self._stdscr.force_full_redraw()
			if os.name == "nt":
				kernel32 = ctypes.windll.kernel32
				handle = kernel32.GetStdHandle(-11)
				mode = ctypes.c_ulong()
				if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
					kernel32.SetConsoleMode(handle, mode.value | 0x0004)
			self.curs_set(0)

		def endwin(self):
			self._ended = True
			self.curs_set(1)
			sys.stdout.write("\033[0m\033[2J\033[H")
			sys.stdout.flush()

		def doupdate(self):
			sys.stdout.flush()

		def flushinp(self):
			while msvcrt.kbhit():
				msvcrt.getwch()

		def wrapper(self, func, *args, **kwargs):
			# Enable Windows 10/11 Virtual Terminal Processing + Mouse Input
			if os.name == "nt":
				kernel32 = ctypes.windll.kernel32
				out_h = kernel32.GetStdHandle(-11)	# STD_OUTPUT_HANDLE
				out_m = ctypes.c_ulong()
				if kernel32.GetConsoleMode(out_h, ctypes.byref(out_m)):
					kernel32.SetConsoleMode(out_h, out_m.value | 0x0004)
				in_h = kernel32.GetStdHandle(-10)	# STD_INPUT_HANDLE
				in_m = ctypes.c_ulong()
				if kernel32.GetConsoleMode(in_h, ctypes.byref(in_m)):
					kernel32.SetConsoleMode(in_h, (in_m.value | 0x0010 | 0x0080) & ~0x0040)
			self.curs_set(0)
			try:
				return func(self._stdscr, *args, **kwargs)
			finally:
				self.curs_set(1)
				sys.stdout.write("\033[0m\033[2J\033[H")
				sys.stdout.flush()

	curses = _Win32CursesModule()
	sys.modules["curses"] = curses
