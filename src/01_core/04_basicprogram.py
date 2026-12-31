class BasicProgram:
	"""Lists Commodore BASIC programs as text, and turns such text back into a program.

	There are two ways to write the text. The magazine style has capital letters and names like {CLR} and
	{3 DOWN}. The petcat style is what the petcat program of VICE makes and reads: small letters, {clr}{down}{down}.
	"""
	_V2 = (
		"END FOR NEXT DATA INPUT# INPUT DIM READ LET GOTO RUN IF RESTORE GOSUB RETURN REM STOP ON WAIT LOAD SAVE "
		"VERIFY DEF POKE PRINT# PRINT CONT LIST CLR CMD SYS OPEN CLOSE GET NEW TAB( TO FN SPC( THEN NOT STEP "
		"+ - * / ^ AND OR > = < SGN INT ABS USR FRE POS SQR RND LOG EXP COS SIN TAN ATN PEEK LEN STR$ VAL ASC "
		"CHR$ LEFT$ RIGHT$ MID$ GO"
	).split()
	_V35 = (
		"RGR RCLR RLUM JOY RDOT DEC HEX$ ERR$ INSTR ELSE RESUME TRAP TRON TROFF SOUND VOL AUTO PUDEF GRAPHIC PAINT "
		"CHAR BOX CIRCLE GSHAPE SSHAPE DRAW LOCATE COLOR SCNCLR SCALE HELP DO LOOP EXIT DIRECTORY DSAVE DLOAD HEADER "
		"SCRATCH COLLECT COPY RENAME BACKUP DELETE RENUMBER KEY MONITOR USING UNTIL WHILE"
	).split()
	_V7_CE = "POT BUMP PEN RSPPOS RSPRITE RSPCOLOR XOR RWINDOW POINTER".split() # From $CE $02
	_V7_FE = (
		"BANK FILTER PLAY TEMPO MOVSPR SPRITE SPRCOLOR RREG ENVELOPE SLEEP CATALOG DOPEN APPEND DCLOSE BSAVE BLOAD "
		"RECORD CONCAT DVERIFY DCLEAR SPRSAV COLLISION BEGIN BEND WINDOW BOOT WIDTH SPRDEF QUIT STASH - FETCH - SWAP "
		"OFF FAST SLOW"
	).split() # From $FE $02; "-" is not used

	# Code: (magazine name, petcat name)
	_CONTROLS = {
		0x03: ("STOP", "stop"), 0x05: ("WHT", "wht"), 0x08: ("DISH", "dish"), 0x09: ("ENSH", "ensh"),
		0x0E: ("LOWER CASE", "swlc"), 0x11: ("DOWN", "down"), 0x12: ("RVS ON", "rvon"), 0x13: ("HOME", "home"),
		0x14: ("DEL", "del"), 0x1B: ("ESC", "esc"), 0x1C: ("RED", "red"), 0x1D: ("RIGHT", "rght"), 0x1E: ("GRN", "grn"),
		0x1F: ("BLU", "blu"), 0x81: ("ORANGE", "orng"), 0x85: ("F1", "f1"), 0x86: ("F3", "f3"), 0x87: ("F5", "f5"),
		0x88: ("F7", "f7"), 0x89: ("F2", "f2"), 0x8A: ("F4", "f4"), 0x8B: ("F6", "f6"), 0x8C: ("F8", "f8"),
		0x8D: ("SHIFT-RETURN", "sret"), 0x8E: ("UPPER CASE", "swuc"), 0x90: ("BLK", "blk"), 0x91: ("UP", "up"),
		0x92: ("RVS OFF", "rvof"), 0x93: ("CLR", "clr"), 0x94: ("INST", "inst"), 0x95: ("BROWN", "brn"),
		0x96: ("LT RED", "lred"), 0x97: ("GRAY 1", "gry1"), 0x98: ("GRAY 2", "gry2"), 0x99: ("LT GREEN", "lgrn"),
		0x9A: ("LT BLUE", "lblu"), 0x9B: ("GRAY 3", "gry3"), 0x9C: ("PUR", "pur"), 0x9D: ("LEFT", "left"),
		0x9E: ("YEL", "yel"), 0x9F: ("CYN", "cyn"), 0xA0: ("SHIFT-SPACE", "$a0"), 0xA9: ("SHIFT-POUND", "SHIFT-POUND"),
		0xBA: ("SHIFT-@", "SHIFT-@"), 0xC0: ("SHIFT-*", "SHIFT-*"), 0xDB: ("SHIFT-+", "SHIFT-+"),
		0xDD: ("SHIFT--", "SHIFT--"), 0xDF: ("CBM-*", "CBM-*"), 0xFF: ("PI", "$ff"),
		0x5C: ("POUND", None), 0x5F: ("LEFT ARROW", None),
	}
	_CBM_KEYS = "K I T @ G + M POUND - N Q D Z S P A E R W H J L Y U O - F C X V B".split() # From $A1; "-" is on SHIFT
	_ALIASES = {
		"CLEAR": 0x93, "CLS": 0x93, "SHIFT-CLR": 0x93, "SHIFT-HOME": 0x93, "SHIFT-CLR/HOME": 0x93, "CLR/HOME": 0x13, "HOM": 0x13,
		"RVS": 0x12, "REV": 0x12, "RVSON": 0x12, "REV ON": 0x12, "REVERSE": 0x12, "REVERSE ON": 0x12, "RVRS": 0x12, "CTRL-9": 0x12,
		"OFF": 0x92, "RVSOFF": 0x92, "REV OFF": 0x92, "REVERSE OFF": 0x92, "ROFF": 0x92, "CTRL-0": 0x92,
		"CRSR UP": 0x91, "CRSR DOWN": 0x11, "CRSR LEFT": 0x9D, "CRSR RIGHT": 0x1D, "CUR UP": 0x91, "CUR DOWN": 0x11,
		"CUR LEFT": 0x9D, "CUR RIGHT": 0x1D, "CD": 0x11, "CU": 0x91, "CL": 0x9D, "CR": 0x1D, "RT": 0x1D, "LT": 0x9D, "DN": 0x11,
		"BLACK": 0x90, "WHITE": 0x05, "CYAN": 0x9F, "PURPLE": 0x9C, "GREEN": 0x1E, "BLUE": 0x1F, "YELLOW": 0x9E, "ORG": 0x81,
		"LIGHT RED": 0x96, "PINK": 0x96, "LIGHT GREEN": 0x99, "LIGHT BLUE": 0x9A, "GRAY1": 0x97, "GRAY2": 0x98, "GRAY3": 0x9B,
		"GREY 1": 0x97, "GREY 2": 0x98, "GREY 3": 0x9B, "GREY1": 0x97, "GREY2": 0x98, "GREY3": 0x9B, "DARK GRAY": 0x97,
		"MEDIUM GRAY": 0x98, "GRAY": 0x98, "LIGHT GRAY": 0x9B, "DARK GREY": 0x97, "MEDIUM GREY": 0x98, "GREY": 0x98, "LIGHT GREY": 0x9B,
		"CTRL-1": 0x90, "CTRL-2": 0x05, "CTRL-3": 0x1C, "CTRL-4": 0x9F, "CTRL-5": 0x9C, "CTRL-6": 0x1E, "CTRL-7": 0x1F, "CTRL-8": 0x9E,
		"CBM-1": 0x81, "CBM-2": 0x95, "CBM-3": 0x96, "CBM-4": 0x97, "CBM-5": 0x98, "CBM-6": 0x99, "CBM-7": 0x9A, "CBM-8": 0x9B,
		"INSERT": 0x94, "INS": 0x94, "DELETE": 0x14, "LOWERCASE": 0x0E, "LOWER": 0x0E, "UPPERCASE": 0x8E, "UPPER": 0x8E,
		"SPACE": 0x20, "SPACES": 0x20, "SPC": 0x20, "SP": 0x20, "SHIFT-SPC": 0xA0, "UP ARROW": 0x5E, "BACK ARROW": 0x5F, "POUND": 0x5C,
		"CBM-POUND": 0xA8, "CBM--": 0xDC, "RETURN": 0x0D, "RET": 0x0D, "PI": 0xFF,
	}
	_names = None

	@classmethod
	def _codes_by_name(cls):
		if cls._names is None:
			names = {}
			for code in range(1, 27):
				names[f"CTRL-{chr(64 + code)}"] = code
			for code, both in cls._CONTROLS.items():
				for name in both:
					if name and not name.startswith("$"):
						names[name.upper()] = code
			for at, key in enumerate(cls._CBM_KEYS):
				if key != "-":
					names["CBM-" + key] = 0xA1 + at
			for at in range(26):
				names[f"SHIFT-{chr(65 + at)}"] = 0xC1 + at
			names.update(cls._ALIASES)
			cls._names = names
		return cls._names

	@classmethod
	def _name_of(cls, code, magazine):
		"""Returns the name of a character that has no key on a PC keyboard, or None."""
		if code in cls._CONTROLS:
			name = cls._CONTROLS[code][0 if magazine else 1]
			return name if name else None
		if code == 0xDC:
			return "CBM--"
		if code <= 0x1A:
			return f"CTRL-{chr(64 + code)}" if code not in (0x0A, 0x0D) else f"${code:02x}"
		if 0xA1 <= code <= 0xBF:
			return "CBM-" + cls._CBM_KEYS[code - 0xA1]
		if 0xC1 <= code <= 0xDA:
			return f"SHIFT-{chr(code - 0x80)}" if magazine else None
		return f"${code:02x}" if code < 0x20 or code >= 0x60 else None

	@classmethod
	def _tokens(cls, dialect):
		"""Returns the BASIC words as {word: bytes}, in the order in which the C64 looks for them."""
		words = {word: bytes([0x80 + at]) for at, word in enumerate(cls._V2)}
		if dialect == "2":
			return words
		for at, word in enumerate(cls._V35):
			if dialect == "3.5" or word != "RLUM":
				words[word] = bytes([0xCC + at])
		if dialect == "7":
			words.update({word: bytes([0xFE, 2 + at]) for at, word in enumerate(cls._V7_FE) if word != "-"})
			words.update({word: bytes([0xCE, 2 + at]) for at, word in enumerate(cls._V7_CE)})
		return words

	# ------------------------------------------------------------------ finding the program in a file

	@staticmethod
	def _split_code(text):
		"""Splits the bytes of a line into (kind, byte): C for code, S for text in quotes, T for REM and D for DATA text."""
		quoted = rem = data = False
		out = []
		for byte in text:
			if byte == 0x22 and not rem:
				quoted = not quoted
				out.append(("D" if data else "C", byte))
				continue
			if quoted:
				out.append(("S", byte))
				continue
			if data and byte == 0x3A:
				data = False
			out.append(("T" if rem else "D" if data else "C", byte))
			if not (rem or data):
				rem, data = byte == 0x8F, byte == 0x83
		return out

	@classmethod
	def find(cls, payload):
		"""Looks for a BASIC program at the start of a file that begins with its load address.

		Returns a dict: kind is "BASIC", "MIX" (machine language or data follows) or "NONE", and lines holds
		(number, bytes, position in the file). End is where the program stops, sys the address of the first SYS.
		"""
		payload = bytes(payload)
		if payload[:8] == b"C64File\0": # A .p00 file has the program after a header of 26 bytes
			payload = payload[26:]
		found = {"kind": "NONE", "load": None, "data": payload, "lines": [], "end": 0, "sys": None, "dialect": "2"}
		if len(payload) < 3:
			return found
		load = found["load"] = payload[0] | payload[1] << 8
		usual_start = load & 0xFF == 1 and load >> 8 in (0x04, 0x08, 0x10, 0x12, 0x1C, 0x20, 0x40)

		pos, lines, shift = 2, [], None
		while pos + 4 <= len(payload):
			if payload[pos + 1] == 0: # A link to page zero ends the program
				break
			stop = payload.find(b"\0", pos + 4)
			if stop < 0:
				break
			link, number = payload[pos] | payload[pos + 1] << 8, payload[pos + 2] | payload[pos + 3] << 8
			text = payload[pos + 4 : stop]
			# The C64 works out the links again when it loads a program, so they may be wrong
			off = link - (stop + 1)
			linked = off == (load - 2 if shift is None else shift)
			code = [byte for kind, byte in cls._split_code(text) if kind == "C"] if usual_start and not linked and len(text) <= 255 else []
			plausible = number <= 63999 and any(byte >= 0x80 for byte in code) and all(0x20 <= byte < 0x60 or 0x80 <= byte < 0xFF for byte in code)
			if not linked and not plausible or not text and not linked:
				break
			if shift is None:
				shift = off
			lines.append((number, text, pos))
			pos = stop + 1
		if not lines or not any(byte >= 0x80 or 0x20 <= byte < 0x60 for byte in lines[0][1]):
			return found
		finished = payload[pos + 1 : pos + 2] in (b"\0", b"")
		if shift != load - 2 and len(lines) == 1 and not finished:
			return found # One line with a wrong link, and no end mark after it, is not enough to go by
		end = min(len(payload), pos + 2) if finished else pos
		rest = payload[end:]
		found.update(kind="MIX" if len(rest) > 2 and any(rest) else "BASIC", lines=lines, end=end)

		code = bytes(byte for _, text, _ in lines for kind, byte in cls._split_code(text) if kind == "C")
		if load in (0x1C01, 0x4001):
			found["dialect"] = "7"
		elif load == 0x1001 and any(0xCC <= byte < 0xFE for byte in code):
			found["dialect"] = "3.5"
		for _, text, _ in lines:
			call = re.search(rb"\x9E[ (]*(\d{3,5})", text)
			if call and int(call.group(1)) <= 0xFFFF:
				found["sys"] = int(call.group(1))
				break
		return found

	# ------------------------------------------------------------------ program to text

	@classmethod
	def list_line(cls, text, dialect="2", magazine=True):
		"""Returns the bytes of a program line as text, without the line number."""
		by_code = {code: word for word, code in cls._tokens(dialect).items()}
		parts, at = [], 0 # Each part is (text, name of a special character or None)
		marked = cls._split_code(text)
		leading = True
		while at < len(marked):
			kind, byte = marked[at]
			if kind == "C" and byte >= 0x80:
				code = bytes([byte])
				if code not in by_code and at + 1 < len(marked):
					code += bytes([marked[at + 1][1]])
				if code in by_code:
					word = by_code[code]
					parts.append((word if magazine else word.lower(), None))
					at += len(code)
					leading = False
					continue
			at += 1
			name = cls._name_of(byte, magazine)
			if not name and kind in "CD" and byte >= 0xC1:
				name = f"SHIFT-{chr(byte - 0x80)}" # As a plain letter it would get lost
			if byte == 0x20 and (leading or magazine and at == len(marked)):
				name = "SPACE" if magazine else "space" # These would get lost
			elif byte == 0x20 and magazine and kind == "S" and (marked[at : at + 1] == [("S", 0x20)] or parts and parts[-1][1] == "SPACE"):
				name = "SPACE" # Two or more in a row are hard to count
			leading = leading and byte == 0x20
			if name:
				parts.append(("", name))
			elif 0x41 <= byte <= 0x5A:
				parts.append((chr(byte) if magazine else chr(byte + 32), None))
			else:
				parts.append((chr(byte & 0x7F) if byte >= 0xC1 else chr(byte), None))

		out, at = [], 0
		while at < len(parts):
			plain, name = parts[at]
			count = 1
			while magazine and name and at + count < len(parts) and parts[at + count][1] == name:
				count += 1
			if not name:
				out.append(plain)
			elif count == 1:
				out.append("{" + name + "}")
			else:
				out.append(f"{{{count} {name}{'S' if name == 'SPACE' else ''}}}")
			at += count
		return "".join(out)

	@classmethod
	def to_text(cls, found, magazine=True):
		"""Returns the whole listing as a list of text lines."""
		lines = []
		for number, text, _ in found["lines"]:
			lines.append(f"{number if magazine else format(number, '5d')} {cls.list_line(text, found['dialect'], magazine)}")
		return lines

	@classmethod
	def to_file(cls, found, magazine=True, name=""):
		"""Returns the listing as the bytes of a text file."""
		lines = cls.to_text(found, magazine)
		if found["load"] != 0x0801: # As petcat does it, so that the text can be turned back into the same program
			basic = f" BASIC {found['dialect']}" if found["dialect"] == "3.5" else ""
			lines.insert(0, f";{name} =={found['load']:04x}=={basic}")
		return (os.linesep.join(lines) + os.linesep).encode("ascii", "replace")

	# ------------------------------------------------------------------ text to program

	@staticmethod
	def _read_text(data):
		"""Returns the content of a text file made on a PC or on a Commodore as a list of lines."""
		data = bytes(data)
		if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
			text = data.decode("utf-16", "replace")
		elif b"\n" not in data and b"\r" in data: # Commodore text only has carriage returns
			chars = []
			shifted = any(0xC1 <= byte <= 0xDA for byte in data)
			for byte in data:
				if 0x41 <= byte <= 0x5A and shifted:
					chars.append(chr(byte + 32))
				elif 0xC1 <= byte <= 0xDA:
					chars.append(chr(byte - 0x80))
				elif byte in (0x0D, 0x5C) or 0x20 <= byte < 0x7F:
					chars.append(chr(byte))
				else:
					chars.append(f"{{${byte:02x}}}")
			text = "".join(chars)
		else:
			try:
				text = data.decode("utf-8-sig")
			except UnicodeDecodeError:
				text = data.decode("cp1252", "replace")
		for old, new in (("\u201c", '"'), ("\u201d", '"'), ("\u2018", "'"), ("\u2019", "'"), ("\u2013", "-"), ("\u2014", "-"), ("\u00a0", " "), ("\u2026", "...")):
			text = text.replace(old, new)
		return text.replace("\r\n", "\n").replace("\r", "\n").replace("\x1a", "").split("\n")

	@classmethod
	def _codes_in_braces(cls, inside):
		"""Returns the bytes for what is written in braces, such as CLR, 3 DOWN, down*3, $a0 or 147. None if unknown."""
		names = cls._codes_by_name()

		def one(name):
			if name in names:
				return names[name]
			for start, meant in (("C=-", "CBM-"), ("C= ", "CBM-"), ("CMDR-", "CBM-"), ("CMDR ", "CBM-"), ("COMMODORE-", "CBM-"), ("CBM ", "CBM-"), ("SHIFT ", "SHIFT-"), ("SHFT-", "SHIFT-"), ("CTRL ", "CTRL-")):
				if name.startswith(start) and meant + name[len(start):] in names:
					return names[meant + name[len(start):]]
			number = re.fullmatch(r"\$([0-9A-F]{1,2})|(\d{1,3})", name)
			if number:
				code = int(number.group(1), 16) if number.group(1) else int(number.group(2))
				return code if 0 < code < 256 else None
			if len(name) > 1 and name.endswith("S") and not name.startswith("$"): # 3 DOWNS
				return names.get(name[:-1])
			return None

		name = " ".join(inside.upper().split())
		code, count = one(name), 1
		if code is None:
			for pattern, name_at in ((r"(\d{1,3}) ?\*? ?(\D.*)", 2), (r"(.*\D) ?[*:] ?(\d{1,3})", 1), (r"(.*\D) (\d{1,3})", 1)):
				match = re.fullmatch(pattern, name)
				if match:
					code, count = one(match.group(name_at).strip()), int(match.group(3 - name_at))
					if code is not None:
						break
		return bytes([code]) * count if code is not None and count else None

	@staticmethod
	def _outside_and_quoted(line):
		"""Returns the letters of a listing line as (code, in quotes, REM text), leaving out names in braces."""
		line = re.sub(r"\{[^{}]*\}", "", re.sub(r"^\s*\d+", "", line))
		pieces = line.split('"')
		code, quoted = "", "".join(pieces[1::2])
		for at, piece in enumerate(pieces[::2]):
			match = re.search(r"rem", piece, re.IGNORECASE)
			if match:
				return code + piece[: match.end()], "".join(pieces[1 : at * 2 : 2]), '"'.join([piece[match.end():]] + pieces[at * 2 + 1 :])
			code += piece
		return code, quoted, ""

	@classmethod
	def _crunch(cls, text, words):
		"""Turns the bytes of a typed line into BASIC words, the way the C64 does it."""
		out = bytearray()
		at, quoted, rem, data = 0, False, False, False
		while at < len(text):
			byte, literal = text[at]
			if literal or quoted or rem:
				if byte == 0x22 and not literal and not rem:
					quoted = False
				out.append(byte)
				at += 1
				continue
			if byte >= 0x80: # The C64 leaves out stray shifted characters
				at += 1
				continue
			if byte == 0x22:
				quoted = True
			elif data and byte != 0x3A:
				pass
			elif byte == 0x3A:
				data = False
			elif byte == 0x3F:
				byte = 0x99 # ? is short for PRINT
			elif not 0x30 <= byte <= 0x3B and byte != 0x20:
				for word, code in words:
					length = 0
					for want in word:
						if at + length >= len(text) or text[at + length][1]:
							length = 0
							break
						have = text[at + length][0]
						length += 1
						if have == want + 0x80 and 1 < length < len(word): # A shifted letter shortens the word
							break
						if have != want:
							length = 0
							break
					if length:
						out += code
						at += length
						rem, data = code == b"\x8f", code == b"\x83"
						break
				else:
					out.append(byte)
					at += 1
				continue
			out.append(byte)
			at += 1
		return bytes(out)

	@staticmethod
	def _readable(text):
		"""Replaces control characters, which can't be drawn on the screen, by question marks."""
		return "".join(ch if ch.isprintable() else "?" for ch in text)

	@classmethod
	def from_text(cls, data):
		"""Turns a listing into a program. Returns (bytes with load address, message). Raises ValueError."""
		source = [(at, line) for at, line in enumerate(cls._read_text(data), start=1) if line.strip() and line.strip().upper() != "READY."]
		load, dialect = 0x0801, "2"
		while source and source[0][1].lstrip().startswith(";"):
			header = re.search(r"==\s*([0-9A-Fa-f]{4})\s*==(?:\s*BASIC ([\d.]+))?", source[0][1])
			if header:
				load = int(header.group(1), 16)
				dialect = "7" if load in (0x1C01, 0x4001) else "3.5" if header.group(2) == "3.5" else "2"
			source.pop(0)
		if not any(re.match(r"\s*\d", line) for _, line in source):
			raise ValueError("This is not a BASIC listing: no line starts with a line number.")

		# Which letters are shifted depends on how the text was written
		pieces = [cls._outside_and_quoted(line) for _, line in source]
		count = lambda which, test: sum(test(ch) for piece in pieces for ch in piece[which] if ch.isascii() and ch.isalpha())
		small, big = count(0, str.islower), count(0, str.isupper)
		small_code = small >= big and small > 0 or not (small or big) and count(1, str.islower) > 0
		if any(re.search(r"(?<![A-Za-z])[A-Z][a-z]{2}", piece[0]) for piece in pieces):
			small_code = False # Someone wrote Print or Goto, which is not meant as a shifted letter
		mixed_texts = small_code or count(1, str.islower) > 0

		special = {"\u00a3": 0x5C, "\u2190": 0x5F, "\u2191": 0x5E, "\u03c0": 0xFF, "|": 0xDD, "~": 0xFF, "`": 0x27}
		words = [(word.encode("ascii"), code) for word, code in cls._tokens(dialect).items()]
		program, repeated = {}, 0
		for at, line in source:
			match = re.match(r"\s*(\d+) ?(.*)", line)
			if not match:
				raise ValueError(f"Line {at} of the text has no line number: {cls._readable(line.strip()[:30])}")
			number, body = int(match.group(1)), match.group(2).lstrip(" ")
			if number > 65535:
				raise ValueError(f"Line {at} of the text: {number} is too high for a line number.")
			rem_text = cls._outside_and_quoted(line)[2]
			rem_mixed = small_code or any(ch.islower() for ch in rem_text)
			rem_from = len(body) - len(rem_text) if "{" not in body else None
			typed, pos, quoted, in_rem = [], 0, False, False
			while pos < len(body):
				ch = body[pos]
				if ch == "{":
					close = body.find("}", pos)
					codes = cls._codes_in_braces(body[pos + 1 : close]) if close > 0 else None
					if codes is None:
						shown = body[pos : close + 1 if close > 0 else pos + 12]
						raise ValueError(f"BASIC line {number}: {shown} is not a known key or character.")
					typed += [(byte, True) for byte in codes]
					pos = close + 1
					continue
				pos += 1
				if ch == '"' and not in_rem:
					quoted = not quoted
				if not quoted and not in_rem and re.search(r"rem$", body[:pos], re.IGNORECASE):
					in_rem = True
					shift_big = small_code
				else:
					shift_big = mixed_texts if quoted else rem_mixed if in_rem else small_code
				if "a" <= ch <= "z":
					typed.append((ord(ch) - 32, False))
				elif "A" <= ch <= "Z":
					typed.append((ord(ch) + (0x80 if shift_big else 0), False))
				elif ch == "\t":
					typed.append((0x20, False))
				elif ch in special:
					typed.append((special[ch], special[ch] >= 0x80))
				elif " " <= ch <= "_":
					typed.append((ord(ch), False))
				else:
					raise ValueError(f"BASIC line {number}: the character '{cls._readable(ch)}' does not exist on a Commodore.")
			if number in program:
				repeated += 1
			if typed:
				program[number] = cls._crunch(typed, words)
			else:
				program.pop(number, None) # A number alone deletes the line, as on the C64
		if not program:
			raise ValueError("There are no BASIC lines in this file.")

		out, address = bytearray([load & 0xFF, load >> 8]), load
		for number in sorted(program):
			line = program[number]
			if len(line) > 251: # The C64 counts through a line with one byte
				raise ValueError(f"BASIC line {number} is too long for the computer ({len(line)} bytes, 251 at most).")
			address += len(line) + 5
			if address > 0xFFFF:
				raise ValueError("The program is too large for the memory of the computer.")
			out += bytes([address & 0xFF, address >> 8, number & 0xFF, number >> 8]) + line + b"\0"
		message = f"{len(program)} BASIC line{'s' if len(program) != 1 else ''}, loads at ${load:04X}"
		if repeated:
			message += f"; {repeated} line number{'s' if repeated != 1 else ''} came up twice, the last one was used"
		return bytes(out + b"\0\0"), message
