class PETSCIIAnsiMap:
	"""Shows PETSCII with ordinary Unicode characters, for terminals without the C64 Pro Mono font.

	The block graphics were matched pixel by pixel with the C64 character ROM and are exact. Outlines, checkerboards
	and card symbols are the closest characters that normal terminal fonts have.
	"""
	# One entry per code, $A0 to $DF. "~" in front swaps the foreground and background colors: Unicode has a block for
	# "bottom 6/8 filled", but none for "top 2/8 filled".
	_A0_BF = (
		"  ▌ ▄ ▔ ▁ ▎ ▒ ~▊ ░ {A9} ~▊ ├ ▗ └ ┐ ▂ "
		"┌ ┴ ┬ ┤ ▎ ▍ ~▋ ~▆ ~▅ ▃ {BA} ▖ ▝ ┘ ▘ ▚"
	)
	_A0_BF_WIDE = (
		"   █_ ▄▄ ▔▔ ▁▁ ▌_ ▒▒ _▐ ░░ {A9} _▐ ├─ _▄ └─ ┐_ ▂▂ "
		"┌─ ┴─ ┬─ ┤_ ▌_ ▊_ _~▎ ~▆~▆ ~▅~▅ ▃▃ {BA} ▄_ _▀ ┘_ ▀_ ▀▄"
	)
	_UPPER_C0_DF = "─ ♠ │ ─ ─ ▔ ▂ ▎ │ ╮ ╰ ╯ └ ╲ ╱ ┌ ┐ ● ▂ ♥ ▎ ╭ ╳ ○ ♣ ~▊ ♦ ┼ ░ │ π ▜"
	_UPPER_C0_DF_WIDE = (
		"── ♠_ │_ ── ── ▔▔ ▂▂ _▌ ▌_ ╮_ ╰─ ╯_ └─ ▀▄ ▄▀ ┌─ ─┐ ●_ ▂▂ ♥_ ▌_ ╭─ ╳_ ○_ ♣_ _▐ ♦_ ┼─ ▒_ │_ π_ ▝▜"
	)
	# Characters missing from old console fonts, with the nearest one that is there
	_PLAIN = str.maketrans({
		"▘": "▀", "▝": "▀", "▔": "▀", "▖": "▄", "▗": "▄", "▁": "_", "▂": "▄", "▃": "▄", "▅": "▄", "▆": "▄",
		"▎": "▌", "▍": "▌", "▋": "▌", "▊": "▌", "▚": "▌", "▛": "█", "▜": "█", "▙": "█", "▟": "█", "▞": "▐",
		"╭": "┌", "╮": "┐", "╰": "└", "╯": "┘", "╱": "/", "╲": "\\", "╳": "X", "●": "•", "○": "o", "✓": "√",
	})
	# Two solid shapes that fill each other's gaps: showing the other one looks better than swapping the colors
	_OPPOSITE = dict(zip(" █▀▄▌▐▘▟▝▜▖▙▗▛▚▞", "█ ▄▀▐▌▟▘▙▖▜▝▛▗▞▚"))
	_tables = {}

	@classmethod
	def _build(cls, lowercase, wide):
		"""Returns {code: [(character, swapped), ...]} for every code that prints something."""
		def cells(text):
			out, swap = [], False
			for ch in text:
				if ch == "~":
					swap = True
				else:
					out.append((" " if ch == "_" and wide else ch, swap))
					swap = False
			return out

		if wide:
			special = {"A9": "▒▒" if lowercase else "▛▘", "BA": "✓_" if lowercase else "─┘"}
			graphics = cls._A0_BF_WIDE
		else:
			special = {"A9": "▒" if lowercase else "▛", "BA": "✓" if lowercase else "┘"}
			graphics = cls._A0_BF
		upper = cls._UPPER_C0_DF_WIDE if wide else cls._UPPER_C0_DF
		table = {0xA0: [(" ", False)] * (2 if wide else 1)}
		for code, text in enumerate(graphics.format(**special).split(), 0xA1):
			table[code] = cells(text)
		for code, text in enumerate(upper.split(), 0xC0):
			table[code] = cells(text)

		pad = [(" ", False)] if wide else []
		letters = {code: chr(code) for code in range(0x20, 0x5C)}
		letters.update({0x5C: "£", 0x5D: "]", 0x5E: "↑", 0x5F: "←"})
		if lowercase:
			for i in range(26):
				letters[0x41 + i] = chr(0x61 + i)
				letters[0xC1 + i] = chr(0x41 + i)
			table[0xDE] = cells("▒▒" if wide else "▒")
			table[0xDF] = cells("▒▒" if wide else "▒")
		for code, ch in letters.items():
			table[code] = [(ch, False)] + pad
		# The same characters appear a second time under other codes
		for code in range(0x60, 0x80):
			table[code] = table[code + 0x60]
		for code in range(0xE0, 0xFF):
			table[code] = table[code - 0x40]
		table[0xFF] = table[0xDE]
		return table

	@classmethod
	def cells(cls, code, lowercase, reverse=False, wide=False):
		"""The terminal characters for one PETSCII code, as [(character, colors swapped), ...]. Control codes give []."""
		key = (bool(lowercase), bool(wide))
		if key not in cls._tables:
			cls._tables[key] = cls._build(*key)
		out = []
		for ch, swap in cls._tables[key].get(code, []):
			swap ^= bool(reverse)
			if swap and ch in cls._OPPOSITE:
				ch, swap = cls._OPPOSITE[ch], False
			out.append((ch, swap))
		return out

	_NO_SPACE = frozenset(range(0x00, 0x20)) - {0x1D} | frozenset(range(0x80, 0xA0))
	_COLORS = frozenset((0x05, 0x1C, 0x1E, 0x1F, 0x81, 0x90)) | frozenset(range(0x95, 0xA0)) - {0x9D}

	@classmethod
	def guess_columns(cls, payload, ascii_text=False):
		"""Returns 40 or 80: the screen width a text or picture was most likely made for. Files do not say it anywhere."""
		if ascii_text:
			lines = payload[:65536].replace(b"\r", b"\n").split(b"\n")
			return 80 if max(map(len, lines)) > 40 else 40
		lines, line, color, reverse = [], [], 5, False
		for b in payload[:65536]:
			if b in (0x0D, 0x8D):
				lines.append(line)
				line, reverse = [], False
			elif b in (0x12, 0x92):
				reverse = b == 0x12
			elif b in cls._COLORS:
				color = b
			elif b not in cls._NO_SPACE:
				line.append(None if b in (0x20, 0x1D, 0xA0) and not reverse else (b, reverse, color))
		lines.append(line)
		longest = max(map(len, lines))
		if longest <= 40:
			return 40

		def lined_up(width):
			"""How often an edge in the picture has one right above it, which is most common at the right width.
			Plain areas such as a sky are left out, as they match at any width."""
			rows = [ln[i : i + width] for ln in lines for i in range(0, max(1, len(ln)), width)]
			same = seen = 0
			for above, row in zip(rows, rows[1:]):
				for x in range(1, len(row)):
					if row[x] != row[x - 1]:
						seen += 1
						same += x < len(above) and above[x] != above[x - 1]
			return same / seen if seen else 0

		at_40, at_80 = lined_up(40), lined_up(80)
		if longest <= 80:
			# Lines that end by themselves before column 80 speak for 80, unless there are only a few of them (a full
			# row of 40 that goes on in the next one) or 40 fits clearly better
			filled = [len(ln) for ln in lines if ln]
			few = sum(n > 40 for n in filled) * 3 < len(filled)
			return 40 if few or at_40 > at_80 * 1.05 else 80
		return 80 if at_80 > at_40 * 1.05 else 40

	@classmethod
	def starts_lowercase(cls, payload, rows):
		"""True if a file is best shown with the lowercase set, False for uppercase and graphics. rows is from lay_out.

		The last set the file switches to counts for the whole screen, as on the C64. Most files never name one: then
		shifted letters that form words speak for lowercase, and shifted letters used as line pieces for uppercase.
		"""
		to_upper, to_lower = payload.rfind(b"\x8e"), payload.rfind(b"\x0e")
		if to_upper != to_lower:
			return to_lower > to_upper

		def is_drawing(cell):
			return cell and (cell[1] or 0x7B <= cell[0] <= 0x7F or 0xA1 <= cell[0] <= 0xC0 or cell[0] >= 0xDB)

		plain_text = not any(is_drawing(cell) for row in rows[:1000] for cell in row)
		words = pieces = 0
		for row in rows[:1000]:
			run = [] # Letters next to each other: (letter, shifted, reversed)
			for cell in row + [None]:
				code = cell[0] if cell else 0
				shifted = 0x61 <= code <= 0x7A or 0xC1 <= code <= 0xDA
				is_letter = shifted or 0x41 <= code <= 0x5A
				if run and (not is_letter or run[-1][2] != cell[1]):
					text = "".join(letter for letter, _, _ in run)
					caps = [shift for _, shift, _ in run]
					vowels = sum(text.count(v) for v in "AEIOUY") / len(text)
					if caps[0] and not any(caps[1:]) and len(text) > 1 and vowels: # "Hello"
						words += 2 * len(text)
					elif all(caps) and len(text) > 3 and 0.2 <= vowels <= 0.67 and len(set(text)) * 2 > len(text) and max(map(text.count, text)) <= max(2, len(text) // 3): # "HELLO"
						words += len(text)
					elif text in ("I", "A") or (plain_text and len(set(text)) * 2 > len(text)):
						pass # A word as well as a line piece, or an abbreviation such as "BBS" in a letter
					else:
						pieces += sum(caps)
					run = []
				if is_letter:
					run.append((chr(0x40 + (code & 0x1F)), shifted, cell[1]))
				elif code in (0x7F, 0xA9, 0xDF, 0xE9): # Triangles, which are only a rough pattern in lowercase
					pieces += 1
		return words >= pieces

	@classmethod
	def lay_out(cls, payload, columns):
		"""Prints a file on an endless screen the way the C64 does, cursor movements included.

		Returns the rows. Every cell is (PETSCII code, reversed, color code), or None where nothing was printed.
		"""
		rows = [[None] * columns]
		row = col = top = 0 # top: the first row of the current screen page, which the cursor cannot leave
		color, reverse = 0x05, False

		def go_to(new_row):
			while len(rows) <= new_row:
				rows.append([None] * columns)
			return new_row

		for b in payload:
			if b in (0x0D, 0x8D):
				row, col, reverse = go_to(row + 1), 0, False
			elif b in (0x12, 0x92):
				reverse = b == 0x12
			elif b in cls._COLORS:
				color = b
			elif b == 0x11:
				row = go_to(row + 1)
			elif b == 0x91:
				row = max(top, len(rows) - 25, row - 1)
			elif b == 0x9D:
				if col:
					col -= 1
				elif row > max(top, len(rows) - 25):
					row, col = row - 1, columns - 1
			elif b == 0x13:
				row, col = max(top, len(rows) - 25), 0
			elif b == 0x93:
				# The C64 forgets the old screen here. It stays above the new one, so that it can still be read
				if any(any(line) for line in rows[top:]):
					top = go_to(len(rows))
				row, col = top, 0
			elif b == 0x14:
				if col:
					col -= 1
					rows[row][col:] = rows[row][col + 1 :] + [None]
			elif b == 0x94:
				rows[row][col:] = [None] + rows[row][col:-1]
			elif b == 0x1D or b not in cls._NO_SPACE:
				if b != 0x1D:
					rows[row][col] = (b, reverse, color)
				col += 1
				if col == columns:
					row, col = go_to(row + 1), 0
		while len(rows) > 1 and not any(rows[-1]):
			rows.pop()
		return rows

	@staticmethod
	def needs_plain():
		"""True where the usual fonts have only the few old block characters, or the terminal cannot print the others."""
		if "utf" not in (getattr(sys.stdout, "encoding", None) or "utf-8").lower():
			return True
		if os.name != "nt":
			return os.environ.get("TERM", "") == "linux" # The text console without a desktop
		try:
			# The old console has a real window of this class; Windows Terminal and others give a stand-in
			name = ctypes.create_unicode_buffer(64)
			get_window = ctypes.windll.kernel32.GetConsoleWindow
			get_window.restype = ctypes.c_void_p
			ctypes.windll.user32.GetClassNameW(ctypes.c_void_p(get_window()), name, 64)
			return name.value == "ConsoleWindowClass"
		except Exception:
			return False

	@classmethod
	def plain(cls, text):
		return text.translate(cls._PLAIN)
