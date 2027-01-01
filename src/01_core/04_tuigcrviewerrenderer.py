class TUIGCRViewerRenderer:
	"""Draws the GCR editor in text mode. GCRViewEngine decides what is shown."""
	LIST_TOP = 5

	@staticmethod
	def paint_gcr_viewer_workspace(stdscr, ctx):
		if not ctx:
			return
		stdscr.erase()
		max_y, max_x = stdscr.getmaxyx()
		if max_y < 16 or max_x < 80:
			stdscr.addstr(0, 0, "The GCR editor needs a window of at least 80x16 characters. [ESC] Exit"[: max_x - 1])
			stdscr.refresh()
			return
		colors = {
			"text": curses.color_pair(2), "dim": curses.color_pair(2) | curses.A_DIM, "bad": curses.color_pair(6) | curses.A_BOLD,
			"good": curses.color_pair(7), "warn": curses.color_pair(8), "head": curses.color_pair(9),
		}
		top = TUIGCRViewerRenderer.LIST_TOP
		view = GCRViewEngine.screen(ctx, max_y - top - 6)
		room = max_x - 4
		stdscr.addstr(0, 2, view["title"][:room], colors["text"] | curses.A_BOLD)
		stdscr.addstr(1, 2, "-" * room, colors["dim"])
		stdscr.addstr(2, 2, view["headings"][0][:room], colors["warn"])
		stdscr.addstr(4, 2, view["headings"][1][:room], colors["text"] | curses.A_BOLD)
		for index, (text, color, marked) in enumerate(view["rows"]):
			if marked:
				stdscr.addstr(top + index, 2, text[:room].ljust(room), curses.color_pair(3))
			else:
				stdscr.addstr(top + index, 2, text[:room], colors[color])
		if view["cursor"]:
			row, column = view["cursor"]
			stdscr.addstr(top + row, 2 + column, view["rows"][row][0][column], curses.color_pair(3))
		stdscr.addstr(max_y - 5, 2, view["status"][:room], colors["warn"])
		for index, line in enumerate(view["footer"]):
			stdscr.addstr(max_y - 4 + index, 2, line[:room], colors["text"])
		ctx["click_lines"] = [(max_y - 4 + index, line) for index, line in enumerate(view["footer"])]
		stdscr.refresh()

	@staticmethod
	def key_name(code):
		"""The name GCRViewEngine uses for a key of curses, or an empty text."""
		names = {
			curses.KEY_UP: "UP", curses.KEY_DOWN: "DOWN", curses.KEY_LEFT: "LEFT", curses.KEY_RIGHT: "RIGHT", curses.KEY_PPAGE: "PGUP", curses.KEY_NPAGE: "PGDN",
			curses.KEY_HOME: "HOME", curses.KEY_END: "END", curses.KEY_BACKSPACE: "BACK", 8: "BACK", 127: "BACK", 9: "TAB", 10: "ENTER", 13: "ENTER", 343: "ENTER", 27: "ESC",
		}
		return names.get(code) or (chr(code) if 32 <= code < 127 else "")

	@staticmethod
	def mouse(ctx, x, y, bstate):
		"""Handles the mouse. Returns the name of a key if an option was clicked, or an empty text."""
		for kind in EditorMouse.text_kinds(bstate):
			if kind in ("wheel_up", "wheel_down"):
				GCRViewEngine.wheel(ctx, 1 if kind == "wheel_down" else -1)
			elif kind == "press":
				for row, line in ctx.get("click_lines", []):
					if y == row:
						return GCRViewEngine.line_key(ctx, line, x - 2)
				if 0 <= y - TUIGCRViewerRenderer.LIST_TOP < ctx["rows"]:
					GCRViewEngine.click(ctx, y - TUIGCRViewerRenderer.LIST_TOP, x - 2)
		return ""
