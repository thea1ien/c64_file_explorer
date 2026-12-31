class DirectoryLine:
	"""Lines in a directory that are no files: dividers and directory artwork, with 0 blocks.

	They are stored the way the Directory Editor of Maverick does it: as a closed DEL entry that points at the header
	of the disk. That block is always in use, so validating the disk on a real drive finds nothing wrong with it.
	"""
	FORMATS = ("D64", "G64", "D71", "D81", "DNP")
	DASHES = b"-" * 16

	@staticmethod
	def header(handler):
		"""Returns (track, sector) of the header of the directory that is shown."""
		fmt = getattr(handler, "format_type", "")
		if fmt == "D81":
			return int(getattr(handler, "current_dir_track", 40)), 0
		if fmt == "DNP":
			core = getattr(handler, "dnp_h", None) or handler
			return int(getattr(core, "current_track", 1)), int(getattr(core, "current_sector", 1))
		return 18, 0

	@classmethod
	def chain(cls, handler):
		"""Returns (track, sector) of every sector of the directory that is shown, in order."""
		fmt, (track, sector) = getattr(handler, "format_type", ""), cls.header(handler)
		if fmt == "DNP":
			track, sector = handler.read_virtual_sector(track, sector)[:2]
		else:
			sector = 3 if fmt == "D81" else 1
		out = []
		while track and (track, sector) not in out:
			data = handler.read_virtual_sector(track, sector)
			if not data or len(data) < 256:
				break
			out.append((track, sector))
			track, sector = int(data[0]), int(data[1])
		return out

	@classmethod
	def system_sectors(cls, handler):
		"""The sectors that hold the header, the block map and the directory. They never belong to a file."""
		fmt, head = getattr(handler, "format_type", ""), cls.header(handler)
		if fmt not in cls.FORMATS:
			return set()
		if fmt == "D81":
			own = {(track, sector) for track in (40, head[0]) for sector in range(4)}
		elif fmt == "DNP":
			own = {(1, sector) for sector in range(35)}
		else:
			own = {(18, 0), (18, 1)} | ({(53, 0)} if fmt == "D71" else set())
		return own | {head} | set(cls.chain(handler))

	@classmethod
	def starts_in_system(cls, handler, meta):
		"""Tells if an entry points at the directory itself. Deleting it must not free those sectors."""
		return (int(meta.get("track", 0)), int(meta.get("sector", 0))) in cls.system_sectors(handler)

	@staticmethod
	def is_line(entry, system):
		"""Tells if a directory entry is only a line. system is what system_sectors returned."""
		return len(entry) >= 30 and entry[0] and entry[0] & 0x0F < 4 and not entry[28] and not entry[29] and (not entry[1] or (entry[1], entry[2]) in system)

	@classmethod
	def is_item(cls, handler, item):
		"""The same for a line of a panel."""
		slot = bytes((item.get("vfs_meta") or {}).get("raw_slot") or b"")
		if len(slot) < 30 or slot[28] or slot[29] or getattr(handler, "format_type", "") not in cls.FORMATS:
			return False
		return cls.is_line(slot, cls.system_sectors(handler))

	@classmethod
	def make(cls, handler, name=DASHES, kind=0x80):
		"""Returns the directory entry for a line."""
		return bytes([kind, *cls.header(handler)]) + bytes(name)[:16].ljust(16, b"\xa0") + bytes(11)

	# --- Room in the directory ---
	@classmethod
	def places(cls, handler, used):
		"""Returns (track, sector, offset) of all entries that are in use, or of all free ones."""
		out = []
		for track, sector in cls.chain(handler):
			data = handler.read_virtual_sector(track, sector)
			out += [(track, sector, offset) for offset in range(2, 256, 32) if bool(data[offset]) == used]
		return out

	@classmethod
	def _free_sectors(cls, handler, bam):
		"""Returns the sectors by which the directory can still grow."""
		fmt, (track, sector), chain = getattr(handler, "format_type", ""), cls.header(handler), cls.chain(handler)
		if fmt == "DNP":
			# The first 64 sectors are kept for the main directory
			wanted = [(1, at) for at in range(34, 64)] if (track, sector) == (1, 1) else []
			wanted += [(trk, at) for trk in range(1, bam.params["max_tracks"] + 1) for at in range(64 if trk == 1 else 0, 256)]
		else:
			wanted = [(track, at) for at in (range(3, 40) if fmt == "D81" else range(1, 19))]
		if fmt == "G64":
			wanted = [place for place in wanted if handler.get_cached_sector_bit_offset(*place) is not None]
		return [place for place in wanted if place not in chain and bam.check_sector_status(*place)]

	@classmethod
	def capacity(cls, handler):
		"""Returns how many entries the directory can hold when it uses all sectors it can get."""
		return 8 * (len(cls.chain(handler)) + len(cls._free_sectors(handler, BAMManager(handler))))

	@classmethod
	def grow(cls, handler):
		"""Adds a sector to the directory. Returns False if there is none left."""
		bam = BAMManager(handler)
		free, last = cls._free_sectors(handler, bam)[:1], cls.chain(handler)[-1:]
		if not free or not last or handler.write_virtual_sector(*free[0], b"\x00\xff" + bytes(254)) is False:
			return False
		if handler.write_virtual_sector(*last[0], bytes(free[0]) + bytes(handler.read_virtual_sector(*last[0]))[2:]) is False:
			return False
		bam.allocate_sector(*free[0])
		bam.flush_bam_changes_to_media()
		return True

	@staticmethod
	def saving_once(handler, work):
		"""Calls work(). A native partition is then saved once instead of once per sector."""
		inner = getattr(handler, "dnp_h", None)
		if not inner:
			return work()
		waiting = getattr(handler, "_defer_disk_flush", False)
		handler._defer_disk_flush = True
		try:
			return work()
		finally:
			handler._defer_disk_flush = waiting
			SubdirCreatorEngine._flush_dnp_to_parent(handler, inner)

	@classmethod
	def set_name(cls, handler, used, name):
		"""Gives the entry that was added since used = places(handler, True) its exact name."""
		for track, sector, offset in cls.places(handler, True):
			data = bytearray(handler.read_virtual_sector(track, sector))
			if (track, sector, offset) in used or data[offset + 3 : offset + 19] == name:
				continue
			data[offset + 3 : offset + 19] = name
			handler.write_virtual_sector(track, sector, bytes(data))
			if getattr(handler, "format_type", "") == "D64":
				handler.mount()
			else:
				listed = handler.list_directory()
				if isinstance(listed, list):
					handler.file_list = listed

	@classmethod
	def copy_to(cls, handler, slot):
		"""Adds a copy of a line to the directory of another disk. Returns (done, message)."""
		name = PETSCIIDecoder.decode_name(slot[3:19]).strip()
		if getattr(handler, "format_type", "") not in cls.FORMATS:
			return False, f"SKIPPED '{name}': it is only a line in the directory."

		def work():
			if not cls.places(handler, False) and not cls.grow(handler):
				return False, "ERROR: Max file names reached."
			track, sector, offset = cls.places(handler, False)[0]
			data = bytearray(handler.read_virtual_sector(track, sector))
			data[offset : offset + 30] = cls.make(handler, slot[3:19], slot[0])
			if handler.write_virtual_sector(track, sector, bytes(data)) is False:
				return False, f"ERROR: Track {track}, sector {sector} could not be written."
			return True, f"SUCCESS: Copied the line '{name}'."
		return cls.saving_once(handler, work)
