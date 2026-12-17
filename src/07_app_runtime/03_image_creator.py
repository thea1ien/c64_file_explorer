import base64
import os
import shutil
import struct
import zlib


class ImageCreatorEngine:
	"""Generates valid formatted C64/CMD virtual disk images and writes them to Host OS or VFS."""

	FORMAT_SPECS = [
		{"ext": "D64", "label": "1541 Disk Image (.d64)",	   "fixed_bytes": 174848,  "dos_ver": "2A"},
		{"ext": "G64", "label": "1541 GCR Flux Image (.g64)",  "fixed_bytes": 333744,  "dos_ver": "2A"},
		{"ext": "D71", "label": "1571 Double-Sided (.d71)",	   "fixed_bytes": 349696,  "dos_ver": "2A"},
		{"ext": "D81", "label": "1581 3.5-Inch Disk (.d81)",   "fixed_bytes": 819200,  "dos_ver": "3D"},
		{"ext": "DNP", "label": "CMD Native Partition (.dnp)", "fixed_bytes": None,	   "dos_ver": "1H"},
		{"ext": "D2M", "label": "CMD FD-2000 Image (.d2m)",	   "fixed_bytes": 1658880, "dos_ver": "1H"},
		{"ext": "D4M", "label": "CMD FD-4000 Image (.d4m)",	   "fixed_bytes": 3317760, "dos_ver": "1H"},
		{"ext": "DHD", "label": "CMD Hard Drive Image (.dhd)", "fixed_bytes": None,	   "dos_ver": "1H"},
	]

	@staticmethod
	def is_panel_writable(panel):
		if not panel:
			return False
		if panel.get("is_in_container"):
			h = panel.get("vfs_handler")
			if not h or getattr(h, "read_only", False) or panel.get("read_only_container", False):
				return False
			return hasattr(h, "write_file")
		c_path = panel.get("current_path", "")
		return bool(c_path and os.path.isdir(c_path) and os.access(c_path, os.W_OK))

	@staticmethod
	def get_available_free_bytes(panel):
		if panel.get("is_in_container") and panel.get("vfs_handler"):
			h = panel["vfs_handler"]
			free_blk = getattr(h, "free_sectors_count", 0)
			if free_blk <= 0 and hasattr(h, "payload"):
				try:
					bam = BAMManager(h, bam_track=getattr(h, "current_dir_track", getattr(h, "default_dir_track", 18)))
					free_blk = bam.count_free_blocks()
				except Exception:
					free_blk = 0
			return max(0, int(free_blk) * 254)
		try:
			return shutil.disk_usage(panel.get("current_path", os.getcwd())).free
		except Exception:
			return 0

	@staticmethod
	def get_fitting_formats(panel):
		free_b = ImageCreatorEngine.get_available_free_bytes(panel)
		fitting = []
		for spec in ImageCreatorEngine.FORMAT_SPECS:
			min_req = spec["fixed_bytes"]
			if min_req is None:
				min_req = 131072 if spec["ext"] == "DNP" else 76800
			if free_b >= min_req:
				fitting.append(spec)
		return fitting, free_b

	@staticmethod
	def get_all_formats_with_fit(panel):
		"""Returns (all_specs_with_fit_meta, free_bytes, is_vfs)."""
		free_b = ImageCreatorEngine.get_available_free_bytes(panel)
		is_vfs = bool(panel and panel.get("is_in_container"))
		out = []
		for spec in ImageCreatorEngine.FORMAT_SPECS:
			min_req = spec["fixed_bytes"]
			if min_req is None:
				min_req = 131072 if spec["ext"] == "DNP" else 76800
			req_cbm = (min_req + 253) // 254
			if is_vfs:
				req_str = f"{req_cbm} free CBM blocks"
			elif min_req >= 1048576:
				req_str = f"{min_req / 1048576:.1f} MB free"
			else:
				req_str = f"{(min_req + 1023) // 1024} KB free"
			entry = dict(spec)
			entry["min_req_bytes"] = min_req
			entry["can_fit"] = (free_b >= min_req)
			entry["req_text"] = f"Need at least {req_str} to create {spec['ext']}."
			out.append(entry)
		return out, free_b, is_vfs

	@staticmethod
	def _petscii_pad(text, length=16, pad_byte=0xA0):
		clean = str(text or "").upper()[:length]
		out = bytearray([pad_byte] * length)
		for i, ch in enumerate(clean):
			code = ord(ch)
			out[i] = code if 32 <= code <= 126 else 0x3F
		return out

	@staticmethod
	def _d64_sector_offset(track, sector):
		total_secs = 0
		for t in range(1, int(track)):
			total_secs += ImageGeometryRegistry.get_sectors_in_track("D64", t)
		return (total_secs + int(sector)) * 256

	@staticmethod
	def build_d64_bytes(disk_label, disk_id):
		buf = bytearray(174848)
		bam_off = ImageCreatorEngine._d64_sector_offset(18, 0)
		dir_off = ImageCreatorEngine._d64_sector_offset(18, 1)
		buf[bam_off : bam_off + 4] = bytes([18, 1, 0x41, 0x00])
		for t in range(1, 36):
			sec_cnt = ImageGeometryRegistry.get_sectors_in_track("D64", t)
			t_off = bam_off + (t * 4)
			free_cnt = 17 if t == 18 else sec_cnt
			mask = (((1 << sec_cnt) - 1) & ~0x03) if t == 18 else ((1 << sec_cnt) - 1)
			buf[t_off] = free_cnt
			buf[t_off + 1] = mask & 0xFF
			buf[t_off + 2] = (mask >> 8) & 0xFF
			buf[t_off + 3] = (mask >> 16) & 0xFF

		buf[bam_off + 0x90 : bam_off + 0xA0] = ImageCreatorEngine._petscii_pad(disk_label, 16, 0xA0)
		buf[bam_off + 0xA0 : bam_off + 0xA2] = b"\xA0\xA0"
		buf[bam_off + 0xA2 : bam_off + 0xA4] = ImageCreatorEngine._petscii_pad(disk_id, 2, 0xA0)
		buf[bam_off + 0xA4 : bam_off + 0xAB] = b"\xA02A\xA0\xA0\xA0\xA0"
		buf[dir_off : dir_off + 2] = bytes([0x00, 0xFF])
		return bytes(buf)

	@staticmethod
	def build_d71_bytes(disk_label, disk_id):
		buf = bytearray(349696)
		s0_off = D71FileSystemPlugin.get_d71_linear_sector_index(18, 0) * 256
		s1_off = D71FileSystemPlugin.get_d71_linear_sector_index(53, 0) * 256
		dir_off = D71FileSystemPlugin.get_d71_linear_sector_index(18, 1) * 256

		buf[s0_off : s0_off + 4] = bytes([18, 1, 0x41, 0x80])  # 0x80 = double-sided flag
		for t in range(1, 36):
			sec_cnt = ImageGeometryRegistry.get_sectors_in_track("D71", t)
			t_off = s0_off + (t * 4)
			free_cnt = 17 if t == 18 else sec_cnt
			mask = (((1 << sec_cnt) - 1) & ~0x03) if t == 18 else ((1 << sec_cnt) - 1)
			buf[t_off] = free_cnt
			buf[t_off + 1] = mask & 0xFF
			buf[t_off + 2] = (mask >> 8) & 0xFF
			buf[t_off + 3] = (mask >> 16) & 0xFF

		for t in range(36, 71):
			sec_cnt = ImageGeometryRegistry.get_sectors_in_track("D71", t)
			idx_s1 = t - 36
			buf[s0_off + 0xDD + idx_s1] = 0 if t == 53 else sec_cnt
			mask = 0 if t == 53 else ((1 << sec_cnt) - 1)
			m_off = s1_off + (idx_s1 * 3)
			buf[m_off] = mask & 0xFF
			buf[m_off + 1] = (mask >> 8) & 0xFF
			buf[m_off + 2] = (mask >> 16) & 0xFF

		buf[s0_off + 0x90 : s0_off + 0xA0] = ImageCreatorEngine._petscii_pad(disk_label, 16, 0xA0)
		buf[s0_off + 0xA0 : s0_off + 0xA2] = b"\xA0\xA0"
		buf[s0_off + 0xA2 : s0_off + 0xA4] = ImageCreatorEngine._petscii_pad(disk_id, 2, 0xA0)
		buf[s0_off + 0xA4 : s0_off + 0xAB] = b"\xA02A\xA0\xA0\xA0\xA0"
		buf[dir_off : dir_off + 2] = bytes([0x00, 0xFF])
		return bytes(buf)

	@staticmethod
	def build_d81_bytes(disk_label, disk_id):
		buf = bytearray(819200)
		hdr_off = ((40 - 1) * 40 + 0) * 256
		bam1_off = ((40 - 1) * 40 + 1) * 256
		bam2_off = ((40 - 1) * 40 + 2) * 256
		dir_off = ((40 - 1) * 40 + 3) * 256
		id_b = ImageCreatorEngine._petscii_pad(disk_id, 2, 0xA0)

		buf[hdr_off : hdr_off + 4] = bytes([40, 3, 0x44, 0x00])
		buf[hdr_off + 4 : hdr_off + 20] = ImageCreatorEngine._petscii_pad(disk_label, 16, 0xA0)
		buf[hdr_off + 20 : hdr_off + 22] = b"\xA0\xA0"
		buf[hdr_off + 22 : hdr_off + 24] = id_b
		buf[hdr_off + 24 : hdr_off + 29] = b"\xA03D\xA0\xA0"

		buf[bam1_off : bam1_off + 7] = bytes([40, 2, 0x44, 0xBB]) + id_b + b"\xC0"
		buf[bam2_off : bam2_off + 7] = bytes([0, 0xFF, 0x44, 0xBB]) + id_b + b"\xC0"

		for t in range(1, 41):
			off = bam1_off + 16 + ((t - 1) * 6)
			buf[off] = 36 if t == 40 else 40
			buf[off + 1 : off + 6] = bytes([0xF0, 0xFF, 0xFF, 0xFF, 0xFF]) if t == 40 else (b"\xFF" * 5)

		for t in range(41, 81):
			off = bam2_off + 16 + ((t - 41) * 6)
			buf[off] = 40
			buf[off + 1 : off + 6] = b"\xFF" * 5

		buf[dir_off : dir_off + 2] = bytes([0x00, 0xFF])
		return bytes(buf)

	@staticmethod
	def build_g64_bytes(disk_label, disk_id):
		d64_raw = ImageCreatorEngine.build_d64_bytes(disk_label, disk_id)
		id_b = ImageCreatorEngine._petscii_pad(disk_id, 2, 0xA0)
		nyb_map = G64FileSystemPlugin.NYBBLE_TO_GCR
		zone_track_lens = {3: 7692, 2: 7142, 1: 6666, 0: 6250}

		def encode_gcr_bytes(raw_chunk):
			bits = []
			for bv in raw_chunk:
				hi, lo = nyb_map[(bv >> 4) & 0x0F], nyb_map[bv & 0x0F]
				for p in range(4, -1, -1):
					bits.append((hi >> p) & 1)
				for p in range(4, -1, -1):
					bits.append((lo >> p) & 1)
			out = bytearray()
			for i in range(0, len(bits), 8):
				v = 0
				for b in bits[i : i + 8]:
					v = (v << 1) | b
				out.append(v)
			return bytes(out)

		header = bytearray(0x02AC)
		header[0:10] = b"GCR-1541\x00\x54"
		struct.pack_into("<H", header, 10, 7928)
		track_blobs = bytearray()
		cur_offset = len(header)

		for t in range(1, 36):
			g64_idx = (t - 1) * 2
			sec_cnt = ImageGeometryRegistry.get_sectors_in_track("D64", t)
			spd = 3 if t <= 17 else (2 if t <= 24 else (1 if t <= 30 else 0))
			target_tlen = zone_track_lens[spd]
			t_stream = bytearray()
			for s in range(sec_cnt):
				h_chk = s ^ t ^ id_b[1] ^ id_b[0]
				hdr_raw = bytes([0x08, h_chk, s, t, id_b[1], id_b[0], 0x0F, 0x0F])
				d64_idx = ImageCreatorEngine._d64_sector_offset(t, s)
				sec_data = d64_raw[d64_idx : d64_idx + 256]
				d_chk = 0
				for b in sec_data:
					d_chk ^= b
				dat_raw = bytes([0x07]) + sec_data + bytes([d_chk, 0x00, 0x00])
				t_stream.extend(b"\xFF" * 5 + encode_gcr_bytes(hdr_raw) + b"\x55" * 9)
				t_stream.extend(b"\xFF" * 5 + encode_gcr_bytes(dat_raw) + b"\x55" * 8)

			t_stream = (t_stream + b"\x55" * target_tlen)[:target_tlen]
			struct.pack_into("<I", header, 12 + (g64_idx * 4), cur_offset)
			struct.pack_into("<I", header, 0x015C + (g64_idx * 4), spd)
			track_blobs.extend(struct.pack("<H", len(t_stream)) + t_stream)
			cur_offset += 2 + len(t_stream)

		return bytes(header + track_blobs)

	@staticmethod
	def build_dnp_bytes(disk_label, disk_id, num_tracks=16):
		tracks = max(2, min(255, int(num_tracks)))
		buf = bytearray(tracks * 65536)
		id_b = ImageCreatorEngine._petscii_pad(disk_id, 2, 0xA0)

		buf[0:2] = bytes([0x00, 0xFF])
		s1 = 256
		buf[s1 : s1 + 4] = bytes([1, 34, 0x48, 0x00])
		buf[s1 + 4 : s1 + 20] = ImageCreatorEngine._petscii_pad(disk_label, 16, 0xA0)
		buf[s1 + 20 : s1 + 22] = b"\xA0\xA0"
		buf[s1 + 22 : s1 + 24] = id_b
		buf[s1 + 24 : s1 + 29] = b"\xA01H\xA0\xA0"
		buf[s1 + 32 : s1 + 34] = bytes([1, 1])

		for b_sec in range(2, 34):
			b_off = b_sec * 256
			buf[b_off] = 1 if b_sec < 33 else 0
			buf[b_off + 1] = (b_sec + 1) if b_sec < 33 else 0xFF
		s2 = 2 * 256
		buf[s2 + 2 : s2 + 9] = bytes([0x48, 0x00]) + id_b + bytes([0xC0, 0x00, tracks])

		for t in range(1, tracks + 1):
			bam_sec = 2 + ((t - 1) // 8)
			trk_off = (bam_sec * 256) + 0x20 + (((t - 1) % 8) * 32)
			if trk_off + 32 > len(buf):
				break
			if t == 1:
				buf[trk_off : trk_off + 8] = b"\x00" * 8
				buf[trk_off + 8 : trk_off + 32] = b"\xFF" * 24
			else:
				buf[trk_off : trk_off + 32] = b"\xFF" * 32

		buf[34 * 256 : 34 * 256 + 2] = bytes([0x00, 0xFF])
		return bytes(buf)

	@staticmethod
	def build_cmd_container_bytes(ext, disk_label, total_blocks=40960, sys_start_lba=384):
		fmt = ext.upper()
		if fmt in ("D2M", "D4M"):
			buf = bytearray(1658880 if fmt == "D2M" else 3317760)
			t81 = 0x190000 if fmt == "D2M" else 0x320000
			blocks = 3200 if fmt == "D2M" else 6400

			cfg = t81 + 0x0500
			for slot_i in range(4):
				s_off = cfg + (slot_i * 56)
				buf[s_off] = 0x00
				buf[s_off + 1 : s_off + 56] = b"\xFF" * 55

			buf[cfg + 0x38] = 0x00
			buf[cfg + 0x39] = (blocks >> 16) & 0xFF
			buf[cfg + 0x70] = 0x00
			buf[cfg + 0x71] = (blocks >> 8) & 0xFF
			buf[cfg + 0xA8] = 0x00
			buf[cfg + 0xA9] = blocks & 0xFF

			buf[cfg + 0xE0 : cfg + 0xF0] = bytes([0x00, 0x00, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
			buf[cfg + 0xF0 : cfg + 0x100] = b"CMD FD SERIES	  "

			pt_base = t81 + 0x0800
			for sec_i in range(4):
				sec_off = pt_base + (sec_i * 256)
				if sec_i < 3:
					buf[sec_off] = 0x01
					buf[sec_off + 1] = sec_i + 1
				else:
					buf[sec_off] = 0x00
					buf[sec_off + 1] = 0xFF

			buf[pt_base + 2 : pt_base + 5] = bytes([0xFF, 0x00, 0x00])
			buf[pt_base + 5 : pt_base + 21] = ImageCreatorEngine._petscii_pad("SYSTEM", 16, 0xA0)
			return bytes(buf)

		# DHD: Enforce 128-block increment for System Starting Block & 150-block (75KB) minimum
		start_lba = max(0, (int(sys_start_lba) // 128) * 128)
		blocks = max(150, min(16777213, int(total_blocks)))
		base = start_lba * 512
		if blocks * 512 < base + 0x12000:
			blocks = ((base + 0x12000) + 511) // 512

		buf = bytearray(blocks * 512)
		cfg = base + 0x0400

		# 1. Unpack & inject authentic CREATE SYS firmware payloads (stripping 2-byte PRG load header)
		sys_hdr = zlib.decompress(base64.b64decode(SYSTEM_HEADER_ZLIB_B64))[2:]
		hdos_bin = zlib.decompress(base64.b64decode(HDOS_192_ZLIB_B64))[2:]
		geos_bin = zlib.decompress(base64.b64decode(GEOS_HD_200_ZLIB_B64))[2:]

		buf[base + 0x0400 : base + 0x0400 + len(sys_hdr)] = sys_hdr
		buf[base + 0x0E00 : base + 0x0E00 + len(hdos_bin)] = hdos_bin
		buf[base + 0x7E00 : base + 0x7E00 + len(geos_bin)] = geos_bin

		# 2. Populate config+0x100..0x200 hardware table & CMD HD signature
		# 2. Populate config+0x100..0x200 hardware table (verified against VICE CREATE SYS)
		for slot_i in range(4):
			s_off = cfg + 0x100 + (slot_i * 56)
			buf[s_off] = 0x00
			buf[s_off + 1 : s_off + 56] = b"\xFF" * 55

		# Stamp 24-bit block capacity across the 3 striped 16-bit big-endian registers
		buf[cfg + 0x138] = 0x00
		buf[cfg + 0x139] = (blocks >> 16) & 0xFF
		buf[cfg + 0x170] = 0x00
		buf[cfg + 0x171] = (blocks >> 8) & 0xFF
		buf[cfg + 0x1A8] = 0x00
		buf[cfg + 0x1A9] = blocks & 0xFF

		buf[cfg + 0x1E0 : cfg + 0x1F0] = bytes([0x00, 0x0C, 0x01, 0x01, 0x0C, 0x80, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
		buf[cfg + 0x1F0 : cfg + 0x1F8] = b"CMD HD  "
		buf[cfg + 0x1F8 : cfg + 0x200] = bytes([0x8D, 0x03, 0x88, 0x8E, 0x02, 0x88, 0xEA, 0x60])

		# 3. Populate Master Partition Table 32-sector chain (01 01 .. 01 1F .. 00 FF) & Slot 0 (SYSTEM)
		pt_base = base + 0x10000
		for sec_i in range(32):
			sec_off = pt_base + (sec_i * 256)
			if sec_i < 31:
				buf[sec_off] = 0x01
				buf[sec_off + 1] = sec_i + 1
			else:
				buf[sec_off] = 0x00
				buf[sec_off + 1] = 0xFF

		buf[pt_base + 2 : pt_base + 5] = bytes([0xFF, 0x00, 0x00])
		buf[pt_base + 5 : pt_base + 21] = ImageCreatorEngine._petscii_pad("SYSTEM", 16, 0xA0)
		buf[pt_base + 21 : pt_base + 24] = bytes([(start_lba >> 16) & 0xFF, (start_lba >> 8) & 0xFF, start_lba & 0xFF])
		buf[pt_base + 29 : pt_base + 32] = bytes([0x00, 0x00, 0x90])
		return bytes(buf)

	@staticmethod
	def validate_dhd_size(size_str, max_free_bytes, sys_start_lba=384):
		raw = str(size_str or "").strip().upper()
		digits = "".join(c for c in raw if c.isdigit())
		if not digits:
			return False, 0, "ERROR: Enter a valid size (e.g. 75KB, 20MB, 8G)."
		val = int(digits)
		if "K" in raw:
			total_b = val * 1024
		elif "G" in raw:
			total_b = val * 1073741824
		else:
			total_b = val * 1048576

		min_b = 76800
		hw_max_b = 16777213 * 512	   # 8,589,933,056 bytes
		user_8g_b = 8 * 1073741824	   # 8,589,934,592 bytes
		if total_b < min_b:
			return False, 0, "ERROR: Minimum DHD size is 75KB (76,800 bytes)."
		if total_b > user_8g_b:
			return False, 0, "ERROR: Maximum DHD size is 8G (8,589,933,056 bytes)."
		if total_b > hw_max_b:
			total_b = hw_max_b
		if total_b > int(max_free_bytes):
			return False, 0, "ERROR: Size exceeds available free space on destination."

		blocks = max(150, (total_b + 511) // 512)
		start_lba = max(0, (int(sys_start_lba) // 128) * 128)
		if start_lba + 144 > blocks:
			min_req_kb = ((start_lba + 144) * 512 + 1023) // 1024
			return False, 0, f"ERROR: Sys Start {start_lba} requires >= {min_req_kb}KB drive size."
		return True, blocks, ""

	@staticmethod
	def parse_dhd_size_to_blocks(size_str, max_free_bytes):
		raw = str(size_str or "20MB").strip().upper()
		digits = "".join(c for c in raw if c.isdigit())
		val = int(digits) if digits else 20
		if "K" in raw:
			total_b = val * 1024
		elif "G" in raw:
			total_b = val * 1073741824
		else:
			total_b = val * 1048576

		min_b = 76800
		max_b = min(16777213 * 512, max(min_b, int(max_free_bytes)))
		clamped_b = max(min_b, min(max_b, total_b))
		return max(150, (clamped_b + 511) // 512)

	@staticmethod
	def build_dhd_system_prefix(disk_label, total_blocks=40960, sys_start_lba=384, dynamic=True):
		"""Builds the SYSTEM prefix and stamps logical platter size into Zone 2 registers."""
		start_lba = max(0, (int(sys_start_lba) // 128) * 128)
		blocks = max(150, min(16777213, int(total_blocks)))
		base = start_lba * 512
		if blocks * 512 < base + 0x12000:
			blocks = ((base + 0x12000) + 511) // 512

		buf = bytearray(base + 0x12000)
		cfg = base + 0x0400

		sys_hdr = zlib.decompress(base64.b64decode(SYSTEM_HEADER_ZLIB_B64))[2:]
		hdos_bin = zlib.decompress(base64.b64decode(HDOS_192_ZLIB_B64))[2:]
		geos_bin = zlib.decompress(base64.b64decode(GEOS_HD_200_ZLIB_B64))[2:]

		buf[base + 0x0400 : base + 0x0400 + len(sys_hdr)] = sys_hdr
		buf[base + 0x0E00 : base + 0x0E00 + len(hdos_bin)] = hdos_bin
		buf[base + 0x7E00 : base + 0x7E00 + len(geos_bin)] = geos_bin

		# 2. Populate config+0x100..0x200 hardware table (verified against VICE CREATE SYS)
		for slot_i in range(4):
			s_off = cfg + 0x100 + (slot_i * 56)
			buf[s_off] = 0x00
			buf[s_off + 1 : s_off + 56] = b"\xFF" * 55

		# Stamp 24-bit block capacity across the 3 striped 16-bit big-endian registers
		buf[cfg + 0x138] = 0x00
		buf[cfg + 0x139] = (blocks >> 16) & 0xFF
		buf[cfg + 0x170] = 0x00
		buf[cfg + 0x171] = (blocks >> 8) & 0xFF
		buf[cfg + 0x1A8] = 0x00
		buf[cfg + 0x1A9] = blocks & 0xFF

		buf[cfg + 0x1E0 : cfg + 0x1F0] = bytes([0x00, 0x0C, 0x01, 0x01, 0x0C, 0x80, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
		buf[cfg + 0x1F0 : cfg + 0x1F8] = b"CMD HD  "
		buf[cfg + 0x1F8 : cfg + 0x200] = bytes([0x8D, 0x03, 0x88, 0x8E, 0x02, 0x88, 0xEA, 0x60])

		# 3. Populate Master Partition Table 32-sector chain (01 01 .. 01 1F .. 00 FF) & Slot 0 (SYSTEM)
		pt_base = base + 0x10000
		for sec_i in range(32):
			sec_off = pt_base + (sec_i * 256)
			if sec_i < 31:
				buf[sec_off] = 0x01
				buf[sec_off + 1] = sec_i + 1
			else:
				buf[sec_off] = 0x00
				buf[sec_off + 1] = 0xFF

		buf[pt_base + 2 : pt_base + 5] = bytes([0xFF, 0x00, 0x00])
		buf[pt_base + 5 : pt_base + 21] = ImageCreatorEngine._petscii_pad("SYSTEM", 16, 0xA0)
		buf[pt_base + 21 : pt_base + 24] = bytes([(start_lba >> 16) & 0xFF, (start_lba >> 8) & 0xFF, start_lba & 0xFF])
		buf[pt_base + 29 : pt_base + 32] = bytes([0x00, 0x00, 0x90])
		return bytes(buf), blocks * 512

	@staticmethod
	def write_dhd_to_file(out_path, disk_label, total_blocks=40960, sys_start_lba=384, dynamic=True, progress_cb=None):
		prefix, total_bytes = ImageCreatorEngine.build_dhd_system_prefix(disk_label, total_blocks, sys_start_lba, dynamic=dynamic)
		with open(out_path, "wb") as f_out:
			f_out.write(prefix)
			if not dynamic and total_bytes > len(prefix):
				remaining = total_bytes - len(prefix)
				chunk = b"\x00" * (4 * 1024 * 1024)
				written = 0
				while remaining > 0:
					step = min(len(chunk), remaining)
					f_out.write(chunk if step == len(chunk) else (b"\x00" * step))
					remaining -= step
					written += step
					if progress_cb and total_bytes > 67108864:
						pct = min(100, int(((len(prefix) + written) * 100) / total_bytes))
						progress_cb(f"Allocating Full-Size DHD... {pct}%")
		return len(prefix) if dynamic else total_bytes
