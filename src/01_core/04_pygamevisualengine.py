class PygameVisualEngine:
	"""Hardware-accelerated graphical interface mirroring our workspace architecture."""
	C64_PALETTE = {
		0: (0, 0, 0), 1: (255, 255, 255), 2: (136, 0, 0), 3: (170, 255, 238),
		4: (204, 68, 204), 5: (0, 204, 85), 6: (0, 0, 170), 7: (238, 238, 119),
		8: (221, 136, 85), 9: (102, 68, 0), 10: (255, 119, 119), 11: (51, 51, 51),
		12: (119, 119, 119), 13: (170, 255, 102), 14: (0, 136, 255), 15: (187, 170, 187)
	}

	@staticmethod
	def ascii_to_c64_screencode(text_str):
		screencodes = []
		for char in text_str:
			ascii_val = ord(char)
			if 65 <= ascii_val <= 90: 
				screencodes.append(ascii_val - 64)
			elif 97 <= ascii_val <= 122: 
				screencodes.append(ascii_val - 96)
			elif 32 <= ascii_val <= 63: 
				screencodes.append(ascii_val)
			else: 
				screencodes.append(0x20)
		return screencodes
		
	@staticmethod
	def launch_graphical_mirror(global_tui_state, stdscr):
		"""Spawns an interactive mirror environment displaying dual panels natively inside Pygame."""
		global sys
		import base64
		import io
		
		# FIXED: Explicitly parse and bind persistent config profiles directly to your active Pygame loop states upon bootup!
		config = ConfigurationManager.load_application_settings()
		if "respect_cbm_extensions" not in global_tui_state:
			global_tui_state["respect_cbm_extensions"] = config.get("respect_cbm_extensions", True)
		if "default_cbm_filetype" not in global_tui_state:
			global_tui_state["default_cbm_filetype"] = config.get("default_cbm_filetype", "PRG")
			
		stdscr.erase()
		stdscr.refresh()
		os.environ["SDL_RENDER_SCALE_QUALITY"] = "nearest"
		pygame.display.init()
		pygame.font.init()
		pygame.key.set_repeat(300, 50)
		
		char_w, char_h = 10, 16
		screen_w, screen_h = 80 * char_w, 32 * char_h
		screen = pygame.display.set_mode((screen_w, screen_h), pygame.SCALED | pygame.RESIZABLE)
		pygame.display.set_caption("C64 Explorer VFS - Graphical Panel Surface (Pixel Sharp)")
		
		try:
			full_b64_data = "".join(FONT_STREAM_ROM)
			clean_font_bytes = base64.b64decode(full_b64_data)
			font_memory_stream = io.BytesIO(clean_font_bytes)
			c64_font_obj = pygame.font.Font(font_memory_stream, 16)
		except Exception as font_load_err:
			global_tui_state["command_buffer"] = f"C64 GRAPHICS FAULT: {str(font_load_err)}"
			c64_font_obj = pygame.font.SysFont("monospace", 14, bold=True)

		font_obj = pygame.font.SysFont("monospace", 14, bold=True)
		clock = pygame.time.Clock()
		
		def pg_show_copy_progress(cur_num, total_num, filename):
				px, py, pw, ph = char_w * 14, char_h * 11, char_w * 52, char_h * 6
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(f" COPYING FILE ({cur_num} OF {total_num}) ", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render(f" Copying: {str(filename)[:36]}", True, (255, 255, 255)), (px + char_w * 2, py + char_h * 3))
				screen.blit(font_obj.render(" Please wait...", True, (170, 255, 255)), (px + char_w * 2, py + char_h * 4))
				pygame.display.flip()
				pygame.event.pump()

		def pg_confirm_delete(prompt_text):
			import textwrap
			lines = textwrap.wrap(str(prompt_text), width=62) or [""]
			px, py, pw, ph = char_w * 6, char_h * 9, char_w * 68, char_h * (6 + len(lines))
			title = " WARNING / CONFIRM " if str(prompt_text).lower().startswith("warning") else " CONFIRM DELETE "
			pygame.draw.rect(screen, (136, 0, 0), (px, py, pw, ph))
			pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
			screen.blit(font_obj.render(title, True, (255, 255, 85)), (px + char_w * 2, py + char_h))
			for idx_l, l_txt in enumerate(lines):
				screen.blit(font_obj.render(l_txt[:64], True, (255, 255, 255)), (px + char_w * 2, py + char_h * (3 + idx_l)))
			screen.blit(font_obj.render(" [Y] Yes	   [N / ESC] No ", True, (255, 255, 85)), (px + char_w * 2, py + char_h * (4 + len(lines))))
			pygame.display.flip()
			while True:
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					if ev.type == pygame.KEYDOWN:
						if ev.key == pygame.K_y: return True
						if ev.key in (pygame.K_n, pygame.K_ESCAPE): return False

		def pg_create_image_wizard(target_side):
			panel = global_tui_state[target_side]
			all_specs, free_b, _ = ImageCreatorEngine.get_all_formats_with_fit(panel)

			fmt_idx = next((i for i, s in enumerate(all_specs) if s["can_fit"]), 0)
			active_field = 0
			fname_buf, label_buf, id_buf = [], list("NEW DISK"), list("2A")
			dnp_tracks = min(255, max(2, free_b // 65536))
			dhd_mb_buf, dhd_res_buf = list("20MB"), list("384")
			dhd_dynamic = True
			err_msg = ""
			px, py, pw, ph = char_w * 6, char_h * 6, char_w * 68, char_h * 18

			while True:
				spec = all_specs[fmt_idx]
				ext = spec["ext"]
				can_fit = spec["can_fit"]
				ext_suffix = "." + ext.lower()

				rows = [
					(0, f" Format	  : < {spec['label']} > "),
					(1, f" File Name  : [ {''.join(fname_buf):<16} ]{ext_suffix} "),
				]
				if ext not in ("D2M", "D4M", "DHD"):
					rows.append((2, f" Disk Label : [ {''.join(label_buf)} ] "))
					rows.append((3, f" Disk ID	  : [ {''.join(id_buf)} ] "))
				if ext == "DNP":
					max_t = min(255, max(2, free_b // 65536))
					dnp_tracks = max(2, min(max_t, dnp_tracks))
					file_cbm_blks = (dnp_tracks * 65536 + 253) // 254
					inner_free_blks = max(0, (dnp_tracks * 256) - 64)
					rows.append((4, f" Tracks	  : < {dnp_tracks:>3} > (2-{max_t} | {file_cbm_blks}B file, {inner_free_blks} free) "))
				elif ext == "DHD":
					rows.append((4, f" Drive Size : [ {''.join(dhd_mb_buf)} ] (75KB - 8G) "))
					rows.append((5, f" Sys Start  : [ {''.join(dhd_res_buf)} ] (128-blk step, 384=def) "))
					mode_lbl = "Dynamic (Expanding)" if dhd_dynamic else "Full Size (Pre-allocated)"
					rows.append((6, f" Image Mode : < {mode_lbl} > "))

				valid_fields = [0] if not can_fit else [r[0] for r in rows]
				if active_field not in valid_fields:
					active_field = 0

				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(f" CREATE DISK IMAGE ({target_side.upper()} PANEL) ", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 64, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))

				for idx, (f_id, txt) in enumerate(rows):
					ry = py + char_h * (4 + idx)
					if not can_fit and f_id != 0:
						screen.blit(font_obj.render(txt[:64], True, (130, 130, 155)), (px + char_w * 2, ry))
					elif active_field == f_id:
						pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
						screen.blit(font_obj.render(txt[:64], True, (0, 0, 0)), (px + char_w * 2, ry))
					else:
						screen.blit(font_obj.render(txt[:64], True, (255, 255, 255)), (px + char_w * 2, ry))

				if not can_fit:
					screen.blit(font_obj.render(f" {spec['req_text'][:62]}", True, (255, 119, 119)), (px + char_w * 2, py + char_h * 12))
				elif ext == "DHD" and int("".join(dhd_res_buf) or "0") < 384:
					screen.blit(font_obj.render(" Warning: < 384 reserved blocks may fail in VICE.", True, (255, 255, 85)), (px + char_w * 2, py + char_h * 12))
				if err_msg:
					screen.blit(font_obj.render(f" {err_msg[:62]}", True, (255, 119, 119)), (px + char_w * 2, py + char_h * 13))

				screen.blit(font_obj.render(" [UP/DN] Field | [L/R] Opt | [ENTER] Create | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 3, py + char_h * 15))
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					if ev.type == pygame.KEYDOWN:
						err_msg = ""
						if ev.key == pygame.K_ESCAPE:
							global_tui_state["command_buffer"] = "Create Image cancelled."
							return False
						if ev.key == pygame.K_UP:
							cur_pos = valid_fields.index(active_field)
							active_field = valid_fields[(cur_pos - 1) % len(valid_fields)]
						elif ev.key == pygame.K_DOWN:
							cur_pos = valid_fields.index(active_field)
							active_field = valid_fields[(cur_pos + 1) % len(valid_fields)]
						elif active_field == 0 and ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_SPACE):
							fmt_idx = (fmt_idx + (-1 if ev.key == pygame.K_LEFT else 1)) % len(all_specs)
							if all_specs[fmt_idx]["ext"] == "DNP":
								dnp_tracks = min(255, max(2, free_b // 65536))
						elif not can_fit:
							if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
								err_msg = spec["req_text"]
							continue
						elif active_field == 4 and ext == "DNP" and ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_SPACE):
							max_t = min(255, max(2, free_b // 65536))
							if ev.key == pygame.K_LEFT:
								dnp_tracks = max_t if dnp_tracks <= 2 else (dnp_tracks - 1)
							else:
								dnp_tracks = 2 if dnp_tracks >= max_t else (dnp_tracks + 1)
						elif active_field == 5 and ext == "DHD" and ev.key in (pygame.K_LEFT, pygame.K_RIGHT):
							cur_s = (int("".join(dhd_res_buf) or "384") // 128) * 128
							cur_s = max(0, cur_s + (-128 if ev.key == pygame.K_LEFT else 128))
							dhd_res_buf[:] = list(str(cur_s))
						elif active_field == 6 and ext == "DHD" and ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_SPACE):
							dhd_dynamic = not dhd_dynamic
						elif ev.key == pygame.K_BACKSPACE:
							buf_map = {1: fname_buf, 2: label_buf, 3: id_buf, 5: dhd_res_buf}
							if ext == "DHD":
								buf_map[4] = dhd_mb_buf
							if active_field in buf_map and buf_map[active_field]:
								buf_map[active_field].pop()
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							raw_fn = "".join(fname_buf).strip()
							if not raw_fn:
								err_msg = "ERROR: Please enter a file name first."
								continue
							ext_dot = "." + ext.lower()
							if raw_fn.lower().endswith(ext_dot):
								raw_fn = raw_fn[:-len(ext_dot)].strip()
							if not raw_fn:
								err_msg = "ERROR: Please enter a file name first."
								continue

							lbl = "".join(label_buf).strip() or "NEW DISK"
							did = ("".join(id_buf).strip() or spec["dos_ver"])[:2]
							if ext == "D64":
								img_bytes = ImageCreatorEngine.build_d64_bytes(lbl, did)
							elif ext == "G64":
								img_bytes = ImageCreatorEngine.build_g64_bytes(lbl, did)
							elif ext == "D71":
								img_bytes = ImageCreatorEngine.build_d71_bytes(lbl, did)
							elif ext == "D81":
								img_bytes = ImageCreatorEngine.build_d81_bytes(lbl, did)
							elif ext == "DNP":
								img_bytes = ImageCreatorEngine.build_dnp_bytes(lbl, did, dnp_tracks)
							elif ext in ("D2M", "D4M"):
								img_bytes = ImageCreatorEngine.build_cmd_container_bytes(ext, lbl)
							else:
								avail_limit = free_b if panel.get("is_in_container") else ((16777213 * 512) if dhd_dynamic else free_b)
								ok_sz, blocks_val, sz_err = ImageCreatorEngine.validate_dhd_size("".join(dhd_mb_buf), avail_limit, (int("".join(dhd_res_buf) or "384") // 128) * 128)
								if not ok_sz:
									err_msg = sz_err
									continue
								res_v = (int("".join(dhd_res_buf) or "384") // 128) * 128
								img_bytes = None

							raw_fn += ext_dot
							if panel.get("is_in_container") and panel.get("vfs_handler"):
								if img_bytes is None:
									img_bytes = ImageCreatorEngine.build_cmd_container_bytes("DHD", lbl, blocks_val, res_v)
								cbm_nm, _ = FileCopyEngine.sanitize_for_cbm_vfs(raw_fn, False, "PRG")
								ok, msg = panel["vfs_handler"].write_file(cbm_nm, img_bytes, "PRG")
								global_tui_state["command_buffer"] = msg
							else:
								out_path = os.path.join(panel["current_path"], raw_fn)
								if os.path.exists(out_path) and not pg_confirm_delete(f"Overwrite existing '{raw_fn}'?"):
									global_tui_state["command_buffer"] = "Create Image skipped."
									return False
								if ext == "DHD":
									total_b = ImageCreatorEngine.write_dhd_to_file(
										out_path, lbl, blocks_val, res_v,
										dynamic=dhd_dynamic,
										progress_cb=lambda msg: pg_show_copy_progress(1, 1, msg)
									)
									global_tui_state["command_buffer"] = f"SUCCESS: Created '{raw_fn}' ({total_b} bytes on disk)."
								else:
									with open(out_path, "wb") as f_out:
										f_out.write(img_bytes)
									global_tui_state["command_buffer"] = f"SUCCESS: Created '{raw_fn}' ({len(img_bytes)} bytes)."

							FileCopyEngine._refresh_panel_view(panel)
							return True
						elif ev.unicode and ev.unicode.isprintable():
							ch = ev.unicode
							if active_field == 1 and len(fname_buf) < 24 and ch not in '\\/:*?"<>|':
								fname_buf.append(ch)
							elif active_field == 2 and len(label_buf) < 16:
								label_buf.append(ch.upper())
							elif active_field == 3 and len(id_buf) < 2:
								id_buf.append(ch.upper())
							elif active_field == 4 and ext == "DHD" and (ch.isdigit() or ch.upper() in ("K", "M", "G", "B")) and len(dhd_mb_buf) < 8:
								dhd_mb_buf.append(ch.upper())
							elif active_field == 5 and ext == "DHD" and ch.isdigit() and len(dhd_res_buf) < 5:
								dhd_res_buf.append(ch)

		def pg_cmd_partition_wizard(target_side):
			panel = global_tui_state[target_side]
			handler = panel.get("vfs_handler")
			if not CMDPartitionManager.is_cmd_pt_view(panel):
				return False

			allowed = CMDPartitionManager.get_allowed_types(handler)
			tot_free, max_gap = CMDPartitionManager.get_free_space_summary(handler)
			if max_gap < 2:
				global_tui_state["command_buffer"] = "ALERT: No contiguous free CBM blocks left in partition table."
				return False

			max_nat_cbm = min(65280, (max_gap // 256) * 256)
			t_idx, active_field = 0, 0
			name_buf = []
			size_buf = list(str(max(512, max_nat_cbm)))
			err_msg = ""
			px, py, pw, ph = char_w * 7, char_h * 7, char_w * 66, char_h * 16

			while True:
				spec = allowed[t_idx]
				fixed_b = spec["fixed_cbm"]
				is_nat = (spec["short"] == "NAT")
				max_field = 1 if fixed_b is not None else 2
				active_field = min(active_field, max_field)

				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(f" CREATE CMD PARTITION ({getattr(handler, 'format_type', '')}) ", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render(f" Free: {tot_free} CBM blks | Max Gap: {max_gap} CBM blks", True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
				screen.blit(font_obj.render("-" * 62, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 3))

				if fixed_b is not None:
					size_disp = f"{fixed_b} CBM blocks (Fixed)"
				elif is_nat:
					size_disp = f"< {''.join(size_buf)} > CBM blks (512-{max_nat_cbm}, 256/trk)"
				else:
					size_disp = f"[ {''.join(size_buf)} ] CBM blocks (2-{max_gap})"

				rows = [
					(0, f" Type : < {spec['label']} > "),
					(1, f" Name : [ {''.join(name_buf):<16} ] "),
					(2, f" Size : {size_disp} "),
				]

				for idx, (f_id, txt) in enumerate(rows):
					ry = py + char_h * (5 + idx)
					if active_field == f_id:
						pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
						screen.blit(font_obj.render(txt[:62], True, (0, 0, 0)), (px + char_w * 2, ry))
					else:
						screen.blit(font_obj.render(txt[:62], True, (255, 255, 255)), (px + char_w * 2, ry))

				if err_msg:
					screen.blit(font_obj.render(f" {err_msg[:60]}", True, (255, 119, 119)), (px + char_w * 2, py + char_h * 10))

				screen.blit(font_obj.render(" [UP/DN] Field | [L/R] Adjust | [ENTER] Create | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 2, py + char_h * 13))
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					if ev.type == pygame.KEYDOWN:
						err_msg = ""
						if ev.key == pygame.K_ESCAPE:
							global_tui_state["command_buffer"] = "Create Partition cancelled."
							return False
						if ev.key == pygame.K_UP:
							active_field = (active_field - 1) % (max_field + 1)
						elif ev.key == pygame.K_DOWN:
							active_field = (active_field + 1) % (max_field + 1)
						elif active_field == 0 and ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_SPACE):
							t_idx = (t_idx + (-1 if ev.key == pygame.K_LEFT else 1)) % len(allowed)
							new_short = allowed[t_idx]["short"]
							if new_short == "NAT":
								size_buf = list(str(max(512, max_nat_cbm)))
							elif allowed[t_idx]["fixed_cbm"] is None:
								size_buf = list(str(min(256, max_gap)))
						elif active_field == 2 and is_nat and ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_SPACE):
							if max_nat_cbm >= 512:
								cur_cbm = max(512, min(max_nat_cbm, (int("".join(size_buf) or str(max_nat_cbm)) // 256) * 256))
								if ev.key == pygame.K_LEFT:
									cur_cbm = max_nat_cbm if cur_cbm <= 512 else (cur_cbm - 256)
								else:
									cur_cbm = 512 if cur_cbm >= max_nat_cbm else (cur_cbm + 256)
								size_buf = list(str(cur_cbm))
						elif ev.key == pygame.K_BACKSPACE:
							if active_field == 1 and name_buf:
								name_buf.pop()
							elif active_field == 2 and fixed_b is None and not is_nat and size_buf:
								size_buf.pop()
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							p_name = "".join(name_buf).strip()
							if not p_name:
								err_msg = "ERROR: Please enter a partition name first."
								continue
							if is_nat and max_nat_cbm < 512:
								err_msg = "ERROR: Needs >= 512 CBM blocks (2 tracks) for Native."
								continue
							req_blks = fixed_b if fixed_b is not None else int("".join(size_buf) or "0")
							if req_blks > max_gap:
								err_msg = f"ERROR: Needs {req_blks} CBM blks (max gap is {max_gap})."
								continue
							ok, msg = CMDPartitionManager.create_partition(handler, spec["short"], p_name, req_blks)
							if not ok:
								err_msg = msg
								continue
							FileCopyEngine._refresh_panel_view(panel)
							global_tui_state["command_buffer"] = msg
							return True
						elif ev.unicode and ev.unicode.isprintable():
							ch = ev.unicode
							if active_field == 1 and len(name_buf) < 16:
								name_buf.append(ch.upper())
							elif active_field == 2 and fixed_b is None and not is_nat and ch.isdigit() and len(size_buf) < 8:
								size_buf.append(ch)

		def pg_make_subdir_wizard(target_side):
			panel = global_tui_state[target_side]
			mode = SubdirCreatorEngine.get_panel_mkdir_mode(panel)
			if mode is None:
				global_tui_state["command_buffer"] = "ALERT: Subdirectories are only supported on Host OS, Native (DNP), and 1581 (D81)."
				return False
			if mode == "D81":
				global_tui_state["command_buffer"] = "ALERT: 1581 Partition Architect is available in Standard TUI mode ([F7] or Left/Right menu)."
				return False

			max_len = 16 if mode == "DNP" else 48
			title_lbl = " CREATE NATIVE SUBDIRECTORY (DNP) " if mode == "DNP" else " CREATE HOST OS FOLDER "
			name_buf = []
			err_msg = ""
			px, py, pw, ph = char_w * 9, char_h * 9, char_w * 62, char_h * 11

			while True:
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(title_lbl, True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 58, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))

				disp_nm = "".join(name_buf)[-36:]
				ry = py + char_h * 4
				pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
				screen.blit(font_obj.render(f" Folder Name : [ {disp_nm:<36} ] ", True, (0, 0, 0)), (px + char_w * 2, ry))

				if err_msg:
					screen.blit(font_obj.render(f" {err_msg[:56]}", True, (255, 119, 119)), (px + char_w * 2, py + char_h * 6))

				screen.blit(font_obj.render(" [ENTER] Create | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 15, py + char_h * 8))
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					if ev.type == pygame.KEYDOWN:
						err_msg = ""
						if ev.key == pygame.K_ESCAPE:
							global_tui_state["command_buffer"] = "Make Subdir cancelled."
							return False
						elif ev.key == pygame.K_BACKSPACE:
							if name_buf:
								name_buf.pop()
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							raw_nm = "".join(name_buf).strip()
							if mode == "DNP":
								ok, msg = SubdirCreatorEngine.create_dnp_subdir(panel.get("vfs_handler"), raw_nm)
							else:
								ok, msg = SubdirCreatorEngine.create_host_subdir(panel, raw_nm)
							if not ok:
								err_msg = msg
								continue
							FileCopyEngine._refresh_panel_view(panel)
							if panel.get("vfs_handler"):
								panel["free_sectors_count"] = getattr(panel["vfs_handler"], "free_sectors_count", panel.get("free_sectors_count", 0))
							global_tui_state["command_buffer"] = msg
							return True
						elif ev.unicode and ev.unicode.isprintable():
							ch = ev.unicode
							if len(name_buf) < max_len and ch not in '\\/:*?"<>|':
								name_buf.append(ch.upper() if mode == "DNP" else ch)

		def pg_file_info_modal(target_side):
			panel = global_tui_state[target_side]
			info = FileInfoEngine.inspect_selected_item(panel)
			if not info:
				global_tui_state["command_buffer"] = "ALERT: Highlight a valid file or entry to inspect."
				return False

			type_opts = FileInfoEngine.CBM_TYPE_OPTIONS
			cur_tb = info.get("raw_type_byte")
			type_idx = next((i for i, o in enumerate(type_opts) if o["byte"] == cur_tb), 0)
			selecting_type = False
			show_chain = False
			chain_list, loop_ts = [], None
			chain_scroll = 0
			status_banner = ""

			actions = []
			if info["can_change_type"]:
				actions.append("CHANGE_TYPE")
			if info["can_trace_chain"]:
				actions.append("SHOW_CHAIN")
			actions.append("CLOSE")
			act_idx = 0
			px, py, pw, ph = char_w * 6, char_h * 4, char_w * 68, char_h * 21

			while True:
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(f" FILE INFO INSPECTOR ({info['format']}) ", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 64, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))

				meta_lines = [
					f" File Name	 : {info['name'][:44]}",
					f" Size (Bytes)	 : {info['byte_size']:,} bytes",
					f" Size (Blocks) : {info['cbm_blocks']} CBM blocks",
					f" Assumed Load	 : {info['load_str']}",
					f" Memory Range	 : {info['range_str']}",
					f" File Type	 : {info['type_str']}",
				]
				for idx, m_txt in enumerate(meta_lines):
					screen.blit(font_obj.render(m_txt[:64], True, (255, 255, 255)), (px + char_w * 2, py + char_h * (3 + idx)))

				btn_x = px + char_w * 2
				btn_y = py + char_h * 10
				for idx, act in enumerate(actions):
					lbl = "[ Change File Type ]" if act == "CHANGE_TYPE" else ("[ Display File Chain ]" if act == "SHOW_CHAIN" else "[ Close ]")
					bw = len(lbl) * char_w
					if act_idx == idx and not selecting_type:
						pygame.draw.rect(screen, (255, 255, 255), (btn_x, btn_y, bw, char_h))
						screen.blit(font_obj.render(lbl, True, (0, 0, 0)), (btn_x, btn_y))
					else:
						screen.blit(font_obj.render(lbl, True, (170, 255, 238)), (btn_x, btn_y))
					btn_x += bw + char_w * 2

				if selecting_type:
					ry = py + char_h * 12
					pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
					screen.blit(font_obj.render(f" Select New Type : < {type_opts[type_idx]['label']} >	 [ENTER=Apply] ", True, (0, 0, 0)), (px + char_w * 2, ry))
				elif show_chain:
					if loop_ts:
						warn_txt = f" File Loop detected at Track {loop_ts[0]:02d} Sector {loop_ts[1]:02d}"
						screen.blit(font_obj.render(warn_txt[:64], True, (255, 119, 119)), (px + char_w * 2, py + char_h * 12))
					else:
						screen.blit(font_obj.render(f" Chain Complete: {len(chain_list)} sector(s) (No loops)", True, (170, 255, 170)), (px + char_w * 2, py + char_h * 12))

					hops = [f"T{t:02d}:S{s:02d}" for t, s in chain_list]
					if loop_ts:
						hops.append(f"-> LOOP T{loop_ts[0]:02d}:S{loop_ts[1]:02d}!")
					wrapped_rows = [" -> ".join(hops[i : i + 5]) for i in range(0, len(hops), 5)]
					for r_i in range(4):
						line_txt = wrapped_rows[chain_scroll + r_i] if (chain_scroll + r_i) < len(wrapped_rows) else ""
						screen.blit(font_obj.render(f" {line_txt[:62]}", True, (255, 255, 255)), (px + char_w * 2, py + char_h * (13 + r_i)))

				if status_banner:
					screen.blit(font_obj.render(f" {status_banner[:62]}", True, (255, 255, 85)), (px + char_w * 2, py + char_h * 17))

				screen.blit(font_obj.render(" [L/R] Select | [UP/DN] Scroll | [ENTER] Run | [ESC] Close ", True, (170, 255, 255)), (px + char_w * 3, py + char_h * 19))
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					if ev.type == pygame.KEYDOWN:
						status_banner = ""
						if ev.key == pygame.K_ESCAPE:
							if selecting_type:
								selecting_type = False
								continue
							return True
						if selecting_type:
							if ev.key in (pygame.K_LEFT, pygame.K_UP):
								type_idx = (type_idx - 1) % len(type_opts)
							elif ev.key in (pygame.K_RIGHT, pygame.K_DOWN, pygame.K_SPACE):
								type_idx = (type_idx + 1) % len(type_opts)
							elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
								new_b = type_opts[type_idx]["byte"]
								ok, msg = FileInfoEngine.change_cbm_file_type(panel, info, new_b)
								selecting_type = False
								status_banner = msg
								if ok:
									info = FileInfoEngine.inspect_selected_item(panel) or info
						else:
							if ev.key == pygame.K_LEFT:
								act_idx = (act_idx - 1) % len(actions)
							elif ev.key == pygame.K_RIGHT:
								act_idx = (act_idx + 1) % len(actions)
							elif ev.key == pygame.K_UP and show_chain and chain_scroll > 0:
								chain_scroll -= 1
							elif ev.key == pygame.K_DOWN and show_chain:
								chain_scroll += 1
							elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
								chosen = actions[act_idx]
								if chosen == "CHANGE_TYPE":
									selecting_type = True
								elif chosen == "SHOW_CHAIN":
									chain_list, loop_ts = FileInfoEngine.trace_file_chain(info)
									chain_scroll = 0
									show_chain = True
								else:
									return True

		last_updir_click = {"side": None, "ts": 0}
		running_mirror = True
		while running_mirror:
			clock.tick(30)
			screen.fill(PygameVisualEngine.C64_PALETTE.get(14))
			m_mode_track = global_tui_state.get("menu_mode")
			if m_mode_track == "PYGAME_VIEWER":
				bg_color_tuple = PygameVisualEngine.C64_PALETTE.get(0)
			else:
				bg_color_tuple = PygameVisualEngine.C64_PALETTE.get(6)
			inner_rect = pygame.Rect(char_w * 2, char_h * 2, screen_w - (char_w * 4), screen_h - (char_h * 4))
			pygame.draw.rect(screen, bg_color_tuple, inner_rect)

			
			# --- TOP HEADER MENUBAR WORDS RASTERIZER ---
			if global_tui_state.get("menu_mode") != "PYGAME_VIEWER":
				headers_map = {0: "Left", 1: "File", 2: "Command", 3: "Options", 4: "Right"}
				menu_cols = {0: 2, 1: 12, 2: 22, 3: 35, 4: 48}
				for h_idx, h_text in headers_map.items():
					col_char_pos = menu_cols[h_idx]
					screen.blit(font_obj.render(f" {h_text} ", True, PygameVisualEngine.C64_PALETTE.get(1)), ((col_char_pos + 1) * char_w, char_h * 2))
				screen.blit(font_obj.render("═" * 76, True, PygameVisualEngine.C64_PALETTE.get(3)), (char_w * 2, char_h * 3))

			if global_tui_state.get("menu_mode") not in ["PYGAME_EDITOR", "PYGAME_VIEWER"]:
				panel_width_chars = 37
				
				# --- LEFT COLUMN FILE PANEL SURFACES ---
				left_state = global_tui_state["left"]
				left_active = (global_tui_state["active_side"] == "left")
				left_x = 2 * char_w
				path_lbl_l = f" PATH: {left_state['current_path']} "
				if len(path_lbl_l) > panel_width_chars:
					path_lbl_l = "..." + path_lbl_l[-(panel_width_chars-3):]
				
				c_choice_l = PygameVisualEngine.C64_PALETTE.get(1) if left_active else PygameVisualEngine.C64_PALETTE.get(12)
				screen.blit(font_obj.render(f"[{path_lbl_l.center(panel_width_chars)}]", True, c_choice_l), (left_x, char_h * 5))
				screen.blit(font_obj.render(" Name │ Type │ Size ", True, PygameVisualEngine.C64_PALETTE.get(1)), (left_x, char_h * 6))
				screen.blit(font_obj.render("────────────────────┼──────┼──────", True, PygameVisualEngine.C64_PALETTE.get(1)), (left_x, char_h * 7))

				file_items_l = left_state["file_list"]
				top_visible_l = left_state.get("top_visible_row", 0)
				highlight_idx_l = left_state.get("highlight_index", 0)
				for r_idx in range(16):
					f_idx = top_visible_l + r_idx
					if f_idx >= len(file_items_l):
						break
					item = file_items_l[f_idx]
					px_y = (8 + r_idx) * char_h
					c_nm = f"{item['name']:<18}"[:18]
					t_lb = f"{item.get('type_display', 'PRG'):<4}"[:4]
					s_lb = f"{str(item.get('size_display', '0')):>4}"[:4]
					row_str = f" {c_nm} │ {t_lb} │ {s_lb} "
					if left_active and f_idx == highlight_idx_l:
						pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (left_x, px_y, panel_width_chars * char_w, char_h))
						screen.blit(font_obj.render(row_str, True, PygameVisualEngine.C64_PALETTE.get(0)), (left_x, px_y))
					else:
						screen.blit(font_obj.render(row_str, True, PygameVisualEngine.C64_PALETTE.get(1)), (left_x, px_y))
				if left_state.get("is_in_container"):
					free_lbl_l = f"{left_state.get('free_sectors_count', 0)} BLOCKS FREE"
				else:
					free_lbl_l = left_state.get("free_space_msg", "SCANNING HOST...")
				screen.blit(font_obj.render(f" {free_lbl_l:<35}", True, PygameVisualEngine.C64_PALETTE.get(3)), (left_x, 24 * char_h))

				# --- RIGHT COLUMN FILE PANEL SURFACES ---
				right_state = global_tui_state["right"]
				right_active = (global_tui_state["active_side"] == "right")
				right_x = (2 + panel_width_chars + 2) * char_w
				path_lbl_r = f" PATH: {right_state['current_path']} "
				if len(path_lbl_r) > panel_width_chars:
					path_lbl_r = "..." + path_lbl_r[-(panel_width_chars-3):]

				c_choice_r = PygameVisualEngine.C64_PALETTE.get(1) if right_active else PygameVisualEngine.C64_PALETTE.get(12)
				screen.blit(font_obj.render(f"[{path_lbl_r.center(panel_width_chars)}]", True, c_choice_r), (right_x, char_h * 5))
				screen.blit(font_obj.render(" Name │ Type │ Size ", True, PygameVisualEngine.C64_PALETTE.get(1)), (right_x, char_h * 6))
				screen.blit(font_obj.render("────────────────────┼──────┼──────", True, PygameVisualEngine.C64_PALETTE.get(1)), (right_x, char_h * 7))

				file_items_r = right_state["file_list"]
				top_visible_r = right_state.get("top_visible_row", 0)
				highlight_idx_r = right_state.get("highlight_index", 0)
				for r_idx in range(16):
					f_idx = top_visible_r + r_idx
					if f_idx >= len(file_items_r):
						break
					item = file_items_r[f_idx]
					px_y = (8 + r_idx) * char_h
					c_nm = f"{item['name']:<18}"[:18]
					t_lb = f"{item.get('type_display', 'PRG'):<4}"[:4]
					s_lb = f"{str(item.get('size_display', '0')):>4}"[:4]
					row_str = f" {c_nm} │ {t_lb} │ {s_lb} "
					if right_active and f_idx == highlight_idx_r:
						pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (right_x, px_y, panel_width_chars * char_w, char_h))
						screen.blit(font_obj.render(row_str, True, PygameVisualEngine.C64_PALETTE.get(0)), (right_x, px_y))
					else:
						screen.blit(font_obj.render(row_str, True, PygameVisualEngine.C64_PALETTE.get(1)), (right_x, px_y))

				if right_state.get("is_in_container"):
					free_lbl_r = f"{right_state.get('free_sectors_count', 0)} BLOCKS FREE"
				else:
					free_lbl_r = right_state.get("free_space_msg", "SCANNING HOST...")
				screen.blit(font_obj.render(f" {free_lbl_r:<35}", True, PygameVisualEngine.C64_PALETTE.get(3)), (right_x, 24 * char_h))

				# --- DUAL VECTOR CORE DRIVER DISK ROUTER MENU COUPLER ---
				# FIXED: Wrap the entire block inside a conditional state guard so the menu vanishes when menu_mode shifts back to PANELS
				if global_tui_state.get("menu_mode") == "MENU":
					m_idx = global_tui_state.get("active_menu_header_idx", 0)
					i_idx = global_tui_state.get("active_menu_item_idx", 0)
					menu_cols = {0: 2, 1: 12, 2: 22, 3: 35, 4: 48}
					mx = menu_cols.get(m_idx, 2) * char_w
					my = 4 * char_h
					active_p_dict = global_tui_state.get("left") if (m_idx == 0 or m_idx == 1 or m_idx == 2 or m_idx == 3) else global_tui_state.get("right")
					show_editor = active_p_dict.get("is_in_container", False) and not active_p_dict.get("no_sector_editor", False) and getattr(active_p_dict.get("vfs_handler"), "format_type", "") not in ("D2M", "D4M", "DHD")
					
					if m_idx == 0 or m_idx == 4:
						items = [" Rescan Directory ", " View Sector Editor "] if show_editor else [" Rescan Directory "]
					if ImageCreatorEngine.is_panel_writable(active_p_dict):
						items.append(" Create Image ")
					if SubdirCreatorEngine.get_panel_mkdir_mode(active_p_dict) is not None:
						items.append(" Make Subdir ")
					if CMDPartitionManager.is_cmd_pt_view(active_p_dict):
						items.extend([" Create New Partition ", " Delete Partition ", " Partition Cleanup "])
					dc_show, _, dc_lbl, _ = DiskCopyEngine.get_disk_copy_menu_state(global_tui_state, "left" if m_idx == 0 else "right")
					if dc_show:
						items.append(dc_lbl)
					if DiskValidatorEngine.can_validate_panel(active_p_dict):
						items.append(" Validate Disk ")


					elif m_idx == 1:
						items = [" View File ", " Copy File ", " Delete ", " File Info "]
					elif m_idx == 2:
						items = [" Mount Archive ", " Run Script Macro "]
					elif m_idx == 3:
						items = [" Settings ", " ───────────────── ", " Credits Info "]
					else:
						items = [" Close Sub-Menu "]
					items = TUIDropDownMenu.format_aligned_menu_items(items)

					mw = (max(len(x) for x in items) + 2) * char_w
					mh = (len(items) + 2) * char_h
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (mx, my, mw, mh)) # White Border
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(0), (mx + 2, my + 2, mw - 4, mh - 4)) # Black Background
					for idx, text in enumerate(items):
						item_y = my + (char_h * (idx + 1))
						if idx == i_idx:
							pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(6), (mx + 4, item_y, mw - 8, char_h)) # Blue Highlight Bar
							screen.blit(font_obj.render(text, True, PygameVisualEngine.C64_PALETTE.get(1)), (mx + 4, item_y)) # White Text
						else:
							c_flag = PygameVisualEngine.C64_PALETTE.get(1) if "───" not in text else PygameVisualEngine.C64_PALETTE.get(12)
							screen.blit(font_obj.render(text, True, c_flag), (mx + 4, item_y))
							
				# --- POPUP SETTINGS HUD MANAGER BAR ---

				# FIXED: Aligned target runtime context references cleanly to use the proper loop variable tracking name
				# --- POPUP SETTINGS HUD MANAGER BAR ---
				elif global_tui_state.get("menu_mode") == "PYGAME_SETTINGS":
					if "pygame_settings_row" not in global_tui_state:
						global_tui_state["pygame_settings_row"] = 0
						
					# Expand box height parameters dynamically to fit all three options safely
					px, py, pw, ph = 12 * char_w, 8 * char_h, 56 * char_w, 13 * char_h
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (px, py, pw, ph)) # White border line
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(0), (px + 2, py + 2, pw - 4, ph - 4)) # Black interior
					
					# Render the main HUD title row header text asset
					screen.blit(font_obj.render(" GLOBAL EXPLORER CONFIGURATION PANELS", True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 3 * char_w, py + 1 * char_h))
					screen.blit(font_obj.render("─" * 50, True, PygameVisualEngine.C64_PALETTE.get(12)), (px + 3 * char_w, py + 2 * char_h))
					
					active_row = global_tui_state["pygame_settings_row"]
					
					# Row 0: Visual Style Mode
					box0 = "[X]" if global_tui_state.get("visual_mode") == "PETSCII" else "[ ]"
					text0 = f" {box0} Switch visual mode to PETSCII "
					if active_row == 0:
						pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (px + 3 * char_w, py + 4 * char_h, 50 * char_w, char_h))
						screen.blit(font_obj.render(text0, True, PygameVisualEngine.C64_PALETTE.get(0)), (px + 3 * char_w, py + 4 * char_h))
					else:
						screen.blit(font_obj.render(text0, True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 3 * char_w, py + 4 * char_h))
						
					# Row 1: Extension Verification Toggle
					box1 = "[X]" if global_tui_state.get("respect_cbm_extensions", True) else "[ ]"
					text1 = f" {box1} Respect CBM file name extensions (.prg/.seq) "
					if active_row == 1:
						pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (px + 3 * char_w, py + 6 * char_h, 50 * char_w, char_h))
						screen.blit(font_obj.render(text1, True, PygameVisualEngine.C64_PALETTE.get(0)), (px + 3 * char_w, py + 6 * char_h))
					else:
						screen.blit(font_obj.render(text1, True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 3 * char_w, py + 6 * char_h))
						
					# Row 2: Default Fallback Filetype Selector
					fallback_type = global_tui_state.get("default_cbm_filetype", "PRG")
					text2 = f" [ ] Default Fallback Filetype Selector: < {fallback_type} > "
					if active_row == 2:
						pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (px + 3 * char_w, py + 8 * char_h, 50 * char_w, char_h))
						screen.blit(font_obj.render(text2, True, PygameVisualEngine.C64_PALETTE.get(0)), (px + 3 * char_w, py + 8 * char_h))
					else:
						screen.blit(font_obj.render(text2, True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 3 * char_w, py + 8 * char_h))
						
					# Bottom Info Toolbar Text
					screen.blit(font_obj.render(" [W/S] Move │ [ENTER/SPACE] Toggle │ [ESC] Save & Exit", True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 4 * char_w, py + 11 * char_h))


				# --- DESIGN ACKNOWLEDGEMENTS POPUP CREDIT CARDS ---
				elif global_tui_state.get("menu_mode") == "PYGAME_CREDITS":
					px, py, pw, ph = 12 * char_w, 10 * char_h, 56 * char_w, 9 * char_h
					
					# FIXED: Added correct static color mapping so the credits window container displays instantly on screen
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (px, py, pw, ph))
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(0), (px + 2, py + 2, pw - 4, ph - 4))
					
					screen.blit(font_obj.render(" C64 File Explorer ", True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 2 * char_w, py + 1 * char_h))
					screen.blit(font_obj.render("Designed by The Alien & The Explorer AI (Gemini) ", True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 5 * char_w, py + 3 * char_h))
					screen.blit(font_obj.render("https://lv426bbs.com", True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 14 * char_w, py + 5 * char_h))
					screen.blit(font_obj.render(" Press ANY KEY to return safely...", True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 11 * char_w, py + 7 * char_h))



			# --- LOW LEVEL VECTOR DRIVER INTERACTIVE HEX EDITOR GRID CANVASES ---
			elif global_tui_state.get("menu_mode") == "PYGAME_EDITOR":
				ctx = global_tui_state.get("editor_runtime_context", {})
				raw_buf = ctx.get("buffer", bytearray(256))
				c_off = ctx.get("cursor_offset", 0)
				ed_hdr = f" DISK SECTOR EDITOR │ {ctx.get('format_type', 'D64')} MODE │ TRACK: {ctx.get('track', 1):<3} │ SECTOR: {ctx.get('sector', 0):<3}"
				screen.blit(font_obj.render(ed_hdr, True, PygameVisualEngine.C64_PALETTE[1]), (4 * char_w, 5 * char_h))
				screen.blit(font_obj.render("─" * 72, True, PygameVisualEngine.C64_PALETTE[3]), (4 * char_w, 6 * char_h))
				screen.blit(font_obj.render("Offset", True, PygameVisualEngine.C64_PALETTE[1]), (2 * char_w, 7 * char_h))
				for col_idx in range(16):
					screen.blit(font_obj.render(f"{col_idx:02X}", True, PygameVisualEngine.C64_PALETTE[1]), ((11 + (col_idx * 3)) * char_w, 7 * char_h))
				screen.blit(font_obj.render("ASCII View", True, PygameVisualEngine.C64_PALETTE[1]), (61 * char_w, 7 * char_h))

				for row_idx in range(16):
					row_base = row_idx * 16; px_y = (8 + row_idx) * char_h
					screen.blit(font_obj.render(f"${row_base:04X} ", True, PygameVisualEngine.C64_PALETTE[12]), (2 * char_w, px_y))
					for col_idx in range(16):
						curr_byte_offset = row_base + col_idx
						val = raw_buf[curr_byte_offset] if curr_byte_offset < len(raw_buf) else 0
						cx = (11 + (col_idx * 3)) * char_w; ax = (61 + col_idx) * char_w
						char_repr = chr(val) if 32 <= val <= 126 else "."
						if curr_byte_offset == c_off:
							pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[1], (cx, px_y, 2 * char_w, char_h))
							screen.blit(font_obj.render(f"{val:02X}", True, PygameVisualEngine.C64_PALETTE[6]), (cx, px_y))
							pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[1], (ax, px_y, char_w, char_h))
							screen.blit(font_obj.render(char_repr, True, PygameVisualEngine.C64_PALETTE[6]), (ax, px_y))
						else:
							screen.blit(font_obj.render(f"{val:02X}", True, PygameVisualEngine.C64_PALETTE[1]), (cx, px_y))
							screen.blit(font_obj.render(char_repr, True, PygameVisualEngine.C64_PALETTE[1]), (ax, px_y))

				if ctx.get("input_prompt_active"):
					px, py, pw, ph = 12 * char_w, 11 * char_h, 56 * char_w, 6 * char_h
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[1], (px, py, pw, ph))
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[0], (px + 2, py + 2, pw - 4, ph - 4))
					screen.blit(font_obj.render(ctx.get("prompt_title", "ENTER VALUE:"), True, PygameVisualEngine.C64_PALETTE[1]), (px + 2 * char_w, py + 1 * char_h))
					screen.blit(font_obj.render(f"> {ctx.get('user_input_buffer', '')}_", True, PygameVisualEngine.C64_PALETTE[3]), (px + 2 * char_w, py + 3 * char_h))

				screen.blit(font_obj.render(" [R] Read Sec │ [W] Write Sec │ [J] Context Jump │ [+/-] Next/Prev Sec ", True, PygameVisualEngine.C64_PALETTE[1]), (2 * char_w, 25 * char_h))
				screen.blit(font_obj.render(" [T] Type Text │ [@] Change Hex │ [Q/ESC] Exit Editor to Panels ", True, PygameVisualEngine.C64_PALETTE[1]), (2 * char_w, 26 * char_h))
				screen.blit(font_obj.render(f" STATUS: {ctx.get('status_msg', 'Active.')}"[:76], True, PygameVisualEngine.C64_PALETTE[1]), (2 * char_w, 28 * char_h))
			# --- NATIVE GRAPHICAL TEXT REPRESENTATION FILE VIEWING HUD ---
			elif global_tui_state.get("menu_mode") == "PYGAME_VIEWER":
				v_ctx = global_tui_state.get("viewer_runtime_context", {})
				raw_payload = v_ctx.get("payload", b"")
				disp_m = v_ctx.get("display_mode", "PROMPT")
				pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[0], inner_rect)
				pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[0], pygame.Rect(char_w * 2, char_h * 2, screen_w - (char_w * 4), char_h * 4))
				
				v_char_w, v_char_h = 16, 16
				start_row = v_ctx.get("scroll_row", 0)
				status_str = "LOWERCASE: TEXT" if v_ctx.get("lowercase_toggle", True) else "UPPERCASE: GRAPHICS"
				screen.blit(c64_font_obj.render(f"| Casing Status: {status_str:<45}|", True, PygameVisualEngine.C64_PALETTE[1], PygameVisualEngine.C64_PALETTE[0]), (2 * char_w, 2 * char_h))
				screen.blit(c64_font_obj.render(f"| [ARROWS]: Scroll View Up/Down │ Rows: {v_ctx.get('max_computed_rows', 1):<4} |", True, PygameVisualEngine.C64_PALETTE[1], PygameVisualEngine.C64_PALETTE[0]), (2 * char_w, 3 * char_h))
				screen.blit(c64_font_obj.render(f"| File: '{v_ctx.get('file_name', 'UNKNOWN').upper()}' ({disp_m:<6})	  |", True, PygameVisualEngine.C64_PALETTE[1], PygameVisualEngine.C64_PALETTE[0]), (2 * char_w, 4 * char_h))
				screen.blit(c64_font_obj.render("-" * 47, True, PygameVisualEngine.C64_PALETTE[1]), (2 * char_w, 5 * char_h))

				if disp_m == "PROMPT":
					px, py, pw, ph = 14 * char_w, 11 * char_h, 52 * char_w, 7 * char_h
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[0], (px, py, pw, ph))
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[1], (px, py, pw, ph), 2)
					screen.blit(font_obj.render(" SELECT TEXT TRANSLATION REPRESENTATION MODE: ", True, PygameVisualEngine.C64_PALETTE[1]), (px + 2 * char_w, py + 1 * char_h))
					screen.blit(font_obj.render(" [A] Standard ASCII │ [P] Commodore PETSCII ", True, PygameVisualEngine.C64_PALETTE[1]), (px + 3 * char_w, py + 3 * char_h))
				else:
					col_cnt, row_cnt = 0, 0
					curr_fg = 15
					reverse_mode = False
					lowercase_mode = v_ctx.get("lowercase_toggle", True)
					idx = 0
					while idx < len(raw_payload) and row_cnt < (start_row + 21):
						b = raw_payload[idx]
						idx += 1
						if b == 13:
							col_cnt = 0
							row_cnt += 1
							reverse_mode = False
							continue
						elif b == 18:
							reverse_mode = True
							continue
						elif b == 146:
							reverse_mode = False
							continue
						elif b == 14:
							lowercase_mode = True
							continue
						elif b == 142:
							lowercase_mode = False
							continue
						C64_CODES = {144:0, 5:1, 28:2, 159:3, 156:4, 30:5, 31:6, 158:7, 129:8, 149:9, 150:10, 151:11, 152:12, 153:13, 154:14, 155:15}
						if b in C64_CODES:
							curr_fg = C64_CODES[b]
							continue
						
						if row_cnt >= start_row:
							render_y = (6 * char_h) + ((row_cnt - start_row) * v_char_h)
							render_x = (2 * char_w) + (col_cnt * v_char_w)
							
							if disp_m == "ASCII":
								# FIXED: Use a clean, modern monospace system font for perfect readability
								char_str = chr(b) if 32 <= b <= 126 else "."
								if not lowercase_mode:
									char_str = char_str.upper()
									
								# FIXED: Explicitly force a static, single-tint color registry palette (White = Index 1) to eliminate color leaks!
								screen.blit(font_obj.render(char_str, True, PygameVisualEngine.C64_PALETTE[1]), (render_x, render_y))
							else:
								# Keep your beautiful PETSCII custom mapping and dynamic color variables perfectly running!
								if b == 0x00:
									screen.blit(c64_font_obj.render(" ", True, PygameVisualEngine.C64_PALETTE[curr_fg]), (render_x, render_y))
								else:
									q_base = 0xE100 if lowercase_mode else 0xE000
									if reverse_mode:
										q_base += 0x0200
									screen.blit(c64_font_obj.render(chr(q_base + b), True, PygameVisualEngine.C64_PALETTE[curr_fg]), (render_x, render_y))


						col_cnt += 1
						if col_cnt == 40:
							col_cnt = 0
							row_cnt += 1
					v_ctx["max_computed_rows"] = max(row_cnt, 1)

				pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(0), (char_w * 2, char_h * 27, 76 * char_w, 4 * char_h))
				screen.blit(c64_font_obj.render("-" * 47, True, PygameVisualEngine.C64_PALETTE.get(1)), (2 * char_w, 27 * char_h))
				
				# Safe properties check: falls back smoothly to row 1 if the calculation engine hasn't initialized the key yet
				max_computed = v_ctx.get("max_computed_rows", 1)
				screen.blit(font_obj.render(f" LINE: {start_row}/{max_computed} │ STATUS: View Layer active. "[:76], True, PygameVisualEngine.C64_PALETTE.get(1)), (3 * char_w, 28 * char_h))
				
				screen.blit(font_obj.render(" [UP/DOWN] Scroll File │ [PAGE UP/DOWN] Large Leap │ [C] Toggle Casing ", True, PygameVisualEngine.C64_PALETTE.get(1)), (3 * char_w, 29 * char_h))
				screen.blit(font_obj.render(" [ESC] Exit Viewer File and Return cleanly to Dual Explorer Panel Dashboards ", True, PygameVisualEngine.C64_PALETTE.get(1)), (3 * char_w, 30 * char_h))

			if global_tui_state.get("menu_mode") != "PYGAME_VIEWER" and global_tui_state.get("menu_mode") != "PYGAME_EDITOR":
				screen.blit(font_obj.render(f" SYSTEM: {global_tui_state['command_buffer']}"[:76], True, PygameVisualEngine.C64_PALETTE.get(1)), (char_w * 3, char_h * 25))
				pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (char_w * 2, char_h * 27, 76 * char_w, char_h))
				screen.blit(font_obj.render(" 1 Help  2 Left   3 View  4 Edit  5 Copy  6 RenMov 7 Mkdir	 8 Delete 9 Right 10 Quit ", True, PygameVisualEngine.C64_PALETTE.get(0)), (char_w * 2, char_h * 27))
				screen.blit(font_obj.render(" [F2/F9/M] Dropdown Menu │ [TAB] Swap Panel │ [Arrows] Move Highlight ", True, PygameVisualEngine.C64_PALETTE.get(1)), (char_w * 3, char_h * 29))


			pygame.display.flip()
			# --- HARDWARE EVENT ROUTERS AND KEYBOARD MAPS INTERCEPT LOOP ---
			for event in pygame.event.get():
				if event.type == pygame.QUIT:
					running_mirror = False
				elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
						mx_px, my_px = event.pos
						col_c = mx_px // char_w
						row_c = my_px // char_h
						cur_mm = global_tui_state.get("menu_mode", "PANELS")
						is_panel_mode = cur_mm in ("PANELS", "PYGAME_PANELS", "NORMAL")

						# 1. Pygame Settings Popup Mouse Clicks (px=12, py=8, pw=56, ph=13)
						if cur_mm == "PYGAME_SETTINGS":
							settings_rows = {12: 0, 14: 1, 16: 2}
							if 15 <= col_c < 65 and row_c in settings_rows:
								global_tui_state["pygame_settings_row"] = settings_rows[row_c]
								pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
							elif row_c == 19 or not (12 <= col_c < 68 and 8 <= row_c < 21):
								pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
							continue

						# 2. Pygame Credits Popup Click Anywhere to Close
						if cur_mm == "PYGAME_CREDITS":
							global_tui_state["menu_mode"] = "PANELS"
							continue

						# 3. Top Menu Bar Clicks (Row 2)
						if row_c == 2 and cur_mm not in ["PYGAME_VIEWER", "PYGAME_EDITOR"]:
							pg_headers = [(0, 2, 10), (1, 12, 20), (2, 22, 33), (3, 35, 46), (4, 48, 57)]
							for h_id, c0, c1 in pg_headers:
								if c0 <= col_c < c1:
									global_tui_state["menu_mode"] = "MENU"
									global_tui_state["active_menu_header_idx"] = h_id
									global_tui_state["active_menu_item_idx"] = 0
									break
							continue

						# 4. Dropdown Menu Item Clicks
						if cur_mm == "MENU":
							m_hdr = global_tui_state.get("active_menu_header_idx", 0)
							menu_cols = {0: 2, 1: 12, 2: 22, 3: 35, 4: 48}
							sx_c = menu_cols.get(m_hdr, 2)
							if sx_c <= col_c <= sx_c + 54 and 5 <= row_c < 5 + len(items):
								global_tui_state["active_menu_item_idx"] = row_c - 5
								pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
							else:
								global_tui_state["menu_mode"] = "PANELS"
							continue

						# 5. Bottom F1-F10 Bar Clicks (Row 27 — scaled to font_obj glyph width)
						if row_c == 27 and is_panel_mode:
							cur_side = global_tui_state.get("active_side", "left")
							cur_p = global_tui_state[cur_side]
							if 9 <= col_c < 16: # 2 Left
								global_tui_state["menu_mode"] = "MENU"
								global_tui_state["active_menu_header_idx"] = 0
								global_tui_state["active_menu_item_idx"] = 0
							elif 55 <= col_c < 63: # 9 Right
								global_tui_state["menu_mode"] = "MENU"
								global_tui_state["active_menu_header_idx"] = 4
								global_tui_state["active_menu_item_idx"] = 0
							elif 16 <= col_c < 23:							# 3 View
								global_tui_state["menu_mode"] = "MENU"
								global_tui_state["active_menu_header_idx"] = 1
								global_tui_state["active_menu_item_idx"] = 0
								pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
							elif 23 <= col_c < 30:							# 4 Edit (only when disk mounted)
								if cur_p.get("is_in_container") and not cur_p.get("no_sector_editor", False):
									global_tui_state["menu_mode"] = "MENU"
									global_tui_state["active_menu_header_idx"] = 0 if cur_side == "left" else 4
									global_tui_state["active_menu_item_idx"] = 1
									pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
								else:
									global_tui_state["command_buffer"] = "ALERT: Mount a disk image first to open Sector Editor."
							elif 30 <= col_c < 37:							# 5 Copy
								FileCopyEngine.execute_copy(global_tui_state)
							elif 41 <= col_c < 47:							# 7 Mkdir
								pg_make_subdir_wizard(global_tui_state.get("active_side", "left"))
							elif 47 <= col_c < 55:							# 8 Delete
								FileDeleteEngine.execute_delete(global_tui_state, pg_confirm_delete)
							elif 63 <= col_c < 74:							# 10 Quit
								pygame.quit()
								import sys
								sys.exit(0)
							continue

						# 6. Left / Right Panel File Row Clicks (Rows 8..23)
						if 8 <= row_c < 24 and is_panel_mode:
							clicked_side = None
							if 2 <= col_c < 39:
								clicked_side = "left"
							elif 41 <= col_c < 78:
								clicked_side = "right"
							if clicked_side:
								was_same = (global_tui_state["active_side"] == clicked_side)
								global_tui_state["active_side"] = clicked_side
								p_dict = global_tui_state[clicked_side]
								clicked_idx = p_dict.get("top_visible_row", 0) + (row_c - 8)
								if 0 <= clicked_idx < len(p_dict.get("file_list", [])):
										clicked_item = p_dict["file_list"][clicked_idx]
										already_sel = was_same and (p_dict.get("highlight_index") == clicked_idx)
										p_dict["highlight_index"] = clicked_idx
										if clicked_item.get("name") == "..":
												now_ms = pygame.time.get_ticks()
												if last_updir_click["side"] == clicked_side and (now_ms - last_updir_click["ts"]) <= 450:
														last_updir_click["side"] = None
														SharedVFSController.execute_file_activation(
															global_tui_state, active_side_key,
															lambda msg: pg_show_copy_progress(1, 1, msg)
														)
												else:
														last_updir_click["side"] = clicked_side
														last_updir_click["ts"] = now_ms
										elif already_sel:
											SharedVFSController.execute_file_activation(
												global_tui_state, active_side_key,
												lambda msg: pg_show_copy_progress(1, 1, msg)
											)
							continue

				elif event.type == pygame.MOUSEWHEEL:
					if global_tui_state.get("menu_mode", "PANELS") in ("PANELS", "PYGAME_PANELS", "NORMAL"):
						mx_px, _ = pygame.mouse.get_pos()
						wheel_side = "left" if (mx_px // char_w) < 40 else "right"
						global_tui_state["active_side"] = wheel_side
						direction = "UP" if event.y > 0 else "DOWN"
						for _ in range(3):
							TUIController.process_scrolling_movement(global_tui_state[wheel_side], direction, (24, 80))
					continue

				elif event.type == pygame.MOUSEMOTION and event.buttons[0]:
					if global_tui_state.get("menu_mode", "PANELS") in ("PANELS", "PYGAME_PANELS", "NORMAL"):
						mx_px, my_px = event.pos
						col_c = mx_px // char_w
						row_c = my_px // char_h
						if col_c in (38, 77) and 8 <= row_c < 24:
							drag_side = "left" if col_c == 38 else "right"
							global_tui_state["active_side"] = drag_side
							p_dict = global_tui_state[drag_side]
							files_len = len(p_dict.get("file_list", []))
							if files_len > 0:
								ratio = max(0.0, min(1.0, (row_c - 8) / 15.0))
								target_idx = int(round(ratio * (files_len - 1)))
								p_dict["highlight_index"] = target_idx
								p_dict["top_visible_row"] = max(0, min(max(0, files_len - 16), target_idx - 8))
					continue
	
				elif event.type == pygame.KEYDOWN:
					if event.key == pygame.K_F10:
						pygame.quit()
						import sys
						sys.exit(0)
					mm_mode = global_tui_state.get("menu_mode")
					active_side_key = global_tui_state["active_side"]
					active_panel = global_tui_state[active_side_key]
					
					if mm_mode == "PYGAME_EDITOR":
						ctx = global_tui_state.get("editor_runtime_context", {})
						c_off = ctx.get("cursor_offset", 0)
						active_handler = left_state.get("vfs_handler") if (global_tui_state["active_side"] == "left") else right_state.get("vfs_handler")
						if ctx.get("input_prompt_active"):
							if event.key == pygame.K_ESCAPE:
								ctx["input_prompt_active"] = False
								ctx["user_input_buffer"] = ""
								ctx["status_msg"] = "Prompt aborted cleanly."
							elif event.key == pygame.K_BACKSPACE:
								ctx["user_input_buffer"] = ctx.get("user_input_buffer", "")[:-1]
							elif event.key in [pygame.K_RETURN, pygame.K_KP_ENTER]:
								input_raw = ctx.get("user_input_buffer", "").strip()
								p_type = ctx.get("prompt_type", "")
								ctx["input_prompt_active"] = False
								ctx["user_input_buffer"] = ""
								if p_type == "READ":
									try:
										nt_str, ns_str = input_raw.split(",")
										nt, ns = int(nt_str.strip()), int(ns_str.strip())
										max_sectors_limit = 256 if ctx.get("format_type") == "DNP" else 21
										if 1 <= nt <= ctx["max_track"] and 0 <= ns < max_sectors_limit:

											ctx["buffer"] = bytearray(active_handler.read_virtual_sector(nt, ns))
											ctx["track"], ctx["sector"] = nt, ns
											ctx["cursor_offset"] = 0
											ctx["status_msg"] = f"SUCCESS: Read Sector Track {nt} Sector {ns}."
										else:
											ctx["status_msg"] = "ALERT: Invalid track/sector coordinate ranges."
									except:
										ctx["status_msg"] = "FAIL: Please use format: Track,Sector (e.g. 18,0)"
								elif p_type == "HEX":
									try:
										ctx["buffer"][c_off] = int(input_raw, 16) & 0xFF
										ctx["status_msg"] = f"SUCCESS: Byte offset ${c_off:02X} updated to ${input_raw.upper()}."
									except:
										ctx["status_msg"] = "FAIL: Invalid two-digit hex values rejected."
								elif p_type == "TEXT":
									for idx, char in enumerate(input_raw):
										ctx["buffer"][(c_off + idx) % 256] = ord(char) & 0xFF
									ctx["status_msg"] = f"SUCCESS: Encoded raw string value onto sector block."
							elif event.unicode and event.unicode.isprintable():
								p_type = ctx.get("prompt_type", "")
								current_buf = ctx.get("user_input_buffer", "")
								if p_type == "HEX" and len(current_buf) >= 2:
									continue
								elif p_type == "TEXT" and len(current_buf) >= (256 - c_off):
									continue
								ctx["user_input_buffer"] = current_buf + event.unicode
							continue
						
						if event.key in [pygame.K_ESCAPE, pygame.K_q]:
							global_tui_state["menu_mode"] = "PANELS"
						elif event.key == pygame.K_LEFT:
							ctx["cursor_offset"] = (c_off - 1) % 256
						elif event.key == pygame.K_RIGHT:
							ctx["cursor_offset"] = (c_off + 1) % 256
						elif event.key == pygame.K_UP:
							ctx["cursor_offset"] = (c_off - 16) % 256
						elif event.key == pygame.K_DOWN:
							ctx["cursor_offset"] = (c_off + 16) % 256
						elif event.key == pygame.K_w:
							try:
								active_handler.write_virtual_sector(ctx["track"], ctx["sector"], ctx["buffer"])
								ctx["status_msg"] = f"SUCCESS: Sector Track {ctx['track']} Sector {ctx['sector']} flushed to disk!"
							except Exception as e:
								ctx["status_msg"] = f"WRITE FAULT: {str(e)}"
						elif event.key in [pygame.K_PLUS, pygame.K_KP_PLUS, pygame.K_EQUALS]:
							try:
								fmt = ctx.get("format_type", "D64")
								ct, cs = ctx["track"], ctx["sector"]
								
								total_sectors = ImageGeometryRegistry.get_sectors_in_track(fmt, ct)
								ns = cs + 1
								nt = ct
								if ns >= total_sectors:
									ns = 0
									nt += 1
									
								if nt <= ctx["max_track"]:
									ctx["track"], ctx["sector"] = nt, ns
									ctx["buffer"] = bytearray(active_handler.read_virtual_sector(nt, ns))
									ctx["cursor_offset"] = 0
									ctx["status_msg"] = f"SUCCESS: Stepped forward to Track {nt} Sector {ns}."
								else:
									ctx["status_msg"] = "ALERT: End of disk container space reached."
							except Exception as e:
								ctx["status_msg"] = f"NAV FAULT: {str(e)}"

						elif event.key in [pygame.K_MINUS, pygame.K_KP_MINUS]:
							try:
								fmt = ctx.get("format_type", "D64")
								ct, cs = ctx["track"], ctx["sector"]
								
								ps = cs - 1
								nt = ct
								if ps < 0:
									nt -= 1
									if nt >= 1:
										ps = ImageGeometryRegistry.get_sectors_in_track(fmt, nt) - 1
										
								if nt >= 1 and ps >= 0:
									ctx["track"], ctx["sector"] = nt, ps
									ctx["buffer"] = bytearray(active_handler.read_virtual_sector(nt, ps))
									ctx["cursor_offset"] = 0
									ctx["status_msg"] = f"SUCCESS: Stepped backward to Track {nt} Sector {ps}."
								else:
									ctx["status_msg"] = "ALERT: Beginning of disk container space reached."
							except Exception as e:
								ctx["status_msg"] = f"NAV FAULT: {str(e)}"

						elif event.key == pygame.K_j:
							try:
								tgt_track = ctx["buffer"][c_off]
								tgt_sector = ctx["buffer"][(c_off + 1) % 256]
								max_sectors_limit = 256 if ctx.get("format_type") == "DNP" else 21
								if 1 <= tgt_track <= ctx["max_track"] and 0 <= tgt_sector < max_sectors_limit:

									ctx["buffer"] = bytearray(active_handler.read_virtual_sector(tgt_track, tgt_sector))
									ctx["track"], ctx["sector"] = tgt_track, tgt_sector
									ctx["cursor_offset"] = 0
									ctx["status_msg"] = f"SUCCESS: Followed pointer warp to Track {tgt_track} Sector {tgt_sector}."
								else:
									ctx["status_msg"] = f"ALERT: Byte pointer T:{tgt_track} S:{tgt_sector} references out-of-bounds sectors."
							except Exception as e:
								ctx["status_msg"] = f"POINTER FAULT: {str(e)}"
						elif event.key == pygame.K_r:
							ctx["input_prompt_active"] = True
							ctx["prompt_type"] = "READ"
							ctx["user_input_buffer"] = ""
							ctx["prompt_title"] = "READ SECTOR COMMAND (Format: Track,Sector e.g. 18,1):"
						elif event.key == pygame.K_t:
							ctx["input_prompt_active"] = True
							ctx["prompt_type"] = "TEXT"
							ctx["user_input_buffer"] = ""
							ctx["prompt_title"] = f"STRING CHARACTER INJECTOR (Max room left: {256 - c_off} bytes):"
						elif event.key == pygame.K_2 and (pygame.key.get_mods() & pygame.KMOD_SHIFT):
							ctx["input_prompt_active"] = True
							ctx["prompt_type"] = "HEX"
							ctx["user_input_buffer"] = ""
							ctx["prompt_title"] = f"CELL OVERWRITE OFFSET ${c_off:02X} (Type exactly 2 Hex characters):"
					elif mm_mode == "PYGAME_CREDITS":
						global_tui_state["menu_mode"] = "PANELS"
					elif mm_mode == "PYGAME_SETTINGS":
						# Initialize an internal tracking row state variable inside app_state if it doesn't exist yet
						if "pygame_settings_row" not in global_tui_state:
							global_tui_state["pygame_settings_row"] = 0
							
						if event.key == pygame.K_ESCAPE:
							current_visual_mode = global_tui_state.get("visual_mode", "STANDARD")
							
							# Commit all three dynamic configurations natively to your persistent configuration file
							ConfigurationManager.save_application_settings({
								"version": ConfigurationManager.VERSION,
								"visual_mode": current_visual_mode,
								"respect_cbm_extensions": global_tui_state.get("respect_cbm_extensions", True),
								"default_cbm_filetype": global_tui_state.get("default_cbm_filetype", "PRG")
							})
							
							if current_visual_mode == "STANDARD":
								pygame.quit()
								import sys
								sys.exit(0)
							else:
								global_tui_state["menu_mode"] = "PANELS"
								continue
								
						# FIXED: Row selection navigation engine handles scrolling through all three toggles cleanly!
						elif event.key == pygame.K_UP or event.key == pygame.K_w:
							global_tui_state["pygame_settings_row"] = (global_tui_state["pygame_settings_row"] - 1) % 3
							continue
						elif event.key == pygame.K_DOWN or event.key == pygame.K_s:
							global_tui_state["pygame_settings_row"] = (global_tui_state["pygame_settings_row"] + 1) % 3
							continue
							
						elif event.key in [pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE]:
							sel_row = global_tui_state["pygame_settings_row"]
							
							if sel_row == 0: # Row 0: Visual Style Toggle
								curr = global_tui_state.get("visual_mode", "STANDARD")
								global_tui_state["visual_mode"] = "STANDARD" if curr == "PETSCII" else "PETSCII"
							elif sel_row == 1: # Row 1: Extension Verification Toggle
								global_tui_state["respect_cbm_extensions"] = not global_tui_state.get("respect_cbm_extensions", True)
							elif sel_row == 2: # Row 2: Default Format Suffix Selector
								curr_type = global_tui_state.get("default_cbm_filetype", "PRG")
								global_tui_state["default_cbm_filetype"] = "SEQ" if curr_type == "PRG" else "PRG"
							continue


					
					elif event.key == pygame.K_F3:
						global_tui_state["menu_mode"] = "MENU"
						global_tui_state["active_menu_header_idx"] = 1
						global_tui_state["active_menu_item_idx"] = 0
						pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
						continue
					elif event.key == pygame.K_F5:
						FileCopyEngine.execute_copy(global_tui_state)
						continue
					elif event.key == pygame.K_F7:
						pg_make_subdir_wizard(global_tui_state.get("active_side", "left"))
						continue
					elif event.key in (pygame.K_F8, pygame.K_DELETE):
						FileDeleteEngine.execute_delete(global_tui_state, pg_confirm_delete)
						continue
					elif event.key == pygame.K_g and (pygame.key.get_mods() & pygame.KMOD_CTRL):
						pg_file_info_modal(global_tui_state.get("active_side", "left"))
						continue
					elif event.key in [pygame.K_F2, pygame.K_F9, pygame.K_m]:
						global_tui_state["menu_mode"] = "MENU"
						global_tui_state["active_menu_header_idx"] = 4 if event.key == pygame.K_F9 else 0
						global_tui_state["active_menu_item_idx"] = 0
					elif mm_mode == "MENU":
						m_idx, i_idx = global_tui_state["active_menu_header_idx"], global_tui_state["active_menu_item_idx"]
						if event.key == pygame.K_ESCAPE:
							global_tui_state["menu_mode"] = "PANELS"
						elif event.key == pygame.K_LEFT:
							global_tui_state["active_menu_header_idx"] = (m_idx - 1) % 5
							global_tui_state["active_menu_item_idx"] = 0
						elif event.key == pygame.K_RIGHT:
							global_tui_state["active_menu_header_idx"] = (m_idx + 1) % 5
							global_tui_state["active_menu_item_idx"] = 0
						elif event.key == pygame.K_UP:
							global_tui_state["active_menu_item_idx"] = (i_idx - 1) % len(items)
						elif event.key == pygame.K_DOWN:
							global_tui_state["active_menu_item_idx"] = (i_idx + 1) % len(items)
						elif event.key in [pygame.K_RETURN, pygame.K_SPACE]:
							if i_idx < 0 or i_idx >= len(items):
								global_tui_state["menu_mode"] = "PANELS"
								continue
							if "─────" in items[i_idx]:
								continue
							active_side_str = "left" if (m_idx == 0 or m_idx == 1 or m_idx == 2 or m_idx == 3) else "right"
							target_panel = global_tui_state[active_side_str]
							if m_idx == 3 and i_idx == 0:
								global_tui_state["menu_mode"] = "PYGAME_SETTINGS"
							elif m_idx == 3 and i_idx == 2:
								global_tui_state["menu_mode"] = "PYGAME_CREDITS"
								continue
							elif (m_idx == 0 or m_idx == 4) and i_idx == 1 and show_editor:
								# Safe properties check: inspects the underlying broker wrapper class name
								is_dnp = "DNP" in active_p_dict["vfs_handler"].__class__.__name__
								fmt_type = "DNP" if is_dnp else "D64"
								
								global_tui_state["editor_runtime_context"] = {
									"archive_name": active_p_dict["current_path"].split("//")[-1], 
									"format_type": fmt_type,
									"track": 1 if is_dnp else 18, 
									"sector": 34 if is_dnp else 0, 
									"max_track": 255 if is_dnp else 35,
									"cursor_offset": 0, 
									"edit_mode": "NAV", 
									"status_msg": "Sector Editor Active. Arrow keys navigation.",
									"buffer": bytearray(active_p_dict["vfs_handler"].read_virtual_sector(1 if is_dnp else 18, 34 if is_dnp else 0))
								}
								global_tui_state["menu_mode"] = "PYGAME_EDITOR"
							elif (m_idx == 0 or m_idx == 4) and "Create Image" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								pg_create_image_wizard("left" if m_idx == 0 else "right")
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Make Subdir" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								pg_make_subdir_wizard("left" if m_idx == 0 else "right")
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Disk image copy" in items[i_idx]:
								src_side = "left" if m_idx == 0 else "right"
								global_tui_state["menu_mode"] = "PANELS"
								dc_show, dc_ok, _, dc_warn = DiskCopyEngine.get_disk_copy_menu_state(global_tui_state, src_side)
								if not dc_ok:
									global_tui_state["command_buffer"] = "ALERT: Target side disk image is Read-Only."
									continue
								if dc_warn and not pg_confirm_delete("Warning copying from .G64 to .D64 may result in missing format data inside the .D64 or a non-working .D64. Still proceed?"):
									global_tui_state["command_buffer"] = "Disk image copy cancelled."
									continue
								_, msg = DiskCopyEngine.execute_disk_copy(
									global_tui_state, src_side,
									progress_cb=lambda m: pg_show_copy_progress(1, 1, m)
								)
								global_tui_state["command_buffer"] = msg
								continue

							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and any(k in items[i_idx] for k in ("Create New Partition", "Delete Partition", "Partition Cleanup")):
								sel_txt = items[i_idx]
								target_side = "left" if m_idx == 0 else "right"
								t_panel = global_tui_state[target_side]
								t_handler = t_panel.get("vfs_handler")
								global_tui_state["menu_mode"] = "PANELS"
								if "Create New Partition" in sel_txt:
									pg_cmd_partition_wizard(target_side)
								elif "Delete Partition" in sel_txt:
									fl = t_panel.get("file_list", [])
									hi = t_panel.get("highlight_index", 0)
									if fl and hi < len(fl) and fl[hi].get("name") not in ("..", "SYSTEM"):
										p_item = fl[hi]
										if pg_confirm_delete(f"Delete partition '{p_item['name']}'?"):
											_, msg = CMDPartitionManager.delete_partition(t_handler, p_item.get("sector", -1))
											FileCopyEngine._refresh_panel_view(t_panel)
											global_tui_state["command_buffer"] = msg
									else:
										global_tui_state["command_buffer"] = "ALERT: Highlight a user partition to delete."
								elif "Partition Cleanup" in sel_txt:
									if pg_confirm_delete("Compact all partitions & remove gaps?"):
										_, msg = CMDPartitionManager.cleanup_partitions(t_handler)
										FileCopyEngine._refresh_panel_view(t_panel)
										global_tui_state["command_buffer"] = msg
								continue

							elif m_idx == 1 and i_idx == 0:
								ledger = target_panel.get("file_list", [])
								h_index = target_panel.get("highlight_index", 0)
								if ledger and h_index < len(ledger):
									sel_file = ledger[h_index]
									if "vfs_meta" in sel_file and not sel_file.get("is_directory") and not sel_file.get("is_virtual_container"):
										try:
											vfs_node = sel_file["vfs_meta"]
											payload = target_panel["vfs_handler"].extract_file_bytes(vfs_node)
											global_tui_state["viewer_runtime_context"] = {"file_name": sel_file["name"], "payload": payload, "display_mode": "PROMPT", "scroll_row": 0, "lowercase_toggle": True, "reverse_state": False}
											if global_tui_state.get("visual_mode") == "PETSCII":
												global_tui_state["menu_mode"] = "PYGAME_VIEWER"
											else:
												global_tui_state["menu_mode"] = "VIEWER"
												running_mirror = False
										except Exception as e:
											global_tui_state["command_buffer"] = f"LOAD FAULT: {str(e)}"
									else:
										global_tui_state["menu_mode"] = "PANELS"
							elif m_idx == 1 and i_idx == 1:
									global_tui_state["menu_mode"] = "PANELS"
									FileCopyEngine.execute_copy(global_tui_state)
									continue
							elif m_idx == 1 and i_idx == 2:
								global_tui_state["menu_mode"] = "PANELS"
								FileDeleteEngine.execute_delete(global_tui_state, pg_confirm_delete)
								continue
							elif m_idx == 1 and i_idx == 3:
								global_tui_state["menu_mode"] = "PANELS"
								pg_file_info_modal(global_tui_state.get("active_side", "left"))
								continue

					elif mm_mode == "PYGAME_VIEWER":
						v_ctx = global_tui_state.get("viewer_runtime_context", {})
						disp_m = v_ctx.get("display_mode", "PROMPT")
						if disp_m == "PROMPT":
							if event.key == pygame.K_ESCAPE:
								global_tui_state["menu_mode"] = "PANELS"
							elif event.key == pygame.K_a:
								v_ctx["display_mode"] = "ASCII"
							elif event.key == pygame.K_p:
								v_ctx["display_mode"] = "PETSCII"
						else:
							cur_scroll = v_ctx.get("scroll_row", 0)
							max_avail = v_ctx.get("max_computed_rows", 1)
							if event.key == pygame.K_ESCAPE:
								global_tui_state["menu_mode"] = "PANELS"
							elif event.key == pygame.K_c:
								v_ctx["lowercase_toggle"] = not v_ctx.get("lowercase_toggle", True)
							elif event.key == pygame.K_UP:
								v_ctx["scroll_row"] = max(0, cur_scroll - 1)
							elif event.key == pygame.K_DOWN:
								v_ctx["scroll_row"] = min(max(0, max_avail - 1), cur_scroll + 1)
							elif event.key == pygame.K_PAGEUP:
								v_ctx["scroll_row"] = max(0, cur_scroll - 10)
							elif event.key == pygame.K_PAGEDOWN:
								v_ctx["scroll_row"] = min(max(0, max_avail - 1), cur_scroll + 10)

					elif event.key == pygame.K_TAB:
						global_tui_state["active_side"] = "right" if (active_side_key == "left") else "left"
					elif event.key == pygame.K_UP:
						TUIController.process_scrolling_movement(active_panel, "UP", (24, 80))
					elif event.key == pygame.K_DOWN:
						TUIController.process_scrolling_movement(active_panel, "DOWN", (24, 80))
					elif event.key in [pygame.K_RETURN, pygame.K_KP_ENTER]:
						# FIXED: Strip away all duplicated code and pass calculations directly to our shared, bug-free driver tracks!
						active_side_key = global_tui_state["active_side"]
						SharedVFSController.execute_file_activation(
							global_tui_state, active_side_key,
							lambda msg: pg_show_copy_progress(1, 1, msg)
						)
						continue

		# --- PROTECTED SHUTDOWN GATEWAY PASS ---
		pygame.display.quit()


