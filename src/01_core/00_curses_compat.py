import os
import sys
import shutil
import ctypes

try:
	import curses
except ImportError:
	import msvcrt

	class _Win32CursesWindow:
		"""Double-buffered pure-Python ANSI + msvcrt replacement for curses stdscr."""
		def __init__(self):
			self._attrs = 0
			self._keypad = True
			self._nodelay = False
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
			self.erase()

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
			for ch in s:
				if col >= cols:
					break
				if col >= 0:
					self._back_buf[y][col] = (ch, active_attr)
				col += 1
			self._cur_y = y
			self._cur_x = min(cols - 1, max(0, col))

		def addch(self, y, x, ch, attr=None):
			self.addstr(y, x, chr(ch) if isinstance(ch, int) else str(ch), attr)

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
				}
				return scan_map.get(ext, -1)
			code = ord(ch)
			if code == 8:
				return curses.KEY_BACKSPACE
			return code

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
		ALL_MOUSE_EVENTS = 0x0FFFFFFF
		BUTTON1_CLICKED = 0x0004
		BUTTON1_DOUBLE_CLICKED = 0x0008
		_last_mouse = (0, 0, 0, 0, 0)

		def mousemask(self, newmask):
			return (newmask, 0)

		def getmouse(self):
			return self._last_mouse


		error = Exception

		def __init__(self):
			self._stdscr = _Win32CursesWindow()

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
			if os.name == "nt":
				kernel32 = ctypes.windll.kernel32
				handle = kernel32.GetStdHandle(-11)
				mode = ctypes.c_ulong()
				if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
					kernel32.SetConsoleMode(handle, mode.value | 0x0004)
			self.curs_set(0)

		def endwin(self):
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
