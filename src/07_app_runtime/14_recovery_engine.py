# Repairs damaged .d2m, .d4m and .dhd images. The image itself is only read: everything goes to a copy.
REC_SECTOR = 256
REC_BLOCK = 512  # CMD partition tables count in blocks of 512 bytes
REC_NAT, REC_P41, REC_P71, REC_P81, REC_CPM = 1, 2, 3, 4, 5
REC_TYPE_NAMES = {REC_NAT: "NAT", REC_P41: "1541", REC_P71: "1571", REC_P81: "1581", REC_CPM: "1581 CP/M", 6: "PRINT BUFFER", 7: "FOREIGN"}
REC_EMULATED_BLOCKS = {REC_P41: 342, REC_P71: 684, REC_P81: 1600, REC_CPM: 1600}
REC_REAL_BLOCKS = {REC_P41: (342,), REC_P71: (683, 684), REC_P81: (1600,), REC_CPM: (1600,)}  # what is found in real partition tables
REC_IMAGE_BYTES = {REC_P41: 174848, REC_P71: 349696, REC_P81: 819200, REC_CPM: 819200}
REC_EXTENSIONS = {REC_NAT: ".dnp", REC_P41: ".d64", REC_P71: ".d71", REC_P81: ".d81", REC_CPM: ".d81"}
REC_HEADER_SECTOR = {REC_NAT: 1, REC_P41: 357, REC_P71: 357, REC_P81: 1560, REC_CPM: 1560}
REC_FD_LAYOUT = {"D2M": (1658880, 0x190000, 3200), "D4M": (3317760, 0x320000, 6400)}  # image size, system area, blocks
REC_TABLE_PAGES = {"D2M": 4, "D4M": 4, "DHD": 32}
REC_TABLE_EXTENSIONS = {"D2M": ".2PT", "D4M": ".4PT", "DHD": ".HPT"}
REC_HD_CODE = b"\x8D\x03\x88\x8E\x02\x88\xEA\x60"
REC_NEAR = 1 << 20   # a partition is looked for this far from where the table says it is
REC_SNAP = 1 << 14   # a smaller gap or overlap between two partitions means that bytes were added or lost

class RecoveryError(ValueError):
	pass

def rec_petscii_text(raw):
	"""A CBM name as plain text. Both kinds of PETSCII capital letters are kept."""
	out = ""
	for byte in raw:
		if byte in (0x00, 0xA0):
			out += " "
		elif 0xC1 <= byte <= 0xDA:
			out += chr(byte - 0x80)
		elif 0x61 <= byte <= 0x7A:
			out += chr(byte - 0x20)
		else:
			out += chr(byte) if 32 <= byte <= 0x5F else "?"
	return out.rstrip()

def rec_safe_filename(text):
	return "".join(c if c.isalnum() or c in " ._-+()!" else "_" for c in text).strip(" .") or "unnamed"

def rec_load_image(path):
	"""Maps an image read-only, so that hard drive images of several GB work too."""
	import mmap
	if os.path.getsize(path) == 0:
		raise RecoveryError("This file is empty.")
	with open(path, "rb") as f_in:
		return mmap.mmap(f_in.fileno(), 0, access=mmap.ACCESS_READ)

def rec_close_image(data):
	if hasattr(data, "close"):
		data.close()

# VOLUMES: one partition or stand-alone disk image
def rec_sectors_41(track):
	return 21 if track < 18 else 19 if track < 25 else 18 if track < 31 else 17

class RecoveryVolume:
	"""Reads the file system of one partition. read(offset) returns the 256 bytes at that offset inside of it."""
	BASE_41 = [0]
	for _track in range(1, 36):
		BASE_41.append(BASE_41[-1] + (21 if _track < 18 else 19 if _track < 25 else 18 if _track < 31 else 17))

	def __init__(self, kind, size, read, write=None):
		self.kind, self.size, self._read = REC_P81 if kind == REC_CPM else kind, size, read
		self._write = write
		self.tracks = {REC_P41: 35, REC_P71: 70, REC_P81: 80}.get(self.kind) or min(255, size // 65536)

	def sectors_in(self, track):
		if self.kind == REC_NAT:
			return 256
		return 40 if self.kind == REC_P81 else rec_sectors_41(track - 35 if track > 35 else track)

	def index(self, track, sector):
		"""The number of a sector, or -1 if there is no such sector."""
		if not 1 <= track <= self.tracks or sector >= self.sectors_in(track):
			return -1
		if self.kind == REC_NAT:
			return (track - 1) * 256 + sector
		if self.kind == REC_P81:
			return (track - 1) * 40 + sector
		return self.BASE_41[track - 1] + sector if track <= 35 else 683 + self.BASE_41[track - 36] + sector

	def position(self, index):
		"""The track and sector of a sector number."""
		if self.kind == REC_NAT:
			return index // 256 + 1, index % 256
		if self.kind == REC_P81:
			return index // 40 + 1, index % 40
		side = 35 if index >= 683 else 0
		index -= 683 if side else 0
		track = next(t for t in range(1, 36) if index < self.BASE_41[t])
		return track + side, index - self.BASE_41[track - 1]

	@property
	def count(self):
		return {REC_P41: 683, REC_P71: 1366, REC_P81: 3200}.get(self.kind) or self.tracks * 256

	def read(self, track, sector):
		index = self.index(track, sector)
		data = self._read(index * REC_SECTOR) if index >= 0 else b""
		return data if len(data) == REC_SECTOR else None

	def chain(self, track, sector, limit=70000):
		"""Follows a chain. Returns (sectors, True if it ends properly)."""
		out, seen = [], set()
		while track:
			data = self.read(track, sector)
			if data is None or (track, sector) in seen or len(out) >= limit:
				return out, False
			seen.add((track, sector))
			out.append((track, sector))
			track, sector = data[0], data[1]
		return out, bool(out)

	def data_of(self, chain):
		out = bytearray()
		for number, place in enumerate(chain):
			data = self.read(*place)
			out += data[2:] if number + 1 < len(chain) or data[0] else data[2 : data[1] + 1]
		return bytes(out)

	# --- DIRECTORIES -----------------------------------------------------------------------------
	def directory_start(self):
		if self.kind in (REC_P41, REC_P71):
			return 18, 1
		if self.kind == REC_P81:
			return 40, 3
		header = self.read(1, 1)
		return (header[0], header[1]) if header and self.index(header[0], header[1]) > 33 else (1, 34)

	def system_sectors(self):
		if self.kind == REC_NAT:
			return {(1, s) for s in range(34)}
		if self.kind == REC_P81:
			return {(40, 0), (40, 1), (40, 2)}
		return {(18, 0)} | ({(53, s) for s in range(19)} if self.kind == REC_P71 else set())

	def is_folder_header(self, track, sector):
		data = self.read(track, sector)
		return bool(data) and data[2] == 0x48 and data[32] == track and data[33] == sector and self.index(data[0], data[1]) >= 0

	def slots(self, track, sector):
		"""All directory entries of one directory, also the scratched ones: (track, sector, offset, 30 bytes)."""
		for place in self.chain(track, sector)[0]:
			data = self.read(*place)
			for offset in range(2, 256, 32):
				yield place[0], place[1], offset, data[offset : offset + 30]

	def walk(self):
		"""Goes through the whole directory tree. Sets files, folders, used (sectors) and scratched."""
		self.files, self.folders, self.scratched = [], [], []
		self.used = {self.index(*place) for place in self.system_sectors()}
		todo, seen = [("", self.directory_start())], set()
		while todo:
			path, start = todo.pop()
			if start in seen:
				continue
			seen.add(start)
			self.used.update(self.index(*place) for place in self.chain(*start)[0])
			for track, sector, offset, slot in self.slots(*start):
				name, kind = rec_petscii_text(slot[3:19]), slot[0] & 0x0F
				entry = {"path": path, "name": name, "slot": bytes(slot), "place": (track, sector, offset)}
				if slot[0] == 0:
					if self.index(slot[1], slot[2]) >= 0 and slot[1] and slot[3] not in (0, 0xA0):
						self.scratched.append(entry)
				elif kind == 6 and self.kind == REC_NAT:
					if self.is_folder_header(slot[1], slot[2]):
						self.used.add(self.index(slot[1], slot[2]))
						header = self.read(slot[1], slot[2])
						self.folders.append(entry)
						todo.append((f"{path}{name}/", (header[0], header[1])))
					else:
						self.files.append({**entry, "ok": False, "sectors": []})
				elif kind == 5 and self.kind == REC_P81:
					first, size = self.index(slot[1], slot[2]), slot[28] + slot[29] * 256
					if first >= 0:
						self.used.update(range(first, min(first + size, self.count)))
					self.files.append({**entry, "ok": 0 <= first and first + size <= self.count, "sectors": []})
				else:
					sectors, ok = self.file_sectors(slot)
					self.used.update(self.index(*place) for place in sectors)
					self.files.append({**entry, "ok": ok, "sectors": sectors})
		return self

	def file_sectors(self, slot):
		"""All sectors of a file, and True if the file is complete."""
		sectors, ok = self.chain(slot[1], slot[2])
		kind, structure = slot[0] & 0x0F, slot[21]
		is_geos = kind != 4 and slot[19] and (structure or slot[22])
		if is_geos:
			info = self.read(slot[19], slot[20])
			is_geos = info is not None and info[2:5] == b"\x03\x15\xBF"
		if is_geos or (kind == 4 and slot[19]):
			extra, extra_ok = self.chain(slot[19], slot[20])
			sectors, ok = sectors + extra, ok and extra_ok
		if is_geos and structure == 1 and sectors:
			index = self.read(slot[1], slot[2])
			for offset in range(2, 256, 2):
				if index[offset]:
					extra, extra_ok = self.chain(index[offset], index[offset + 1])
					sectors, ok = sectors + extra, ok and extra_ok
		blocks = slot[28] + slot[29] * 256
		return sectors, ok and (not blocks or blocks == len(sectors))

	def file_data(self, entry):
		"""The content of a file for the PC, and the extension for its name."""
		slot, kind = entry["slot"], entry["slot"][0] & 0x0F
		if kind == 4:
			data = self.data_of(self.chain(slot[1], slot[2])[0])
			return b"C64File\x00" + bytes(slot[3:19]).rstrip(b"\xA0").ljust(17, b"\x00") + bytes((slot[21],)) + data, ".r00"
		converted = rec_geos_file(self, slot)
		if converted:
			return converted, ".cvt"
		return self.data_of(entry["sectors"]), {1: ".seq", 3: ".usr"}.get(kind, ".prg")

	# --- WRITING: only used to put lost files back into a repaired copy ---------------------------
	def change(self, track, sector, offset, new_bytes):
		data = bytearray(self.read(track, sector))
		data[offset : offset + len(new_bytes)] = new_bytes
		self._write(self.index(track, sector) * REC_SECTOR, bytes(data))

	def _bam_place(self, track, sector):
		"""Where the BAM bit of a sector is (track, sector, byte, bit mask), and where the counter of its track is."""
		if self.kind == REC_NAT:
			position = track * 32 + sector // 8
			return (1, 2 + position // 256, position % 256, 0x80 >> sector % 8), None
		if self.kind == REC_P81:
			place, entry = (40, 1 if track <= 40 else 2), 16 + (track - 1) % 40 * 6
			return (*place, entry + 1 + sector // 8, 1 << sector % 8), (*place, entry)
		if track <= 35:
			return (18, 0, track * 4 + 1 + sector // 8, 1 << sector % 8), (18, 0, track * 4)
		return (53, 0, (track - 36) * 3 + sector // 8, 1 << sector % 8), (18, 0, 0xDD + track - 36)

	def is_free(self, track, sector):
		bam_track, bam_sector, byte, mask = self._bam_place(track, sector)[0]
		return bool(self.read(bam_track, bam_sector)[byte] & mask)

	def allocate(self, places):
		for place in places:
			(track, sector, byte, mask), counter = self._bam_place(*place)
			value = self.read(track, sector)[byte]
			if value & mask:
				self.change(track, sector, byte, bytes((value & ~mask,)))
				if counter:
					count = self.read(counter[0], counter[1])[counter[2]]
					self.change(*counter, bytes((max(0, count - 1),)))

	def _free_slot(self):
		"""A free place in the main directory. The directory is made longer if it is full."""
		start = self.directory_start()
		slots = list(self.slots(*start))
		if not self.chain(*start)[1]:
			raise RecoveryError("The directory of this partition is damaged. Save the files to a folder instead.")
		for track, sector, offset, slot in slots:
			if not any(slot):
				return track, sector, offset
		last = self.chain(*start)[0][-1]
		tracks = range(1, self.tracks + 1) if self.kind == REC_NAT else [start[0]]
		for place in ((t, s) for t in tracks for s in range(self.sectors_in(t))):
			if self.is_free(*place) and self.index(*place) not in self.used:
				self.allocate([place])
				self.change(*place, 0, b"\x00\xFF" + bytes(254))
				self.change(*last, 0, bytes(place))
				return (*place, 2)
		for track, sector, offset, slot in slots:  # no room: use the place of a deleted file
			if slot[0] == 0:
				return track, sector, offset
		raise RecoveryError("The directory is full. Save the files to a folder instead.")

	def put_back(self, item):
		"""Makes a lost file or folder visible in the directory again and protects its sectors in the BAM."""
		self.walk()
		names = {bytes(entry["slot"][3:19]) for entry in self.files + self.folders if not entry["path"]}

		def add(slot, place=None):
			slot, number = bytearray(slot), 2
			base = bytes(slot[3:19]).rstrip(b"\xA0")
			while bytes(slot[3:19]) in names and place is None:
				slot[3:19] = (base[:13] + b"/%d" % number)[:16].ljust(16, b"\xA0")
				number += 1
			names.add(bytes(slot[3:19]))
			track, sector, offset = place or self._free_slot()
			self.change(track, sector, offset, slot)
			return track, sector, offset

		if item["what"] == "scratched":
			self.allocate(item["sectors"])
			add(item["slot"], item["place"])
		elif item["what"] == "chain":
			if not item["ok"]:  # the chain breaks off: the file ends at the last sector that is left
				self.change(*item["sectors"][-1], 0, b"\x00\xFF")
			self.allocate(item["sectors"])
			add(item["slot"])
		else:
			self.allocate(item["sectors"])
			for entry in item["files"]:
				self.allocate(entry["sectors"])
			if item["start"]:
				slot = bytearray(30)
				slot[0], slot[1:3], slot[3:19], slot[28] = 0x86, bytes(item["start"]), item["raw_name"], 1
				place = add(slot)
				# The header of a folder knows its parent header and where its directory entry is
				self.change(*item["start"], 34, bytes((1, 1, *place)))
			else:
				for entry in item["files"]:
					add(entry["slot"])

	# --- LOST FILES ------------------------------------------------------------------------------
	@staticmethod
	def _is_blank(data):
		return len(set(data[2:])) <= 1

	def find_lost(self):
		"""Finds what no directory knows any more. Returns scratched files, folders and file chains without a name."""
		self.walk()
		taken, found = set(self.used), []

		def claim(places):
			numbers = [self.index(*place) for place in places]
			if any(number in taken for number in numbers):
				return False
			taken.update(numbers)
			return True

		if self.kind == REC_NAT:
			for number in range(self.count):
				track, sector = self.position(number)
				if number in taken or not self.is_folder_header(track, sector):
					continue
				header = self.read(track, sector)
				inside, ok = self.chain(header[0], header[1])
				if ok and claim([(track, sector)] + inside):
					files, inner, folders = [], [(track, sector)] + inside, [("", (header[0], header[1]))]
					while folders:
						path, start = folders.pop()
						for _, _, _, slot in self.slots(*start):
							if slot[0] & 0x0F == 6 and self.is_folder_header(slot[1], slot[2]):
								sub = self.read(slot[1], slot[2])
								part = [(slot[1], slot[2])] + self.chain(sub[0], sub[1])[0]
								if claim(part):
									inner += part
									folders.append((f"{path}{rec_petscii_text(slot[3:19])}/", (sub[0], sub[1])))
							elif slot[0]:
								sectors, good = self.file_sectors(slot)
								if claim(sectors):
									files.append({"path": path, "name": rec_petscii_text(slot[3:19]), "slot": bytes(slot), "sectors": sectors, "ok": good})
					found.append({"what": "folder", "name": rec_petscii_text(header[4:20]), "raw_name": bytes(header[4:20]), "start": (track, sector), "files": files, "sectors": inner, "ok": True})

		# Directory sectors that no directory leads to any more, for example because a link was destroyed
		orphans = {}
		for number in range(self.count):
			if number not in taken:
				data = self.read(*self.position(number))
				if data and self._is_directory(data):
					orphans[number] = self.index(data[0], data[1]) if data[0] else None
		for number in sorted(set(orphans) - set(orphans.values())):
			files, inside, here = [], [], number
			while here in orphans and here not in inside:
				inside.append(here)
				here = orphans[here]
			for here in inside:
				data = self.read(*self.position(here))
				for offset in range(2, 256, 32):
					slot = data[offset : offset + 30]
					if slot[0] & 0x80 and slot[0] & 0x0F in (1, 2, 3, 4):
						sectors, ok = self.file_sectors(slot)
						if ok and claim(sectors):
							files.append({"path": "", "name": rec_petscii_text(slot[3:19]), "slot": bytes(slot), "sectors": sectors, "ok": True})
			if files:
				claim([self.position(n) for n in inside])
				track, sector = self.position(number)
				name = f"DIR T{track} S{sector}"
				found.append({"what": "folder", "name": name, "raw_name": name.encode().ljust(16, b"\xA0"), "start": None, "files": files, "sectors": [], "ok": True})

		for entry in self.scratched:
			slot = bytearray(entry["slot"])
			slot[0] = 0x82
			if slot[19] and slot[21]:  # the type is erased, but only REL files have side sectors and a record length
				info = self.read(slot[19], slot[20])
				slot[0] = 0x83 if info and info[2:5] == b"\x03\x15\xBF" else 0x84
			sectors, ok = self.file_sectors(slot)
			if not ok or not claim(sectors):
				continue
			if slot[0] != 0x84:
				slot[0] = 0x83 if slot[21] or slot[22] else 0x82 if self._looks_like_prg(sectors) else 0x81
			found.append({**entry, "what": "scratched", "slot": bytes(slot), "sectors": sectors, "ok": True})

		# Chains that nothing points to. A chain starts at a sector that no other free sector links to
		links, targets = {}, set()
		for number in range(self.count):
			if number in taken:
				continue
			data = self.read(*self.position(number))
			if data is None or self._is_blank(data) or data[2:5] == b"\x03\x15\xBF" or self._is_directory(data):
				continue
			target = self.index(data[0], data[1]) if data[0] else None
			if target == -1 or target == number or (target is None and data[1] < 2):
				continue
			links[number] = target
			if target is not None:
				targets.add(target)
		for number in sorted(links):
			if number in targets or number in taken:
				continue
			chain, here = [], number
			while here in links and here not in taken and here not in chain:
				chain.append(here)
				here = links[here]
			taken.update(chain)
			sectors = [self.position(n) for n in chain]
			ok = here is None
			if ok or len(chain) >= 3:
				found.append({"what": "chain", "name": f"LOST T{sectors[0][0]} S{sectors[0][1]}", "path": "", "sectors": sectors, "ok": ok,
					"slot": self._new_slot(sectors, f"LOST T{sectors[0][0]} S{sectors[0][1]}")})
		return found

	def _is_directory(self, data):
		slots = [data[i : i + 30] for i in range(2, 256, 32)]
		return any(slot[0] & 0x80 for slot in slots) and all(slot[0] == 0 or self.good_slot(slot) for slot in slots)

	def is_empty_directory(self, data):
		return data[0] == 0 and data[1] in (0, 0xFF) and not any(data[2:])

	def good_slot(self, slot):
		"""True if this looks like a directory entry."""
		name = bytes(slot[3:19]).rstrip(b"\xA0")
		return slot[0] & 0x0F <= 6 and slot[0] & 0x30 == 0 and (slot[0] & 0x0F == 0 or slot[1] > 0) and self.index(slot[1], slot[2]) >= 0 and 0 not in name and slot[28] + slot[29] * 256 <= self.count

	def _looks_like_prg(self, sectors):
		first = self.read(*sectors[0])
		text = sum(1 for c in first[2:66] if 32 <= c <= 95 or 0xC1 <= c <= 0xDA or c in (10, 13))
		return text < 52

	def _new_slot(self, sectors, name):
		slot = bytearray(30)
		slot[0] = 0x82 if self._looks_like_prg(sectors) else 0x81
		slot[1:3] = bytes(sectors[0])
		slot[3:19] = name.encode("ascii", "replace")[:16].ljust(16, b"\xA0")
		slot[28:30] = min(len(sectors), 65535).to_bytes(2, "little")
		return bytes(slot)

class RecoveryCPMVolume(RecoveryVolume):
	"""A CP/M Plus disk of the C128 in a 1581 partition or image. Its files are found through the directory of CP/M,
	which is at the beginning. Blocks have 2048 bytes. The first 20 sectors of track 40 belong to the 1581 and are skipped."""
	DIRECTORY, CLUSTER, SKIP_AT, SKIP = 4096, 2048, 1560, 20
	LAST_BLOCK = (3200 - 20) * REC_SECTOR // 2048 - 1

	def __init__(self, size, read, write=None):
		super().__init__(REC_P81, size, read, write)
		self.kind = REC_CPM

	def sectors_in(self, track):
		return 40

	@staticmethod
	def name_of(entry):
		raw = "".join(chr(byte & 0x7F) for byte in entry[1:12])
		return raw[:8].rstrip() + ("." + raw[8:].rstrip() if raw[8:].strip() else "")

	@classmethod
	def good_entry(cls, entry):
		"""True for the directory entry of a file, also if it is deleted (its first byte is $E5 then)."""
		if entry[0] > 15 and entry[0] != 0xE5 or entry[12] > 31 or entry[14] > 63 or entry[15] > 128 or entry[1] & 0x7F == 0x20 and entry[15]:
			return False
		letters = [byte & 0x7F for byte in entry[1:12]]
		blocks = [entry[at] | entry[at + 1] << 8 for at in range(16, 32, 2)]
		used = [block for block in blocks if block]
		return all(32 <= byte < 127 for byte in letters) and all(2 <= block <= cls.LAST_BLOCK for block in used) and len(set(used)) == len(used) \
			and blocks[: len(used)] == used and len(used) == (entry[15] + 15) // 16

	@classmethod
	def is_directory(cls, raw):
		"""True if these 4096 bytes are a CP/M directory with files."""
		entries = [raw[at : at + 32] for at in range(0, len(raw) - 31, 32)]
		files = [entry for entry in entries if entry[0] <= 15 and entry[15]]
		good = sum(cls.good_entry(entry) for entry in files)
		return good > 0 and good >= 0.7 * len(files) and all(entry[0] in (0x20, 0x21, 0xE5) for entry in entries if entry[0] > 15)

	@staticmethod
	def raw_directory(read):
		return b"".join(read(at) for at in range(0, 4096, REC_SECTOR))

	def block_places(self, block):
		first = block * 8
		return [self.position(number + (self.SKIP if number >= self.SKIP_AT else 0)) for number in range(first, first + 8)]

	def position(self, index):
		return index // 40 + 1, index % 40

	def index(self, track, sector):
		return (track - 1) * 40 + sector if 1 <= track <= 80 and sector < 40 else -1

	def _entries(self, deleted):
		"""Files of the directory: (user, name) -> [(number of the part, entry, its place)]."""
		files = {}
		for number in range(self.DIRECTORY // 32):
			sector = self.read(*self.position(number // 8)) or bytes(REC_SECTOR)
			entry = sector[number % 8 * 32 : number % 8 * 32 + 32]
			if self.good_entry(entry) and (entry[0] == 0xE5) == deleted:
				files.setdefault((entry[0], self.name_of(entry)), []).append((entry[12] + 32 * entry[14], entry, number))
			elif not deleted and entry[0] <= 15:
				files.setdefault((entry[0], self.name_of(entry) if all(byte & 0x7F > 31 for byte in entry[1:12]) else f"ENTRY {number + 1}"), []).append((-1, entry, number))
		return files

	def _file(self, user, name, parts):
		parts.sort(key=lambda part: part[0])
		blocks = [part[1][at] | part[1][at + 1] << 8 for part in parts if part[0] >= 0 for at in range(16, 32, 2)]
		blocks = [block for block in blocks if block]
		records = sum(part[1][15] for part in parts if part[0] >= 0)
		complete = [part[0] for part in parts] == list(range(len(parts))) and all(part[1][15] == 128 for part in parts[:-1])
		sectors = [place for block in blocks for place in self.block_places(block)]
		return {"path": f"user {user}/" if user else "", "name": name, "slot": b"\x81" + bytes(29), "ok": complete and len(set(blocks)) == len(blocks),
			"sectors": sectors, "blocks": blocks, "size": records * 128, "entries": [part[2] for part in parts]}

	def walk(self):
		self.files, self.folders, self.scratched = [], [], []
		self.used = set(range(16)) | set(range(self.SKIP_AT, self.SKIP_AT + self.SKIP))
		owner = {}
		for (user, name), parts in self._entries(False).items():
			entry = self._file(user, name, parts)
			for block in entry["blocks"]:
				if block in owner:  # two files can't have the same block
					entry["ok"] = owner[block]["ok"] = False
				owner[block] = entry
			self.used.update(self.index(*place) for place in entry["sectors"])
			self.files.append(entry)
		return self

	def file_data(self, entry):
		return b"".join(self.read(*place) or bytes(REC_SECTOR) for place in entry["sectors"])[: entry["size"]], ""

	def find_lost(self):
		"""Deleted CP/M files whose blocks are still free."""
		self.walk()
		taken, found = set(self.used), []
		for (_, name), parts in self._entries(True).items():
			entry = self._file(0, name, parts)
			numbers = {self.index(*place) for place in entry["sectors"]}
			if entry["ok"] and entry["blocks"] and not numbers & taken:
				taken |= numbers
				found.append({**entry, "what": "scratched"})
		return found

	def put_back(self, item):
		for number in item["entries"]:
			self.change(*self.position(number // 8), number % 8 * 32, b"\x00")

def rec_open_volume(kind, size, read, write=None):
	"""The right kind of Volume for a partition. CP/M disks are recognized by their directory."""
	if kind in (REC_P81, REC_CPM) and size >= 819200 and RecoveryCPMVolume.is_directory(RecoveryCPMVolume.raw_directory(read)):
		return RecoveryCPMVolume(size, read, write)
	return RecoveryVolume(kind, size, read, write)

# SCANNING: finds partitions and system areas at any byte, also where bytes were lost or added
class RecoveryScan:
	NATIVE = re.compile(rb"\x01[\x01-\xFF]H[\x00-\xFF]{22}1H[\x00-\xFF]{5}\x01\x01")
	NATIVE_BAM = re.compile(rb"\x00\x00H\xB7[\x00-\xFF]{4}[\x01-\xFF]\x00{7}")
	FOLDER = re.compile(rb"[\x01-\xFF][\x00-\xFF]H[\x00-\xFF]{22}1H[\x00-\xFF]{5}[\x01-\xFF][\x00-\xFF]")
	CBM_1581 = re.compile(rb"\x28\x03D[\x00-\xFF]{22}3D")
	BAM_1581 = re.compile(rb"\x28\x02D\xBB")
	CBM_1541 = re.compile(rb"\x12\x01A[\x00-\xFF]")
	ENTRY = re.compile(rb"[\x01-\x07]\x00\x00[\x20-\xFF][\x20-\xFF]{15}[\x00-\xFF]{3}\x00{5}[\x00-\xFF]{3}")

	def __init__(self, data):
		self.data, self.length = data, len(data)
		self.hits = self._find_partitions()
		self.systems = self._find_systems()
		self.tables = self._find_tables()

	def read(self, offset, size=REC_SECTOR):
		return bytes(self.data[offset : offset + size]) if offset >= 0 else b""

	def volume(self, hit):
		return rec_open_volume(hit["type"], hit["size"], lambda offset: self.read(hit["start"] + offset))

	@staticmethod
	def _bam_41_score(sector):
		"""How many of the 35 tracks have a BAM entry that makes sense."""
		good = 0
		for track in range(1, 36):
			free, bits = sector[track * 4], int.from_bytes(sector[track * 4 + 1 : track * 4 + 4], "little")
			good += bits >> rec_sectors_41(track) == 0 and bin(bits).count("1") == free
		return good

	def _find_partitions(self):
		hits = {}

		def add(kind, start, name, size, by):
			# Up to one mebibyte may be missing at the front of an image
			if start > -REC_NEAR and size > 0 and start + REC_HEADER_SECTOR[kind] * REC_SECTOR < self.length:
				hits.setdefault((kind, start), {"type": kind, "start": start, "name": name, "size": size, "found_by": by})

		for match in self.NATIVE.finditer(self.data):
			at = match.start()
			bam = self.read(at + REC_SECTOR, 16)
			tracks = bam[8] if len(bam) > 8 and bam[2:4] == b"H\xB7" else 0
			if tracks:
				add(REC_NAT, at - REC_SECTOR, rec_petscii_text(self.read(at + 4, 16)), tracks * 65536, "header")
			else:
				add(REC_NAT, at - REC_SECTOR, rec_petscii_text(self.read(at + 4, 16)), 1, "header only")
		for match in self.NATIVE_BAM.finditer(self.data):
			add(REC_NAT, match.start() - 2 * REC_SECTOR, "", self.data[match.start() + 8] * 65536, "BAM")
		for match in self.CBM_1581.finditer(self.data):
			add(REC_P81, match.start() - 1560 * REC_SECTOR, rec_petscii_text(self.read(match.start() + 4, 16)), 819200, "header")
		for match in self.BAM_1581.finditer(self.data):
			if self.read(match.start() + REC_SECTOR, 4) in (b"\x00\xFFD\xBB", b"\x00\xFFD\xFF"):
				add(REC_P81, match.start() - 1561 * REC_SECTOR, "", 819200, "BAM")
		for match in self.CBM_1541.finditer(self.data):
			sector = self.read(match.start())
			if len(sector) < REC_SECTOR or self._bam_41_score(sector) < 30:
				continue
			kind = REC_P71 if sector[3] == 0x80 else REC_P41
			add(kind, match.start() - 357 * REC_SECTOR, rec_petscii_text(sector[144:160]), REC_EMULATED_BLOCKS[kind] * REC_BLOCK, "header")
		for hit in hits.values():
			hit["stored"] = hit["size"] > 1 and self._is_stored_file(hit)
		return sorted(hits.values(), key=lambda hit: hit["start"])

	def _is_stored_file(self, hit):
		"""True if this is a disk image (.d64, .d71, .d81, .dnp) that is stored as a file, not a partition.
		Files have two link bytes in every sector. That moves everything after the header, so the
		sectors that belong next to it are not exactly where they are in a partition."""
		volume = self.volume(hit)
		if hit["type"] == REC_NAT:
			if hit["found_by"] == "header":
				return False  # its BAM was found exactly where it belongs
			place = (1, 34)
		elif hit["type"] == REC_P81:
			if self.read(hit["start"] + 1561 * REC_SECTOR, 3) == b"\x28\x02D" or self.read(hit["start"] + 1562 * REC_SECTOR, 3) == b"\x00\xFFD":
				return False
			place = (40, 3)
		else:
			place = (18, 1)
		data = volume.read(*place)
		if data and (volume._is_directory(data) or (data[0] in (0, place[0]) and not any(data[i] for i in range(2, 256, 32)))):
			return False
		# The directory sector may be destroyed. Then this is only believed if any of its files can be read
		return not any(entry["ok"] for entry in volume.walk().files)

	def judge(self, hit):
		"""Fills in how many files of a partition are intact, and a score that tells how trustworthy it is."""
		if "score" not in hit:
			volume = self.volume(hit).walk()
			hit["good"] = sum(1 for entry in volume.files if entry["ok"])
			hit["bad"] = len(volume.files) - hit["good"]
			hit["folders"] = len(volume.folders)
			# Damaged files count against a header, but lost bytes must not hide a real partition
			hit["score"] = max(8, 10 + 5 * min(hit["good"] + hit["folders"], 200) - 2 * min(hit["bad"], 200))
			hit["score"] -= 0 if hit["found_by"] == "header" else 6
		return hit["score"]

	def _find_systems(self):
		"""System areas: (kind, offset of the area). The kind is FD or DHD."""
		out = []
		for match in re.finditer(rb"CMD FD SERIES", self.data):
			out.append(("FD", match.start() - 0x5F0))
		for match in re.finditer(rb"CMD HD  " + re.escape(REC_HD_CODE), self.data):
			# The drive's own programs contain the same text. Only a real system area has a device list in front of it
			if self.read(match.start() - 0xF0, 8) == b"\x00" + b"\xFF" * 7:
				out.append(("DHD", match.start() - 0x5F0))
		return out

	@staticmethod
	def parse_entries(raw):
		"""The partitions in the bytes of a table: number -> entry."""
		out = {}
		for number in range(1, len(raw) // 32):
			entry = raw[number * 32 : number * 32 + 32]
			if not 1 <= entry[2] <= 7 or any(entry[3:5]) or any(entry[24:29]) or any(0 < c < 32 or 0x80 <= c < 0xA0 for c in entry[5:21]):
				continue
			blocks = int.from_bytes(entry[29:32], "big")
			if blocks:
				out[number] = {"number": number, "type": entry[2], "name": rec_petscii_text(entry[5:21]), "raw_name": bytes(entry[5:21]),
					"start": int.from_bytes(entry[21:24], "big") * REC_BLOCK, "blocks": blocks}
		return out

	def _find_tables(self):
		"""Partition tables: first by their beginning, then by single entries if that is destroyed."""
		out = []
		for match in re.finditer(rb"[\x00-\xFF]{2}\xFF\x00\x00SYSTEM\xA0{10}", self.data):
			at = match.start()
			pages = 0
			while pages < 32 and at + pages * REC_SECTOR + REC_SECTOR <= self.length:
				link = self.read(at + pages * REC_SECTOR, 2)
				pages += 1
				if link[0] != 1:
					break
			pages = max(4, pages) if pages < 32 else 32
			raw = self.read(at, pages * REC_SECTOR)
			entries = self.parse_entries(raw)
			out.append({"at": at, "entries": entries, "system_start": int.from_bytes(raw[21:24], "big") * REC_BLOCK, "damaged": False})
		return out

	def loose_entries(self):
		"""Tables whose beginning is destroyed, put together from their single entries."""
		out = []
		known = [(table["at"], table["at"] + 32 * REC_SECTOR) for table in self.tables if table["entries"]]
		slots = [match.start() - 2 for match in self.ENTRY.finditer(self.data)]
		slots = [at for at in slots if not any(low <= at < high for low, high in known)]
		groups = []
		for at in slots:
			entry = self.parse_entries(bytes(32) + self.read(at, 32)).get(1)
			if not entry or not self._entry_makes_sense(entry):
				continue
			if groups and at - groups[-1][-1][0] <= 0x2000 and (at - groups[-1][-1][0]) % 32 == 0:
				groups[-1].append((at, entry))
			else:
				groups.append([(at, entry)])
		for group in groups:
			# Entry 0 is the system partition. Tables start at a multiple of 256 bytes, counted from any entry
			first = group[0][0]
			base = first - (first % REC_SECTOR if first % 32 == 0 else 32)
			entries = {}
			for at, entry in group:
				number = (at - base) // 32
				entries[number] = {**entry, "number": number}
			out.append({"at": base, "entries": entries, "system_start": None, "damaged": True})
		return out

	@staticmethod
	def _entry_makes_sense(entry):
		fixed = REC_EMULATED_BLOCKS.get(entry["type"])
		if fixed:
			return entry["blocks"] in REC_REAL_BLOCKS[entry["type"]]
		return entry["type"] == REC_NAT and entry["blocks"] % 128 == 0 and entry["blocks"] <= 255 * 128

# PLANNING: decides which partitions there are, where they belong, and where bytes are missing
def rec_same_partition(hit, kind, size):
	"""True if a header that was found can belong to a partition of this type and size."""
	if hit["type"] != (REC_P81 if kind == REC_CPM else kind):
		return False
	return kind != REC_NAT or hit["size"] in (size, 1)

def rec_system_reference():
	"""HDOS and the other files of a hard drive's system area, as Create Image writes them: offset -> bytes."""
	prefix = bytes(ImageCreatorEngine.build_dhd_system_prefix("X", 40960, 0)[0])
	return {start: prefix[start:end] for start, end in ((0x400, 0x500), (0x500, 0x600), (0xE00, 0x7A00), (0x7E00, 0x8000))}

class RecoveryPlan:
	def __init__(self, data, mode=None, name=""):
		"""mode: D2M, D4M or DHD, if it is known. name: the file name, which helps if the system area is destroyed."""
		self.name = name
		self.data, self.scan = data, RecoveryScan(data)
		self.notes, self.unused, self.entry_cache, self.patches = [], [], {}, {}
		self.doubtful = {}  # break -> range in which it can really be
		self.exact = set()  # breaks that are known to the byte
		self.mode = mode or self.detect_mode()
		self.parts = self._from_table() or self._from_scan()
		self._add_unlisted()
		self.parts.sort(key=lambda part: part["target"])
		self._number()
		self.regions = self._find_regions()
		for part in self.parts:
			self._check(part)
		self._split_breaks()
		self._refine_breaks()
		self.repairs = []
		for before, after in zip(self.regions, self.regions[1:]):
			self._note_break(after[0], before[2], after[2])
		self.system_notes = []
		if self.mode == "DHD":
			self._check_system_area()
		self._rebuild_headers()
		self.first_patches = dict(self.patches)

	def _refine_breaks(self):
		"""With several breaks, files that cross more than one can only be used when all of the others are known."""
		for _ in range(2):
			changed = False
			for number in range(len(self.regions) - 1 if len(self.regions) > 2 else 0):
				best = self.regions
				(start, at, shift_a), (_, end, shift_b) = best[number : number + 2]
				point = self._find_break(start, shift_a, end, shift_b)
				if not start < point < end or point == at:
					continue
				touched = [part for part in self.parts if part["target"] < end and part["target"] + part["size"] > start]
				before = sum(part["good"] for part in touched)
				self._set_regions(best[:number] + [[start, point, shift_a], [point, end, shift_b]] + best[number + 2 :])
				for part in touched:
					self._check(part)
				if sum(part["good"] for part in touched) > before:
					changed = True
				else:
					self._set_regions(best)
					for part in touched:
						self._check(part)
			if not changed:
				return

	def _shift_at(self, offset, default):
		"""The offset change at a place, as far as it is known already."""
		return next((shift for start, end, shift in getattr(self, "regions", []) if start <= offset < end), default)

	def _split_breaks(self):
		"""Sectors may be missing at two places of one partition. Every way to share them out is tried."""
		number = 0
		while number + 1 < len(self.regions):
			(start, at, shift_a), (_, end, shift_b) = self.regions[number : number + 2]
			number += 1
			total = shift_b - shift_a
			if total % REC_SECTOR or not 2 * REC_SECTOR <= abs(total) <= 16 * REC_SECTOR:
				continue
			touched = [part for part in self.parts if part["target"] <= at <= part["target"] + part["size"] and part["type"] in REC_EXTENSIONS]
			if not touched:
				continue
			best, found = self.regions, None
			low, high = max(start, touched[0]["target"]), min(end, touched[-1]["target"] + touched[-1]["size"])
			count = sum(part["good"] for part in touched)
			for middle in range(min(shift_a, shift_b) + REC_SECTOR, max(shift_a, shift_b), REC_SECTOR):
				self._set_regions(best[: number - 1] + [[start, at, shift_a], [at, at, middle], [at, end, shift_b]] + best[number + 1 :])
				first = self._find_break(low, shift_a, high, middle)
				second = self._find_break(max(low, first), middle, high, shift_b)
				if low <= first < second <= high:
					self._set_regions(best[: number - 1] + [[start, first, shift_a], [first, second, middle], [second, end, shift_b]] + best[number + 1 :])
					for part in touched:
						self._check(part)
					if sum(part["good"] for part in touched) > count:
						count, found = sum(part["good"] for part in touched), self.regions
				self._set_regions(best)
			if found:
				self._set_regions(found)
				number += 1
			for part in touched:
				self._check(part)

	def detect_mode(self):
		length = self.scan.length
		for mode, (size, system, _) in REC_FD_LAYOUT.items():
			if abs(length - size) <= REC_SNAP * 4 and any(kind == "FD" and abs(at - system) <= REC_SNAP * 4 for kind, at in self.scan.systems):
				return mode
		if any(kind == "DHD" for kind, _ in self.scan.systems):
			return "DHD"
		for mode, (size, system, _) in REC_FD_LAYOUT.items():
			if length < size + REC_NEAR and any(kind == "FD" and abs(at - system) < REC_NEAR // 2 for kind, at in self.scan.systems):
				return mode
		by_name = self.name.upper().rpartition(".")[2]
		if by_name in REC_TABLE_PAGES:
			return by_name
		near = min(REC_FD_LAYOUT, key=lambda mode: abs(REC_FD_LAYOUT[mode][0] - length))
		if abs(REC_FD_LAYOUT[near][0] - length) <= REC_NEAR // 2:
			return near
		return "DHD"

	@property
	def limit(self):
		"""Where the last partition must end."""
		return REC_FD_LAYOUT[self.mode][1] if self.mode in REC_FD_LAYOUT else (1 << 24) * REC_BLOCK

	# --- WITH A PARTITION TABLE ------------------------------------------------------------------
	def _table_value(self, table):
		matched = 0
		for entry in table["entries"].values():
			matched += any(rec_same_partition(hit, entry["type"], entry["blocks"] * REC_BLOCK) and abs(hit["start"] - entry["start"]) < REC_NEAR for hit in self.scan.hits)
		return (not table["damaged"], matched * 10 + len(table["entries"]))

	def _is_own_table(self, table):
		"""False for the table of another disk image that is stored as a file on this one."""
		if self.mode in REC_FD_LAYOUT:
			return abs(table["at"] - REC_FD_LAYOUT[self.mode][1] - 0x800) <= REC_SNAP * 4
		if any(kind == "FD" and 0 <= table["at"] - at <= 0x1000 for kind, at in self.scan.systems):
			return False
		if table["system_start"] is not None and not table["damaged"]:
			return abs(table["at"] - table["system_start"] - 0x10000) <= REC_SNAP * 4
		checked = [entry for entry in table["entries"].values() if entry["type"] in REC_EXTENSIONS]
		fitting = sum(any(rec_same_partition(hit, entry["type"], entry["blocks"] * REC_BLOCK) and abs(hit["start"] - entry["start"]) <= REC_SNAP * 4
			for hit in self.scan.hits) for entry in checked)
		return 2 * fitting >= len(checked) > 0

	def _from_table(self):
		if not any(table["entries"] and self._is_own_table(table) for table in self.scan.tables):
			self.scan.tables += self.scan.loose_entries()
		others = [table for table in self.scan.tables if not self._is_own_table(table)]
		self.scan.tables = [table for table in self.scan.tables if table not in others]
		if any(table["entries"] for table in others):
			self.notes.append("The partition table of another disk image, which is stored as a file, was ignored.")
		tables = sorted((table for table in self.scan.tables if table["entries"]), key=self._table_value, reverse=True)
		self.table = tables[0] if tables else None
		if not self.table:
			self.notes.append("The partition table is empty." if self.scan.tables else "No partition table was found.")
			if self.scan.hits:
				self.notes.append("The partitions were found by scanning the image.")
			self.table = self.scan.tables[0] if self.scan.tables else None
			return []
		if self.table["damaged"]:
			self.notes.append("The beginning of the partition table is damaged. Its single entries were read.")
		parts, shift, end = [], 0, 0
		for entry in sorted(self.table["entries"].values(), key=lambda item: item["start"]):
			part = {"number": entry["number"], "type": entry["type"], "name": entry["name"], "raw_name": entry["raw_name"],
				"target": entry["start"], "size": entry["blocks"] * REC_BLOCK, "from": "table", "source": None}
			hits = [hit for hit in self.scan.hits if abs(hit["start"] - shift - part["target"]) < REC_NEAR]
			same = [hit for hit in hits if rec_same_partition(hit, part["type"], part["size"])]
			exact = [hit for hit in hits if hit["start"] - shift == part["target"]]
			bad_size = part["type"] in REC_EMULATED_BLOCKS and entry["blocks"] not in REC_REAL_BLOCKS[part["type"]]
			if (part["target"] + part["size"] > self.limit or bad_size or part["target"] < end or not same) and exact:
				best = max(exact, key=self.scan.judge)
				fits = part["target"] + best["size"] <= self.limit
				if fits and best["size"] > 1 and (best["type"] != part["type"] or best["size"] != part["size"]) and (bad_size or not same):
					self.notes.append(f"Entry {part['number']} '{part['name']}' said {REC_TYPE_NAMES[part['type']]}, {entry['blocks']} blocks. "
						f"The partition there is {REC_TYPE_NAMES[best['type']]}, {best['size'] // REC_BLOCK} blocks.")
					part["type"], part["size"], same = best["type"], best["size"], [best]
			if part["target"] + part["size"] > self.limit or part["target"] < end:
				self.notes.append(f"Entry {part['number']} '{part['name']}' can't be right and was left out: it overlaps another partition or ends outside of the disk.")
				continue
			if same:
				best = min(same, key=lambda hit: abs(hit["start"] - shift - part["target"]))
				part["source"], shift = best["start"], best["start"] - part["target"]
				if not part["name"].strip("?"):
					part["name"], part["raw_name"] = best["name"], best["name"].encode("ascii", "replace")
			elif part["type"] in REC_EXTENSIONS:
				self.notes.append(f"The header of partition {part['number']} '{part['name']}' is damaged. It is taken from the place that the table says.")
			end = part["target"] + part["size"]
			parts.append(part)
		return parts

	# --- WITHOUT A TABLE -------------------------------------------------------------------------
	def _type_of(self, hit):
		"""A 1581 partition with CP/M files needs the CP/M type, so that the hard drive handles it right."""
		return REC_CPM if hit["type"] == REC_P81 and self.mode == "DHD" and isinstance(self.scan.volume(hit), RecoveryCPMVolume) else hit["type"]

	def _from_scan(self):
		"""Picks the partitions that fit together best. Old headers of earlier partitions are often still in the image."""
		hits = [hit for hit in self.scan.hits if hit["size"] > 1 and hit["size"] <= self.limit + REC_NEAR and not hit["stored"]]
		hits += self._from_folders(hits)
		hits.sort(key=lambda hit: hit["start"] + hit["size"])
		best = []
		for number, hit in enumerate(hits):
			value = self.scan.judge(hit) + hit["size"] / (1 << 23)
			chosen = (value, None)
			for earlier in range(number):
				gap = hit["start"] - (hits[earlier]["start"] + hits[earlier]["size"])
				if gap > -REC_SNAP and hits[earlier]["start"] < hit["start"]:
					total = best[earlier][0] + value - (3 if gap < 0 else 0)
					if total > chosen[0]:
						chosen = (total, earlier)
			best.append(chosen)
		picked, at = [], max(range(len(best)), key=lambda n: best[n][0]) if best else None
		while at is not None:
			picked.insert(0, hits[at])
			at = best[at][1]
		for hit, following in zip(picked, picked[1:]):
			# 1571 partitions exist with 684 and with 683 blocks. The start of the next one shows which it is
			if hit["type"] == REC_P71 and following["start"] - hit["start"] == 683 * REC_BLOCK:
				hit["size"] = 683 * REC_BLOCK
		parts, shift, end = [], 0, 0
		for hit in picked:
			target = hit["start"] - shift
			if abs(target - end) < REC_SNAP:
				target = end  # partitions follow each other without a gap
			target = max(end, (target + REC_BLOCK // 2) // REC_BLOCK * REC_BLOCK)
			if target + hit["size"] > self.limit:
				self.notes.append(f"'{hit['name']}' does not fit on the disk and was left out.")
				continue
			shift, end = hit["start"] - target, target + hit["size"]
			parts.append({"number": 0, "type": self._type_of(hit), "name": hit["name"], "raw_name": hit["name"].encode("ascii", "replace"),
				"target": target, "size": hit["size"], "from": "scan", "source": hit["start"]})
		return parts

	def _from_folders(self, hits):
		"""Native partitions whose header and BAM are both lost. Their folders still know where the partition begins."""
		found = {}
		# The main directory begins at track 1, sector 34. With more than 8 files it continues at sector 35
		entry = rb"[\x81-\x86\xC1-\xC6][\x01-\xFF][\x00-\xFF][\x20-\xFF]{16}"
		for match in (match for link in (rb"\x01\x23", rb"\x00\xFF") for match in re.finditer(link + entry, self.data)):
			start = match.start() - 34 * REC_SECTOR
			volume = RecoveryVolume(REC_NAT, 255 * 65536, lambda offset, start=start: self.scan.read(start + offset))
			if start > -REC_NEAR and volume._is_directory(self.scan.read(match.start()) or bytes(REC_SECTOR)):
				self._add_native(found, hits, start, match.start(), 3 if self.data[match.start()] else 1)
		# A CP/M disk: the first file in its directory normally begins at block 2
		cpm = []
		for match in re.finditer(rb"\x02\x00(?<=[\x00-\x0F\xE5][\x21-\x5F\xA1-\xDF][\x20-\x5F\xA0-\xDF]{10}[\x00-\x1F]\x00[\x00-\x3F][\x01-\x80]\x02\x00)", self.data):
			start = match.start() - 16  # searching for the two fixed bytes first is much faster
			for _ in range(127):  # other files can come before it
				entry = self.data[max(0, start - 32) : start]
				if len(entry) < 32 or entry[0] > 15 and entry[0] != 0xE5 or not entry[15] or not RecoveryCPMVolume.good_entry(entry):
					break
				start -= 32
			if not any(hit["type"] == REC_P81 and hit["start"] == start for hit in hits) and RecoveryCPMVolume.is_directory(self.scan.read(start, 4096)):
				hit = {"type": REC_P81, "start": start, "name": "CP/M", "size": 819200, "found_by": "folder", "stored": False}
				if self.scan.judge(hit) > 4 and hit["good"]:
					cpm.append(hit)
		# The same for the other types: their directories begin at track 18, sector 1 and at track 40, sector 3
		others = {}
		entry = rb"[\x81-\x86\xC1-\xC6][\x01-\x50][\x00-\x27][\x20-\xFF]{16}"
		for match in (match for link in (rb"\x12[\x02-\x12]", rb"\x28[\x04-\x27]", rb"\x00\xFF") for match in re.finditer(link + entry, self.data)):
			sector, link = self.scan.read(match.start()), self.data[match.start()]
			for kind, first in ((REC_P41, 358), (REC_P71, 358), (REC_P81, 1563)):
				start = match.start() - first * REC_SECTOR
				if len(sector) < REC_SECTOR or link not in (0, 40 if kind == REC_P81 else 18) or start <= -REC_NEAR or any(hit["start"] == start and hit["type"] != REC_NAT for hit in hits):
					continue
				hit = {"type": kind, "start": start, "name": "RECOVERED", "size": REC_EMULATED_BLOCKS[kind] * REC_BLOCK, "found_by": "folder", "stored": False}
				self.scan.judge(hit)
				if hit["good"] >= 2 and hit["good"] > hit["bad"] and hit["good"] > others.get(start, hit | {"good": 0})["good"]:
					others[start] = hit
		for match in RecoveryScan.FOLDER.finditer(self.data):
			at = match.start()
			start = at - ((self.data[at + 32] - 1) * 256 + self.data[at + 33]) * REC_SECTOR
			if start <= -REC_NEAR or any(hit["type"] == REC_NAT and hit["start"] == start for hit in hits) or self.data[at + 32 : at + 34] == b"\x01\x01":
				continue
			volume = RecoveryVolume(REC_NAT, 255 * 65536, lambda offset, start=start: self.scan.read(start + offset))
			first = volume.read(self.data[at], self.data[at + 1])
			if first and (volume._is_directory(first) or volume.is_empty_directory(first)):
				self._add_native(found, hits, start, at, 0)
		# The size is not known any more: they go on until the next partition begins
		starts = sorted([hit["start"] for hit in hits if self.scan.judge(hit) > 0] + list(found) + list(others) + [hit["start"] for hit in cpm])
		for start, hit in found.items():
			following = min([other for other in starts if other > start] + [min(self.scan.length, self.limit)])
			hit["size"] = min((following - start) // 65536, 255) * 65536
		return [hit for hit in found.values() if hit["size"]] + list(others.values()) + cpm

	def _add_native(self, found, hits, start, at, files):
		if start in found:
			return
		volume = RecoveryVolume(REC_NAT, 255 * 65536, lambda offset: self.scan.read(start + offset))
		if not files or sum(entry["ok"] for entry in volume.walk().files) >= files:
			found[start] = {"type": REC_NAT, "start": start, "name": "RECOVERED", "size": 65536, "found_by": "folder", "stored": False}

	def _add_unlisted(self):
		"""Partitions that are in the image but not in the table. They are added if nothing else is there."""
		starts = {hit["start"] for hit in self.scan.hits}
		for hit in self.scan.hits:
			if hit["type"] == REC_P71 and hit["start"] + 683 * REC_BLOCK in starts:
				hit["size"] = 683 * REC_BLOCK
		for hit in self.scan.hits:
			if any(part["source"] == hit["start"] and rec_same_partition(hit, part["type"], part["size"]) for part in self.parts) or hit["size"] == 1 or hit["stored"]:
				continue
			before = [part for part in self.parts if part["source"] is not None and part["source"] <= hit["start"]]
			shift = before[-1]["source"] - before[-1]["target"] if before else 0
			target = hit["start"] - shift
			free = target >= 0 and target % REC_BLOCK == 0 and target + hit["size"] <= self.limit and all(
				target >= part["target"] + part["size"] or target + hit["size"] <= part["target"] for part in self.parts)
			hd = self.mode == "DHD" and any(target < at + 0x12000 and at < target + hit["size"] for kind, at in self.scan.systems if kind == "DHD")
			if self.table and self.table["entries"] and free and not hd and hit["found_by"] == "header":
				self.parts.append({"number": 0, "type": self._type_of(hit), "name": hit["name"], "raw_name": hit["name"].encode("ascii", "replace"),
					"target": target, "size": hit["size"], "from": "scan", "source": hit["start"]})
				self.parts.sort(key=lambda part: part["target"])
				self.notes.append(f"'{hit['name']}' ({REC_TYPE_NAMES[hit['type']]}) is not in the partition table. It was deleted, or its entry was lost.")
			else:
				self.unused.append(hit)

	def _number(self):
		used = {part["number"] for part in self.parts if part["number"]}
		highest = REC_TABLE_PAGES[self.mode] * 8 - 1
		for part in self.parts:
			if not part["number"]:
				free = [n for n in range(1, highest + 1) if n not in used]
				if not free:
					self.notes.append("The partition table is full. Some partitions were left out.")
					self.parts = [p for p in self.parts if p["number"]]
					return
				part["number"] = free[0]
				used.add(free[0])
		for part in self.parts:
			if not part["name"].strip(" ?"):
				part["name"] = f"PARTITION {part['number']}"
				part["raw_name"] = part["name"].encode()
		if any(part["number"] > highest for part in self.parts):
			raise RecoveryError("The partition table has numbers that this disk type can't have.")

	# --- WHERE BYTES WERE LOST OR ADDED ----------------------------------------------------------
	def _find_regions(self):
		"""Returns [(target start, target end, source offset - target offset)]: where every part of the new image comes from."""
		anchors = []
		for part in self.parts:
			if part["source"] is not None:
				anchors.append((part["target"] + REC_HEADER_SECTOR[part["type"]] * REC_SECTOR, part["source"] - part["target"]))
		system = self._system_anchor()
		if system:
			place, shift = system
			anchors.append((place + 0x600 if self.mode in REC_FD_LAYOUT or any(at == place + shift for _, at in self.scan.systems) else place, shift))
			if self.mode == "DHD" and abs(self.table["at"] - self.table["system_start"] - 0x10000 - shift) < REC_NEAR // 2:
				anchors.append((self.table["system_start"] + 0x10000, self.table["at"] - self.table["system_start"] - 0x10000))
		anchors += self._folder_anchors(anchors)
		anchors.sort()
		shift = 0
		if anchors:
			shift = anchors[0][1]
			if shift and 0 < anchors[0][0]:
				at = self._find_break(0, 0, *anchors[0], prefer_start=True)
				regions = [[0, at, 0]] if at > 0 else []
			else:
				regions = []
		else:
			regions = []
		start = regions[-1][1] if regions else 0
		for (at_a, shift_a), (at_b, shift_b) in zip(anchors, anchors[1:]):
			if shift_a == shift_b:
				continue
			at = self._find_break(at_a, shift_a, at_b, shift_b)
			regions.append([start, at, shift_a])
			start, shift = at, shift_b
		# Hard drive images may end where the data ends, before the end of the last partition
		length = self.scan.length - shift
		if self.mode in REC_FD_LAYOUT:
			length = REC_FD_LAYOUT[self.mode][0]
		self.target_length = length
		regions.append([start, length, shift])
		self._set_regions(regions)
		return regions

	def _set_regions(self, regions):
		self.regions = regions
		self.regions_hole = {after[0]: max(0, before[2] - after[2]) for before, after in zip(regions, regions[1:])}

	def _folder_anchors(self, anchors):
		"""Headers of native folders hold their own position, so they show the offset in the middle of a partition."""
		out = []
		for match in RecoveryScan.FOLDER.finditer(self.data):
			at = match.start()
			place = ((self.data[at + 32] - 1) * 256 + self.data[at + 33]) * REC_SECTOR
			inside = ((self.data[at] - 1) * 256 + self.data[at + 1]) * REC_SECTOR
			for part in self.parts:
				if part["type"] != REC_NAT or part["source"] is None or not 34 * REC_SECTOR < place < part["size"] or inside >= part["size"]:
					continue
				shift = at - part["target"] - place
				before = [s for a, s in anchors if a <= part["target"] + place]
				after = [s for a, s in anchors if a > part["target"] + place]
				near = before[-1:] + after[:1] if before else after[:1]
				volume = RecoveryVolume(REC_NAT, part["size"], lambda offset, base=part["target"] + shift: self.scan.read(base + offset))
				first = volume.read(self.data[at], self.data[at + 1]) if near else None
				if first and min(near) - 8192 <= shift <= max(near) + 8192 and (volume._is_directory(first) or volume.is_empty_directory(first)):
					out.append((part["target"] + place, shift))
		return out

	def _system_anchor(self):
		if self.mode in REC_FD_LAYOUT:
			places = [(REC_FD_LAYOUT[self.mode][1], at - REC_FD_LAYOUT[self.mode][1]) for kind, at in self.scan.systems if kind == "FD"]
			if self.table and not places:
				places = [(REC_FD_LAYOUT[self.mode][1] + 0x800, self.table["at"] - REC_FD_LAYOUT[self.mode][1] - 0x800)]
			places = [place for place in places if abs(place[1]) < REC_NEAR]
		else:
			start = self.table["system_start"] if self.table else None
			places = [(start, at - start) for kind, at in self.scan.systems if start is not None and abs(at - start) < REC_NEAR]
			if start is not None and (not places or self.table["at"] == start + 0x10000):
				places = [(start + 0x10000, self.table["at"] - start - 0x10000)]
		return min(places, key=lambda place: abs(place[1])) if places else None

	def _note_break(self, at, before, after):
		change = after - before
		where = next((f"in partition {part['number']} '{part['name']}'" for part in self.parts if part["target"] < at < part["target"] + part["size"]), "between two partitions")
		what = f"{-change} bytes are missing" if change < 0 else f"{change} extra bytes were removed"
		self.notes.append(f"{what[0].upper()}{what[1:]} near offset ${at:X}, {where}.")
		self.repairs.append(f"{abs(change)} {'missing' if change < 0 else 'extra'} bytes near offset ${at:X}, {where}: everything behind them is in its right place again.")

	@staticmethod
	def _system_files(header):
		"""The two entries of the system header: (name, version, offset, size, checksum)."""
		out = []
		for at, name in ((0, "HDOS"), (0x40, "GEOS driver")):
			entry = header[at : at + 0x40]
			size, offset = entry[1] * REC_SECTOR, entry[2] | entry[3] << 8
			if size and 0x600 <= offset and offset + size <= 0x10000 and offset % REC_SECTOR == 0:
				out.append((name, rec_petscii_text(entry[0x10:0x18]).strip() or "?", offset, size, entry[4] << 8 | entry[5]))
		return out

	def _check_system_area(self):
		"""Checks HDOS with its checksum. Damaged sectors are written again if this program has the same version."""
		reference = rec_system_reference()
		if not self.table or self.table["system_start"] is None:
			if not reference or not self._place_system_area(reference):
				return
		start = self.table["system_start"]
		if self.parts and self.parts[0]["target"] < start + 0x12000 and self.parts[0]["target"] + self.parts[0]["size"] > start:
			return
		intact = lambda item: sum(self.read(start + item[2], item[3])) & 0xFFFF == item[4]
		files = self._system_files(self.read(start + 0x400))
		names = [item[0] for item in files]
		if len(files) == 2 and all(intact(item) for item in files):
			self.system_notes.append(f"HDOS {files[0][1]} of the system partition was checked: it is in order.")
		elif not reference:
			self.system_notes.append("HDOS in the system partition is damaged. The drive may not start with it.")
			self.system_damaged = True
		else:
			known = self._system_files(reference[0x400])
			wrong = [offset + at for offset, data in reference.items() if offset != 0x500 for at in range(0, len(data), REC_SECTOR)
				if self.read(start + offset + at)[: len(data) - at] != data[at : at + REC_SECTOR]]
			total = sum(-(-len(data) // REC_SECTOR) for offset, data in reference.items() if offset != 0x500)
			version = files[0][1] if "HDOS" in names else "?"
			for offset, data in reference.items():
				if offset != 0x500:
					for at in range(0, len(data), REC_SECTOR):
						self.patches[start + offset + at] = data[at : at + REC_SECTOR].ljust(REC_SECTOR, b"\x00")
			if len(wrong) <= total // 2 or version == known[0][1]:
				self.repairs.append(f"HDOS {known[0][1]} in the system partition was damaged: {len(wrong)} of {total} sectors were written again.")
			elif version == "?":
				self.repairs.append(f"HDOS in the system partition was destroyed. Version {known[0][1]} was written.")
			else:
				self.repairs.append(f"HDOS {version} in the system partition was damaged. It was replaced by version {known[0][1]}, as only this one is available.")
		block = self.read(start + 0x500)
		if block[0xF0:] != b"CMD HD  " + REC_HD_CODE:
			if block[:8] != b"\x00" + b"\xFF" * 7 and reference:
				total = max(self.scan.length, self.target_length) // REC_BLOCK
				block = bytearray(reference[0x500])
				for at in (0x39, 0x71, 0xA9):
					if block[at - 1] == 0 or at == 0x39:
						block[at - 1 : at + 2] = total.to_bytes(3, "big")
				self.repairs.append("The device settings of the hard drive were destroyed. The standard settings were written: check the device number and the default partition.")
			else:
				block = bytearray(block)
				self.repairs.append("The signature of the hard drive's system area was written again.")
			block[0xF0:] = b"CMD HD  " + REC_HD_CODE
			self.patches[start + 0x500] = bytes(block)

	def _place_system_area(self, reference):
		"""The whole system area is lost: finds its place in front of the first partition. Returns False if there is none."""
		if not self.parts:
			return False
		start = (self.parts[0]["target"] // REC_BLOCK - 144) // 128 * 128
		found = [at for kind, at in self.scan.systems if kind == "DHD" and at % 65536 == 0]
		if found:
			start = found[0] // REC_BLOCK
		if start < 0:
			return False
		self.table = {"at": start * REC_BLOCK + 0x10000, "entries": {}, "system_start": start * REC_BLOCK, "damaged": True}
		self.patches[start * REC_BLOCK + 0x10000] = (b"\x01\x01\xFF\x00\x00" + b"SYSTEM".ljust(16, b"\xA0") + (start).to_bytes(3, "big") + bytes(5) + b"\x00\x00\x90").ljust(REC_SECTOR, b"\x00")
		if not found:
			self.repairs.append("The system partition of the hard drive was destroyed and written again.")
		return True

	def _rebuild_headers(self):
		"""Writes a new header and block map for partitions that lost them. The drive can't use them otherwise."""
		for part in self.parts:
			kind = part["type"]
			if kind not in REC_EXTENSIONS:
				continue
			volume = self.volume(part)
			is_cpm = isinstance(volume, RecoveryCPMVolume)
			kind = REC_P81 if kind == REC_CPM else kind
			header_at = {REC_NAT: (1, 1), REC_P81: (40, 0)}.get(kind, (18, 0))
			bam_at = {REC_NAT: [(1, 2)], REC_P81: [(40, 1), (40, 2)]}.get(kind, [])
			letter = {REC_NAT: 0x48, REC_P81: 0x44}.get(kind, 0x41)
			header, first = volume.read(*header_at), volume.read(*volume.directory_start())
			header_ok = bool(header) and header[2] == letter
			bam_ok = all((volume.read(*place) or bytes(3))[2] == letter for place in bam_at) if bam_at else header_ok
			if header_ok and bam_ok:
				continue
			if is_cpm:
				self._rebuild_cpm_track(part, volume)
				continue
			if not first or not (volume._is_directory(first) or volume.is_empty_directory(first)):
				part["lost_header"] = True
				continue
			volume.walk()
			name = part["raw_name"].rstrip(b"\xA0\x00 ")[:16].ljust(18, b"\xA0")
			if not header_ok:
				version = {REC_NAT: b"1H", REC_P81: b"3D"}.get(kind, b"2A")
				label = name + b"RC\xA0" + version + b"\xA0\xA0"
				if kind == REC_NAT:
					header = (b"\x01\x22H\x00" + label + bytes(3) + b"\x01\x01").ljust(REC_SECTOR, b"\x00")
				elif kind == REC_P81:
					header = (b"\x28\x03D\x00" + label).ljust(REC_SECTOR, b"\x00")
				else:
					counts = b"".join(self._free_track(rec_sectors_41(track)) for track in range(1, 36))
					header = (b"\x12\x01A" + (b"\x80" if kind == REC_P71 else b"\x00") + counts + label + b"\xA0\xA0").ljust(REC_SECTOR, b"\x00")
					if kind == REC_P71:  # the second side: counters in the header, bits in track 53, which is all in use
						second = [b"\x00" * 4 if track == 18 else self._free_track(rec_sectors_41(track)) for track in range(1, 36)]
						header = header[:0xDD] + bytes(entry[0] for entry in second)
						volume._write(volume.index(53, 0) * REC_SECTOR, b"".join(entry[1:] for entry in second).ljust(REC_SECTOR, b"\x00"))
				volume._write(volume.index(*header_at) * REC_SECTOR, header)
			if kind == REC_NAT:
				disk_id = header[22:24]
				bam = (b"\x00\x00H\xB7" + disk_id + b"\xC0\x00" + bytes((volume.tracks,))).ljust(32, b"\x00") + b"\xFF" * (32 * volume.tracks)
				bam = bam.ljust(32 * REC_SECTOR, b"\x00")
				for number in range(32):
					volume._write((2 + number) * REC_SECTOR, bam[number * REC_SECTOR : (number + 1) * REC_SECTOR])
			elif kind == REC_P81:
				for number, link in enumerate((b"\x28\x02", b"\x00\xFF")):
					bam = (link + b"D\xBB" + header[22:24] + b"\xC0").ljust(16, b"\x00") + (b"\x28" + b"\xFF" * 5) * 40
					volume._write((1561 + number) * REC_SECTOR, bam)
			volume.allocate([volume.position(number) for number in sorted(volume.used) if 0 <= number < volume.count])
			what = "header and block map were" if not header_ok else "block map was"
			self.repairs.append(f"Partition {part['number']} '{part['name']}': the {what} destroyed and built again.")

	def _rebuild_cpm_track(self, part, volume):
		"""Track 40 of a CP/M disk, as the C128 formats it: a block map without free blocks and one file. The 1581 starts
		this file by itself, and then the C128 can boot from the disk. It is only listed if it is there."""
		name = part["raw_name"].rstrip(b"\xA0\x00 ")[:16].ljust(18, b"\xA0")
		entry = b"\x00\xFF\x83\x28\x04COPYRIGHT CBM 86".ljust(30, b"\x00") + b"\x01"
		if not any(volume.read(40, 4)[2:]):
			entry = b"\x00\xFF"
		for sector, data in enumerate((b"\x28\x03D\x00" + name + b"80\xA03D\xA0\xA0", b"\x28\x02D\xBB80\x40\x80", b"\x00\xFFD\xBB80\x40\x80", entry)):
			volume._write((1560 + sector) * REC_SECTOR, data.ljust(REC_SECTOR, b"\x00"))
		self.repairs.append(f"Partition {part['number']} '{part['name']}': the 1581 header and block map of this CP/M disk were destroyed and built again.")

	@staticmethod
	def _free_track(sectors):
		return bytes((sectors,)) + ((1 << sectors) - 1).to_bytes(3, "little")

	def table_changes(self):
		"""What is different between the partition table in the image and the new one."""
		try:
			place = self._table_place()
		except RecoveryError:
			return []
		old = RecoveryScan.parse_entries(self.read(place, REC_TABLE_PAGES[self.mode] * REC_SECTOR))
		new = RecoveryScan.parse_entries(self.build_table(self.old_table()))
		if not old:
			return [f"The partition table was lost. It was built again with {len(new)} partitions."] if new else []
		out = []
		for number, entry in new.items():
			if number not in old:
				out.append(f"Partition {number} '{entry['name']}' was put back into the partition table.")
			elif (old[number]["type"], old[number]["start"], old[number]["blocks"]) != (entry["type"], entry["start"], entry["blocks"]):
				out.append(f"The table entry of partition {number} '{entry['name']}' was corrected.")
		out += [f"The wrong table entry {number} '{entry['name']}' was removed." for number, entry in old.items() if number not in new]
		return out

	def summary(self):
		"""What a repaired copy corrects, and what is probably missing: two lists of sentences."""
		repaired, missing = list(self.repairs) + self.table_changes(), []
		if self.mode in REC_FD_LAYOUT:
			if self.read(REC_FD_LAYOUT[self.mode][1] + 0x5F0)[:13] != b"CMD FD SERIES":
				repaired.append("The system area of the disk was destroyed and built again.")
			if self.scan.length != self.target_length:
				repaired.append(f"The image has its right size again ({self.target_length:,} bytes, it had {self.scan.length:,}).")
		ranges = [self.doubtful.get(after[0], (after[0], after[0] + REC_SECTOR)) for after in self.regions[1:]]
		hit = set()
		for part in self.parts:
			if part["type"] not in REC_EXTENSIONS:
				continue
			label = f"Partition {part['number']} '{part['name']}'"
			if part.get("lost_header"):
				missing.append(f"{label}: its header and main directory are destroyed. Look for its files with 'Find lost files and folders'.")
			touched = [(low, high) for low, high in ranges if low < part["target"] + part["size"] and high > part["target"]]
			volume = self.volume(part).walk()
			maybe = []
			for entry in volume.files:
				places = [part["target"] + volume.index(*place) * REC_SECTOR for place in entry["sectors"]] if touched else []
				if entry["ok"] and any(at < high and at + REC_SECTOR > low for at in places for low, high in touched):
					maybe.append(entry["path"] + entry["name"])
			for text, names in (("damaged, a part of the data is missing", part["damaged_files"]), ("readable, but may contain some wrong bytes", maybe)):
				if names:
					hit.add(part["number"])
					missing.append(f"{label}, {text}: " + ", ".join(names))
			if touched or part["damaged_files"] or part.get("lost_header"):
				lost = [item for item in volume.find_lost() if item["what"] != "scratched"]
				if lost:
					missing.append(f"{label}: {len(lost)} files or folders were found that no directory lists. Get them back with 'Find lost files and folders'.")
					hit.add(part["number"])
		for before, after in zip(self.regions, self.regions[1:]):
			if after[2] < before[2]:
				low, high = self.doubtful.get(after[0], (after[0], after[0] + REC_SECTOR))
				near = [part["number"] for part in self.parts if low < part["target"] + part["size"] and high > part["target"]]
				if not hit & set(near):
					missing.append(f"The {before[2] - after[2]} missing bytes themselves can't be brought back. No file seems to need them.")
		if getattr(self, "system_damaged", False):
			missing.append("HDOS in the system partition is damaged. The drive may not start with this image.")
		if any(part["type"] in (6, 7) for part in self.parts):
			missing.append("Print buffer and foreign partitions can't be checked.")
		return repaired, missing + self.gaps()

	def gaps(self):
		"""Large areas without a partition, if the partitions had to be found by scanning."""
		out, end = [], 0
		if any(part["from"] == "scan" for part in self.parts):
			for part in self.parts + [{"target": min(self.limit, self.target_length), "size": 0}]:
				if part["target"] - end >= 64 * 1024 and not (self.mode == "DHD" and end == 0):
					out.append(f"Blocks {end // REC_BLOCK} to {part['target'] // REC_BLOCK - 1} have no partition that can be recognized. "
						"Print buffer and foreign partitions can only be found through a partition table.")
				end = part["target"] + part["size"]
		return out

	def undo_put_back(self):
		"""Forgets the lost files that were put back, but keeps headers that were built again."""
		self.patches = dict(self.first_patches)

	def check_copy(self, path):
		"""Opens a repaired copy again. Returns True if every partition is in it as planned."""
		data = rec_load_image(path)
		try:
			copy = RecoveryPlan(data, self.mode)
			place = lambda plan: sorted((part["number"], part["type"], part["target"], part["size"], part["good"]) for part in plan.parts)
			self_parts = [dict(part) for part in self.parts]
			for part in self.parts:
				self._check(part)
			same = place(copy) == place(self) and len(copy.regions) == 1
			self.parts = self_parts
			return same
		finally:
			rec_close_image(data)

	def _find_break(self, at_a, shift_a, at_b, shift_b, prefer_start=False):
		"""Finds the place between two headers where the offset changes. File chains show it: they only make sense
		if every sector is read with the right offset."""
		votes, broken = [], []
		for part in self.parts:
			if part["type"] not in REC_EXTENSIONS or part["target"] + part["size"] <= at_a or part["target"] >= at_b:
				continue
			votes += self._chain_votes(part, at_a, shift_a, at_b, shift_b)
			votes += self._directory_votes(part, at_a, shift_a, at_b, shift_b, broken)
		boundaries = [part["target"] for part in self.parts if at_a < part["target"] <= at_b]
		if prefer_start:
			boundaries.insert(0, 0)
		def remember(at, exact=False):
			"""Keeps the range in which the change can be. Files with sectors in it may have wrong data."""
			fitting = [(low, high) for low, high, _ in votes if low <= at <= high]
			low, high = max([at_a] + [low for low, _ in fitting]), min([at_b] + [high for _, high in fitting])
			self.doubtful[at] = (at, at + max(0, shift_a - shift_b)) if exact else (low, max(low, high))
			return at

		if not votes:
			return remember(boundaries[0] if boundaries else at_a + REC_SECTOR)
		points = sorted({at_a} | {low for low, _, _ in votes})
		value = lambda point: sum(weight for low, high, weight in votes if low <= point <= high)
		best = max(points, key=value)
		top = value(best)
		good = [point for point in boundaries if value(point) == top]
		for sector_at, volume in broken:
			exact = self._exact_break(sector_at, volume, shift_a, shift_b)
			if exact and value(sector_at) + value(sector_at + REC_SECTOR) >= top:
				self.exact.add(exact)
				return remember(exact, True)
		return remember(good[0] if good else best)

	def _exact_break(self, sector_at, volume, shift_a, shift_b):
		"""The exact byte, if the change is in the middle of a directory sector. This saves the entries around it."""
		best = (4, None)
		old, new = self.scan.read(sector_at + shift_a), self.scan.read(sector_at + shift_b)
		lost = max(0, shift_a - shift_b)
		for cut in range(REC_SECTOR + 1):
			sector = (old[:cut] + bytes(lost) + new[cut + lost :])[:REC_SECTOR]
			if len(sector) < REC_SECTOR:
				continue
			slots = [sector[i : i + 30] for i in range(2, 256, 32)]
			links = sector[0] == 0 or volume.index(sector[0], sector[1]) >= 0
			score = sum(1 for slot in slots if slot[0] & 0x80 and volume.good_slot(slot)) + (0.5 if links else 0)
			if score > best[0]:
				best = (score, sector_at + cut)
		return best[1]

	def _directory_votes(self, part, at_a, shift_a, at_b, shift_b, broken):
		"""Directory sectors and folder headers are easy to recognize. Each one shows which offset is right for it."""
		volumes = [RecoveryVolume(part["type"], part["size"], lambda offset, shift=shift: self.scan.read(part["target"] + offset + shift)) for shift in (shift_a, shift_b)]
		others = {shift for _, _, shift in getattr(self, "regions", [])} - {shift_a, shift_b}
		volumes += [RecoveryVolume(part["type"], part["size"], lambda offset, shift=shift: self.scan.read(part["target"] + offset + shift)) for shift in others]
		votes, seen = [], set()
		if part["type"] in (REC_P81, REC_CPM):  # the directory of a CP/M disk shows it too
			counts = []
			for shift in (shift_a, shift_b):
				raw = RecoveryCPMVolume.raw_directory(lambda offset, shift=shift: self.scan.read(part["target"] + offset + shift))
				first = raw[0] == 0xE5 or raw[0] in (0x20, 0x21) or RecoveryCPMVolume.good_entry(raw[:32])
				counts.append(first + sum(raw[at] <= 15 and RecoveryCPMVolume.good_entry(raw[at : at + 32]) for at in range(0, len(raw) - 31, 32)) if RecoveryCPMVolume.is_directory(raw) else 0)
			if counts[0] > counts[1]:
				votes.append((part["target"] + 4096, max(at_b, part["target"] + 4096), 30))
			elif counts[1] > counts[0]:
				votes.append((min(at_a, part["target"]), part["target"], 30))
		todo = [(volume.directory_start(), False) for volume in volumes]
		while todo:
			place, is_header = todo.pop()
			index = volumes[0].index(*place)
			if index < 0 or (place, is_header) in seen:
				continue
			seen.add((place, is_header))
			at = part["target"] + index * REC_SECTOR
			valid = []
			for volume in volumes:
				data = volume.read(*place)
				valid.append(bool(data) and (volume.is_folder_header(*place) if is_header else volume._is_directory(data)))
				if valid[-1]:
					if data[0]:
						todo.append(((data[0], data[1]), False))
					if not is_header and part["type"] == REC_NAT:
						todo += [((data[i + 1], data[i + 2]), True) for i in range(2, 256, 32) if data[i] & 0x0F == 6]
			others_fit, valid = any(valid[2:]), valid[:2]
			if valid == [True, False]:
				votes.append((at + REC_SECTOR, max(at_b, at + REC_SECTOR), 30))
			elif valid == [False, True]:
				votes.append((min(at_a, at), at, 30))
			elif valid == [False, False] and not others_fit and not is_header and at_a < at < at_b:
				broken.append((at, volumes[0]))
		return votes

	def _entries_of(self, part, residue):
		"""All directory entries inside of a partition, wherever they are, for sectors that begin at this offset."""
		key = (part["target"], residue)
		if key not in self.entry_cache:
			volume, out = RecoveryVolume(part["type"], part["size"], None), []
			begin = max(0, part["target"] - 32 * REC_SECTOR)
			begin += (part["target"] + residue - begin) % REC_SECTOR
			end = min(self.scan.length, part["target"] + part["size"] + 32 * REC_SECTOR) - REC_SECTOR
			for at in range(begin, end + 1, REC_SECTOR):
				if (self.data[at + 2] & 0x70) == 0 and (self.data[at + 34] & 0x70) == 0 and (self.data[at + 66] & 0x70) == 0:
					sector = self.scan.read(at)
					if volume._is_directory(sector):
						out += [bytes(sector[i : i + 30]) for i in range(2, 256, 32) if sector[i]]
			self.entry_cache[key] = out
		return self.entry_cache[key]

	def _chain_votes(self, part, at_a, shift_a, at_b, shift_b):
		"""For every file: the ranges in which the change must be for the file to be complete."""
		read = self.scan.read
		base = part["target"]
		volumes = [RecoveryVolume(part["type"], part["size"], lambda offset, shift=shift: read(base + offset + shift)) for shift in (shift_a, shift_b)]
		slots = {}
		for residue in {shift_a % REC_SECTOR, shift_b % REC_SECTOR} | {shift % REC_SECTOR for _, _, shift in getattr(self, "regions", [])}:
			for slot in self._entries_of(part, residue):
				if slot[0] & 0x0F in (1, 2, 3, 4) and (slot[0] & 0x0F == 4 or not slot[19]) and slot[28] + slot[29] * 256:
					slots[slot] = slot
		votes = []
		for slot in slots.values():
			blocks, budget = slot[28] + slot[29] * 256, 20000
			# The size of a REL file also counts its side sectors
			sizes = {blocks} if slot[0] & 0x0F != 4 else {n for n in range(max(1, blocks - 550), blocks) if blocks - n - (n + 119) // 120 in (0, 1)}
			todo = [(slot[1], slot[2], 0, at_a, at_b)]
			while todo and budget > 0:
				track, sector, count, low, high = todo.pop()
				while True:
					budget -= 1
					index = volumes[0].index(track, sector)
					if index < 0 or count >= blocks or budget <= 0:
						break
					at = base + index * REC_SECTOR
					choices = []
					if at < high:
						choices.append((shift_a, max(low, at + REC_SECTOR), high))
					if at + REC_SECTOR > low:
						choices.append((shift_b, low, min(high, at)))
					if at + REC_SECTOR <= low:
						choices = [(self._shift_at(at, shift_a) if at < at_a else shift_a, low, high)]
					elif at >= high:
						choices = [(self._shift_at(at, shift_b) if at >= at_b else shift_b, low, high)]
					choices = [choice for choice in choices if choice[1] <= choice[2]]
					if not choices:
						break
					count += 1
					following = []
					for shift, new_low, new_high in choices:
						link = read(at + shift, 2)
						if len(link) < 2:
							continue
						if link[0] == 0:
							if count in sizes and link[1]:
								votes.append((new_low, new_high, blocks))
						else:
							following.append((link[0], link[1], count, new_low, new_high))
					if not following:
						break
					todo += following[1:]
					track, sector, count, low, high = following[0]
		return votes

	# --- READING THROUGH THE PLAN ----------------------------------------------------------------
	def read(self, offset, size=REC_SECTOR):
		"""Bytes of the repaired image."""
		if size == REC_SECTOR and offset in self.patches:
			return self.patches[offset]
		out = bytearray(size)
		for start, end, shift in self.regions:
			if start in self.exact:
				start += self.regions_hole[start]  # the missing bytes themselves stay empty
			low, high = max(start, offset), min(end, offset + size)
			if low < high:
				source = max(0, low + shift)
				chunk = bytes(self.data[source : high + shift]) if high + shift > 0 else b""
				out[source - shift - offset : source - shift - offset + len(chunk)] = chunk
		for at, data in self.patches.items():
			low, high = max(at, offset), min(at + REC_SECTOR, offset + size)
			if low < high:
				out[low - offset : high - offset] = data[low - at : high - at]
		return bytes(out)

	def volume(self, part):
		base = part["target"]
		return rec_open_volume(part["type"], part["size"], lambda offset: self.read(base + offset), lambda offset, data: self.patches.__setitem__(base + offset, data))

	def _check(self, part):
		part["good"] = part["bad"] = part["folders"] = 0
		part["damaged_files"] = []
		if part["type"] in REC_EXTENSIONS:
			volume = self.volume(part).walk()
			part["damaged_files"] = [entry["path"] + entry["name"] for entry in volume.files if not entry["ok"]]
			part["bad"], part["folders"] = len(part["damaged_files"]), len(volume.folders)
			part["good"] = len(volume.files) - part["bad"]

	# --- RESULTS ---------------------------------------------------------------------------------
	def build_table(self, old=None):
		"""The partition table for the repaired image. Bytes that are right already are kept."""
		pages = REC_TABLE_PAGES[self.mode]
		table = bytearray(pages * REC_SECTOR)
		for page in range(pages):
			table[page * REC_SECTOR : page * REC_SECTOR + 2] = bytes((1, page + 1)) if page + 1 < pages else b"\x00\xFF"
		table[2:21] = b"\xFF\x00\x00" + b"SYSTEM".ljust(16, b"\xA0")
		if old:
			table[21:32] = old[21:32]
		for part in self.parts:
			at = part["number"] * 32
			table[at + 2] = part["type"]
			table[at + 5 : at + 21] = part["raw_name"].rstrip(b"\xA0\x00 ")[:16].ljust(16, b"\xA0")
			table[at + 21 : at + 24] = (part["target"] // REC_BLOCK).to_bytes(3, "big")
			table[at + 29 : at + 32] = (part["size"] // REC_BLOCK).to_bytes(3, "big")
		return bytes(table)

	def old_table(self):
		"""The table sector that is in the image now, or None."""
		old = self.read(self._table_place())
		return old if old[2] == 0xFF else None

	def use_table(self, raw):
		"""Takes the partitions from a saved table instead."""
		self.parts = [{"number": entry["number"], "type": entry["type"], "name": entry["name"], "raw_name": entry["raw_name"], "target": entry["start"],
			"size": entry["blocks"] * REC_BLOCK, "from": "table", "source": None} for entry in sorted(RecoveryScan.parse_entries(raw).values(), key=lambda item: item["start"])]
		for part in self.parts:
			self._check(part)

	def _table_place(self):
		if self.mode in REC_FD_LAYOUT:
			return REC_FD_LAYOUT[self.mode][1] + 0x800
		if not self.table or self.table["system_start"] is None:
			raise RecoveryError("The system area of this hard drive image is lost. Extract the partitions instead.")
		return self.table["system_start"] + self._hd_table_offset()

	def write_image(self, path):
		"""Writes the repaired image to a new file."""
		if not self.parts:
			raise RecoveryError("No partitions were found, so there is nothing to repair.")
		table_at = self._table_place()
		with open(path, "wb") as f_out:
			position = 0
			while position < self.target_length:
				size = min(1 << 20, self.target_length - position)
				f_out.write(self.read(position, size))
				position += size
			if self.mode in REC_FD_LAYOUT:
				f_out.seek(REC_FD_LAYOUT[self.mode][1] + 0x500)
				block = self.read(REC_FD_LAYOUT[self.mode][1] + 0x500)
				f_out.write(block if block[0xF0:0xFD] == b"CMD FD SERIES" else self._fd_device_block())
			f_out.seek(table_at)
			f_out.write(self.build_table(self.old_table()))

	def _hd_table_offset(self):
		"""Where the table is, counted from the start of the system area of a hard drive."""
		start = self.table["system_start"]
		config = self.read(start + 0x400, 512)
		return int.from_bytes(config[0x1E6:0x1E8], "big") * REC_SECTOR or 0x10000

	def _fd_device_block(self):
		blocks = REC_FD_LAYOUT[self.mode][2]
		out = bytearray((b"\x00" + b"\xFF" * 55) * 4 + bytes(32))
		out[0x39], out[0x71], out[0xA9] = blocks >> 16, blocks >> 8 & 0xFF, blocks & 0xFF
		out[0x38] = out[0x70] = out[0xA8] = 0
		out[0xE2:0xE4] = b"\x01\x01"
		out[0xF0:0x100] = b"CMD FD SERIES   "
		return bytes(out)

	def partition_bytes(self, part):
		return self.read(part["target"], REC_IMAGE_BYTES.get(part["type"], part["size"]))

	def extract(self, folder):
		"""Writes every partition as a disk image of its own. Returns the file names."""
		os.makedirs(folder, exist_ok=True)
		out = []
		for part in self.parts:
			path = rec_free_path(os.path.join(folder, f"{part['number']:03d} {rec_safe_filename(part['name'])}{REC_EXTENSIONS.get(part['type'], '.bin')}"))
			with open(path, "wb") as f_out:
				f_out.write(self.partition_bytes(part))
			out.append(path)
		return out

	def report(self):
		lines = [f"Image type: {self.mode}, {self.scan.length:,} bytes"]
		for part in self.parts:
			state = f"{part['good']} files" if part["type"] in REC_EXTENSIONS else "not checked"
			state += f" in {part['folders'] + 1} folders" if part["folders"] else ""
			state += f", {part['bad']} DAMAGED" if part["bad"] else ""
			lines.append(f"  {part['number']:3}  {REC_TYPE_NAMES[part['type']]:<12} {part['name']:<16}  start {part['target'] // REC_BLOCK:>8}  blocks {part['size'] // REC_BLOCK:>7}  {state}"
				+ ("" if part["from"] == "table" else "  (found by scanning)"))
			lines += [f"         damaged: {name}" for name in part["damaged_files"][:20]]
		if not self.parts:
			lines.append("  No partitions were found.")
		lines += [f"* {note}" for note in self.notes]
		if self.unused:
			lines.append(f"* {len(self.unused)} old header(s) of earlier partitions are still in the image. They were not used.")
		lines += [f"* {line}" for line in self.system_notes + [text for text in self.repairs if "missing bytes near" not in text and "extra bytes near" not in text] + self.gaps()]
		stored = sum(hit["stored"] for hit in self.scan.hits)
		if stored:
			lines.append(f"* {stored} disk image(s) stored as files were recognized. They are not partitions.")
		return "\n".join(lines)

def rec_free_path(path):
	"""Never overwrite a file: add a number to the name if it exists."""
	base, ext = os.path.splitext(path)
	number = 2
	while os.path.exists(path):
		path = f"{base} ({number}){ext}"
		number += 1
	return path

def rec_read_table_file(path, mode):
	"""Checks a saved partition table and returns its bytes."""
	with open(path, "rb") as f_in:
		raw = f_in.read()
	pages = REC_TABLE_PAGES[mode]
	if len(raw) != pages * REC_SECTOR:
		raise RecoveryError(f"A partition table for {mode} has {pages * REC_SECTOR} bytes. This file has {len(raw)}.")
	if raw[2] != 0xFF or not RecoveryScan.parse_entries(raw):
		raise RecoveryError("This file is not a partition table.")
	end = 0
	for entry in sorted(RecoveryScan.parse_entries(raw).values(), key=lambda item: item["start"]):
		if entry["start"] < end:
			raise RecoveryError(f"In this table, partition {entry['number']} '{entry['name']}' overlaps another one.")
		end = entry["start"] + entry["blocks"] * REC_BLOCK
	if mode in REC_FD_LAYOUT and end > REC_FD_LAYOUT[mode][1]:
		raise RecoveryError("The partitions of this table do not fit on this disk type.")
	return raw

def rec_geos_file(volume, slot):
	"""A GEOS file as a .cvt file, or None if it is none."""
	info = volume.read(slot[19], slot[20]) if slot[19] else None
	if not info or info[2:5] != b"\x03\x15\xBF":
		return None
	out = bytearray((bytes(slot[:30]) + b"PRG formatted GEOS file V1.0").ljust(254, b"\x00") + info[2:])
	if slot[21] != 1:
		return bytes(out + volume.data_of(volume.chain(slot[1], slot[2])[0]))
	index, records = bytearray(volume.read(slot[1], slot[2])[2:]), []
	for at in range(0, 254, 2):
		if index[at]:
			chain = volume.chain(index[at], index[at + 1])[0]
			if chain:
				index[at : at + 2] = bytes((len(chain) & 0xFF, volume.read(*chain[-1])[1]))
				records.append(volume.data_of(chain))
	for number, record in enumerate(records):
		out_size = -(-len(record) // 254) * 254 if number + 1 < len(records) else len(record)
		records[number] = record.ljust(out_size, b"\x00")
	return bytes(out + index + b"".join(records))

def rec_save_lost(volume, items, folder):
	"""Writes lost files to a folder on the PC. Returns how many were written."""
	count = 0
	for item in items:
		target = os.path.join(folder, rec_safe_filename(item["name"])) if item["what"] == "folder" else folder
		for entry in item["files"] if item["what"] == "folder" else [item]:
			where = os.path.join(target, *[rec_safe_filename(name) for name in entry["path"].split("/") if name and item["what"] == "folder"])
			os.makedirs(where, exist_ok=True)
			data, extension = volume.file_data(entry)
			with open(rec_free_path(os.path.join(where, rec_safe_filename(entry["name"]) + extension)), "wb") as f_out:
				f_out.write(data)
			count += 1
	return count
