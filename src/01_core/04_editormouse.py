class EditorMouse:
	"""Mouse support for the BAM editor and the sector editor, shared by text mode and Pygame.

	The code that draws an editor notes where things are, in the units the mouse is reported in
	(text cells or pixels). The clicks are looked up there, so both always agree.
	"""
	EDITOR_MODES = ("EDITOR", "BAM_EDITOR", "GCR_VIEWER")
	DOUBLE_CLICK = 0.5 # Most seconds between the two clicks
	_normal_interval = None

	# --- Scroll bars. A bar is (start, length, arrow size, first shown, number shown, total), counting from 0 ---
	@staticmethod
	def thumb(bar):
		"""Returns where the thumb of a scroll bar starts and how long it is."""
		start, length, arrow, first, shown, total = bar
		track = max(1, length - 2 * arrow)
		if total <= shown:
			return start + arrow, track
		size = max(1, min(track - 1, max(arrow, track * shown // total)))
		first = max(0, min(first, total - shown))
		return start + arrow + round((track - size) * first / (total - shown)), size

	@staticmethod
	def _first_for(bar, thumb_start):
		"""Returns what to show first when the thumb is dragged to this place."""
		start, length, arrow, first, shown, total = bar
		room = max(1, length - 2 * arrow) - EditorMouse.thumb(bar)[1]
		if total <= shown or room <= 0:
			return 0
		return max(0, min(total - shown, round((total - shown) * (thumb_start - start - arrow) / room)))

	# --- BAM editor ---
	@staticmethod
	def bam_grid(ctx, left, top, cell_w, cell_h, cols, rows, bar_x, bar_y, bar_w, bar_h, slack=0):
		"""Notes where the BAM grid is drawn. Slack makes a thin vertical bar easier to hit."""
		ctx["mouse_grid"] = {
			"left": left, "top": top, "cell_w": cell_w, "cell_h": cell_h, "cols": cols, "rows": rows,
			"bar_x": bar_x, "bar_y": bar_y, "bar_w": bar_w, "bar_h": bar_h, "slack": slack,
		}

	@staticmethod
	def bam_options(ctx, lines, cell_w=1, cell_h=1):
		"""Notes where the options are drawn. Lines holds (x, y, text), with the options separated by bars."""
		keys = {"Toggle": " ", "Reverse": "r", "Write": "w", "Exit": "\x1b"}
		ctx["mouse_options"] = options = []
		for left, top, text in lines:
			for part in re.finditer(r"[^│|]+", text):
				label = part.group().strip()
				key = next((keys[word] for word in keys if word in label), None)
				if key:
					start = left + (part.start() + part.group().index(label)) * cell_w
					options.append((start, start + len(label) * cell_w, top, top + cell_h, key))

	@staticmethod
	def _is_second_click(ctx, place):
		"""Tells if the same place was clicked just before. A third click then counts as a first one again."""
		import time
		now = time.monotonic()
		last_place, last_time = ctx.get("mouse_last_click") or (None, 0)
		second = place is not None and place == last_place and now - last_time <= EditorMouse.DOUBLE_CLICK
		ctx["mouse_last_click"] = None if second else (place, now)
		return second

	@staticmethod
	def bam_bars(ctx):
		"""Returns the vertical (sectors) and the horizontal (tracks) scroll bar."""
		grid = ctx["mouse_grid"]
		max_t = ctx.get("max_track", 35)
		sectors = max([n for t, n in ctx.get("sector_map", {}).items() if t <= max_t] or [1])
		return (
			(grid["top"], grid["rows"] * grid["cell_h"], grid["bar_h"], ctx.get("top_visible_sector", 0), grid["rows"], sectors),
			(grid["left"], grid["cols"] * grid["cell_w"], grid["bar_w"], ctx.get("left_visible_track", 1) - 1, grid["cols"], max_t),
		)

	@staticmethod
	def bam_show_cursor(ctx):
		"""Scrolls the grid just enough to show the cursor. Used after the cursor was moved."""
		grid = ctx.get("mouse_grid", {})
		rows, cols = grid.get("rows", 16), grid.get("cols", 8)
		track, sector = ctx["cursor_track"], ctx["cursor_sector"]
		ctx["left_visible_track"] = max(track - cols + 1, min(ctx.get("left_visible_track", 1), track))
		ctx["top_visible_sector"] = max(sector - rows + 1, min(ctx.get("top_visible_sector", 0), sector))

	@staticmethod
	def _bam_scroll(ctx, first, vertical):
		"""Scrolls the grid, and takes the cursor along when it would go out of view."""
		grid = ctx["mouse_grid"]
		bar = EditorMouse.bam_bars(ctx)[0 if vertical else 1]
		first = max(0, min(first, bar[5] - bar[4]))
		if vertical:
			ctx["top_visible_sector"] = first
		else:
			ctx["left_visible_track"] = first + 1
		top, left = ctx.get("top_visible_sector", 0), ctx.get("left_visible_track", 1)
		track = max(left, min(ctx["cursor_track"], left + grid["cols"] - 1, ctx.get("max_track", 35)))
		sector = max(top, min(ctx["cursor_sector"], top + grid["rows"] - 1))
		ctx["cursor_track"] = track
		ctx["cursor_sector"] = max(0, min(sector, ctx.get("sector_map", {}).get(track, 21) - 1))

	@staticmethod
	def bam_event(ctx, kind, x, y):
		"""Handles "press", "move", "release", "wheel_up" or "wheel_down" in the BAM editor.
		Returns the key to act on when an option was clicked, or a sector was double-clicked."""
		if kind == "press":
			for x1, x2, y1, y2, key in ctx.get("mouse_options", ()):
				if x1 <= x < x2 and y1 <= y < y2:
					ctx["mouse_drag"] = None
					# A double click on an option counts once, or Reverse would undo itself
					return None if EditorMouse._is_second_click(ctx, key) else key
		grid = ctx.get("mouse_grid")
		if not grid:
			return
		bars = EditorMouse.bam_bars(ctx)
		if kind in ("wheel_up", "wheel_down"):
			EditorMouse._bam_scroll(ctx, bars[0][3] + (3 if kind == "wheel_down" else -3), True)
			return
		if kind in ("move", "release"):
			drag = ctx.get("mouse_drag")
			if drag:
				vertical, grab, last = drag
				pos = y if vertical else x
				if pos != last: # A press and release in one place is not a drag
					EditorMouse._bam_scroll(ctx, EditorMouse._first_for(bars[0 if vertical else 1], pos - grab), vertical)
					ctx["mouse_drag"] = (vertical, grab, pos)
				if kind == "release":
					ctx["mouse_drag"] = None
			return

		ctx["mouse_drag"] = None
		right, bottom = grid["left"] + grid["cols"] * grid["cell_w"], grid["top"] + grid["rows"] * grid["cell_h"]
		if grid["left"] <= x < right and grid["top"] <= y < bottom:
			track = ctx.get("left_visible_track", 1) + (x - grid["left"]) // grid["cell_w"]
			sector = ctx.get("top_visible_sector", 0) + (y - grid["top"]) // grid["cell_h"]
			if track <= ctx.get("max_track", 35) and sector < ctx.get("sector_map", {}).get(track, 0):
				ctx["cursor_track"], ctx["cursor_sector"] = track, sector
				return " " if EditorMouse._is_second_click(ctx, (track, sector)) else None
			ctx["mouse_last_click"] = None
			return
		ctx["mouse_last_click"] = None
		if grid["bar_x"] - grid["slack"] <= x < grid["bar_x"] + grid["bar_w"] + grid["slack"] and grid["top"] <= y < bottom:
			vertical, pos = True, y
		elif grid["left"] <= x < right and grid["bar_y"] <= y < grid["bar_y"] + grid["bar_h"]:
			vertical, pos = False, x
		else:
			return
		bar = bars[0 if vertical else 1]
		start, length, arrow, first, shown, total = bar
		if total <= shown:
			return
		if pos < start + arrow:
			EditorMouse._bam_scroll(ctx, first - 1, vertical)
		elif pos >= start + length - arrow:
			EditorMouse._bam_scroll(ctx, first + 1, vertical)
		else:
			thumb_start, size = EditorMouse.thumb(bar)
			if thumb_start <= pos < thumb_start + size:
				grab = pos - thumb_start
			else: # Next to the thumb: bring it here
				grab = size // 2
				EditorMouse._bam_scroll(ctx, EditorMouse._first_for(bar, pos - grab), vertical)
			ctx["mouse_drag"] = (vertical, grab, pos)

	# --- Sector editor ---
	@staticmethod
	def sector_areas(ctx, hex_left, char_left, top, char_w, char_h, lines):
		"""Notes where the bytes and the [+], [-] and [J] options are drawn. Lines holds (x, y, text)."""
		buttons = []
		for left, line_top, text in lines:
			offset = 0
			for part in text.split("│"):
				label = part.strip()
				if label[:3] in ("[+]", "[-]", "[J]"):
					start = left + (offset + part.index(label)) * char_w
					buttons.append((start, start + len(label) * char_w, line_top, line_top + char_h, label[1].lower()))
				offset += len(part) + 1
		ctx["mouse_areas"] = (hex_left, char_left, top, char_w, char_h, buttons)

	@staticmethod
	def sector_press(ctx, x, y):
		"""Moves the cursor to the clicked byte. Returns the key to act on when an option was clicked."""
		areas = ctx.get("mouse_areas")
		if not areas:
			return None
		hex_left, char_left, top, char_w, char_h, buttons = areas
		for x1, x2, y1, y2, key in buttons:
			if x1 <= x < x2 and y1 <= y < y2:
				return key
		row = (y - top) // char_h
		if 0 <= row < 16:
			for left, width in ((hex_left, 3 * char_w), (char_left, char_w)):
				col = (x - left) // width
				if 0 <= col < 16:
					ctx["cursor_offset"] = row * 16 + col
					break
		return None

	# --- Text mode input ---
	@staticmethod
	def set_text_mouse(in_editor):
		"""In the editors every press and release counts at once, and moving with the button down is reported."""
		dragging = getattr(curses, "REPORT_MOUSE_POSITION", 0) if in_editor else 0
		try:
			curses.mousemask(curses.ALL_MOUSE_EVENTS | dragging)
			if in_editor:
				before = curses.mouseinterval(0)
				if EditorMouse._normal_interval is None:
					EditorMouse._normal_interval = before if before and before > 0 else 200
			elif EditorMouse._normal_interval is not None:
				curses.mouseinterval(EditorMouse._normal_interval)
		except Exception:
			pass
		if os.name != "nt":
			# Curses only asks the terminal for clicks. 1002 adds moves with the button down; 1000 is clicks only
			if in_editor and not getattr(EditorMouse, "_undo_at_exit", False):
				import atexit
				EditorMouse._undo_at_exit = True
				atexit.register(lambda: (sys.stdout.write("\033[?1002l"), sys.stdout.flush()))
			sys.stdout.write("\033[?1002h" if in_editor else "\033[?1002l\033[?1000h")
			sys.stdout.flush()

	@staticmethod
	def label_key(text, column):
		"""Returns the key named in the part of a line that was clicked, such as C for "[C]: Casing", or None."""
		start = 0
		for part in re.split(r"[│|]", text):
			if start <= column < start + len(part):
				label = re.search(r"\[(ESC|ENTER|SPACE|TAB|F[23]|SHIFT\+D|[A-Z0-9])\]", part)
				return label.group(1) if label else None
			start += len(part) + 1
		return None

	@staticmethod
	def text_getch(stdscr):
		"""Waits for a key. The built-in curses replacement only reports clicks when it is asked to."""
		if hasattr(stdscr, "getch_or_wheel"):
			return stdscr.getch_or_wheel(buttons=True)
		return stdscr.getch()

	@staticmethod
	def text_click():
		"""Returns (column, row) if the mouse event that curses just reported is a left click, or None."""
		try:
			_, x, y, _, bstate = curses.getmouse()
		except Exception:
			return None
		return (x, y) if "press" in EditorMouse.text_kinds(bstate) else None

	@staticmethod
	def text_label_key(line, x):
		"""Like label_key, but gives the key as the number that curses uses."""
		key = EditorMouse.label_key(line, x)
		return {None: -1, "ESC": 27, "ENTER": 10, "TAB": 9}.get(key) or ord(key.lower())

	@staticmethod
	def choice_at(line, column):
		"""Returns the key of the answer at a place in a line such as "[Y] Yes   [N / ESC] No", as the number that curses uses, or -1."""
		for part in re.finditer(r"\[(\w+)[^\]]*\][^\[│|]*", line):
			if part.start() <= column < part.start() + len(part.group().rstrip()):
				key = part.group(1).lower()
				return 27 if key == "esc" else ord(key[0])
		return -1

	@staticmethod
	def text_choice(window, line, left, top):
		"""Waits for a key in a question box. A click on an answer gives its key. The line with the answers is at this place on the screen."""
		key = EditorMouse.text_getch(window)
		if key != getattr(curses, "KEY_MOUSE", 409):
			return key
		x, y = EditorMouse.text_click() or (-1, -1)
		return EditorMouse.choice_at(line, x - left) if y == top else -1

	@staticmethod
	def text_kinds(bstate):
		"""Returns what a curses mouse event means here."""
		if bstate & getattr(curses, "BUTTON4_PRESSED", 0x00010000):
			return ["wheel_up"]
		if bstate & getattr(curses, "BUTTON5_PRESSED", 0x00200000):
			return ["wheel_down"]
		whole = getattr(curses, "BUTTON1_CLICKED", 0x0004) | getattr(curses, "BUTTON1_DOUBLE_CLICKED", 0x0008) | getattr(curses, "BUTTON1_TRIPLE_CLICKED", 0)
		if bstate & whole:
			return ["press", "release"]
		if bstate & getattr(curses, "BUTTON1_PRESSED", 0x0002):
			return ["press"]
		if bstate & getattr(curses, "BUTTON1_RELEASED", 0x0001):
			return ["release"]
		# The curses for Windows reports a move with no state at all
		return ["move"] if not bstate or bstate & getattr(curses, "REPORT_MOUSE_POSITION", 0) else []
