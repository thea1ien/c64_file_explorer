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
	def format_file_row(item):
		"""One line of a file panel. The types of PC files and folders are the same as in text mode."""
		kind = item.get("type_display")
		if kind == "UP-DIR" or (not kind and item.get("is_directory")):
			kind = "DIR"
		elif not kind:
			kind = "CBM" if item.get("is_virtual_container") else "FILE"
		mark = ">" if item.get("is_default_partition") else " "
		return f"{mark}{item['name'][:18]:<18} │ {kind[:4]:<4} │ {str(item.get('size_display', '0'))[:9]:>7}"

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

		# The font a Mac gives for "monospace" has no line characters. Courier New has, and is what Windows gives
		font_obj = pygame.font.SysFont("couriernew,menlo" if sys.platform == "darwin" else "monospace", 14, bold=True)
		# How far apart the letters are drawn. The size of a single letter can be larger than that
		FieldForm.c64_font = c64_font_obj
		letter_w = max(1, round((font_obj.size("0" * 20)[0] - font_obj.size("0" * 10)[0]) / 10))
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
			title = " WARNING / CONFIRM " if str(prompt_text).lower().startswith("warning") else " CONFIRM WRITE " if str(prompt_text).startswith("Write BAM") else " CONFIRM DELETE "
			pygame.draw.rect(screen, (136, 0, 0), (px, py, pw, ph))
			pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
			screen.blit(font_obj.render(title, True, (255, 255, 85)), (px + char_w * 2, py + char_h))
			for idx_l, l_txt in enumerate(lines):
				screen.blit(font_obj.render(l_txt[:64], True, (255, 255, 255)), (px + char_w * 2, py + char_h * (3 + idx_l)))
			answers = " [Y] Yes      [N / ESC] No "
			screen.blit(font_obj.render(answers, True, (255, 255, 85)), (px + char_w * 2, py + char_h * (4 + len(lines))))
			pygame.display.flip()
			while True:
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
						mx_c, my_c = ev.pos
						if py + char_h * (4 + len(lines)) <= my_c < py + char_h * (5 + len(lines)):
							col_c = (mx_c - px - char_w * 2) // letter_w
							if answers.index("[Y]") <= col_c < answers.index("Yes") + 3:
								return True
							if answers.index("[N") <= col_c < len(answers):
								return False
					if ev.type == pygame.KEYDOWN:
						if ev.key == pygame.K_y: return True
						if ev.key in (pygame.K_n, pygame.K_ESCAPE): return False

		def pg_prompt_overwrite(filename):
			"""Asks what to do with a file that already exists. Returns "REPLACE", "SKIP" or "CANCEL"."""
			px, py, pw, ph = char_w * 6, char_h * 9, char_w * 68, char_h * 7
			options = " [R] Replace   [S] Skip   [ESC/C] Cancel "
			pygame.draw.rect(screen, (136, 0, 0), (px, py, pw, ph))
			pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
			screen.blit(font_obj.render(f"DUPLICATE FILE: '{filename[:44]}'", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
			screen.blit(font_obj.render("File already exists in destination panel.", True, (255, 255, 255)), (px + char_w * 2, py + char_h * 3))
			screen.blit(font_obj.render(options, True, (255, 255, 85)), (px + char_w * 2, py + char_h * 5))
			pygame.display.flip()
			while True:
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return "CANCEL"
					if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and py + char_h * 5 <= ev.pos[1] < py + char_h * 6:
						col = (ev.pos[0] - px - char_w * 2) // letter_w
						if 0 <= col < len(options):
							return "REPLACE" if col < options.index("[S]") else "SKIP" if col < options.index("[ESC") else "CANCEL"
					if ev.type == pygame.KEYDOWN:
						if ev.key == pygame.K_r:
							return "REPLACE"
						if ev.key == pygame.K_s:
							return "SKIP"
						if ev.key in (pygame.K_c, pygame.K_ESCAPE):
							return "CANCEL"
				clock.tick(30)

		def pg_create_image_wizard(target_side):
			panel = global_tui_state[target_side]
			all_specs, free_b, _ = ImageCreatorEngine.get_all_formats_with_fit(panel)

			fmt_idx = next((i for i, s in enumerate(all_specs) if s["can_fit"]), 0)
			active_field = 0
			form = FieldForm()
			name_field = TextField("", 24, allowed=lambda char: char not in '\\/:*?"<>|')
			label_field = TextField("NEW DISK", 16, str.upper)
			id_field = TextField("2A", 2, str.upper)
			dnp_tracks = min(255, max(2, free_b // 65536))
			size_field = TextField("20MB", 8, str.upper, lambda char: char.isdigit() or char in "KMGB")
			res_field = TextField("384", 5, allowed=str.isdigit)
			dev_field = TextField("12", 2, allowed=str.isdigit)
			dhd_dynamic = True
			err_msg = ""
			px, py, pw, ph = char_w * 6, char_h * 6, char_w * 68, char_h * 18

			while True:
				spec = all_specs[fmt_idx]
				ext = spec["ext"]
				can_fit = spec["can_fit"]
				ext_suffix = "." + ext.lower()

				rows = [
					(0, f" Format     : < {spec['label']} > ", None),
					(1, f" File Name  : [ {name_field.show(24)}]{ext_suffix} ", name_field),
				]
				if ext not in ("D2M", "D4M", "DHD") and not spec.get("cpm"):
					rows.append((2, f" Disk Label : [ {label_field.show(16)}] ", label_field))
					rows.append((3, f" Disk ID    : [ {id_field.show(2)}] ", id_field))
				if ext == "DNP":
					max_t = min(255, max(2, free_b // 65536))
					dnp_tracks = max(2, min(max_t, dnp_tracks))
					file_cbm_blks = (dnp_tracks * 65536 + 253) // 254
					inner_free_blks = max(0, (dnp_tracks * 256) - 64)
					rows.append((4, f" Tracks     : < {dnp_tracks:>3} > (2-{max_t} | {file_cbm_blks}B file, {inner_free_blks} free) ", None))
				elif ext == "DHD":
					rows.append((4, f" Drive Size : [ {size_field.show(8)}] (75KB - 8G) ", size_field))
					rows.append((5, f" Sys Start  : [ {res_field.show(5)}] (128-blk step, 384=def) ", res_field))
					mode_lbl = "Dynamic (Expanding)" if dhd_dynamic else "Full Size (Pre-allocated)"
					rows.append((6, f" Image Mode : < {mode_lbl} > ", None))
					rows.append((7, f" Device No. : [ {dev_field.show(2)}] (8-29, used by a real CMD HD) ", dev_field))

				valid_fields = [0] if not can_fit else [r[0] for r in rows]
				if active_field not in valid_fields:
					active_field = 0

				form.start(px, px + pw)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(f" CREATE DISK IMAGE ({target_side.upper()} PANEL) ", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 64, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))

				for idx, (f_id, txt, field) in enumerate(rows):
					ry = py + char_h * (4 + idx)
					if not can_fit and f_id != 0:
						screen.blit(font_obj.render(txt[:64], True, (130, 130, 155)), (px + char_w * 2, ry))
					elif active_field == f_id:
						pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
						form.put_pygame(screen, font_obj, f_id, px + char_w * 2, ry, txt[:64], (0, 0, 0), letter_w, char_h, field, True)
					else:
						form.put_pygame(screen, font_obj, f_id, px + char_w * 2, ry, txt[:64], (255, 255, 255), letter_w, char_h, field)

				if not can_fit:
					screen.blit(font_obj.render(f" {spec['req_text'][:62]}", True, (255, 119, 119)), (px + char_w * 2, py + char_h * 12))
				elif spec.get("cpm"):
					screen.blit(font_obj.render(f" {ImageCreatorEngine.CPM_HINT}", True, (170, 255, 238)), (px + char_w * 2, py + char_h * 12))
				elif ext == "DHD" and int(res_field.text or "0") < 384:
					screen.blit(font_obj.render(" Warning: < 384 reserved blocks may fail in VICE.", True, (255, 255, 85)), (px + char_w * 2, py + char_h * 12))
				if err_msg:
					screen.blit(font_obj.render(f" {err_msg[:62]}", True, (255, 119, 119)), (px + char_w * 2, py + char_h * 13))

				screen.blit(font_obj.render(" [UP/DN] Field | [L/R] Opt | [ENTER] Create | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 3, py + char_h * 15))
				form.footer(px + char_w * 3, py + char_h * 15, " [UP/DN] Field | [L/R] Opt | [ENTER] Create | [ESC] Cancel ")
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					ev, clicked = form.read_pygame(ev, letter_w, char_h)
					if clicked is not None:
						active_field = clicked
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
							cur_s = (int(res_field.text or "384") // 128) * 128
							cur_s = max(0, cur_s + (-128 if ev.key == pygame.K_LEFT else 128))
							res_field.text = str(cur_s)
						elif active_field == 6 and ext == "DHD" and ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_SPACE):
							dhd_dynamic = not dhd_dynamic
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							raw_fn = name_field.text.strip()
							if not raw_fn:
								err_msg = "ERROR: Please enter a file name first."
								continue
							ext_dot = "." + ext.lower()
							if raw_fn.lower().endswith(ext_dot):
								raw_fn = raw_fn[:-len(ext_dot)].strip()
							if not raw_fn:
								err_msg = "ERROR: Please enter a file name first."
								continue

							lbl = label_field.text.strip() or "NEW DISK"
							did = (id_field.text.strip() or spec["dos_ver"])[:2]
							if spec.get("cpm"):
								img_bytes = CPMFileSystem.build_image(spec["cpm"])
							elif ext == "D64":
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
								ok_sz, blocks_val, sz_err = ImageCreatorEngine.validate_dhd_size(size_field.text, avail_limit, (int(res_field.text or "384") // 128) * 128)
								if not ok_sz:
									err_msg = sz_err
									continue
								res_v = (int(res_field.text or "384") // 128) * 128
								dev_val = CMDPartitionManager.parse_device_number(dev_field.text)
								if dev_val is None:
									err_msg = "ERROR: The device number must be 8 to 29."
									continue
								img_bytes = None

							raw_fn += ext_dot
							if panel.get("is_in_container") and panel.get("vfs_handler"):
								if img_bytes is None:
									img_bytes = ImageCreatorEngine.build_cmd_container_bytes("DHD", lbl, blocks_val, res_v, device=dev_val)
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
										device=dev_val,
										progress_cb=lambda msg: pg_show_copy_progress(1, 1, msg)
									)
									global_tui_state["command_buffer"] = f"SUCCESS: Created '{raw_fn}' ({total_b} bytes on disk)."
								else:
									with open(out_path, "wb") as f_out:
										f_out.write(img_bytes)
									global_tui_state["command_buffer"] = f"SUCCESS: Created '{raw_fn}' ({len(img_bytes)} bytes)."

							if panel.get("is_in_container") and panel.get("vfs_handler"):
								vh = panel["vfs_handler"]
								if hasattr(vh, "list_directory"):
									res_fl = vh.list_directory()
									if isinstance(res_fl, list):
										vh.file_list = res_fl
								panel["file_list"] = getattr(vh, "file_list", [])
								panel["free_sectors_count"] = getattr(vh, "free_sectors_count", panel.get("free_sectors_count", 0))
								panel["disk_label_msg"] = getattr(vh, "disk_label_msg", panel.get("disk_label_msg", ""))
							else:
								FileCopyEngine._refresh_panel_view(panel)
							pygame.event.clear()
							return True
						else:
							field = next((row[2] for row in rows if row[0] == active_field), None)
							if field:
								field.pygame_key(ev)

		def pg_choose_disk_id(choices):
			"""Asks which of a 4-pack's two disk IDs the .D64 gets. Returns the ID bytes, or None if cancelled."""
			sel = 0
			px, py, pw, ph = char_w * 6, char_h * 6, char_w * 68, char_h * 14
			while True:
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(f" {DISK_ID_CHOICE_TITLE}", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 64, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
				for row, txt in enumerate(DISK_ID_CHOICE_TEXT):
					screen.blit(font_obj.render(f" {txt}", True, (255, 255, 255)), (px + char_w * 2, py + char_h * (3 + row)))
				for row, (_, txt) in enumerate(choices):
					ry = py + char_h * (8 + row)
					if row == sel:
						pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
					screen.blit(font_obj.render(f" {txt}"[:64], True, (0, 0, 0) if row == sel else (255, 255, 255)), (px + char_w * 2, ry))
				screen.blit(font_obj.render(" [UP/DN] Select | [ENTER] Copy with this ID | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 2, py + char_h * 12))
				pygame.display.flip()
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return None
					if ev.type == pygame.KEYDOWN:
						if ev.key == pygame.K_ESCAPE:
							return None
						if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							return choices[sel][0]
						if ev.key == pygame.K_UP:
							sel = max(0, sel - 1)
						elif ev.key == pygame.K_DOWN:
							sel = min(len(choices) - 1, sel + 1)
				clock.tick(30)

		def pg_choose_default_partition(handler, title, start_id=None, exclude_id=None):
			"""Lets the user pick the partition the drive starts in. Returns its id, or None if cancelled."""
			choices = CMDPartitionManager.get_default_choices(handler, exclude_id)
			if not choices:
				return None
			ids = [c[0] for c in choices]
			current = getattr(handler, "default_partition_id", None)
			sel = ids.index(start_id) if start_id in ids else ids.index(current) if current in ids else 0
			vis, top = 10, 0
			px, py, pw, ph = char_w * 6, char_h * 6, char_w * 68, char_h * 18
			while True:
				top = max(0, min(top, sel), sel - vis + 1)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(f" {title}"[:64], True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 64, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
				for row, (_, txt) in enumerate(choices[top : top + vis]):
					ry = py + char_h * (4 + row)
					is_cur = (top + row == sel)
					if is_cur:
						pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
					screen.blit(font_obj.render(f" {txt}"[:64], True, (0, 0, 0) if is_cur else (255, 255, 255)), (px + char_w * 2, ry))
				screen.blit(font_obj.render(f" {sel + 1} of {len(choices)}" + ("   (> = current default)" if current in ids else ""), True, (170, 255, 238)), (px + char_w * 2, py + char_h * 14))
				screen.blit(font_obj.render(" [UP/DN] Select | [ENTER] Set as Default | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 2, py + char_h * 16))
				pygame.display.flip()
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return None
					if ev.type == pygame.KEYDOWN:
						if ev.key == pygame.K_ESCAPE:
							return None
						if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							return ids[sel]
						if ev.key == pygame.K_UP:
							sel = max(0, sel - 1)
						elif ev.key == pygame.K_DOWN:
							sel = min(len(ids) - 1, sel + 1)
						elif ev.key == pygame.K_PAGEUP:
							sel = max(0, sel - vis)
						elif ev.key == pygame.K_PAGEDOWN:
							sel = min(len(ids) - 1, sel + vis)
				clock.tick(30)

		def pg_choose_device_number(current):
			"""Asks for the device number a CMD HD starts with. Returns it, or None if cancelled."""
			form, field, message = FieldForm(), TextField(str(current), 2, allowed=str.isdigit), ""
			px, py, pw, ph = char_w * 6, char_h * 8, char_w * 68, char_h * 13
			while True:
				form.start(px, px + pw)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(" SET DEVICE NUMBER", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 64, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
				pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, py + char_h * 4, pw - char_w * 4, char_h))
				form.put_pygame(screen, font_obj, 0, px + char_w * 2, py + char_h * 4, f" Device Number : [ {field.show(2)}] (8-29) ", (0, 0, 0), letter_w, char_h, field, True)
				for row, txt in enumerate(CMDPartitionManager.DEVICE_NOTES):
					screen.blit(font_obj.render(f" {txt}", True, (255, 255, 255)), (px + char_w * 2, py + char_h * (6 + row)))
				screen.blit(font_obj.render(f" {message}", True, (255, 119, 119)), (px + char_w * 2, py + char_h * 9))
				footer = " [ENTER] Save | [ESC] Cancel "
				screen.blit(font_obj.render(footer, True, (170, 255, 255)), (px + char_w * 2, py + char_h * 11))
				form.footer(px + char_w * 2, py + char_h * 11, footer)
				pygame.display.flip()
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return None
					ev, _ = form.read_pygame(ev, letter_w, char_h)
					if ev.type != pygame.KEYDOWN:
						continue
					message = ""
					if ev.key == pygame.K_ESCAPE:
						return None
					if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
						number = CMDPartitionManager.parse_device_number(field.text)
						if number is not None:
							return number
						message = "ERROR: Enter a number from 8 to 29."
					else:
						field.pygame_key(ev)
				clock.tick(30)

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
			form = FieldForm()
			name_field = TextField("", 16, str.upper)
			size_field = TextField(str(max(512, max_nat_cbm)), 8, allowed=str.isdigit)
			err_msg = ""
			px, py, pw, ph = char_w * 7, char_h * 7, char_w * 66, char_h * 16

			while True:
				spec = allowed[t_idx]
				fixed_b = spec["fixed_cbm"]
				is_nat = (spec["short"] == "NAT")
				max_field = 1 if fixed_b is not None else 2
				active_field = min(active_field, max_field)

				form.start(px, px + pw)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(f" CREATE CMD PARTITION ({getattr(handler, 'format_type', '')}) ", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render(f" Free: {tot_free} CBM blks | Max Gap: {max_gap} CBM blks", True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
				screen.blit(font_obj.render("-" * 62, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 3))

				if fixed_b is not None:
					size_disp = f"{fixed_b} CBM blocks (Fixed)"
				elif is_nat:
					size_disp = f"< {size_field.text} > CBM blks (512-{max_nat_cbm}, 256/trk)"
				else:
					size_disp = f"[ {size_field.show(8)}] CBM blocks (2-{max_gap})"

				rows = [
					(0, f" Type : < {spec['label']} > ", None),
					(1, f" Name : [ {name_field.show(16)}] ", name_field),
					(2, f" Size : {size_disp} ", size_field if fixed_b is None and not is_nat else None),
				]

				for idx, (f_id, txt, field) in enumerate(rows):
					ry = py + char_h * (5 + idx)
					if active_field == f_id:
						pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
						form.put_pygame(screen, font_obj, f_id, px + char_w * 2, ry, txt[:62], (0, 0, 0), letter_w, char_h, field, True)
					else:
						form.put_pygame(screen, font_obj, f_id if f_id <= max_field else None, px + char_w * 2, ry, txt[:62], (255, 255, 255), letter_w, char_h, field)

				if err_msg:
					screen.blit(font_obj.render(f" {err_msg[:60]}", True, (255, 119, 119)), (px + char_w * 2, py + char_h * 10))

				screen.blit(font_obj.render(" [UP/DN] Field | [L/R] Adjust | [ENTER] Create | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 2, py + char_h * 13))
				form.footer(px + char_w * 2, py + char_h * 13, " [UP/DN] Field | [L/R] Adjust | [ENTER] Create | [ESC] Cancel ")
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					ev, clicked = form.read_pygame(ev, letter_w, char_h)
					if clicked is not None:
						active_field = clicked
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
								size_field.text = str(max(512, max_nat_cbm))
							elif allowed[t_idx]["fixed_cbm"] is None:
								size_field.text = str(min(256, max_gap))
						elif active_field == 2 and is_nat and ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_SPACE):
							if max_nat_cbm >= 512:
								cur_cbm = max(512, min(max_nat_cbm, (int(size_field.text or str(max_nat_cbm)) // 256) * 256))
								if ev.key == pygame.K_LEFT:
									cur_cbm = max_nat_cbm if cur_cbm <= 512 else (cur_cbm - 256)
								else:
									cur_cbm = 512 if cur_cbm >= max_nat_cbm else (cur_cbm + 256)
								size_field.text = str(cur_cbm)
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							p_name = name_field.text.strip()
							if not p_name:
								err_msg = "ERROR: Please enter a partition name first."
								continue
							if is_nat and max_nat_cbm < 512:
								err_msg = "ERROR: Needs >= 512 CBM blocks (2 tracks) for Native."
								continue
							req_blks = fixed_b if fixed_b is not None else int(size_field.text or "0")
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
						elif rows[active_field][2]:
							rows[active_field][2].pygame_key(ev)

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
			form = FieldForm()
			name_field = TextField("", max_len, str.upper if mode == "DNP" else None, lambda char: char not in '\\/:*?"<>|')
			err_msg = ""
			px, py, pw, ph = char_w * 9, char_h * 9, char_w * 62, char_h * 11

			while True:
				form.start(px, px + pw)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(title_lbl, True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 58, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))

				ry = py + char_h * 4
				pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
				form.put_pygame(screen, font_obj, 0, px + char_w * 2, ry, f" Folder Name : [ {name_field.show(36)}] ", (0, 0, 0), letter_w, char_h, name_field, True)

				if err_msg:
					screen.blit(font_obj.render(f" {err_msg[:56]}", True, (255, 119, 119)), (px + char_w * 2, py + char_h * 6))

				screen.blit(font_obj.render(" [ENTER] Create | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 15, py + char_h * 8))
				form.footer(px + char_w * 15, py + char_h * 8, " [ENTER] Create | [ESC] Cancel ")
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					ev, clicked = form.read_pygame(ev, letter_w, char_h)
					if ev.type == pygame.KEYDOWN:
						err_msg = ""
						if ev.key == pygame.K_ESCAPE:
							global_tui_state["command_buffer"] = "Make Subdir cancelled."
							return False
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							raw_nm = name_field.text.strip()
							if mode == "DNP":
								ok, msg = SubdirCreatorEngine.create_dnp_subdir(panel.get("vfs_handler"), raw_nm)
							else:
								ok, msg = SubdirCreatorEngine.create_host_subdir(panel, raw_nm)
							if not ok:
								err_msg = msg
								continue
							FileCopyEngine.refresh_after_host_change(global_tui_state, target_side)
							if panel.get("vfs_handler"):
								panel["free_sectors_count"] = getattr(panel["vfs_handler"], "free_sectors_count", panel.get("free_sectors_count", 0))
							global_tui_state["command_buffer"] = msg
							return True
						else:
							name_field.pygame_key(ev)

		def pg_show_archive_progress(cur_num, total_num, text):
			px, py, pw, ph = char_w * 13, char_h * 10, char_w * 54, char_h * 5
			pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
			pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
			screen.blit(font_obj.render(f"MAKING ARCHIVE ({cur_num} OF {total_num})", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
			screen.blit(font_obj.render(f"{str(text)[:32]} - please wait...", True, (255, 255, 255)), (px + char_w * 2, py + char_h * 3))
			pygame.display.flip()
			pygame.event.pump()

		def pg_create_archive_wizard(target_side):
			"""The Make Archive pop-up: pick a type, type a name, and the archive is made in this panel from the other one."""
			import textwrap
			panel = global_tui_state[target_side]
			info = ArchiveCreateEngine.get_dialog(global_tui_state, target_side)
			rows, sel = info["rows"], info["first_row"]
			name_field, message = TextField(info["name"], 255, allowed=ArchiveCreateEngine.is_name_char), ""
			form = FieldForm()
			footer = "    [UP/DN] Type | [ENTER] Make archive | [ESC] Cancel"
			px, py, pw, ph = char_w * 6, char_h * 2, char_w * 68, char_h * 21
			white, yellow, cyan, gray, black = (255, 255, 255), (255, 255, 85), (170, 255, 238), (136, 136, 170), (0, 0, 0)

			def put(text, row, color):
				screen.blit(font_obj.render(text, True, color), (px + char_w * 3, py + char_h * row))

			while True:
				form.start(px, px + pw)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, white, (px, py, pw, ph), 2)
				put(f"MAKE ARCHIVE IN {target_side.upper()} PANEL", 1, yellow)
				put(info["source_text"][:62], 2, white)
				put(info["free_text"][:62], 3, white)
				put("-" * 62, 4, cyan)
				for idx, row in enumerate(rows):
					color = white if row["enabled"] else gray
					if idx == sel:
						pygame.draw.rect(screen, white, (px + char_w * 3, py + char_h * (5 + idx), char_w * 62, char_h))
						color = black if row["enabled"] else gray
					form.put_pygame(screen, font_obj, idx, px + char_w * 3, py + char_h * (5 + idx), f" {' ' if row['enabled'] else 'x'} {row['label']}", color, letter_w, char_h)
				put("-" * 62, 13, cyan)
				for idx, line in enumerate(textwrap.wrap(message or rows[sel]["note"], 60)[:3]):
					put(line, 14 + idx, (255, 119, 119) if message else white)
				pygame.draw.rect(screen, white, (px + char_w * 3, py + char_h * 17, char_w * 62, char_h))
				form.put_pygame(screen, font_obj, -1, px + char_w * 3, py + char_h * 17, f" Name : [ {name_field.show(47)}] ", black, letter_w, char_h, name_field, True)
				put(footer, 19, cyan)
				form.footer(px + char_w * 3, py + char_h * 19, footer)
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					ev, clicked = form.read_pygame(ev, letter_w, char_h)
					if clicked is not None and clicked >= 0:
						sel, message = clicked, ""
					if ev.type != pygame.KEYDOWN:
						continue
					message = ""
					if ev.key == pygame.K_ESCAPE:
						global_tui_state["command_buffer"] = "Create Archive cancelled."
						return False
					if ev.key == pygame.K_UP:
						sel = (sel - 1) % len(rows)
					elif ev.key == pygame.K_DOWN:
						sel = (sel + 1) % len(rows)
					elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
						if not rows[sel]["enabled"]:
							message = rows[sel]["note"]
							continue
						done, result = ArchiveCreateEngine.create(
							global_tui_state, target_side, rows[sel]["key"], name_field.text,
							pg_prompt_overwrite, pg_confirm_delete, pg_show_archive_progress,
						)
						if done or not result.startswith("ERROR"):
							global_tui_state["command_buffer"] = result
							return done
						message = result
					else:
						name_field.limit = ArchiveCreateEngine.max_name_length(rows[sel]["key"], panel)
						name_field.pygame_key(ev)
				clock.tick(30)

		def pg_program_file_wizard(v_ctx, export):
			"""Asks for the name of an exported listing or a converted program, and writes the file. Returns (done, message)."""
			import textwrap
			info = ProgramViewEngine.get_dialog(global_tui_state, v_ctx, export)
			targets, at, message = info["targets"], 0, ""
			name_field, form = TextField(info["name"], 255, allowed=ArchiveCreateEngine.is_name_char), FieldForm()
			if not targets:
				return False, "There is no folder or disk image that can be written to in either panel."
			px, py, pw, ph = char_w * 6, char_h * 6, char_w * 68, char_h * 17
			white, yellow, cyan, black = (255, 255, 255), (255, 255, 85), (170, 255, 238), (0, 0, 0)

			def put(text, row, color):
				screen.blit(font_obj.render(text, True, color), (px + char_w * 3, py + char_h * row))

			while True:
				name_field.set_limit(ProgramViewEngine.name_limit(targets[at], export))
				form.start(px, px + pw)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, white, (px, py, pw, ph), 2)
				put(info["title"], 1, yellow)
				put("-" * 62, 2, cyan)
				for idx, line in enumerate([row for note in info["notes"] for row in textwrap.wrap(note, 60)][:3]):
					put(line, 3 + idx, white)
				form.put_pygame(screen, font_obj, 7, px + char_w * 3, py + char_h * 7, f"Goes to  {ProgramViewEngine.target_text(targets[at])}"[:62], white, letter_w, char_h)
				pygame.draw.rect(screen, white, (px + char_w * 3, py + char_h * 9, char_w * 62, char_h))
				form.put_pygame(screen, font_obj, 9, px + char_w * 3, py + char_h * 9, f" Name : [ {name_field.show(47)}] ", black, letter_w, char_h, name_field, True)
				saved_as = ProgramViewEngine.final_name(name_field.text, targets[at], export) if name_field.text.strip() else ""
				for idx, line in enumerate(textwrap.wrap(message or f"Will be saved as: {saved_as}", 60)[:3]):
					put(line, 11 + idx, (255, 119, 119) if message else white)
				footer = "[ENTER] Save |" + (" [TAB] Other place |" if len(targets) > 1 else "") + " [ESC] Cancel"
				put(footer.center(62), 15, cyan)
				form.footer(px + char_w * 3, py + char_h * 15, footer.center(62))
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False, ""
					ev, clicked = form.read_pygame(ev, letter_w, char_h)
					if clicked == 7:
						ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, unicode="", mod=0)
					if ev.type != pygame.KEYDOWN:
						continue
					message = ""
					if ev.key == pygame.K_ESCAPE:
						return False, "Export cancelled." if export else "Convert cancelled."
					if ev.key == pygame.K_TAB:
						at = (at + 1) % len(targets)
						name_field.set_limit(ProgramViewEngine.name_limit(targets[at], export))
					elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
						done, message = ProgramViewEngine.save(global_tui_state, v_ctx, export, name_field.text, targets[at], pg_prompt_overwrite)
						if done:
							return True, message
					else:
						name_field.pygame_key(ev)
				clock.tick(30)

		def pg_browse_vice(path):
			"""Lets the user go to the folder with x64sc. Returns that folder, or "" if cancelled."""
			browser, message = ViceBrowser(ViceEngine.browse_start(path)), ""
			px, py, pw, ph = char_w * 6, char_h * 4, char_w * 68, char_h * 22
			height, chars = 14, 62 * char_w // letter_w
			white, yellow, cyan, black = (255, 255, 255), (255, 255, 85), (170, 255, 238), (0, 0, 0)
			footer = "[UP/DN] Move | [ENTER] Open or pick | [ESC] Cancel"

			def put(text, row, color):
				screen.blit(font_obj.render(text[:chars], True, color), (px + char_w * 3, py + char_h * row))

			while True:
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, white, (px, py, pw, ph), 2)
				put("GO TO THE FOLDER WITH X64SC", 1, yellow)
				put(browser.title(chars), 2, white)
				put("-" * chars, 3, cyan)
				top, shown = browser.visible(height)
				for idx, (label, kind, _) in enumerate(shown):
					if top + idx == browser.at:
						pygame.draw.rect(screen, white, (px + char_w * 3, py + char_h * (4 + idx), char_w * 62, char_h))
					put(f" {label}", 4 + idx, black if top + idx == browser.at else yellow if kind == "USE" else white)
				put(message, 18, (255, 119, 119))
				put(footer, 20, cyan)
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return ""
					if ev.type == pygame.MOUSEWHEEL:
						browser.move(-3 * ev.y)
						break
					key = ev.key if ev.type == pygame.KEYDOWN else None
					if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and px <= ev.pos[0] < px + pw:
						row_ev = (ev.pos[1] - py) // char_h
						if row_ev == 20:
							label = EditorMouse.label_key(footer, (ev.pos[0] - px - 3 * char_w) // letter_w)
							key = {"ESC": pygame.K_ESCAPE, "ENTER": pygame.K_RETURN}.get(label)
						elif 0 <= row_ev - 4 < len(shown):
							browser.at, key = top + row_ev - 4, pygame.K_RETURN
					if key is None:
						continue
					message = ""
					if key == pygame.K_ESCAPE:
						return ""
					if key in (pygame.K_UP, pygame.K_DOWN):
						browser.move(-1 if key == pygame.K_UP else 1)
					elif key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
						browser.move(-height if key == pygame.K_PAGEUP else height)
					elif key in (pygame.K_HOME, pygame.K_END):
						browser.move(-len(browser.entries) if key == pygame.K_HOME else len(browser.entries))
					elif key == pygame.K_BACKSPACE:
						message = browser.up()
					elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
						picked, message = browser.choose()
						if picked and not message:
							return picked
					break # Draw the list again before the next event, as a click goes by what is on the screen
				clock.tick(30)

		def pg_recovery_dialog(side):
			"""Repairs the highlighted .d2m, .d4m or .dhd image."""
			dialog, form = RecoveryDialog(global_tui_state, side), FieldForm()
			px, py, pw, ph = char_w * 6, char_h * 4, char_w * 68, char_h * 22
			chars = 62 * char_w // letter_w
			white, yellow, cyan, red, black = (255, 255, 255), (255, 255, 85), (170, 255, 238), (255, 119, 119), (0, 0, 0)
			looks = {"text": white, "item": white, "head": yellow, "good": (170, 255, 102), "bad": red}
			names = {
				pygame.K_ESCAPE: "ESC", pygame.K_RETURN: "ENTER", pygame.K_KP_ENTER: "ENTER", pygame.K_UP: "UP", pygame.K_DOWN: "DOWN",
				pygame.K_PAGEUP: "PGUP", pygame.K_PAGEDOWN: "PGDN", pygame.K_HOME: "HOME", pygame.K_END: "END",
			}

			def put(text, row, color):
				screen.blit(font_obj.render(text[:chars], True, color), (px + char_w * 3, py + char_h * row))

			while not dialog.closed:
				dialog.tick()
				form.start(px, px + pw)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, white, (px, py, pw, ph), 2)
				put(dialog.title or "RECOVER CMD IMAGE", 1, yellow)
				put(dialog.subtitle(), 2, white)
				put("-" * chars, 3, cyan)
				busy = dialog.busy()
				if busy:
					for idx, text in enumerate(busy):
						put(text, 6 + idx, yellow)
					footer = "[ESC] Cancel" if dialog.plan is None else ""
				else:
					for idx, (text, kind, chosen) in enumerate(dialog.visible()):
						if chosen:
							pygame.draw.rect(screen, white, (px + char_w * 3, py + char_h * (4 + idx), char_w * 62, char_h))
						put(f" {text}", 4 + idx, black if chosen else looks[kind])
					if dialog.field:
						pygame.draw.rect(screen, white, (px + char_w * 3, py + char_h * 12, char_w * 62, char_h))
						form.put_pygame(screen, font_obj, -1, px + char_w * 3, py + char_h * 12, f" Name : [ {dialog.field.show(47)}] ", black, letter_w, char_h, dialog.field, True)
					put(dialog.message, 18, red)
					footer = dialog.footer
				put(footer, 20, cyan)
				form.footer(px + char_w * 3, py + char_h * 20, footer)
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT and (not busy or dialog.plan is None): # A file that is being written gets finished first
						dialog._close()
						break
					if ev.type == pygame.MOUSEWHEEL:
						dialog.move(-3 * ev.y)
						break
					if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
						_, label = form.click(*ev.pos, letter_w, char_h)
						if label:
							dialog.press(label)
						elif not dialog.field and px <= ev.pos[0] < px + pw:
							dialog.click((ev.pos[1] - py) // char_h - 4)
						break # Draw the list again before the next event, as a click goes by what is on the screen
					if ev.type != pygame.KEYDOWN:
						continue
					if dialog.field and not busy and names.get(ev.key) not in ("ESC", "ENTER"):
						dialog.message = ""
						dialog.field.pygame_key(ev)
						continue
					key = names.get(ev.key) or (ev.unicode or "").upper()
					if key:
						dialog.press(key)
						break
				clock.tick(30)

		def pg_vice_disk_dialog(disk):
			"""Asks how to start VICE with a disk image, and does it. Returns a message."""
			import textwrap
			rows, sel = ViceEngine.START_CHOICES, 0
			px, py, pw, ph = char_w * 6, char_h * 7, char_w * 68, char_h * 15
			white, yellow, cyan, black = (255, 255, 255), (255, 255, 85), (170, 255, 238), (0, 0, 0)
			footer = "[UP/DN] Choose | [ENTER] Start VICE | [ESC] Cancel"

			def put(text, row, color):
				screen.blit(font_obj.render(text, True, color), (px + char_w * 3, py + char_h * row))

			while True:
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, white, (px, py, pw, ph), 2)
				put(f"OPEN IN VICE: {disk['name'][:46]}", 1, yellow)
				put("-" * 62, 2, cyan)
				for idx, row in enumerate(rows):
					if idx == sel:
						pygame.draw.rect(screen, white, (px + char_w * 3, py + char_h * (4 + idx), char_w * 62, char_h))
					put(f" {idx + 1}. {row[0]}", 4 + idx, black if idx == sel else white)
				for idx, line in enumerate(textwrap.wrap(ViceEngine.disk_notes(global_tui_state, disk), 60)[:3]):
					put(line, 9 + idx, white)
				put(footer, 13, cyan)
				pygame.display.flip()

				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return "VICE was not started."
					key = ev.key if ev.type == pygame.KEYDOWN else None
					if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and px <= ev.pos[0] < px + pw:
						row_ev = (ev.pos[1] - py) // char_h
						if row_ev == 13:
							label = EditorMouse.label_key(footer, (ev.pos[0] - px - 3 * char_w) // letter_w)
							key = {"ESC": pygame.K_ESCAPE, "ENTER": pygame.K_RETURN}.get(label)
						elif 0 <= row_ev - 4 < len(rows):
							key = pygame.K_1 + row_ev - 4
					if key is None:
						continue
					if key == pygame.K_ESCAPE:
						return "VICE was not started."
					if key in (pygame.K_UP, pygame.K_DOWN):
						sel = (sel + (1 if key == pygame.K_DOWN else -1)) % len(rows)
					elif pygame.K_1 <= key < pygame.K_1 + len(rows):
						return ViceEngine.open_disk(global_tui_state, disk, *rows[key - pygame.K_1][1:])
					elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
						return ViceEngine.open_disk(global_tui_state, disk, *rows[sel][1:])
				clock.tick(30)

		def pg_run_in_vice(side):
			"""Runs the highlighted program, or asks how to start the highlighted disk image."""
			disk = ViceEngine.highlighted_disk(global_tui_state[side])
			global_tui_state["command_buffer"] = pg_vice_disk_dialog(disk) if disk else ViceEngine.run_file(global_tui_state, side)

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
					f" File Name     : {info['name'][:44]}",
					f" Size (Bytes)  : {info['byte_size']:,} bytes",
					f" Size (Blocks) : {info['cbm_blocks']} CBM blocks",
					f" Assumed Load  : {info['load_str']}",
					f" Memory Range  : {info['range_str']}",
					f" File Type     : {info['type_str']}",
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
					screen.blit(font_obj.render(f" Select New Type : < {type_opts[type_idx]['label']} >  [ENTER=Apply] ", True, (0, 0, 0)), (px + char_w * 2, ry))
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
					if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
						mx_i, my_i = ev.pos
						ci_x, ci_y = mx_i // char_w, my_i // char_h
						if ci_y == 14:
							bx = 8
							for idx_b, act_b in enumerate(actions):
								lbl_b = "[ Change File Type ]" if act_b == "CHANGE_TYPE" else ("[ Display File Chain ]" if act_b == "SHOW_CHAIN" else "[ Close ]")
								bw_c = len(lbl_b)
								if bx <= ci_x < bx + bw_c:
									act_idx = idx_b
									selecting_type = False
									chosen_b = actions[act_idx]
									if chosen_b == "CHANGE_TYPE":
										selecting_type = True
									elif chosen_b == "SHOW_CHAIN":
										chain_list, loop_ts = FileInfoEngine.trace_file_chain(info)
										chain_scroll = 0
										show_chain = True
									else:
										return True
									break
								bx += bw_c + 2
						elif selecting_type and ci_y == 16 and 8 <= ci_x < 72:
							new_b = type_opts[type_idx]["byte"]
							ok, msg = FileInfoEngine.change_cbm_file_type(panel, info, new_b)
							selecting_type = False
							status_banner = msg
							if ok:
								info = FileInfoEngine.inspect_selected_item(panel) or info
						elif ci_y == 23 or not (6 <= ci_x < 74 and 4 <= ci_y < 25):
							return True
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

		def pg_help_modal():
			lines = [
				" [TAB]          Switch Active Left / Right Panel",
				" [ENTER]        Open Folder / Mount Image / Run Action",
				" [ESC] / [..]   Step Back / Unmount Container",
				" [F1]           Show This Quick Reference Help",
				" [F2] / [F9]    Open Left / Right Context Pull-Down Menu",
				" [F3]           View File (ASCII / PETSCII / Hex / BASIC / M/L)",
				" [F4]           Open Sector Editor (Mounted Disk / Partition)",
				" [F5]           Copy File(s) Across Panels",
				" [F7]           Make Subdir (Host/DNP) or 1581 Partition (D81)",
				" [F8] / [DEL]   Delete File / Subdir / 1581 Partition",
				" [CTRL+G]       File Info Inspector / Change Type / Trace Chain",
				" [F10]          Exit Application",
			]
			px, py, pw, ph = char_w * 5, char_h * 5, char_w * 70, char_h * 20
			pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
			pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
			screen.blit(font_obj.render(" C64 FILE EXPLORER - KEYBOARD & MOUSE REFERENCE", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
			screen.blit(font_obj.render("-" * 66, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
			for idx_h, l_h in enumerate(lines):
				screen.blit(font_obj.render(l_h[:66], True, (255, 255, 255)), (px + char_w * 2, py + char_h * (4 + idx_h)))
			screen.blit(font_obj.render(" Press [ESC], [ENTER], or Click to Close ", True, (170, 255, 255)), (px + char_w * 14, py + char_h * 17))
			pygame.display.flip()
			while True:
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					if ev.type == pygame.MOUSEBUTTONDOWN or (ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE, pygame.K_F1)):
						pygame.event.clear()
						return True

		def pg_d81_partition_wizard(target_side):
			panel = global_tui_state[target_side]
			h_inst = panel.get("vfs_handler")
			if not panel.get("is_in_container") or not h_inst or getattr(h_inst, "format_type", "") != "D81":
				global_tui_state["command_buffer"] = "ALERT: Mount a 1581 (.d81) image first."
				return False
			if getattr(h_inst, "read_only", False) or panel.get("read_only_container", False):
				global_tui_state["command_buffer"] = "ERROR: Target 1581 image is read-only."
				return False

			elig = h_inst.get_partition_creation_track_matrix()
			cur_t = next((t for t in range(1, 81) if elig.get(t) == "."), 1)
			start_t = None
			err_m = ""
			px, py, pw, ph = char_w * 5, char_h * 5, char_w * 70, char_h * 20

			while start_t is None:
				win_s = max(1, min(69, cur_t - 6))
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(" COMMODORE 1581 VIRTUAL PARTITION ARCHITECT", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 66, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
				screen.blit(font_obj.render(" STEP 1: Select Starting Track ([L/R] Move, [ENTER] Lock)", True, (255, 255, 255)), (px + char_w * 2, py + char_h * 4))
				screen.blit(font_obj.render("Track:", True, (255, 255, 85)), (px + char_w * 2, py + char_h * 7))
				screen.blit(font_obj.render("State:", True, (255, 255, 255)), (px + char_w * 2, py + char_h * 8))
				for c_i, t in enumerate(range(win_s, win_s + 12)):
					cx = px + char_w * (9 + c_i * 4)
					st = elig.get(t, "X")
					screen.blit(font_obj.render(f" T{t:02d}", True, (255, 255, 255)), (cx, py + char_h * 7))
					screen.blit(font_obj.render(f"\x20\x20{st}\x20", True, (170, 255, 170) if st == "." else (255, 119, 119)), (cx, py + char_h * 8))
					if t == cur_t:
						screen.blit(font_obj.render("^", True, (255, 255, 85)), (cx + char_w * 2, py + char_h * 9))
				screen.blit(font_obj.render(f" Active Focus: Track {cur_t:02d} | Eligible: {'YES' if elig.get(cur_t) == '.' else 'NO'}", True, (170, 255, 238)), (px + char_w * 2, py + char_h * 12))
				if err_m:
					screen.blit(font_obj.render(err_m[:66], True, (255, 119, 119)), (px + char_w * 2, py + char_h * 14))
				screen.blit(font_obj.render(" [LEFT/RIGHT] Move | [ENTER] Confirm | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 8, py + char_h * 17))
				pygame.display.flip()
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					if ev.type == pygame.KEYDOWN:
						err_m = ""
						if ev.key == pygame.K_ESCAPE:
							global_tui_state["command_buffer"] = "Create 1581 Partition cancelled."
							pygame.event.clear()
							return False
						elif ev.key == pygame.K_LEFT and cur_t > 1:
							cur_t -= 1
						elif ev.key == pygame.K_RIGHT and cur_t < 80:
							cur_t += 1
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							if elig.get(cur_t) == ".":
								start_t = cur_t
							else:
								err_m = "ERROR: Track locked or lacks 3-track look-ahead."
			min_end = start_t + 2
			end_cur = min_end
			end_elig = {t: "X" for t in range(1, 81)}
			act_ctx = getattr(h_inst, "current_dir_track", 40)
			ceil_max = 80 if act_ctx == 40 else getattr(h_inst, "current_partition_end_track", 80)
			for t in range(min_end, ceil_max + 1):
				if t == 40:
					break
				b_sec = 1 if t <= 40 else 2
				l_t = t if t <= 40 else (t - 40)
				b_data = h_inst.read_virtual_sector(act_ctx, b_sec)
				if not b_data or len(b_data) < 256:
					break
				if int(b_data[16 + ((l_t - 1) * 6)]) < 40:
					break
				end_elig[t] = "."

			end_t = None
			while end_t is None:
				win_e = max(1, min(69, end_cur - 6))
				span_trks = (end_cur - start_t) + 1
				calc_blks = (span_trks - 1) * 40
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(" COMMODORE 1581 VIRTUAL PARTITION ARCHITECT", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 66, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
				screen.blit(font_obj.render(f" STEP 2: Select Ending Track Ceiling (Start: Track {start_t:02d})", True, (255, 255, 255)), (px + char_w * 2, py + char_h * 4))
				screen.blit(font_obj.render("Track:", True, (255, 255, 85)), (px + char_w * 2, py + char_h * 7))
				screen.blit(font_obj.render("State:", True, (255, 255, 255)), (px + char_w * 2, py + char_h * 8))
				for c_i, t in enumerate(range(win_e, win_e + 12)):
					cx = px + char_w * (9 + c_i * 4)
					st = end_elig.get(t, "X")
					screen.blit(font_obj.render(f" T{t:02d}", True, (255, 255, 255)), (cx, py + char_h * 7))
					screen.blit(font_obj.render(f"\x20\x20{st}\x20", True, (170, 255, 170) if st == "." else (255, 119, 119)), (cx, py + char_h * 8))
					if t == end_cur:
						screen.blit(font_obj.render("^", True, (255, 255, 85)), (cx + char_w * 2, py + char_h * 9))
				screen.blit(font_obj.render(f" Span: Tracks {start_t:02d}-{end_cur:02d} ({span_trks} tracks) | {calc_blks} Blocks Free", True, (170, 255, 238)), (px + char_w * 2, py + char_h * 12))
				screen.blit(font_obj.render(" [LEFT/RIGHT] Move | [ENTER] Confirm | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 8, py + char_h * 17))
				pygame.display.flip()
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					if ev.type == pygame.KEYDOWN:
						if ev.key == pygame.K_ESCAPE:
							global_tui_state["command_buffer"] = "Create 1581 Partition cancelled."
							pygame.event.clear()
							return False
						elif ev.key == pygame.K_LEFT and end_cur > min_end:
							end_cur -= 1
						elif ev.key == pygame.K_RIGHT and end_elig.get(end_cur + 1) == ".":
							end_cur += 1
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and end_elig.get(end_cur) == ".":
							end_t = end_cur

			form = FieldForm()
			fields = (
				TextField("PARTITION", 16, str.upper, lambda char: char not in '\\/:*?"<>|'),
				TextField("PART TITLE", 16, str.upper), TextField("82", 2, str.upper),
			)
			fld = 0
			while True:
				form.start(px, px + pw)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(" STEP 3: 1581 PARTITION METADATA", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 66, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
				m_rows = [
					(0, f" Partition Filename : [ {fields[0].show(16)}] "),
					(1, f" Volume Disk Label  : [ {fields[1].show(16)}] "),
					(2, f" 2-Char Disk ID     : [ {fields[2].show(2)}] "),
				]
				for idx_m, (fid, ftxt) in enumerate(m_rows):
					ry_m = py + char_h * (5 + idx_m * 2)
					if fld == fid:
						pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry_m, pw - char_w * 4, char_h))
						form.put_pygame(screen, font_obj, fid, px + char_w * 2, ry_m, ftxt, (0, 0, 0), letter_w, char_h, fields[fid], True)
					else:
						form.put_pygame(screen, font_obj, fid, px + char_w * 2, ry_m, ftxt, (255, 255, 255), letter_w, char_h, fields[fid])
				screen.blit(font_obj.render(" [UP/DN] Field | [ENTER] Create | [ESC] Cancel ", True, (170, 255, 255)), (px + char_w * 10, py + char_h * 17))
				form.footer(px + char_w * 10, py + char_h * 17, " [UP/DN] Field | [ENTER] Create | [ESC] Cancel ")
				pygame.display.flip()
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					ev, clicked = form.read_pygame(ev, letter_w, char_h)
					if clicked is not None:
						fld = clicked
					if ev.type == pygame.KEYDOWN:
						if ev.key == pygame.K_ESCAPE:
							global_tui_state["command_buffer"] = "Create 1581 Partition cancelled."
							pygame.event.clear()
							return False
						elif ev.key == pygame.K_UP:
							fld = (fld - 1) % 3
						elif ev.key == pygame.K_DOWN:
							fld = (fld + 1) % 3
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							p_fn = fields[0].text.strip() or "PARTITION"
							p_lb = fields[1].text.strip() or "PART TITLE"
							p_id = (fields[2].text.strip() or "82")[:2]
							ok = h_inst.create_1581_partition_sectors(start_t, end_t, p_fn, p_lb, p_id)
							res_fl = h_inst.list_directory()
							if isinstance(res_fl, list):
								h_inst.file_list = res_fl
							panel["file_list"] = getattr(h_inst, "file_list", [])
							panel["free_sectors_count"] = getattr(h_inst, "free_sectors_count", 0)
							global_tui_state["command_buffer"] = f"SUCCESS: Created 1581 partition '{p_fn}' (T{start_t:02d}-T{end_t:02d})." if ok else "ERROR: Failed to create 1581 partition."
							pygame.event.clear()
							return ok
						else:
							fields[fld].pygame_key(ev)

		def pg_rename_item_wizard(target_side):
			panel = global_tui_state[target_side]
			files = panel.get("file_list", [])
			h_idx = panel.get("highlight_index", 0)
			if not files or h_idx >= len(files):
				global_tui_state["command_buffer"] = "ALERT: Nothing selected to rename."
				return False
			old_nm = files[h_idx].get("name", "")
			if old_nm == ".." or files[h_idx].get("type_display") == "SYSTEM":
				global_tui_state["command_buffer"] = "ALERT: Cannot rename system or parent '..' entry."
				return False

			is_vfs = bool(panel.get("is_in_container") and panel.get("vfs_handler")) and not getattr(panel["vfs_handler"], "has_pc_names", False)
			max_len = 16 if is_vfs else 48
			raw_nm = RenameEngine.stored_name(panel) if is_vfs else None
			form = FieldForm()
			name_field = TextField(
				(old_nm if not is_vfs else PetsciiName.from_bytes(raw_nm) if raw_nm else old_nm.replace("_", " ").lower())[:max_len], max_len, str.lower if is_vfs else None,
				lambda char: char not in '\\/:*?"<>|',
			)
			err_msg = ""
			px, py, pw, ph = char_w * 9, char_h * 9, char_w * 62, char_h * 11
			while True:
				form.start(px, px + pw)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(f" RENAME: '{old_nm[:36]}'", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 58, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
				ry = py + char_h * 4
				pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
				form.put_pygame(screen, font_obj, 0, px + char_w * 2, ry, f" New Name : [ {name_field.show(36)}] ", (0, 0, 0), letter_w, char_h, name_field, True)
				if err_msg:
					screen.blit(font_obj.render(f" {err_msg[:56]}", True, (255, 119, 119)), (px + char_w * 2, py + char_h * 7))
				if is_vfs:
					PetsciiPicker.draw_preview_pygame(screen, font_obj, px + char_w * 2, py + char_h * 5 + 4, name_field, letter_w)
				footer = " [ENTER] Rename | [F2] PETSCII | [ESC] Cancel " if is_vfs else " [ENTER] Rename | [ESC] Cancel "
				foot_x = px + (pw - len(footer) * letter_w) // 2
				screen.blit(font_obj.render(footer, True, (170, 255, 255)), (foot_x, py + char_h * 9))
				form.footer(foot_x, py + char_h * 9, footer)
				pygame.display.flip()
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					ev, clicked = form.read_pygame(ev, letter_w, char_h)
					if ev.type == pygame.KEYDOWN:
						err_msg = ""
						if ev.key == pygame.K_ESCAPE:
							global_tui_state["command_buffer"] = "Rename cancelled."
							pygame.event.clear()
							return False
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							ok, msg = RenameEngine.rename_selected_item(panel, name_field.text)
							if not ok:
								err_msg = msg
								continue
							global_tui_state["command_buffer"] = msg
							pygame.event.clear()
							return True
						elif ev.key == pygame.K_F2:
							if is_vfs:
								PetsciiPicker(name_field, "New Name").run_pygame(screen, font_obj, char_w, char_h, letter_w)
						else:
							name_field.pygame_key(ev)

		def pg_rename_disk_wizard(target_side, do_format=False):
			panel = global_tui_state[target_side]
			if not RenameEngine.can_rename_disk_header(panel):
				global_tui_state["command_buffer"] = "ERROR: Active disk/partition header cannot be modified."
				return False
			h = panel["vfs_handler"]
			fmt = getattr(h, "format_type", "D64")
			cur_lbl, cur_id = RenameEngine.stored_header(h)
			form = FieldForm()
			fields = (TextField(cur_lbl[:16], 16, str.lower), TextField(cur_id[:2], 2, str.upper))
			fld = 0
			px, py, pw, ph = char_w * 9, char_h * 8, char_w * 62, char_h * 13
			while True:
				form.start(px, px + pw)
				pygame.draw.rect(screen, (0, 0, 170), (px, py, pw, ph))
				pygame.draw.rect(screen, (255, 255, 255), (px, py, pw, ph), 2)
				screen.blit(font_obj.render(f" FORMAT {fmt} DISK" if do_format else f" RENAME {fmt} DISK HEADER & ID", True, (255, 255, 85)), (px + char_w * 2, py + char_h))
				screen.blit(font_obj.render("-" * 58, True, (170, 255, 238)), (px + char_w * 2, py + char_h * 2))
				rows = [
					(0, f" Disk Label (16 max): [ {fields[0].show(16)}] "),
					(1, f" Disk ID    (2 max) : [ {fields[1].show(2)}] "),
				]
				for fid, ftxt in rows:
					ry = py + char_h * (4 + fid * 2)
					if fld == fid:
						pygame.draw.rect(screen, (255, 255, 255), (px + char_w * 2, ry, pw - char_w * 4, char_h))
						form.put_pygame(screen, font_obj, fid, px + char_w * 2, ry, ftxt, (0, 0, 0), letter_w, char_h, fields[fid], True)
					else:
						form.put_pygame(screen, font_obj, fid, px + char_w * 2, ry, ftxt, (255, 255, 255), letter_w, char_h, fields[fid])
				PetsciiPicker.draw_preview_pygame(screen, font_obj, px + char_w * 2, py + char_h * 8, fields[fld], letter_w)
				footer = f" [UP/DN] Field | [ENTER] {'Format' if do_format else 'Save'} | [F2] PETSCII | [ESC] Cancel "
				foot_x = px + (pw - len(footer) * letter_w) // 2
				screen.blit(font_obj.render(footer, True, (170, 255, 255)), (foot_x, py + char_h * 11))
				form.footer(foot_x, py + char_h * 11, footer)
				pygame.display.flip()
				for ev in pygame.event.get():
					if ev.type == pygame.QUIT:
						return False
					ev, clicked = form.read_pygame(ev, letter_w, char_h)
					if clicked is not None:
						fld = clicked
					if ev.type == pygame.KEYDOWN:
						if ev.key == pygame.K_ESCAPE:
							global_tui_state["command_buffer"] = "Format Disk cancelled." if do_format else "Disk header rename cancelled."
							pygame.event.clear()
							return False
						elif ev.key in (pygame.K_UP, pygame.K_DOWN, pygame.K_TAB):
							fld = 1 - fld
						elif ev.key == pygame.K_F2:
							PetsciiPicker(fields[fld], ("Disk Label", "Disk ID")[fld]).run_pygame(screen, font_obj, char_w, char_h, letter_w)
						elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
							if do_format and not pg_confirm_delete("Warning: formatting erases everything on this disk image. This cannot be undone. Format it?"):
								msg = "Format Disk cancelled."
							elif do_format:
								_, msg = ImageCreatorEngine.format_disk(panel, fields[0].text, fields[1].text)
							else:
								_, msg = RenameEngine.rename_disk_header(panel, fields[0].text, fields[1].text)
							global_tui_state["command_buffer"] = msg
							pygame.event.clear()
							return True
						else:
							fields[fld].pygame_key(ev)

		last_updir_click = {"side": None, "ts": 0}
		running_mirror = True
		while running_mirror:
			clock.tick(30)
			PanelSync.run(global_tui_state)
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

			if global_tui_state.get("menu_mode") not in ["PYGAME_EDITOR", "PYGAME_VIEWER", "PYGAME_BAM", "PYGAME_GCR"]:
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
				screen.blit(font_obj.render(f" {'Name':<18} │ Type │ {'Size':>7}", True, PygameVisualEngine.C64_PALETTE.get(1)), (left_x, char_h * 6))
				screen.blit(font_obj.render("────────────────────┼──────┼─────────", True, PygameVisualEngine.C64_PALETTE.get(1)), (left_x, char_h * 7))

				has_hdr_l = bool(left_state.get("is_in_container") and left_state.get("disk_label_msg"))
				start_row_l = 9 if has_hdr_l else 8
				vis_rows_l = 15 if has_hdr_l else 16
				if has_hdr_l:
					hdr_col_l = PygameVisualEngine.C64_PALETTE.get(7) if left_active else PygameVisualEngine.C64_PALETTE.get(1)
					hdr_txt_l = f"{left_state.get('disk_label_msg', ''):<33}{getattr(left_state.get('vfs_handler'), 'size_heading', 'Blks')}"[:37]
					screen.blit(font_obj.render(hdr_txt_l, True, hdr_col_l), (left_x, 8 * char_h))

				file_items_l = left_state["file_list"]
				top_visible_l = left_state.get("top_visible_row", 0)
				highlight_idx_l = left_state.get("highlight_index", 0)
				for r_idx in range(vis_rows_l):
					f_idx = top_visible_l + r_idx
					if f_idx >= len(file_items_l):
						break
					item = file_items_l[f_idx]
					px_y = (start_row_l + r_idx) * char_h
					row_str = PygameVisualEngine.format_file_row(item)
					is_sel_l = bool(item.get("selected"))
					if left_active and f_idx == highlight_idx_l:
						pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (left_x, px_y, panel_width_chars * char_w, char_h))
						txt_c_l = PygameVisualEngine.C64_PALETTE.get(6) if is_sel_l else PygameVisualEngine.C64_PALETTE.get(0)
						screen.blit(font_obj.render(row_str, True, txt_c_l), (left_x, px_y))
					elif is_sel_l:
						screen.blit(font_obj.render(row_str, True, PygameVisualEngine.C64_PALETTE.get(7)), (left_x, px_y))
					else:
						screen.blit(font_obj.render(row_str, True, PygameVisualEngine.C64_PALETTE.get(1)), (left_x, px_y))
				sel_cnt_l = sum(1 for f in file_items_l if f.get("selected") and f.get("name") not in ("..", "SYSTEM"))
				sel_tag_l = f"[{sel_cnt_l} SEL] " if sel_cnt_l > 0 else ""
				if left_state.get("is_in_container"):
					free_lbl_l = f"{sel_tag_l}{CPMFileSystem.free_text(left_state)}"
				else:
					free_lbl_l = f"{sel_tag_l}{left_state.get('free_space_msg', 'SCANNING HOST...')}"
				def_lbl_l = CMDPartitionManager.get_default_label(left_state.get("vfs_handler"), 34 - len(free_lbl_l)) if left_state.get("is_in_container") else ""
				if def_lbl_l and len(free_lbl_l) + len(def_lbl_l) + 1 <= 35:
					free_lbl_l = f"{free_lbl_l}{def_lbl_l:>{35 - len(free_lbl_l)}}"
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
				screen.blit(font_obj.render(f" {'Name':<18} │ Type │ {'Size':>7}", True, PygameVisualEngine.C64_PALETTE.get(1)), (right_x, char_h * 6))
				screen.blit(font_obj.render("────────────────────┼──────┼─────────", True, PygameVisualEngine.C64_PALETTE.get(1)), (right_x, char_h * 7))

				has_hdr_r = bool(right_state.get("is_in_container") and right_state.get("disk_label_msg"))
				start_row_r = 9 if has_hdr_r else 8
				vis_rows_r = 15 if has_hdr_r else 16
				if has_hdr_r:
					hdr_col_r = PygameVisualEngine.C64_PALETTE.get(7) if right_active else PygameVisualEngine.C64_PALETTE.get(1)
					hdr_txt_r = f"{right_state.get('disk_label_msg', ''):<33}{getattr(right_state.get('vfs_handler'), 'size_heading', 'Blks')}"[:37]
					screen.blit(font_obj.render(hdr_txt_r, True, hdr_col_r), (right_x, 8 * char_h))

				file_items_r = right_state["file_list"]
				top_visible_r = right_state.get("top_visible_row", 0)
				highlight_idx_r = right_state.get("highlight_index", 0)
				for r_idx in range(vis_rows_r):
					f_idx = top_visible_r + r_idx
					if f_idx >= len(file_items_r):
						break
					item = file_items_r[f_idx]
					px_y = (start_row_r + r_idx) * char_h
					row_str = PygameVisualEngine.format_file_row(item)
					is_sel_r = bool(item.get("selected"))
					if right_active and f_idx == highlight_idx_r:
						pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (right_x, px_y, panel_width_chars * char_w, char_h))
						txt_c_r = PygameVisualEngine.C64_PALETTE.get(6) if is_sel_r else PygameVisualEngine.C64_PALETTE.get(0)
						screen.blit(font_obj.render(row_str, True, txt_c_r), (right_x, px_y))
					elif is_sel_r:
						screen.blit(font_obj.render(row_str, True, PygameVisualEngine.C64_PALETTE.get(7)), (right_x, px_y))
					else:
						screen.blit(font_obj.render(row_str, True, PygameVisualEngine.C64_PALETTE.get(1)), (right_x, px_y))
				sel_cnt_r = sum(1 for f in file_items_r if f.get("selected") and f.get("name") not in ("..", "SYSTEM"))
				sel_tag_r = f"[{sel_cnt_r} SEL] " if sel_cnt_r > 0 else ""
				if right_state.get("is_in_container"):
					free_lbl_r = f"{sel_tag_r}{CPMFileSystem.free_text(right_state)}"
				else:
					free_lbl_r = f"{sel_tag_r}{right_state.get('free_space_msg', 'SCANNING HOST...')}"
				def_lbl_r = CMDPartitionManager.get_default_label(right_state.get("vfs_handler"), 34 - len(free_lbl_r)) if right_state.get("is_in_container") else ""
				if def_lbl_r and len(free_lbl_r) + len(def_lbl_r) + 1 <= 35:
					free_lbl_r = f"{free_lbl_r}{def_lbl_r:>{35 - len(free_lbl_r)}}"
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
					
					items = TUIDropDownMenu.build_menu_items(m_idx, global_tui_state)
					if not items:
						items = [" Close Sub-Menu "]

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
					cfg_live = ConfigurationManager.load_application_settings()
					if "pygame_settings_row" not in global_tui_state:
						global_tui_state["pygame_settings_row"] = 0
					if "override_cmd_hd_max_size" not in global_tui_state:
						global_tui_state["override_cmd_hd_max_size"] = cfg_live.get("override_cmd_hd_max_size", False)
					if "custom_cmd_hd_size_str" not in global_tui_state:
						global_tui_state["custom_cmd_hd_size_str"] = str(cfg_live.get("custom_cmd_hd_size_str", "8G")).strip().upper()
					if "disable_file_delete_warning" not in global_tui_state:
						global_tui_state["disable_file_delete_warning"] = cfg_live.get("disable_file_delete_warning", False)
					if "vice_support" not in global_tui_state:
						global_tui_state["vice_support"] = bool(cfg_live.get("vice_support", False))
						global_tui_state["vice_path"] = str(cfg_live.get("vice_path", "") or "")
					if "_settings_fields" not in global_tui_state:
						global_tui_state["_settings_fields"] = {
							4: TextField(global_tui_state["custom_cmd_hd_size_str"], 8, str.upper, lambda char: char.isdigit() or char in "MGB"),
							7: TextField(global_tui_state["vice_path"], 400),
						}
						global_tui_state["_settings_form"] = FieldForm()
					set_fields, set_form = global_tui_state["_settings_fields"], global_tui_state["_settings_form"]

					px, py, pw, ph = 6 * char_w, 4 * char_h, 68 * char_w, 20 * char_h
					set_form.start(px, px + pw)
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (px, py, pw, ph))
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(0), (px + 2, py + 2, pw - 4, ph - 4))
					screen.blit(font_obj.render(f" GLOBAL EXPLORER CONFIGURATION (v{ConfigurationManager.VERSION})", True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 3 * char_w, py + 1 * char_h))
					screen.blit(font_obj.render("-" * 62, True, PygameVisualEngine.C64_PALETTE.get(12)), (px + 3 * char_w, py + 2 * char_h))

					active_row = global_tui_state["pygame_settings_row"]
					curr_ov = global_tui_state.get("override_cmd_hd_max_size", False)
					vice_on, vice_path = global_tui_state["vice_support"], global_tui_state["vice_path"]
					# Looking for the files for every picture would be slow on a network drive
					if global_tui_state.get("_vice_seen") != (vice_on, vice_path):
						global_tui_state["_vice_seen"] = (vice_on, vice_path)
						global_tui_state["_vice_note"] = ViceEngine.status(vice_path) if vice_on else (False, "")
					vice_ok, vice_text = global_tui_state["_vice_note"]
					s_rows = [
						(0, 4, f" {'[X]' if global_tui_state.get('visual_mode') == 'PETSCII' else '[ ]'} Switch visual mode to PETSCII ", True),
						(1, 5, f" {'[X]' if global_tui_state.get('respect_cbm_extensions', True) else '[ ]'} Respect CBM file name extensions (.prg/.seq) ", True),
						(2, 6, f" [ ] Default Fallback Filetype Selector: < {global_tui_state.get('default_cbm_filetype', 'PRG')} > ", True),
						(3, 7, f" {'[X]' if curr_ov else '[ ]'} Override CMD-HD Max Size Setting ", True),
						(4, 8, f"     Target Disk Image Max Size: [ {set_fields[4].show(8)}] ", curr_ov),
						(5, 11, f" {'[X]' if global_tui_state.get('disable_file_delete_warning', False) else '[ ]'} Disable file delete warning ", True),
						(6, 13, f" {'[X]' if vice_on else '[ ]'} VICE emulator support ", True),
						(7, 14, f"     Path: [ {set_fields[7].show(46)}] ", vice_on),
						(8, 15, "     [ Browse... ] ", vice_on),
					]
					for r_id, y_off, r_txt, is_en in s_rows:
						if active_row == r_id:
							pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (px + 3 * char_w, py + y_off * char_h, 62 * char_w, char_h))
							set_form.put_pygame(screen, font_obj, r_id, px + 3 * char_w, py + y_off * char_h, r_txt, PygameVisualEngine.C64_PALETTE.get(0), letter_w, char_h, set_fields.get(r_id), is_en)
						else:
							col = PygameVisualEngine.C64_PALETTE.get(1) if is_en else PygameVisualEngine.C64_PALETTE.get(12)
							set_form.put_pygame(screen, font_obj, r_id, px + 3 * char_w, py + y_off * char_h, r_txt, col, letter_w, char_h, set_fields.get(r_id))

					screen.blit(font_obj.render("     Accepts 'G'/'GB' or 'MB' (20MB - 8G).", True, PygameVisualEngine.C64_PALETTE.get(12)), (px + 3 * char_w, py + 9 * char_h))
					screen.blit(font_obj.render(f"       {vice_text}", True, PygameVisualEngine.C64_PALETTE.get(13 if vice_ok else 7)), (px + 3 * char_w, py + 16 * char_h))
					screen.blit(font_obj.render(" [UP/DN] Move | [ENTER/SPACE] Toggle/Edit | [ESC] Save & Exit ", True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 3 * char_w, py + 18 * char_h))

				elif global_tui_state.get("menu_mode") == "PYGAME_DEV_MODE":
					insp_side = global_tui_state.get("dev_inspect_side", global_tui_state.get("active_side", "left"))
					dev_row = global_tui_state.get("dev_selected_row", 0)
					p = global_tui_state[insp_side]
					h = p.get("vfs_handler")
					d_rows = [
						("Target Panel Side", f"< {insp_side.upper()} > (ENTER/SPACE switch)", True),
						("panel['is_in_container']", str(p.get("is_in_container", False)), False),
						("panel['read_only_container']", str(p.get("read_only_container", False)), True),
						("panel['no_sector_editor']", str(p.get("no_sector_editor", False)), True),
						("handler.read_only", str(getattr(h, "read_only", False) if h else False), h is not None),
						("handler.no_sector_editor", str(getattr(h, "no_sector_editor", False) if h else False), h is not None),
						("vfs_handler Class", h.__class__.__name__ if h else "None (Host OS)", False),
						("handler.format_type", str(getattr(h, "format_type", "HOST") if h else "HOST"), False),
						("current_path", str(p.get("current_path", ""))[:36], False),
					]
					px, py, pw, ph = 3 * char_w, 4 * char_h, 74 * char_w, 19 * char_h
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (px, py, pw, ph))
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(0), (px + 2, py + 2, pw - 4, ph - 4))
					screen.blit(font_obj.render(" DEV MODE: LIVE PANEL & VFS STATE INSPECTOR", True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 2 * char_w, py + 1 * char_h))
					screen.blit(font_obj.render("-" * 70, True, PygameVisualEngine.C64_PALETTE.get(12)), (px + 2 * char_w, py + 2 * char_h))
					for idx_d, (lbl_d, val_d, ed_d) in enumerate(d_rows):
						tag_d = "[TOGGLE]" if ed_d else "[READ]  "
						txt_d = f"{tag_d} {lbl_d:<26}: {val_d}"[:70]
						ry_d = py + (4 + idx_d) * char_h
						if idx_d == dev_row:
							pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (px + 2 * char_w, ry_d, pw - 4 * char_w, char_h))
							screen.blit(font_obj.render(txt_d, True, PygameVisualEngine.C64_PALETTE.get(0)), (px + 2 * char_w, ry_d))
						else:
							col_d = PygameVisualEngine.C64_PALETTE.get(1) if ed_d else PygameVisualEngine.C64_PALETTE.get(12)
							screen.blit(font_obj.render(txt_d, True, col_d), (px + 2 * char_w, ry_d))
					screen.blit(font_obj.render(" [UP/DN] Select | [ENTER/SPACE] Toggle Value | [Q/ESC] Close ", True, PygameVisualEngine.C64_PALETTE.get(1)), (px + 6 * char_w, py + 16 * char_h))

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
				check = getattr(ctx.get("vfs_handler"), "sector_problem", None)
				problem = check(ctx.get("track", 1), ctx.get("sector", 0)) if check else ""
				if problem:
					screen.blit(font_obj.render(f"WARNING: {problem}"[:74], True, PygameVisualEngine.C64_PALETTE[7]), (4 * char_w, 6 * char_h))
				else:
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
					ctx["prompt_form"].start(px, px + pw)
					ctx["prompt_form"].put_pygame(screen, font_obj, 0, px + 2 * char_w, py + 3 * char_h, f"[ {ctx['prompt_field'].show(min(60, ctx['prompt_field'].limit))}]", PygameVisualEngine.C64_PALETTE[3], letter_w, char_h, ctx["prompt_field"], True)

				ed_options = " [R] Read Sec │ [W] Write Sec │ [J] Context Jump │ [+] Next │ [-] Prev"
				screen.blit(font_obj.render(ed_options, True, PygameVisualEngine.C64_PALETTE[1]), (2 * char_w, 25 * char_h))
				EditorMouse.sector_areas(ctx, 11 * char_w, 61 * char_w, 8 * char_h, char_w, char_h, [(2 * char_w, 25 * char_h, ed_options)])
				screen.blit(font_obj.render(" [T] Type Text │ [@] Change Hex │ [Q/ESC] Exit Editor to Panels ", True, PygameVisualEngine.C64_PALETTE[1]), (2 * char_w, 26 * char_h))
				screen.blit(font_obj.render(f" STATUS: {ctx.get('status_msg', 'Active.')}"[:76], True, PygameVisualEngine.C64_PALETTE[1]), (2 * char_w, 28 * char_h))
			elif global_tui_state.get("menu_mode") == "PYGAME_BAM":
				b_ctx = global_tui_state.get("bam_editor_state", {})
				b_mgr = b_ctx.get("bam_manager")
				cur_t = b_ctx.get("cursor_track", 1)
				cur_s = b_ctx.get("cursor_sector", 0)
				top_s = b_ctx.get("top_visible_sector", 0)
				left_t = b_ctx.get("left_visible_track", 1)
				max_t = b_ctx.get("max_track", 35)
				s_map = b_ctx.get("sector_map", {})
				free_b = b_mgr.count_free_blocks(use_historical=False) if b_mgr else 0
				dirty_tag = " [MODIFIED]" if b_ctx.get("dirty") else ""

				screen.blit(font_obj.render(f" DISK BAM EDITOR ({b_ctx.get('format_type', 'D64')}) | FREE: {free_b} BLOCKS{dirty_tag}"[:76], True, PygameVisualEngine.C64_PALETTE[7]), (3 * char_w, 4 * char_h))
				screen.blit(font_obj.render("-" * 74, True, PygameVisualEngine.C64_PALETTE[3]), (3 * char_w, 5 * char_h))

				vis_tracks = list(range(left_t, min(max_t + 1, left_t + 12)))
				screen.blit(font_obj.render("SEC", True, PygameVisualEngine.C64_PALETTE[1]), (3 * char_w, 6 * char_h))
				for idx_t, trk_num in enumerate(vis_tracks):
					t_col = PygameVisualEngine.C64_PALETTE[7] if trk_num == cur_t else PygameVisualEngine.C64_PALETTE[1]
					screen.blit(font_obj.render(f"T{trk_num:02d}", True, t_col), ((9 + idx_t * 5) * char_w, 6 * char_h))

				for r_s in range(16):
					sec_num = top_s + r_s
					ry_b = (8 + r_s) * char_h
					screen.blit(font_obj.render(f"S{sec_num:03d}", True, PygameVisualEngine.C64_PALETTE[12]), (3 * char_w, ry_b))
					for idx_t, trk_num in enumerate(vis_tracks):
						cx_b = (9 + idx_t * 5) * char_w
						t_max_s = s_map.get(trk_num, 21)
						if sec_num >= t_max_s:
							glyph, g_col = " ", PygameVisualEngine.C64_PALETTE[12]
						else:
							is_free = b_mgr.check_sector_status(trk_num, sec_num) if b_mgr else True
							glyph = "-" if is_free else "*"
							g_col = PygameVisualEngine.C64_PALETTE[13] if is_free else PygameVisualEngine.C64_PALETTE[10]
						if trk_num == cur_t and sec_num == cur_s:
							pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[1], (cx_b, ry_b, 3 * char_w, char_h))
							screen.blit(font_obj.render(f" {glyph} ", True, PygameVisualEngine.C64_PALETTE[6]), (cx_b, ry_b))
						else:
							screen.blit(font_obj.render(f" {glyph} ", True, g_col), (cx_b, ry_b))

				# Scroll bars, right of and below the grid
				EditorMouse.bam_grid(b_ctx, 9 * char_w, 8 * char_h, 5 * char_w, char_h, 12, 16, 70 * char_w, 24 * char_h, char_w, char_h)
				for is_vertical, bar in zip((True, False), EditorMouse.bam_bars(b_ctx)):
					b_start, b_len, b_arrow = bar[:3]
					thumb, t_size = EditorMouse.thumb(bar)
					for p_from, p_size, p_col in ((b_start, b_len, 11), (thumb, t_size, 15)):
						if is_vertical:
							p_rect = (70 * char_w, p_from, char_w, p_size)
						else:
							p_rect = (p_from, 24 * char_h, p_size, char_h)
						pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[p_col], p_rect)
					for p_from, points in ((b_start, (0.75, 0.25)), (b_start + b_len - b_arrow, (0.25, 0.75))):
						base, tip = p_from + points[0] * b_arrow, p_from + points[1] * b_arrow
						if is_vertical:
							arrow_pts = [(70.15 * char_w, base), (70.85 * char_w, base), (70.5 * char_w, tip)]
						else:
							arrow_pts = [(base, 24.2 * char_h), (base, 24.8 * char_h), (tip, 24.5 * char_h)]
						pygame.draw.polygon(screen, PygameVisualEngine.C64_PALETTE[1], arrow_pts)

				bam_lines = (
					(3 * char_w, 25 * char_h, " [-] = Free | [*] = Used | ARROWS/MOUSE = Move | SPACE/DOUBLE-CLICK = Toggle"),
					(3 * char_w, 26 * char_h, " [R] = Reverse BAM | [W] = Write to Disk | [Q/ESC] = Exit"),
				)
				for bx_l, by_l, text_l in bam_lines:
					screen.blit(font_obj.render(text_l, True, PygameVisualEngine.C64_PALETTE[1]), (bx_l, by_l))
				EditorMouse.bam_options(b_ctx, bam_lines, letter_w, char_h)
				screen.blit(font_obj.render(f" STATUS: {b_ctx.get('status_msg', 'Active.')}"[:74], True, PygameVisualEngine.C64_PALETTE[7]), (3 * char_w, 28 * char_h))

			elif global_tui_state.get("menu_mode") == "PYGAME_GCR":
				g_ctx = global_tui_state.get("gcr_viewer_state", {})
				if g_ctx:
					palette = PygameVisualEngine.C64_PALETTE
					g_colors = {"text": 1, "dim": 14, "bad": 10, "good": 13, "warn": 7, "head": 3}
					g_view = GCRViewEngine.screen(g_ctx, 17)
					g_room = 74 * char_w // letter_w
					screen.blit(font_obj.render(g_view["title"][:g_room], True, palette[7]), (3 * char_w, 4 * char_h))
					screen.blit(font_obj.render(g_view["headings"][0][:g_room], True, palette[3]), (3 * char_w, 5 * char_h))
					screen.blit(font_obj.render(g_view["headings"][1], True, palette[1]), (3 * char_w, 6 * char_h))
					for r_g, (g_text, g_color, g_marked) in enumerate(g_view["rows"]):
						g_y = (7 + r_g) * char_h
						if g_marked:
							pygame.draw.rect(screen, palette[1], (3 * char_w, g_y, 74 * char_w, char_h))
						screen.blit(font_obj.render(g_text[:g_room], True, palette[6 if g_marked else g_colors[g_color]]), (3 * char_w, g_y))
					if g_view["cursor"]:
						r_g, g_col = g_view["cursor"]
						pygame.draw.rect(screen, palette[1], (3 * char_w + g_col * letter_w, (7 + r_g) * char_h, letter_w, char_h))
						screen.blit(font_obj.render(g_view["rows"][r_g][0][g_col], True, palette[6]), (3 * char_w + g_col * letter_w, (7 + r_g) * char_h))
					screen.blit(font_obj.render(g_view["status"], True, palette[7]), (3 * char_w, 25 * char_h))
					for r_g, g_line in enumerate(g_view["footer"]):
						screen.blit(font_obj.render(g_line, True, palette[1]), (3 * char_w, (26 + r_g) * char_h))
					g_ctx["click_lines"] = [(26 + r_g, g_line) for r_g, g_line in enumerate(g_view["footer"])]

			# --- NATIVE GRAPHICAL TEXT REPRESENTATION FILE VIEWING HUD ---
			elif global_tui_state.get("menu_mode") == "PYGAME_VIEWER":
				v_ctx = global_tui_state.get("viewer_runtime_context", {})
				raw_payload = v_ctx.get("payload", b"")
				disp_m = v_ctx.get("display_mode", "PROMPT")
				pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[0], inner_rect)
				pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[0], pygame.Rect(char_w * 2, char_h * 2, screen_w - (char_w * 4), char_h * 4))
				
				v_char_w, v_char_h = 16, 16
				start_row = v_ctx.get("scroll_row", 0)
				if disp_m == "PETSCII":
					if "columns" not in v_ctx:
						v_ctx["columns"] = PETSCIIAnsiMap.guess_columns(raw_payload)
					if v_ctx.get("layout_columns") != v_ctx["columns"]:
						v_ctx["layout"] = PETSCIIAnsiMap.lay_out(raw_payload, v_ctx["columns"])
						v_ctx["layout_columns"] = v_ctx["columns"]
					if not v_ctx.get("case_known"):
						v_ctx["case_known"] = True
						v_ctx["lowercase_toggle"] = PETSCIIAnsiMap.starts_lowercase(raw_payload, v_ctx["layout"])
				status_str = "LOWERCASE: TEXT" if v_ctx.get("lowercase_toggle", True) else "UPPERCASE: GRAPHICS"
				program_view = disp_m in ProgramViewEngine.MODES
				top_line = f"| Casing Status: {status_str:<45}|"
				if program_view: # Also counts the rows, for the next line
					v_ctx["program_width"] = 75 * char_w // letter_w
					v_ctx["max_computed_rows"] = max(1, len(ProgramViewEngine.rows(v_ctx, v_ctx["program_width"])))
					top_line = f"| {ProgramViewEngine.summary(v_ctx, short=True)[:43]:<43} |"
				mode_name = {"BASIC_LIST": "BASIC", "ML_LIST": "M/L"}.get(disp_m, disp_m)
				screen.blit(c64_font_obj.render(top_line, True, PygameVisualEngine.C64_PALETTE[1], PygameVisualEngine.C64_PALETTE[0]), (2 * char_w, 2 * char_h))
				screen.blit(c64_font_obj.render(f"| [ARROWS]: Scroll View Up/Down │ Rows: {v_ctx.get('max_computed_rows', 1):<4} |", True, PygameVisualEngine.C64_PALETTE[1], PygameVisualEngine.C64_PALETTE[0]), (2 * char_w, 3 * char_h))
				screen.blit(c64_font_obj.render(f"| File: '{v_ctx.get('file_name', 'UNKNOWN').upper()}' ({mode_name:<6})     |", True, PygameVisualEngine.C64_PALETTE[1], PygameVisualEngine.C64_PALETTE[0]), (2 * char_w, 4 * char_h))
				screen.blit(c64_font_obj.render("-" * 47, True, PygameVisualEngine.C64_PALETTE[1]), (2 * char_w, 5 * char_h))

				if disp_m == "PROMPT":
					px, py, pw, ph = 6 * char_w, 8 * char_h, 68 * char_w, 18 * char_h
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[0], (px, py, pw, ph))
					pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE[1], (px, py, pw, ph), 2)
					screen.blit(font_obj.render(" SELECT TEXT TRANSLATION REPRESENTATION MODE: ", True, PygameVisualEngine.C64_PALETTE[1]), (px + 2 * char_w, py + 1 * char_h))
					no_basic = ProgramViewEngine.program(v_ctx)["kind"] == "NONE"
					v_ctx["click_rows"] = []
					for row_p, text_p, usable in (
						(3, "[A] ASCII | [P] Commodore PETSCII | [H] Hex Dump", True),
						(5, "[B] BASIC program listing (with export to a text file)", not no_basic),
						(6, "[M] Machine language disassembly", True),
						(8, "[I] Convert this text listing into a BASIC program (.prg)", no_basic),
						(10, "This file:", True),
						(11, ProgramViewEngine.summary(v_ctx), True),
						(16, "[ESC] Back to the panels", True),
					):
						screen.blit(font_obj.render(f" {text_p}", True, PygameVisualEngine.C64_PALETTE[1 if usable else 11]), (px + 2 * char_w, py + row_p * char_h))
						if row_p not in (10, 11):
							v_ctx["click_rows"].append((8 + row_p, 8, f" {text_p}"))
					import textwrap
					for idx_p, line_p in enumerate(textwrap.wrap(v_ctx.get("notice", ""), 62)[:2]):
						screen.blit(font_obj.render(f" {line_p}", True, PygameVisualEngine.C64_PALETTE[7]), (px + 2 * char_w, py + (13 + idx_p) * char_h))
				elif program_view:
					kind_colors = {"N": 7, "B": 3, "T": 1, "C": 13, "A": 10}
					for row_p, parts_p in enumerate(ProgramViewEngine.rows(v_ctx, v_ctx["program_width"])[start_row : start_row + 21]):
						col_p = 0
						for kind, text_p in parts_p:
							if text_p.strip():
								screen.blit(font_obj.render(text_p, True, PygameVisualEngine.C64_PALETTE[kind_colors[kind]]), (2 * char_w + col_p * letter_w, (6 * char_h) + (row_p * v_char_h)))
							col_p += len(text_p)
				elif disp_m == "HEX":
					total_h_rows = max(1, (len(raw_payload) + 15) // 16)
					v_ctx["max_computed_rows"] = total_h_rows
					for r_h in range(20):
						row_idx_h = start_row + r_h
						if row_idx_h >= total_h_rows:
							break
						off_h = row_idx_h * 16
						chk_h = raw_payload[off_h : off_h + 16]
						hex_h = " ".join(f"{b:02X}" for b in chk_h)
						asc_h = "".join(chr(b) if 32 <= b <= 126 else "." for b in chk_h)
						line_h = f"${off_h:04X}: {hex_h:<48} | {asc_h}"
						screen.blit(font_obj.render(line_h[:76], True, PygameVisualEngine.C64_PALETTE[1]), (2 * char_w, (6 + r_h) * char_h))
				else:
					if "columns" not in v_ctx:
						v_ctx["columns"] = PETSCIIAnsiMap.guess_columns(raw_payload, disp_m == "ASCII")
					columns = v_ctx["columns"]

					def draw_cell(font_used, text, color, where):
						glyph = font_used.render(text, True, color)
						if columns == 80: # Half as wide, like the C128 80-column screen
							glyph = pygame.transform.scale(glyph, (8, 16)) if font_used is c64_font_obj else pygame.transform.smoothscale(glyph, (8, 16))
						screen.blit(glyph, where)

					if columns == 80:
						v_char_w = 8
					lowercase_mode = v_ctx.get("lowercase_toggle", True)
					if disp_m == "ASCII":
						# FIXED: Use a clean, modern monospace system font for perfect readability, in a single color
						if v_ctx.get("ascii_columns") != columns: # Counting the rows of a large file once is enough
							v_ctx["ascii_columns"] = columns
							v_ctx["ascii_rows"] = sum(len(ln) // columns + 1 for ln in raw_payload.split(b"\r"))
						col_cnt, row_cnt = 0, 0
						idx = 0
						while idx < len(raw_payload) and row_cnt < (start_row + 21):
							b = raw_payload[idx]
							idx += 1
							if b == 13:
								col_cnt = 0
								row_cnt += 1
								continue
							if row_cnt >= start_row:
								char_str = chr(b) if 32 <= b <= 126 else "."
								if not lowercase_mode:
									char_str = char_str.upper()
								draw_cell(font_obj, char_str, PygameVisualEngine.C64_PALETTE[1], ((2 * char_w) + (col_cnt * v_char_w), (6 * char_h) + ((row_cnt - start_row) * v_char_h)))
							col_cnt += 1
							if col_cnt == columns:
								col_cnt = 0
								row_cnt += 1
						row_cnt = v_ctx["ascii_rows"]
					else:
						C64_CODES = {144:0, 5:1, 28:2, 159:3, 156:4, 30:5, 31:6, 158:7, 129:8, 149:9, 150:10, 151:11, 152:12, 153:13, 154:14, 155:15}
						row_cnt = len(v_ctx["layout"])
						for row_no, row_cells in enumerate(v_ctx["layout"][start_row : start_row + 21]):
							for col_no, cell in enumerate(row_cells):
								if cell:
									code, reverse_mode, color_code = cell
									q_base = (0xE100 if lowercase_mode else 0xE000) + (0x0200 if reverse_mode else 0)
									draw_cell(c64_font_obj, chr(q_base + code), PygameVisualEngine.C64_PALETTE[C64_CODES.get(color_code, 1)], ((2 * char_w) + (col_no * v_char_w), (6 * char_h) + (row_no * v_char_h)))
					v_ctx["max_computed_rows"] = max(row_cnt, 1)

				pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(0), (char_w * 2, char_h * 27, 76 * char_w, 4 * char_h))
				screen.blit(c64_font_obj.render("-" * 47, True, PygameVisualEngine.C64_PALETTE.get(1)), (2 * char_w, 27 * char_h))
				
				# Safe properties check: falls back smoothly to row 1 if the calculation engine hasn't initialized the key yet
				max_computed = v_ctx.get("max_computed_rows", 1)
				status_p = v_ctx.get("notice") or (f"Text shown as {ProgramViewEngine.text_codes(v_ctx)}" if disp_m == "ML_LIST" else "View Layer active. ")
				screen.blit(font_obj.render(f" LINE: {start_row}/{max_computed} │ STATUS: {status_p if disp_m != 'PROMPT' else 'View Layer active. '}"[:76], True, PygameVisualEngine.C64_PALETTE.get(1)), (3 * char_w, 28 * char_h))
				
				keys_line = (" [UP/DN/WHEEL/PGUP/PGDN/HOME/END] Scroll" + (" │ [C] Casing" if disp_m in ("ASCII", "PETSCII") else "") + (f" │ [8] {40 if v_ctx['columns'] == 80 else 80} Columns" if disp_m in ("ASCII", "PETSCII") else "") + (f" │ [C] {'petcat' if v_ctx.get('magazine', True) else 'Magazine'} │ [E] Export" if disp_m == "BASIC_LIST" else "") + (f" │ [C] {ProgramViewEngine.text_codes(v_ctx, True)}" if disp_m == "ML_LIST" else ""))
				exit_line = " [ESC] Exit Viewer File and Return cleanly to Dual Explorer Panel Dashboards "
				v_ctx["click_rows"] = (v_ctx["click_rows"] if disp_m == "PROMPT" else []) + [(29, 3, keys_line), (30, 3, exit_line)]
				screen.blit(font_obj.render(keys_line, True, PygameVisualEngine.C64_PALETTE.get(1)), (3 * char_w, 29 * char_h))
				screen.blit(font_obj.render(exit_line, True, PygameVisualEngine.C64_PALETTE.get(1)), (3 * char_w, 30 * char_h))

			if global_tui_state.get("menu_mode") not in ["PYGAME_VIEWER", "PYGAME_EDITOR", "PYGAME_BAM", "PYGAME_GCR"]:
				screen.blit(font_obj.render(f" SYSTEM: {global_tui_state['command_buffer']}"[:76], True, PygameVisualEngine.C64_PALETTE.get(1)), (char_w * 3, char_h * 25))
				pygame.draw.rect(screen, PygameVisualEngine.C64_PALETTE.get(1), (char_w * 2, char_h * 27, 76 * char_w, char_h))
				screen.blit(font_obj.render(" 1 Help  2 Left   3 View  4 Edit  5 Copy  6 Rename 7 Mkdir  8 Delete 9 Right 10 Quit ", True, PygameVisualEngine.C64_PALETTE.get(0)), (char_w * 2, char_h * 27))
				screen.blit(font_obj.render(" [F2/F9/M] Dropdown Menu │ [TAB] Swap Panel │ [Arrows] Move Highlight ", True, PygameVisualEngine.C64_PALETTE.get(1)), (char_w * 3, char_h * 29))


			pygame.display.flip()
			# --- HARDWARE EVENT ROUTERS AND KEYBOARD MAPS INTERCEPT LOOP ---
			TUIController.forget_old_anchor(global_tui_state["left"], global_tui_state["right"])
			for event in pygame.event.get():
				if event.type == pygame.QUIT:
					running_mirror = False
				elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 3: # Right-click selects a range of files
					col_c, row_c = event.pos[0] // char_w, event.pos[1] // char_h
					clicked_side = "left" if 2 <= col_c < 39 else "right" if 41 <= col_c < 78 else None
					if clicked_side and 8 <= row_c < 24 and global_tui_state.get("menu_mode", "PANELS") in ("PANELS", "PYGAME_PANELS", "NORMAL"):
						global_tui_state["active_side"] = clicked_side
						p_dict = global_tui_state[clicked_side]
						row_start_c = 9 if (p_dict.get("is_in_container") and p_dict.get("disk_label_msg")) else 8
						if row_c >= row_start_c:
							TUIController.select_range_to(p_dict, p_dict.get("top_visible_row", 0) + row_c - row_start_c)
				elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
						mx_px, my_px = event.pos
						col_c = mx_px // char_w
						row_c = my_px // char_h
						cur_mm = global_tui_state.get("menu_mode", "PANELS")
						is_panel_mode = cur_mm in ("PANELS", "PYGAME_PANELS", "NORMAL")

						# 0. The editors have their own mouse areas
						if cur_mm == "PYGAME_BAM":
							option = EditorMouse.bam_event(global_tui_state.get("bam_editor_state", {}), "press", mx_px, my_px)
							if option:
								option_key = {" ": pygame.K_SPACE, "r": pygame.K_r, "w": pygame.K_w, "\x1b": pygame.K_ESCAPE}[option]
								pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=option_key, unicode=option))
							continue
						if cur_mm == "PYGAME_GCR":
							g_ctx = global_tui_state.get("gcr_viewer_state", {})
							clicked = next((GCRViewEngine.line_key(g_ctx, g_line, (mx_px - 3 * char_w) // letter_w) for g_row, g_line in g_ctx.get("click_lines", []) if g_row == row_c), "")
							if clicked and not GCRViewEngine.key(g_ctx, clicked):
								global_tui_state["menu_mode"] = "PANELS"
								global_tui_state["command_buffer"] = "Returned from the GCR editor."
							elif 7 <= row_c < 24 and g_ctx:
								GCRViewEngine.click(g_ctx, row_c - 7, (mx_px - 3 * char_w) // letter_w)
							continue
						if cur_mm == "PYGAME_VIEWER":
							for row_l, col_l, text_l in global_tui_state.get("viewer_runtime_context", {}).get("click_rows", []):
								label = EditorMouse.label_key(text_l, (mx_px - col_l * char_w) // letter_w) if row_c == row_l else None
								if label:
									pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE if label == "ESC" else ord(label.lower()), unicode="" if label == "ESC" else label.lower()))
							continue
						if cur_mm == "PYGAME_EDITOR":
							ctx = global_tui_state.get("editor_runtime_context", {})
							if ctx.get("input_prompt_active"):
								ctx["prompt_form"].click(*event.pos, letter_w, char_h)
							else:
								option = EditorMouse.sector_press(ctx, mx_px, my_px)
								if option:
									option_key = {"+": pygame.K_PLUS, "-": pygame.K_MINUS, "j": pygame.K_j}[option]
									pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=option_key, unicode=option))
							continue

						# 1. Pygame Settings Popup Mouse Clicks (px=6, py=4, pw=68, ph=20)
						if cur_mm == "PYGAME_SETTINGS":
							settings_rows = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 15: 5, 17: 6}
							if global_tui_state.get("vice_support"):
								settings_rows.update({18: 7, 19: 8})
							if 9 <= col_c < 71 and row_c in settings_rows:
								global_tui_state["pygame_settings_row"] = settings_rows[row_c]
								if settings_rows[row_c] in (4, 7): # Puts the cursor where the text was clicked
									global_tui_state["_settings_form"].click(*event.pos, letter_w, char_h)
									continue
								pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="", mod=0))
							elif row_c == 22 or not (6 <= col_c < 74 and 4 <= row_c < 24):
								pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="", mod=0))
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
								pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="", mod=0))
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
								pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="", mod=0))
							elif 23 <= col_c < 30:							# 4 Edit (only when disk mounted)
								if cur_p.get("is_in_container") and not cur_p.get("no_sector_editor", False):
									global_tui_state["menu_mode"] = "MENU"
									global_tui_state["active_menu_header_idx"] = 0 if cur_side == "left" else 4
									global_tui_state["active_menu_item_idx"] = 1
									pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="", mod=0))
								else:
									global_tui_state["command_buffer"] = CPMFileSystem.no_editor_text(global_tui_state)
							elif 30 <= col_c < 37:							# 5 Copy
								FileCopyEngine.execute_copy(global_tui_state, pg_prompt_overwrite)
							elif 37 <= col_c < 41: # 6 RenMov
								pg_rename_item_wizard(global_tui_state.get("active_side", "left"))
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
								has_hdr_row = bool(p_dict.get("is_in_container") and p_dict.get("disk_label_msg"))
								row_start_c = 9 if has_hdr_row else 8
								if row_c < row_start_c:
									continue
								clicked_idx = p_dict.get("top_visible_row", 0) + (row_c - row_start_c)
								if 0 <= clicked_idx < len(p_dict.get("file_list", [])):
										clicked_item = p_dict["file_list"][clicked_idx]
										already_sel = was_same and (p_dict.get("highlight_index") == clicked_idx)
										mods_c = pygame.key.get_mods()
										if mods_c & (pygame.KMOD_CTRL | pygame.KMOD_LCTRL | pygame.KMOD_RCTRL):
											p_dict["highlight_index"] = clicked_idx
											p_dict["_sel_anchor"] = clicked_idx
											if clicked_item.get("name") not in ("..", "SYSTEM"):
												clicked_item["selected"] = not bool(clicked_item.get("selected"))
											continue
										elif mods_c & (pygame.KMOD_SHIFT | pygame.KMOD_LSHIFT | pygame.KMOD_RSHIFT):
											anc = p_dict.setdefault("_sel_anchor", p_dict.get("highlight_index", 0))
											lo_i, hi_i = min(anc, clicked_idx), max(anc, clicked_idx)
											for r_sel, it_r in enumerate(p_dict["file_list"]):
												if it_r.get("name") not in ("..", "SYSTEM"):
													it_r["selected"] = (lo_i <= r_sel <= hi_i)
											p_dict["highlight_index"] = clicked_idx
											continue

										# Plain click clears any prior multi-selection and sets new anchor
										for f_clr in p_dict["file_list"]:
											f_clr.pop("selected", None)
										p_dict["_sel_anchor"] = clicked_idx
										p_dict["highlight_index"] = clicked_idx
										if clicked_item.get("name") == "..":
											now_ms = pygame.time.get_ticks()
											if last_updir_click["side"] == clicked_side and (now_ms - last_updir_click["ts"]) <= 450:
												last_updir_click["side"] = None
												SharedVFSController.execute_file_activation(
													global_tui_state,
													clicked_side,
													lambda msg: pg_show_copy_progress(1, 1, msg)
												)
											else:
												last_updir_click["side"] = clicked_side
												last_updir_click["ts"] = now_ms
										elif already_sel:
											SharedVFSController.execute_file_activation(
												global_tui_state, clicked_side,
												lambda msg: pg_show_copy_progress(1, 1, msg)
											)
										continue

				elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
					if global_tui_state.get("menu_mode") == "PYGAME_BAM":
						EditorMouse.bam_event(global_tui_state.get("bam_editor_state", {}), "release", *event.pos)
					continue

				elif event.type == pygame.MOUSEWHEEL:
					if global_tui_state.get("menu_mode", "PANELS") in ("PANELS", "PYGAME_PANELS", "NORMAL"):
						mx_px, _ = pygame.mouse.get_pos()
						wheel_side = "left" if (mx_px // char_w) < 40 else "right"
						global_tui_state["active_side"] = wheel_side
						direction = "UP" if event.y > 0 else "DOWN"
						for _ in range(3):
							TUIController.process_scrolling_movement(global_tui_state[wheel_side], direction, (24, 80))
					elif global_tui_state.get("menu_mode") == "PYGAME_BAM":
						if event.y:
							EditorMouse.bam_event(global_tui_state.get("bam_editor_state", {}), "wheel_up" if event.y > 0 else "wheel_down", 0, 0)
					elif global_tui_state.get("menu_mode") == "PYGAME_GCR":
						if event.y and global_tui_state.get("gcr_viewer_state"):
							GCRViewEngine.wheel(global_tui_state["gcr_viewer_state"], -event.y)
					elif global_tui_state.get("menu_mode") == "PYGAME_VIEWER":
						v_ctx = global_tui_state.get("viewer_runtime_context", {})
						if v_ctx.get("display_mode", "PROMPT") != "PROMPT":
							cur_scroll = v_ctx.get("scroll_row", 0)
							rows_in_view = 20 if v_ctx["display_mode"] == "HEX" else 21
							if event.y > 0:
								v_ctx["scroll_row"] = max(0, cur_scroll - 3 * event.y)
							elif event.y < 0:
								# Stops when the last row is in view, but never jumps back if the keys went further
								v_ctx["scroll_row"] = max(cur_scroll, min(cur_scroll - 3 * event.y, v_ctx.get("max_computed_rows", 1) - rows_in_view))
					continue

				elif event.type == pygame.MOUSEMOTION and event.buttons[0]:
					if global_tui_state.get("menu_mode") == "PYGAME_BAM":
						EditorMouse.bam_event(global_tui_state.get("bam_editor_state", {}), "move", *event.pos)
						continue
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
					if getattr(event, "repeat", False) and event.key in (
						pygame.K_F1, pygame.K_F3, pygame.K_F4, pygame.K_F5, pygame.K_F6,
						pygame.K_F7, pygame.K_F8, pygame.K_DELETE, pygame.K_RETURN, pygame.K_KP_ENTER
					):
						continue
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
						active_handler = ctx.get("vfs_handler") # Always the disk the editor was opened on
						if ctx.get("input_prompt_active"):
							if event.key == pygame.K_ESCAPE:
								ctx["input_prompt_active"] = False
								ctx["status_msg"] = "Prompt aborted cleanly."
							elif event.key in [pygame.K_RETURN, pygame.K_KP_ENTER]:
								input_raw = ctx["prompt_field"].text.strip()
								p_type = ctx.get("prompt_type", "")
								ctx["input_prompt_active"] = False
								if p_type == "READ":
									try:
										nt_str, ns_str = input_raw.split(",")
										nt, ns = int(nt_str.strip()), int(ns_str.strip())
										max_sectors_limit = ImageGeometryRegistry.get_sectors_in_track(ctx.get("format_type", "D64"), nt)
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
							else:
								ctx["prompt_field"].pygame_key(event)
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
								max_sectors_limit = ImageGeometryRegistry.get_sectors_in_track(ctx.get("format_type", "D64"), tgt_track)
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
							ctx["prompt_field"], ctx["prompt_form"] = TextField("", 12), FieldForm()
							ctx["prompt_title"] = "READ SECTOR COMMAND (Format: Track,Sector e.g. 18,1):"
						elif event.key == pygame.K_t:
							ctx["input_prompt_active"] = True
							ctx["prompt_type"] = "TEXT"
							ctx["prompt_field"], ctx["prompt_form"] = TextField("", 256 - c_off), FieldForm()
							ctx["prompt_title"] = f"STRING CHARACTER INJECTOR (Max room left: {256 - c_off} bytes):"
						elif event.key == pygame.K_2 and (pygame.key.get_mods() & pygame.KMOD_SHIFT):
							ctx["input_prompt_active"] = True
							ctx["prompt_type"] = "HEX"
							ctx["prompt_field"], ctx["prompt_form"] = TextField("", 2), FieldForm()
							ctx["prompt_title"] = f"CELL OVERWRITE OFFSET ${c_off:02X} (Type exactly 2 Hex characters):"
					elif mm_mode == "PYGAME_CREDITS":
						global_tui_state["menu_mode"] = "PANELS"
					elif mm_mode == "PYGAME_SETTINGS":
						if "pygame_settings_row" not in global_tui_state:
							global_tui_state["pygame_settings_row"] = 0
						sel_row = global_tui_state["pygame_settings_row"]
						curr_ov = global_tui_state.get("override_cmd_hd_max_size", False)
						setting_rows = 9 if global_tui_state.get("vice_support") else 7

						# In the path field, all letters belong to the path
						set_fields = global_tui_state["_settings_fields"]
						if sel_row == 7 and set_fields[7].pygame_key(event):
							global_tui_state["vice_path"] = set_fields[7].text
							continue

						if event.key == pygame.K_ESCAPE:
							current_visual_mode = global_tui_state.get("visual_mode", "STANDARD")
							raw_sz = str(global_tui_state.get("custom_cmd_hd_size_str", "8G")).strip().upper() or "8G"
							digits = "".join(c for c in raw_sz if c.isdigit())
							scalar = int(digits) if digits else 8
							blocks = (scalar * 1048576) // 512 if "M" in raw_sz else (scalar * 1073741824) // 512
							if blocks < 40960:
								blocks, raw_sz = 40960, "20MB"
							elif blocks > 16777216:
								blocks, raw_sz = 16777216, "8G"
							ConfigurationManager.save_application_settings({
								"version": ConfigurationManager.VERSION,
								"visual_mode": current_visual_mode,
								"respect_cbm_extensions": global_tui_state.get("respect_cbm_extensions", True),
								"default_cbm_filetype": global_tui_state.get("default_cbm_filetype", "PRG"),
								"override_cmd_hd_max_size": curr_ov,
								"custom_cmd_hd_size_str": raw_sz,
								"custom_cmd_hd_blocks_value": blocks,
								"disable_file_delete_warning": global_tui_state.get("disable_file_delete_warning", False),
								"vice_support": bool(global_tui_state.get("vice_support", False)),
								"vice_path": str(global_tui_state.get("vice_path", "")).strip(),
								"petscii_pro_font": PetsciiPicker.uses_pro_font(),
							})
							for key_v in ("vice_support", "vice_path", "_settings_fields", "_settings_form"): # Read again the next time, as text mode can change them too
								global_tui_state.pop(key_v, None)
							if current_visual_mode == "STANDARD":
								global_tui_state["visual_mode"] = "STANDARD"
								running_mirror = False
							else:
								global_tui_state["menu_mode"] = "PANELS"
							continue
						elif event.key in (pygame.K_UP, pygame.K_w):
							global_tui_state["pygame_settings_row"] = (sel_row - 1) % setting_rows
							continue
						elif event.key in (pygame.K_DOWN, pygame.K_s):
							global_tui_state["pygame_settings_row"] = (sel_row + 1) % setting_rows
							continue
						elif sel_row == 4 and curr_ov and set_fields[4].pygame_key(event):
							global_tui_state["custom_cmd_hd_size_str"] = set_fields[4].text
							continue
						elif event.key in [pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE]:
							if sel_row == 0:
								curr = global_tui_state.get("visual_mode", "STANDARD")
								global_tui_state["visual_mode"] = "STANDARD" if curr == "PETSCII" else "PETSCII"
							elif sel_row == 1:
								global_tui_state["respect_cbm_extensions"] = not global_tui_state.get("respect_cbm_extensions", True)
							elif sel_row == 2:
								curr_type = global_tui_state.get("default_cbm_filetype", "PRG")
								global_tui_state["default_cbm_filetype"] = "SEQ" if curr_type == "PRG" else "PRG"
							elif sel_row == 3:
								global_tui_state["override_cmd_hd_max_size"] = not curr_ov
							elif sel_row == 5:
								global_tui_state["disable_file_delete_warning"] = not global_tui_state.get("disable_file_delete_warning", False)
							elif sel_row == 6:
								global_tui_state["vice_support"] = not global_tui_state.get("vice_support", False)
							elif sel_row == 8:
								global_tui_state["vice_path"] = pg_browse_vice(global_tui_state["vice_path"]) or global_tui_state["vice_path"]
								set_fields[7].text = global_tui_state["vice_path"]
							continue

					elif mm_mode == "PYGAME_DEV_MODE":
						insp_side = global_tui_state.get("dev_inspect_side", global_tui_state.get("active_side", "left"))
						dev_row = global_tui_state.get("dev_selected_row", 0)
						p = global_tui_state[insp_side]
						h = p.get("vfs_handler")
						if event.key in (pygame.K_ESCAPE, pygame.K_q):
							global_tui_state["menu_mode"] = "PANELS"
							continue
						elif event.key == pygame.K_UP:
							global_tui_state["dev_selected_row"] = (dev_row - 1) % 9
							continue
						elif event.key == pygame.K_DOWN:
							global_tui_state["dev_selected_row"] = (dev_row + 1) % 9
							continue
						elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
							if dev_row == 0:
								global_tui_state["dev_inspect_side"] = "right" if insp_side == "left" else "left"
							elif dev_row in (2, 3): # Changing is_in_container by hand would leave the panel half mounted
								tk = ["read_only_container", "no_sector_editor"][dev_row - 2]
								p[tk] = not bool(p.get(tk, False))
							elif dev_row == 4 and h is not None:
								h.read_only = not bool(getattr(h, "read_only", False))
							elif dev_row == 5 and h is not None:
								h.no_sector_editor = not bool(getattr(h, "no_sector_editor", False))
							continue

					
					elif mm_mode == "PYGAME_BAM":
						b_ctx = global_tui_state.get("bam_editor_state", {})
						b_mgr = b_ctx.get("bam_manager")
						cur_t = b_ctx.get("cursor_track", 1)
						cur_s = b_ctx.get("cursor_sector", 0)
						max_t = b_ctx.get("max_track", 35)
						s_map = b_ctx.get("sector_map", {})
						if event.key in (pygame.K_ESCAPE, pygame.K_q):
							global_tui_state["menu_mode"] = "PANELS"
							global_tui_state["command_buffer"] = "Returned cleanly from BAM Editor."
						elif event.key == pygame.K_UP and cur_s > 0:
							b_ctx["cursor_sector"] = cur_s - 1
							EditorMouse.bam_show_cursor(b_ctx)
						elif event.key == pygame.K_DOWN and cur_s < s_map.get(cur_t, 21) - 1:
							b_ctx["cursor_sector"] = cur_s + 1
							EditorMouse.bam_show_cursor(b_ctx)
						elif event.key == pygame.K_LEFT and cur_t > 1:
							b_ctx["cursor_track"] = cur_t - 1
							b_ctx["cursor_sector"] = min(cur_s, s_map.get(b_ctx["cursor_track"], 21) - 1)
							EditorMouse.bam_show_cursor(b_ctx)
						elif event.key == pygame.K_RIGHT and cur_t < max_t:
							b_ctx["cursor_track"] = cur_t + 1
							b_ctx["cursor_sector"] = min(cur_s, s_map.get(b_ctx["cursor_track"], 21) - 1)
							EditorMouse.bam_show_cursor(b_ctx)
						elif event.key == pygame.K_SPACE and b_mgr:
							b_mgr.toggle_sector(cur_t, cur_s)
							b_ctx["dirty"] = True
						elif event.key == pygame.K_r and b_mgr:
							b_mgr.reverse_bam()
							b_ctx["dirty"] = True
							b_ctx["status_msg"] = "BAM bits reversed (press [W] to save to disk)."
						elif event.key == pygame.K_w and b_mgr:
							if pg_confirm_delete("Write BAM changes permanently to disk image?"):
								b_mgr.flush_bam_changes_to_media()
								ah = b_mgr.driver
								if ah:
									if getattr(ah, "format_type", "") == "DNP" and hasattr(ah, "dnp_h"):
										SubdirCreatorEngine._flush_dnp_to_parent(ah, ah.dnp_h)
									if hasattr(ah, "mount"):
										ah.mount()
									if hasattr(ah, "list_directory"):
										res_fl = ah.list_directory()
										if isinstance(res_fl, list):
											ah.file_list = res_fl
									new_f = b_mgr.count_free_blocks(use_historical=False)
									ah.free_sectors_count = new_f
									tp = global_tui_state.get(global_tui_state.get("active_side", "left"), {})
									tp["file_list"] = getattr(ah, "file_list", [])
									tp["free_sectors_count"] = new_f
									tp["disk_label_msg"] = getattr(ah, "disk_label_msg", "")
								b_ctx["dirty"] = False
								b_ctx["status_msg"] = "SUCCESS: BAM maps written to disk."
						continue

					elif mm_mode == "PYGAME_GCR":
						g_ctx = global_tui_state.get("gcr_viewer_state", {})
						g_names = {
							pygame.K_UP: "UP", pygame.K_DOWN: "DOWN", pygame.K_LEFT: "LEFT", pygame.K_RIGHT: "RIGHT", pygame.K_PAGEUP: "PGUP", pygame.K_PAGEDOWN: "PGDN",
							pygame.K_HOME: "HOME", pygame.K_END: "END", pygame.K_RETURN: "ENTER", pygame.K_KP_ENTER: "ENTER", pygame.K_ESCAPE: "ESC", pygame.K_BACKSPACE: "BACK", pygame.K_TAB: "TAB",
						}
						g_name = g_names.get(event.key) or event.unicode
						if not g_ctx or (g_name and not GCRViewEngine.key(g_ctx, g_name)):
							global_tui_state["menu_mode"] = "PANELS"
							global_tui_state["command_buffer"] = "Returned from the GCR editor."
						continue

					elif event.key == pygame.K_F1:
						pg_help_modal()
						continue
					elif event.key == pygame.K_F4:
						if active_panel.get("is_in_container") and not active_panel.get("no_sector_editor", False):
							global_tui_state["menu_mode"] = "MENU"
							global_tui_state["active_menu_header_idx"] = 0 if active_side_key == "left" else 4
							global_tui_state["active_menu_item_idx"] = 1
							pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="", mod=0))
						else:
							global_tui_state["command_buffer"] = CPMFileSystem.no_editor_text(global_tui_state)
						continue
					elif event.key == pygame.K_F3:
						global_tui_state["menu_mode"] = "MENU"
						global_tui_state["active_menu_header_idx"] = 1
						global_tui_state["active_menu_item_idx"] = 0
						pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="", mod=0))
						continue
					elif event.key == pygame.K_F5:
						FileCopyEngine.execute_copy(global_tui_state, pg_prompt_overwrite)
						continue
					elif event.key == pygame.K_F6 and (pygame.key.get_mods() & pygame.KMOD_CTRL):
						pg_rename_disk_wizard(global_tui_state.get("active_side", "left"))
						continue
					elif event.key == pygame.K_F6:
						pg_rename_item_wizard(global_tui_state.get("active_side", "left"))
						continue
					elif event.key == pygame.K_F7:
						t_s = global_tui_state.get("active_side", "left")
						t_p = global_tui_state[t_s]
						h_i = t_p.get("vfs_handler")
						if t_p.get("is_in_container") and h_i and getattr(h_i, "format_type", "") == "D81":
							pg_d81_partition_wizard(t_s)
						else:
							pg_make_subdir_wizard(t_s)
						continue
					elif event.key in (pygame.K_F8, pygame.K_DELETE):
						FileDeleteEngine.execute_delete(global_tui_state, pg_confirm_delete)
						continue
					elif event.key == pygame.K_g and (pygame.key.get_mods() & pygame.KMOD_CTRL):
						pg_file_info_modal(global_tui_state.get("active_side", "left"))
						continue
					elif event.key in [pygame.K_F2, pygame.K_F9, pygame.K_m] and not (event.key == pygame.K_m and global_tui_state.get("menu_mode") == "PYGAME_VIEWER"):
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
						elif event.key in [pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE]:
							if i_idx < 0 or i_idx >= len(items):
								global_tui_state["menu_mode"] = "PANELS"
								continue
							if "─────" in items[i_idx]:
								continue
							active_side_str = "left" if m_idx == 0 else ("right" if m_idx == 4 else global_tui_state.get("active_side", "left"))
							target_panel = global_tui_state[active_side_str]
							if m_idx == 3 and i_idx == 0:
								global_tui_state["menu_mode"] = "PYGAME_SETTINGS"
							elif m_idx == 2:
								SharedVFSController.run_command_menu(global_tui_state, i_idx, lambda msg: pg_show_copy_progress(1, 1, msg))
								continue
							elif m_idx == 3 and i_idx == 1:
								global_tui_state["dev_inspect_side"] = global_tui_state.get("active_side", "left")
								global_tui_state["dev_selected_row"] = 0
								global_tui_state["menu_mode"] = "PYGAME_DEV_MODE"
							elif m_idx == 3 and i_idx == 3:
								global_tui_state["menu_mode"] = "PYGAME_CREDITS"
								continue
							elif (m_idx == 0 or m_idx == 4) and i_idx == 1 and show_editor:
								h_ed = active_p_dict["vfs_handler"]
								fmt_type = getattr(h_ed, "format_type", "D64")
								start_t = getattr(h_ed, "default_dir_track", 1 if fmt_type == "DNP" else (40 if fmt_type == "D81" else 18))
								start_s = getattr(h_ed, "default_dir_sector", 1 if fmt_type == "DNP" else 0)
								max_t = getattr(h_ed, "max_tracks_limit", 255 if fmt_type == "DNP" else (80 if fmt_type == "D81" else (70 if fmt_type == "D71" else 35)))
								global_tui_state["editor_runtime_context"] = {
									"archive_name": active_p_dict["current_path"].split("//")[-1],
									"format_type": fmt_type,
									"track": start_t,
									"sector": start_s,
									"max_track": max_t,
									"cursor_offset": 0,
									"edit_mode": "NAV",
									"status_msg": f"Sector Editor Active ({fmt_type}). Arrow keys navigation.",
									"vfs_handler": h_ed,
									"buffer": bytearray(h_ed.read_virtual_sector(start_t, start_s))
								}
								global_tui_state["menu_mode"] = "PYGAME_EDITOR"
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "View BAM Editor" in items[i_idx]:
								target_side = "left" if m_idx == 0 else "right"
								m_panel = global_tui_state[target_side]
								h_inst = m_panel.get("vfs_handler")
								if m_panel.get("is_in_container") and h_inst and not m_panel.get("no_sector_editor", False):
									b_trk = getattr(h_inst, "current_dir_track", 40) if getattr(h_inst, "format_type", "") == "D81" else 40
									b_mgr = BAMManager(h_inst, bam_track=b_trk)
									global_tui_state["bam_editor_state"] = {
										"archive_name": m_panel["current_path"].split("//")[-1],
										"format_type": b_mgr.params["format_type"],
										"cursor_track": 1,
										"cursor_sector": 0,
										"top_visible_sector": 0,
										"left_visible_track": 1,
										"max_track": b_mgr.params["max_tracks"],
										"sector_map": b_mgr.params["sector_map"],
										"bam_manager": b_mgr,
										"status_msg": f"BAM Editor Active ({b_mgr.params['format_type']}).",
										"dirty": False,
									}
									global_tui_state["menu_mode"] = "PYGAME_BAM"
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "GCR Stream" in items[i_idx]:
								target_side = "left" if m_idx == 0 else "right"
								m_panel = global_tui_state[target_side]
								h_inst = m_panel.get("vfs_handler")
								if m_panel.get("is_in_container") and h_inst and getattr(h_inst, "format_type", "") == "G64":
									global_tui_state["gcr_viewer_state"] = GCRViewEngine.open(m_panel)
									global_tui_state["menu_mode"] = "PYGAME_GCR"
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Create 1581 Partition" in items[i_idx]:
								target_side = "left" if m_idx == 0 else "right"
								global_tui_state["menu_mode"] = "PANELS"
								pg_d81_partition_wizard(target_side)
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Validate Disk" in items[i_idx]:
								target_side = "left" if m_idx == 0 else "right"
								global_tui_state["menu_mode"] = "PANELS"
								if pg_confirm_delete("Validate Disk? Unclosed splat files will be scratched and BAM rebuilt."):
									_, msg = DiskValidatorEngine.validate_disk(global_tui_state[target_side])
									global_tui_state["command_buffer"] = msg
								else:
									global_tui_state["command_buffer"] = "Validate Disk cancelled."
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Rename Disk / ID" in items[i_idx]:
								target_side = "left" if m_idx == 0 else "right"
								global_tui_state["menu_mode"] = "PANELS"
								pg_rename_disk_wizard(target_side)
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Reorder Files" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								order = DirectoryOrder(global_tui_state["left" if m_idx == 0 else "right"])
								global_tui_state["command_buffer"] = order.run_pygame(screen, font_obj, char_w, char_h, letter_w, pg_confirm_delete)
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Format Disk" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								pg_rename_disk_wizard("left" if m_idx == 0 else "right", do_format=True)
								continue
							elif (m_idx == 0 or m_idx == 4) and "Create Image" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								pg_create_image_wizard("left" if m_idx == 0 else "right")
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Open Disk in VICE" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								disk_v = ViceEngine.mounted_disk(global_tui_state["left" if m_idx == 0 else "right"])
								if disk_v:
									global_tui_state["command_buffer"] = pg_vice_disk_dialog(disk_v)
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Switch to C" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								global_tui_state["command_buffer"] = CPMFileSystem.switch_panel(global_tui_state["left" if m_idx == 0 else "right"])
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Copy CP/M System" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								global_tui_state["command_buffer"] = CPMFileSystem.run_copy_system(
									global_tui_state, "left" if m_idx == 0 else "right", pg_confirm_delete
								)
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Recover CMD Image" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								pg_recovery_dialog("left" if m_idx == 0 else "right")
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Create Archive" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								pg_create_archive_wizard("left" if m_idx == 0 else "right")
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
								id_choices = DiskCopyEngine.get_zipcode_id_choices(global_tui_state, src_side)
								new_id = pg_choose_disk_id(id_choices) if id_choices else None
								if id_choices and new_id is None:
									global_tui_state["command_buffer"] = "Disk image copy cancelled."
									continue
								_, msg = DiskCopyEngine.execute_disk_copy(
									global_tui_state, src_side,
									progress_cb=lambda m: pg_show_copy_progress(1, 1, m),
									disk_id=new_id
								)
								dst_side = "right" if src_side == "left" else "left"
								dst_p = global_tui_state.get(dst_side, {})
								if dst_p.get("is_in_container") and dst_p.get("vfs_handler"):
									dh = dst_p["vfs_handler"]
									if hasattr(dh, "mount"):
										dh.mount()
									if hasattr(dh, "list_directory"):
										res_fl = dh.list_directory()
										if isinstance(res_fl, list):
											dh.file_list = res_fl
									dst_p["file_list"] = getattr(dh, "file_list", [])
									dst_p["free_sectors_count"] = getattr(dh, "free_sectors_count", 0)
									dst_p["disk_label_msg"] = getattr(dh, "disk_label_msg", "")
								global_tui_state["command_buffer"] = msg
								continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Import " in items[i_idx] and "Partition" in items[i_idx]:
								src_side = "left" if m_idx == 0 else "right"
								pt_side = "right" if src_side == "left" else "left"
								global_tui_state["menu_mode"] = "PANELS"
								_, _, imp_ok, imp_lbl = DiskCopyEngine.get_partition_xfer_menu_state(global_tui_state, src_side)
								if not imp_ok:
									global_tui_state["command_buffer"] = f"ALERT: {imp_lbl.strip()}"
									continue
								s_p = global_tui_state[src_side]
								s_it = s_p["file_list"][s_p["highlight_index"]]
								def_nm = os.path.splitext(s_it.get("name", "IMPORT"))[0].upper()[:16]
								form_i = FieldForm()
								name_field = TextField(def_nm, 16, str.upper, lambda char: char not in '\\/:*?"<>|')
								px_i, py_i, pw_i, ph_i = char_w * 11, char_h * 9, char_w * 58, char_h * 10
								chosen_nm = None
								while True:
									form_i.start(px_i, px_i + pw_i)
									pygame.draw.rect(screen, (0, 0, 170), (px_i, py_i, pw_i, ph_i))
									pygame.draw.rect(screen, (255, 255, 255), (px_i, py_i, pw_i, ph_i), 2)
									screen.blit(font_obj.render(" IMPORT DISK IMAGE AS NEW PARTITION", True, (255, 255, 85)), (px_i + char_w * 2, py_i + char_h))
									screen.blit(font_obj.render(f" Source : {s_it.get('name', '')[:38]}", True, (255, 255, 255)), (px_i + char_w * 2, py_i + char_h * 3))
									pygame.draw.rect(screen, (255, 255, 255), (px_i + char_w * 2, py_i + char_h * 5, pw_i - char_w * 4, char_h))
									form_i.put_pygame(screen, font_obj, 0, px_i + char_w * 2, py_i + char_h * 5, f" Partition Name: [ {name_field.show(16)}] ", (0, 0, 0), letter_w, char_h, name_field, True)
									form_i.footer(px_i + char_w * 13, py_i + char_h * 8, " [ENTER] Import | [ESC] Cancel ")
									screen.blit(font_obj.render(" [ENTER] Import | [ESC] Cancel ", True, (170, 255, 255)), (px_i + char_w * 13, py_i + char_h * 8))
									pygame.display.flip()
									aborted_i = False
									for ev_i in pygame.event.get():
										ev_i, _ = form_i.read_pygame(ev_i, letter_w, char_h)
										if ev_i.type == pygame.KEYDOWN:
											if ev_i.key == pygame.K_ESCAPE:
												aborted_i = True
											elif ev_i.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
												chosen_nm = name_field.text.strip()
											else:
												name_field.pygame_key(ev_i)
									if aborted_i or chosen_nm is not None:
										pygame.event.clear()
										break
								if not chosen_nm:
									global_tui_state["command_buffer"] = "Partition import cancelled."
									continue
								_, msg = DiskCopyEngine.import_image_to_partition(
									global_tui_state, pt_side, new_part_name=chosen_nm,
									progress_cb=lambda m: pg_show_copy_progress(1, 1, m)
								)
								global_tui_state["command_buffer"] = msg
								continue

							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and any(k in items[i_idx] for k in ("Create New Partition", "Set Default Partition", "Delete Partition", "Partition Cleanup", "Set Device Number", "Export partition to Disk image")):
								sel_txt = items[i_idx]
								target_side = "left" if m_idx == 0 else "right"
								t_panel = global_tui_state[target_side]
								t_handler = t_panel.get("vfs_handler")
								global_tui_state["menu_mode"] = "PANELS"
								if "Create New Partition" in sel_txt:
									pg_cmd_partition_wizard(target_side)
								elif "Set Device Number" in sel_txt:
									number = pg_choose_device_number(CMDPartitionManager.get_device_number(t_handler))
									if number is None:
										global_tui_state["command_buffer"] = "The device number was not changed."
										continue
									_, msg = CMDPartitionManager.set_device_number(t_handler, number)
									FileCopyEngine._refresh_panel_view(t_panel)
									global_tui_state["command_buffer"] = msg
								elif "Set Default Partition" in sel_txt:
									if not CMDPartitionManager.get_default_choices(t_handler):
										global_tui_state["command_buffer"] = "ALERT: There is no partition to set as the default yet."
										continue
									fl = t_panel.get("file_list", [])
									hi = t_panel.get("highlight_index", 0)
									start_id = fl[hi].get("sector") if fl and hi < len(fl) else None
									new_id = pg_choose_default_partition(t_handler, "SET DEFAULT PARTITION", start_id=start_id)
									if new_id is None:
										global_tui_state["command_buffer"] = "Set Default Partition cancelled."
										continue
									_, msg = CMDPartitionManager.set_default_partition(t_handler, new_id)
									FileCopyEngine._refresh_panel_view(t_panel)
									global_tui_state["command_buffer"] = msg
								elif "Delete Partition" in sel_txt:
									fl = t_panel.get("file_list", [])
									hi = t_panel.get("highlight_index", 0)
									if fl and hi < len(fl) and fl[hi].get("name") not in ("..", "SYSTEM"):
										p_item = fl[hi]
										if pg_confirm_delete(f"Delete partition '{p_item['name']}'?"):
											new_id = None
											if CMDPartitionManager.needs_new_default(t_handler, p_item.get("sector", -1)):
												new_id = pg_choose_default_partition(t_handler, f"DELETING THE DEFAULT '{p_item['name']}': CHOOSE A NEW ONE", exclude_id=p_item["sector"])
												if new_id is None:
													global_tui_state["command_buffer"] = "Delete cancelled: no new default partition was chosen."
													continue
											_, msg = CMDPartitionManager.delete_partition(t_handler, p_item.get("sector", -1), new_id)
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
								elif "Export partition to Disk image" in sel_txt:
									global_tui_state["menu_mode"] = "PANELS"
									fl_e = t_panel.get("file_list", [])
									hi_e = t_panel.get("highlight_index", 0)
									exp_fmt = None
									if fl_e and hi_e < len(fl_e) and fl_e[hi_e].get("type_display") == "41":
										px_e, py_e, pw_e, ph_e = char_w * 14, char_h * 10, char_w * 52, char_h * 7
										pygame.draw.rect(screen, (0, 0, 170), (px_e, py_e, pw_e, ph_e))
										pygame.draw.rect(screen, (255, 255, 255), (px_e, py_e, pw_e, ph_e), 2)
										screen.blit(font_obj.render(" EXPORT 1541 PARTITION FORMAT", True, (255, 255, 85)), (px_e + char_w * 2, py_e + char_h))
										screen.blit(font_obj.render(" [D] Standard .D64  |  [G] GCR .G64  |  [ESC] ", True, (255, 255, 255)), (px_e + char_w * 2, py_e + char_h * 3))
										pygame.display.flip()
										while True:
											for ev_e in pygame.event.get():
												if ev_e.type == pygame.KEYDOWN:
													if ev_e.key == pygame.K_ESCAPE:
														exp_fmt = "CANCEL"
													elif ev_e.key == pygame.K_d:
														exp_fmt = "D64"
													elif ev_e.key == pygame.K_g:
														exp_fmt = "G64"
											if exp_fmt is not None:
												break
									if exp_fmt == "CANCEL":
										global_tui_state["command_buffer"] = "Partition export cancelled."
										continue
									def _pg_overwrite(fn):
										return "REPLACE" if pg_confirm_delete(f"Overwrite existing '{fn}' in destination panel?") else "SKIP"
									_, msg = DiskCopyEngine.export_partition_to_image(
										global_tui_state, target_side, export_ext=exp_fmt,
										confirm_overwrite_fn=_pg_overwrite,
										progress_cb=lambda m: pg_show_copy_progress(1, 1, m)
									)
									global_tui_state["command_buffer"] = msg
									continue
							elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Rescan Directory" in items[i_idx]:
								target_side = "left" if m_idx == 0 else "right"
								global_tui_state["menu_mode"] = "PANELS"
								global_tui_state["command_buffer"] = FileCopyEngine.rescan_panel(
									global_tui_state[target_side], target_side, pg_confirm_delete
								)
								continue
							elif m_idx == 1 and i_idx == 0:
								ledger = target_panel.get("file_list", [])
								h_index = target_panel.get("highlight_index", 0)
								if ledger and h_index < len(ledger):
									sel_file = ledger[h_index]
									if not sel_file.get("is_directory") and not sel_file.get("is_virtual_container"):
										try:
											if target_panel.get("is_in_container") and target_panel.get("vfs_handler") and "vfs_meta" in sel_file:
												vfs_node = sel_file["vfs_meta"]
												FileCopyEngine.take_read_problems(target_panel["vfs_handler"])
												payload = target_panel["vfs_handler"].extract_file_bytes(vfs_node)
												problem = FileCopyEngine.take_read_problems(target_panel["vfs_handler"])
											else:
												full_host_p = os.path.join(target_panel.get("current_path", ""), sel_file["name"])
												problem = ""
												with open(full_host_p, "rb") as f_host:
													payload = f_host.read()
											global_tui_state["viewer_runtime_context"] = {
												"file_name": sel_file["name"],
												"payload": payload,
												"notice": f"WARNING: {problem}" if problem else "",
												"display_mode": "PROMPT",
												"scroll_row": 0,
												"lowercase_toggle": True,
												"reverse_state": False
											}
											global_tui_state["menu_mode"] = "PYGAME_VIEWER"
										except Exception as e:
											global_tui_state["command_buffer"] = f"LOAD FAULT: {str(e)}"
											global_tui_state["menu_mode"] = "PANELS"
									else:
										global_tui_state["menu_mode"] = "PANELS"
								else:
									global_tui_state["menu_mode"] = "PANELS"
								continue
							elif m_idx == 1 and i_idx == 1:
									global_tui_state["menu_mode"] = "PANELS"
									FileCopyEngine.execute_copy(global_tui_state, pg_prompt_overwrite)
									continue
							elif m_idx == 1 and i_idx == 2:
								global_tui_state["menu_mode"] = "PANELS"
								pg_rename_item_wizard(global_tui_state.get("active_side", "left"))
								continue
							elif m_idx == 1 and i_idx == 3:
								global_tui_state["menu_mode"] = "PANELS"
								FileDeleteEngine.execute_delete(global_tui_state, pg_confirm_delete)
								continue
							elif m_idx == 1 and i_idx == 4:
								global_tui_state["menu_mode"] = "PANELS"
								pg_file_info_modal(global_tui_state.get("active_side", "left"))
								continue
							elif m_idx == 1 and "Run in VICE" in items[i_idx]:
								global_tui_state["menu_mode"] = "PANELS"
								pg_run_in_vice(global_tui_state.get("active_side", "left"))
								continue

					elif mm_mode == "PYGAME_VIEWER":
						v_ctx = global_tui_state.get("viewer_runtime_context", {})
						disp_m = v_ctx.get("display_mode", "PROMPT")
						v_ctx["notice"] = ""
						if disp_m == "PROMPT":
							if event.key == pygame.K_ESCAPE:
								global_tui_state["menu_mode"] = "PANELS"
							elif event.key == pygame.K_a:
								v_ctx["display_mode"] = "ASCII"
							elif event.key == pygame.K_p:
								v_ctx["display_mode"] = "PETSCII"
							elif event.key == pygame.K_h:
								v_ctx["display_mode"] = "HEX"
								v_ctx["scroll_row"] = 0
							elif event.key in (pygame.K_b, pygame.K_m):
								v_ctx["notice"] = ProgramViewEngine.open(v_ctx, "BASIC_LIST" if event.key == pygame.K_b else "ML_LIST")
							elif event.key == pygame.K_i:
								v_ctx["notice"] = ProgramViewEngine.import_problem(v_ctx)
								if not v_ctx["notice"]:
									done, v_ctx["notice"] = pg_program_file_wizard(v_ctx, False)
									if done:
										global_tui_state["command_buffer"] = v_ctx["notice"]
										global_tui_state["menu_mode"] = "PANELS"
						else:
							cur_scroll = v_ctx.get("scroll_row", 0)
							max_avail = v_ctx.get("max_computed_rows", 1)
							if event.key == pygame.K_ESCAPE:
								global_tui_state["menu_mode"] = "PANELS"
							elif event.key == pygame.K_c and disp_m == "BASIC_LIST":
								# Lines can take up a different number of rows now, so stay at about the same place
								v_ctx["magazine"] = not v_ctx.get("magazine", True)
								v_ctx["max_computed_rows"] = max(1, len(ProgramViewEngine.rows(v_ctx, v_ctx["program_width"])))
								v_ctx["scroll_row"] = cur_scroll * v_ctx["max_computed_rows"] // max(1, max_avail)
							elif event.key == pygame.K_c and disp_m == "ML_LIST":
								ProgramViewEngine.next_text_codes(v_ctx)
							elif event.key == pygame.K_e and disp_m == "BASIC_LIST":
								_, v_ctx["notice"] = pg_program_file_wizard(v_ctx, True)
							elif event.key == pygame.K_HOME:
								v_ctx["scroll_row"] = 0
							elif event.key == pygame.K_END:
								v_ctx["scroll_row"] = max(0, max_avail - (20 if disp_m == "HEX" else 21))
							elif event.key == pygame.K_c:
								v_ctx["lowercase_toggle"] = not v_ctx.get("lowercase_toggle", True)
							elif event.key in (pygame.K_8, pygame.K_KP8) and disp_m in ("ASCII", "PETSCII"):
								v_ctx["columns"] = 40 if v_ctx.get("columns", 40) == 80 else 80
								v_ctx["scroll_row"] = 0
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
					elif event.key in (pygame.K_SPACE, pygame.K_INSERT):
						fl_s = active_panel.get("file_list", [])
						hi_s = active_panel.get("highlight_index", 0)
						mods_sp = pygame.key.get_mods()
						is_toggle = (event.key == pygame.K_INSERT) or bool(mods_sp & (pygame.KMOD_CTRL | pygame.KMOD_LCTRL | pygame.KMOD_RCTRL))
						if not is_toggle:
							for f_clr in fl_s:
								f_clr.pop("selected", None)
						if 0 <= hi_s < len(fl_s) and fl_s[hi_s].get("name") not in ("..", "SYSTEM"):
							fl_s[hi_s]["selected"] = True if not is_toggle else (not bool(fl_s[hi_s].get("selected")))
							active_panel["_sel_anchor"] = hi_s
						TUIController.process_scrolling_movement(active_panel, "DOWN", (24, 80))
					elif event.key == pygame.K_HOME:
						fl_s = active_panel.get("file_list", [])
						mods_h = pygame.key.get_mods() & (pygame.KMOD_SHIFT | pygame.KMOD_LSHIFT | pygame.KMOD_RSHIFT)
						if mods_h and fl_s:
							anc = active_panel.setdefault("_sel_anchor", active_panel.get("highlight_index", 0))
							lo_r, hi_r = min(anc, 0), max(anc, 0)
							for idx_r, it_r in enumerate(fl_s):
								if it_r.get("name") not in ("..", "SYSTEM"):
									it_r["selected"] = (lo_r <= idx_r <= hi_r)
						else:
							active_panel.pop("_sel_anchor", None)
							for f_clr in fl_s:
								f_clr.pop("selected", None)
						active_panel["highlight_index"] = 0
						active_panel["top_visible_row"] = 0
					elif event.key == pygame.K_END:
						fl_s = active_panel.get("file_list", [])
						mods_e = pygame.key.get_mods() & (pygame.KMOD_SHIFT | pygame.KMOD_LSHIFT | pygame.KMOD_RSHIFT)
						if mods_e and fl_s:
							anc = active_panel.setdefault("_sel_anchor", active_panel.get("highlight_index", 0))
							end_i = len(fl_s) - 1
							lo_r, hi_r = min(anc, end_i), max(anc, end_i)
							for idx_r, it_r in enumerate(fl_s):
								if it_r.get("name") not in ("..", "SYSTEM"):
									it_r["selected"] = (lo_r <= idx_r <= hi_r)
						else:
							active_panel.pop("_sel_anchor", None)
							for f_clr in fl_s:
								f_clr.pop("selected", None)
						if fl_s:
							vis_r = 15 if (active_panel.get("is_in_container") and active_panel.get("disk_label_msg")) else 16
							active_panel["highlight_index"] = len(fl_s) - 1
							active_panel["top_visible_row"] = max(0, len(fl_s) - vis_r)
					elif event.key == pygame.K_UP:
						mods_u = pygame.key.get_mods() & (pygame.KMOD_SHIFT | pygame.KMOD_LSHIFT | pygame.KMOD_RSHIFT)
						fl_s = active_panel.get("file_list", [])
						old_i = active_panel.get("highlight_index", 0)
						TUIController.process_scrolling_movement(active_panel, "UP", (24, 80))
						new_i = active_panel.get("highlight_index", 0)
						if mods_u and fl_s:
							anc = active_panel.setdefault("_sel_anchor", old_i)
							lo_r, hi_r = min(anc, new_i), max(anc, new_i)
							for idx_r, it_r in enumerate(fl_s):
								if it_r.get("name") not in ("..", "SYSTEM"):
									it_r["selected"] = (lo_r <= idx_r <= hi_r)
						else:
							active_panel.pop("_sel_anchor", None)
					elif event.key == pygame.K_DOWN:
						mods_d = pygame.key.get_mods() & (pygame.KMOD_SHIFT | pygame.KMOD_LSHIFT | pygame.KMOD_RSHIFT)
						fl_s = active_panel.get("file_list", [])
						old_i = active_panel.get("highlight_index", 0)
						TUIController.process_scrolling_movement(active_panel, "DOWN", (24, 80))
						new_i = active_panel.get("highlight_index", 0)
						if mods_d and fl_s:
							anc = active_panel.setdefault("_sel_anchor", old_i)
							lo_r, hi_r = min(anc, new_i), max(anc, new_i)
							for idx_r, it_r in enumerate(fl_s):
								if it_r.get("name") not in ("..", "SYSTEM"):
									it_r["selected"] = (lo_r <= idx_r <= hi_r)
						else:
							active_panel.pop("_sel_anchor", None)
					elif event.key == pygame.K_PAGEUP:
						for _ in range(16):
							TUIController.process_scrolling_movement(active_panel, "UP", (24, 80))
					elif event.key == pygame.K_PAGEDOWN:
						for _ in range(16):
							TUIController.process_scrolling_movement(active_panel, "DOWN", (24, 80))
					elif event.key == pygame.K_ESCAPE:
						if active_panel.get("is_in_container"):
							SharedVFSController.leave_container(active_panel)
							global_tui_state["command_buffer"] = "VFS Dropped: Returned cleanly to host filesystem views."
						continue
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


