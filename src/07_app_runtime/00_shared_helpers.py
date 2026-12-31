def install_library(module_name, pip_package_name):
	"""Installs a library with pip and loads it. Raises an exception if that does not work."""
	global pygame
	import importlib
	subprocess.check_call([sys.executable, "-m", "pip", "install", pip_package_name])
	importlib.invalidate_caches()
	module = __import__(module_name)
	if module_name == "pygame":
		pygame = module

def tui_offer_pygame_install(stdscr, app_state):
	"""Asks to install pygame when the graphical mode is chosen without it. Returns True if it can be used now."""
	if getattr(sys, "frozen", False): # The standalone program has no pip
		app_state["command_buffer"] = "ALERT: The graphical mode is not available in this copy."
		return False
	if not tui_confirm_delete(stdscr, "Pygame is not installed. Install it now?", "INSTALL PYGAME"):
		app_state["command_buffer"] = "Pygame was not installed. Staying in text mode."
		return False

	# Leave the text screen while pip runs, so that its messages can be read
	curses.def_prog_mode()
	curses.endwin()
	try:
		print("\n Installing pygame...\n", flush=True)
		install_library("pygame", OPTIONAL_LIBS["pygame"])
		app_state["command_buffer"] = "Pygame was installed."
		return True
	except Exception as err:
		print(f"\n The installation did not work: {str(err)}")
		input(" Press ENTER to go back to text mode: ")
		app_state["command_buffer"] = "ALERT: Pygame could not be installed. Staying in text mode."
		return False
	finally:
		curses.reset_prog_mode()
		curses.curs_set(0)
		stdscr.clear()
		stdscr.refresh()

def verify_and_bootstrap_dependencies():
	"""Offers to install missing libraries. Only a missing mandatory one stops the program.
	Pygame is only asked about if the graphical mode is the saved mode; Settings asks when it is switched on."""
	if getattr(sys, "frozen", False):
		return
	wanted = dict(MANDATORY_LIBS)
	if ConfigurationManager.load_application_settings().get("visual_mode") == "PETSCII":
		wanted.update(OPTIONAL_LIBS)
	for module_name, pip_package_name in wanted.items():
		try:
			__import__(module_name)
			continue
		except ImportError:
			required = module_name in MANDATORY_LIBS
		if required:
			print(f"\n SYSTEM CONFIGURATION WARNING: The '{module_name}' library is required.")
		else:
			print(f"\n The '{module_name}' library is not installed. It is only needed for the graphical mode.")
		is_interactive = hasattr(sys.stdin, "isatty") and sys.stdin.isatty() and hasattr(sys.stdout, "isatty") and sys.stdout.isatty()
		installed = False
		if not is_interactive:
			print(" Automatic installation is unavailable because this session is not running in an interactive terminal.")
		elif input(f" Install '{pip_package_name}' via pip right now? (y/n): ").strip().lower() == "y":
			try:
				install_library(module_name, pip_package_name)
				installed = True
			except Exception as err:
				print(f"\n AUTOMATED INSTALLATION ROUTINE FAILED: {str(err)}")
				if not required:
					input(" Press ENTER to continue in text mode: ")
		if required and not installed:
			sys.exit(1)

def tui_prompt_overwrite(stdscr, filename):
	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 56, 7
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)
	stdscr.attron(curses.color_pair(4))
	for r in range(box_h):
		stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
	stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
	stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
	stdscr.addstr(sy + 1, sx + 2, f"DUPLICATE FILE: '{filename[:32]}'", curses.A_BOLD)
	stdscr.addstr(sy + 3, sx + 2, "File already exists in destination panel.")
	stdscr.addstr(sy + 5, sx + 2, " [R] Replace   [S] Skip   [ESC/C] Cancel ", curses.A_REVERSE)
	stdscr.attroff(curses.color_pair(4))
	stdscr.refresh()
	while True:
		k = stdscr.getch()
		if k in (ord('r'), ord('R')): return "REPLACE"
		if k in (ord('s'), ord('S')): return "SKIP"
		if k in (27, ord('c'), ord('C')): return "CANCEL"
		
def tui_show_copy_progress(stdscr, cur_num, total_num, filename):
	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 54, 6
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)
	stdscr.attron(curses.color_pair(4))
	for r in range(box_h):
		stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
	stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
	stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
	stdscr.addstr(sy + 1, sx + 2, f"COPYING FILE ({cur_num} OF {total_num})", curses.A_BOLD)
	stdscr.addstr(sy + 3, sx + 2, f"Copying: {str(filename)[:38]}")
	stdscr.addstr(sy + 4, sx + 2, "Please wait...")
	stdscr.attroff(curses.color_pair(4))
	stdscr.refresh()

def tui_confirm_delete(stdscr, prompt_text, title=None):
	import textwrap
	max_y, max_x = stdscr.getmaxyx()
	wrap_w = min(max_x - 8, 68)
	lines = textwrap.wrap(str(prompt_text), width=max(30, wrap_w)) or [""]
	box_w = min(max_x - 4, max(54, max(len(l) for l in lines) + 6))
	box_h = 6 + len(lines)
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)
	title = title or "WARNING / CONFIRM" if title or str(prompt_text).lower().startswith("warning") else "CONFIRM DELETE"
	stdscr.attron(curses.color_pair(4))
	for r in range(box_h):
		stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
	stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
	stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
	stdscr.addstr(sy + 1, sx + 2, title, curses.A_BOLD)
	for idx_l, l_txt in enumerate(lines):
		stdscr.addstr(sy + 3 + idx_l, sx + 2, l_txt[:box_w - 4])
	stdscr.addstr(sy + 4 + len(lines), sx + 2, " [Y] Yes      [N / ESC] No ", curses.A_REVERSE)
	stdscr.attroff(curses.color_pair(4))
	stdscr.refresh()
	while True:
		k = stdscr.getch()
		if k in (ord('y'), ord('Y')): return True
		if k in (27, ord('n'), ord('N')): return False

def tui_create_image_wizard(stdscr, app_state, target_side):
	panel = app_state[target_side]
	all_specs, free_b, _ = ImageCreatorEngine.get_all_formats_with_fit(panel)

	fmt_idx = next((i for i, s in enumerate(all_specs) if s["can_fit"]), 0)
	active_field = 0
	form = FieldForm()
	name_field = TextField("", 24, allowed=lambda char: char not in '\\/:*?"<>|')
	label_field = TextField("NEW DISK", 16, str.upper)
	id_field = TextField("2A", 2, str.upper)
	max_dnp_init = min(255, max(2, free_b // 65536))
	dnp_tracks = max_dnp_init
	size_field = TextField("20MB", 8, str.upper, lambda char: char.isdigit() or char in "KMGB")
	res_field = TextField("384", 5, allowed=str.isdigit)
	dev_field = TextField("12", 2, allowed=str.isdigit)
	dhd_dynamic = True
	err_msg = ""

	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 68, 18
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)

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

		form.start(sx, sx + box_w)
		stdscr.attron(curses.color_pair(4))
		for r in range(box_h):
			if r == 0:
				stdscr.addstr(sy + r, sx, "┌" + "─" * (box_w - 2) + "┐")
			elif r == box_h - 1:
				stdscr.addstr(sy + r, sx, "└" + "─" * (box_w - 2) + "┘")
			else:
				stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")

		stdscr.addstr(sy + 1, sx + 3, f"CREATE DISK IMAGE ({target_side.upper()} PANEL)", curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 2, "─" * (box_w - 4))

		for idx, (f_id, txt, field) in enumerate(rows):
			if not can_fit and f_id != 0:
				attr = curses.color_pair(4) | curses.A_DIM
			elif active_field == f_id:
				attr = curses.color_pair(3)
			else:
				attr = curses.color_pair(4)
			form.put_text(
				stdscr, f_id if can_fit or f_id == 0 else None, sx + 3, sy + 4 + idx,
				f"{txt:<{box_w - 6}}"[:box_w - 6], attr, field, active_field == f_id,
			)

		if not can_fit:
			stdscr.addstr(sy + 12, sx + 3, f"{spec['req_text']:<{box_w - 6}}"[:box_w - 6], curses.color_pair(2) | curses.A_BOLD)
		elif spec.get("cpm"):
			stdscr.addstr(sy + 12, sx + 3, ImageCreatorEngine.CPM_HINT)
		elif ext == "DHD" and int(res_field.text or "0") < 384:
			stdscr.addstr(sy + 12, sx + 3, "Warning: < 384 reserved blocks may fail in VICE.", curses.color_pair(4) | curses.A_BOLD)
		if err_msg:
			stdscr.addstr(sy + 13, sx + 3, f"{err_msg:<{box_w - 6}}"[:box_w - 6], curses.color_pair(2) | curses.A_BOLD)

		footer = " [UP/DN] Field | [L/R] Opt | [ENTER] Create | [ESC] Cancel "
		stdscr.addstr(sy + 15, sx + max(2, (box_w - len(footer)) // 2), footer[:box_w - 4], curses.A_REVERSE)
		form.footer(sx + max(2, (box_w - len(footer)) // 2), sy + 15, footer)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k, clicked = form.read_text(stdscr)
		if clicked is not None:
			active_field = clicked
		if k < 0:
			continue
		err_msg = ""
		if k == 27:
			app_state["command_buffer"] = "Create Image cancelled."
			return False
		if k == curses.KEY_UP:
			cur_pos = valid_fields.index(active_field)
			active_field = valid_fields[(cur_pos - 1) % len(valid_fields)]
		elif k == curses.KEY_DOWN:
			cur_pos = valid_fields.index(active_field)
			active_field = valid_fields[(cur_pos + 1) % len(valid_fields)]
		elif active_field == 0 and k in (curses.KEY_LEFT, curses.KEY_RIGHT, 32):
			fmt_idx = (fmt_idx + (-1 if k == curses.KEY_LEFT else 1)) % len(all_specs)
			if all_specs[fmt_idx]["ext"] == "DNP":
				dnp_tracks = min(255, max(2, free_b // 65536))
		elif not can_fit:
			if k in (10, 13):
				err_msg = spec["req_text"]
			continue
		elif active_field == 4 and ext == "DNP" and k in (curses.KEY_LEFT, curses.KEY_RIGHT, 32):
			max_t = min(255, max(2, free_b // 65536))
			if k == curses.KEY_LEFT:
				dnp_tracks = max_t if dnp_tracks <= 2 else (dnp_tracks - 1)
			else:
				dnp_tracks = 2 if dnp_tracks >= max_t else (dnp_tracks + 1)
		elif active_field == 5 and ext == "DHD" and k in (curses.KEY_LEFT, curses.KEY_RIGHT):
			cur_s = (int(res_field.text or "384") // 128) * 128
			cur_s = max(0, cur_s + (-128 if k == curses.KEY_LEFT else 128))
			res_field.text = str(cur_s)
		elif active_field == 6 and ext == "DHD" and k in (curses.KEY_LEFT, curses.KEY_RIGHT, 32):
			dhd_dynamic = not dhd_dynamic
		elif k in (10, 13):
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
				res_val = (int(res_field.text or "384") // 128) * 128
				dev_val = CMDPartitionManager.parse_device_number(dev_field.text)
				if dev_val is None:
					err_msg = "ERROR: The device number must be 8 to 29."
					continue
				img_bytes = None

			raw_fn += ext_dot
			if panel.get("is_in_container") and panel.get("vfs_handler"):
				if img_bytes is None:
					img_bytes = ImageCreatorEngine.build_cmd_container_bytes("DHD", lbl, blocks_val, res_val, device=dev_val)
				cbm_nm, _ = FileCopyEngine.sanitize_for_cbm_vfs(raw_fn, False, "PRG")
				ok, msg = panel["vfs_handler"].write_file(cbm_nm, img_bytes, "PRG")
				app_state["command_buffer"] = msg
			else:
				out_path = os.path.join(panel["current_path"], raw_fn)
				if os.path.exists(out_path) and tui_prompt_overwrite(stdscr, raw_fn) != "REPLACE":
					app_state["command_buffer"] = "Create Image skipped."
					return False
				if ext == "DHD":
					total_b = ImageCreatorEngine.write_dhd_to_file(
						out_path, lbl, blocks_val, res_val,
						dynamic=dhd_dynamic,
						device=dev_val,
						progress_cb=lambda msg: tui_show_copy_progress(stdscr, 1, 1, msg)
					)
					app_state["command_buffer"] = f"SUCCESS: Created '{raw_fn}' ({total_b} bytes on disk)."
				else:
					with open(out_path, "wb") as f_out:
						f_out.write(img_bytes)
					app_state["command_buffer"] = f"SUCCESS: Created '{raw_fn}' ({len(img_bytes)} bytes)."

			FileCopyEngine._refresh_panel_view(panel)
			return True
		else:
			field = next((row[2] for row in rows if row[0] == active_field), None)
			if field:
				field.text_key(k)

DISK_ID_CHOICE_TITLE = "THIS ZIPCODE HAS TWO DIFFERENT DISK IDS"
DISK_ID_CHOICE_TEXT = (
	"A .D64 can only hold one ID. The one you choose is written to",
	"track 18 sector 0 and is also used as the sector header ID.",
	"Software that checks the disk ID usually needs the first one.",
)

def tui_choose_default_partition(stdscr, handler, title, start_id=None, exclude_id=None):
	"""Lets the user pick the partition the drive starts in. Returns its id, or None if cancelled."""
	choices = CMDPartitionManager.get_default_choices(handler, exclude_id)
	if not choices:
		return None
	ids = [c[0] for c in choices]
	current = getattr(handler, "default_partition_id", None)
	sel = ids.index(start_id) if start_id in ids else ids.index(current) if current in ids else 0
	vis, top = 10, 0
	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 66, 18
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)
	while True:
		top = max(0, min(top, sel), sel - vis + 1)
		stdscr.attron(curses.color_pair(4))
		for r in range(1, box_h - 1):
			stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
		stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
		stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
		stdscr.addstr(sy + 1, sx + 3, title[:box_w - 6], curses.color_pair(4) | curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 2, "─" * (box_w - 4))
		for row, (_, txt) in enumerate(choices[top : top + vis]):
			attr = curses.color_pair(3) if top + row == sel else curses.color_pair(4)
			stdscr.addstr(sy + 4 + row, sx + 3, f" {txt:<{box_w - 7}}"[:box_w - 6], attr)
		stdscr.addstr(sy + 14, sx + 3, f" {sel + 1} of {len(choices)}" + ("   (> = current default)" if current in ids else ""))
		footer = " [UP/DN] Select | [ENTER] Set as Default | [ESC] Cancel "
		stdscr.addstr(sy + 16, sx + (box_w - len(footer)) // 2, footer, curses.A_REVERSE)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k = stdscr.getch()
		if k == 27:
			return None
		if k in (10, 13):
			return ids[sel]
		if k == curses.KEY_UP:
			sel = max(0, sel - 1)
		elif k == curses.KEY_DOWN:
			sel = min(len(ids) - 1, sel + 1)
		elif k == curses.KEY_PPAGE:
			sel = max(0, sel - vis)
		elif k == curses.KEY_NPAGE:
			sel = min(len(ids) - 1, sel + vis)

def tui_choose_disk_id(stdscr, choices):
	"""Asks which of a 4-pack's two disk IDs the .D64 gets. Returns the ID bytes, or None if cancelled."""
	sel = 0
	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 66, 14
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)
	while True:
		stdscr.attron(curses.color_pair(4))
		for r in range(1, box_h - 1):
			stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
		stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
		stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
		stdscr.addstr(sy + 1, sx + 3, DISK_ID_CHOICE_TITLE, curses.color_pair(4) | curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 2, "─" * (box_w - 4))
		for row, txt in enumerate(DISK_ID_CHOICE_TEXT):
			stdscr.addstr(sy + 3 + row, sx + 3, txt)
		for row, (_, txt) in enumerate(choices):
			attr = curses.color_pair(3) if row == sel else curses.color_pair(4)
			stdscr.addstr(sy + 8 + row, sx + 3, f" {txt:<{box_w - 7}}"[:box_w - 6], attr)
		footer = " [UP/DN] Select | [ENTER] Copy with this ID | [ESC] Cancel "
		stdscr.addstr(sy + 12, sx + (box_w - len(footer)) // 2, footer, curses.A_REVERSE)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k = stdscr.getch()
		if k == 27:
			return None
		if k in (10, 13):
			return choices[sel][0]
		if k == curses.KEY_UP:
			sel = max(0, sel - 1)
		elif k == curses.KEY_DOWN:
			sel = min(len(choices) - 1, sel + 1)

def tui_choose_device_number(stdscr, current):
	"""Asks for the device number a CMD HD starts with. Returns it, or None if cancelled."""
	form, field, message = FieldForm(), TextField(str(current), 2, allowed=str.isdigit), ""
	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 72, 13
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)
	while True:
		form.start(sx, sx + box_w)
		stdscr.attron(curses.color_pair(4))
		for r in range(1, box_h - 1):
			stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
		stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
		stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
		stdscr.addstr(sy + 1, sx + 3, "SET DEVICE NUMBER", curses.color_pair(4) | curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 2, "─" * (box_w - 4))
		line = f" Device Number : [ {field.show(2)}] (8-29) "
		form.put_text(stdscr, 0, sx + 3, sy + 4, f"{line:<{box_w - 6}}", curses.color_pair(3), field, True)
		for row, txt in enumerate(CMDPartitionManager.DEVICE_NOTES):
			stdscr.addstr(sy + 6 + row, sx + 3, txt, curses.color_pair(4))
		if message:
			stdscr.addstr(sy + 9, sx + 3, message, curses.color_pair(2) | curses.A_BOLD)
		footer = " [ENTER] Save | [ESC] Cancel "
		stdscr.addstr(sy + 11, sx + (box_w - len(footer)) // 2, footer, curses.A_REVERSE)
		form.footer(sx + (box_w - len(footer)) // 2, sy + 11, footer)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k, _ = form.read_text(stdscr)
		if k < 0:
			continue
		message = ""
		if k == 27:
			return None
		if k in (10, 13):
			number = CMDPartitionManager.parse_device_number(field.text)
			if number is not None:
				return number
			message = "ERROR: Enter a number from 8 to 29."
		else:
			field.text_key(k)

def tui_cmd_partition_wizard(stdscr, app_state, target_side):
	panel = app_state[target_side]
	handler = panel.get("vfs_handler")
	if not CMDPartitionManager.is_cmd_pt_view(panel):
		return False

	allowed = CMDPartitionManager.get_allowed_types(handler)
	tot_free, max_gap = CMDPartitionManager.get_free_space_summary(handler)
	if max_gap < 2:
		app_state["command_buffer"] = "ALERT: No contiguous free CBM blocks left in partition table."
		return False

	max_nat_cbm = min(65280, (max_gap // 256) * 256)
	t_idx, active_field = 0, 0
	form = FieldForm()
	name_field = TextField("", 16, str.upper)
	size_field = TextField(str(max(512, max_nat_cbm)), 8, allowed=str.isdigit)
	err_msg = ""

	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 66, 16
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)

	while True:
		spec = allowed[t_idx]
		fixed_b = spec["fixed_cbm"]
		is_nat = (spec["short"] == "NAT")
		max_field = 1 if fixed_b is not None else 2
		active_field = min(active_field, max_field)

		form.start(sx, sx + box_w)
		stdscr.attron(curses.color_pair(4))
		for r in range(box_h):
			if r == 0:
				stdscr.addstr(sy + r, sx, "┌" + "─" * (box_w - 2) + "┐")
			elif r == box_h - 1:
				stdscr.addstr(sy + r, sx, "└" + "─" * (box_w - 2) + "┘")
			else:
				stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")

		stdscr.addstr(sy + 1, sx + 3, f"CREATE CMD PARTITION ({getattr(handler, 'format_type', '')})", curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 3, f"Free: {tot_free} CBM blks | Max Gap: {max_gap} CBM blks")
		stdscr.addstr(sy + 3, sx + 2, "─" * (box_w - 4))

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
			attr = curses.color_pair(3) if active_field == f_id else curses.color_pair(4)
			form.put_text(stdscr, f_id if f_id <= max_field else None, sx + 3, sy + 5 + idx, f"{txt:<{box_w - 6}}"[:box_w - 6], attr, field, active_field == f_id)

		if err_msg:
			stdscr.addstr(sy + 10, sx + 3, f"{err_msg:<{box_w - 6}}"[:box_w - 6], curses.color_pair(2) | curses.A_BOLD)

		footer = " [UP/DN] Field | [L/R] Adjust | [ENTER] Create | [ESC] Cancel "
		stdscr.addstr(sy + 13, sx + max(2, (box_w - len(footer)) // 2), footer[:box_w - 4], curses.A_REVERSE)
		form.footer(sx + max(2, (box_w - len(footer)) // 2), sy + 13, footer)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k, clicked = form.read_text(stdscr)
		if clicked is not None:
			active_field = clicked
		if k < 0:
			continue
		err_msg = ""
		if k == 27:
			app_state["command_buffer"] = "Create Partition cancelled."
			return False
		if k == curses.KEY_UP:
			active_field = (active_field - 1) % (max_field + 1)
		elif k == curses.KEY_DOWN:
			active_field = (active_field + 1) % (max_field + 1)
		elif active_field == 0 and k in (curses.KEY_LEFT, curses.KEY_RIGHT, 32):
			t_idx = (t_idx + (-1 if k == curses.KEY_LEFT else 1)) % len(allowed)
			new_short = allowed[t_idx]["short"]
			if new_short == "NAT":
				size_field.text = str(max(512, max_nat_cbm))
			elif allowed[t_idx]["fixed_cbm"] is None:
				size_field.text = str(min(256, max_gap))
		elif active_field == 2 and is_nat and k in (curses.KEY_LEFT, curses.KEY_RIGHT, 32):
			if max_nat_cbm >= 512:
				cur_cbm = max(512, min(max_nat_cbm, (int(size_field.text or str(max_nat_cbm)) // 256) * 256))
				if k == curses.KEY_LEFT:
					cur_cbm = max_nat_cbm if cur_cbm <= 512 else (cur_cbm - 256)
				else:
					cur_cbm = 512 if cur_cbm >= max_nat_cbm else (cur_cbm + 256)
				size_field.text = str(cur_cbm)
		elif k in (10, 13):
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
			app_state["command_buffer"] = msg
			return True
		elif rows[active_field][2]:
			rows[active_field][2].text_key(k)

def tui_make_subdir_wizard(stdscr, app_state, target_side):
	panel = app_state[target_side]
	mode = SubdirCreatorEngine.get_panel_mkdir_mode(panel)
	if mode is None:
		app_state["command_buffer"] = "ALERT: Subdirectories are only supported on Host OS, Native (DNP), and 1581 (D81)."
		return False

	# 1581 (D81): hand off directly to the existing 1581 Virtual Partition Architect
	if mode == "D81":
		app_state["menu_mode"] = "MENU"
		app_state["active_menu_header_idx"] = 0 if target_side == "left" else 4
		app_state["active_menu_item_idx"] = 3
		return "LAUNCH_D81_WIZARD"

	max_len = 16 if mode == "DNP" else 48
	title_lbl = "CREATE NATIVE SUBDIRECTORY (DNP)" if mode == "DNP" else "CREATE HOST OS FOLDER"
	form = FieldForm()
	name_field = TextField("", max_len, str.upper if mode == "DNP" else None, lambda char: char not in '\\/:*?"<>|', wide=mode != "DNP")
	err_msg = ""

	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 62, 11
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)

	while True:
		form.start(sx, sx + box_w)
		stdscr.attron(curses.color_pair(4))
		for r in range(box_h):
			if r == 0:
				stdscr.addstr(sy + r, sx, "┌" + "─" * (box_w - 2) + "┐")
			elif r == box_h - 1:
				stdscr.addstr(sy + r, sx, "└" + "─" * (box_w - 2) + "┘")
			else:
				stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")

		stdscr.addstr(sy + 1, sx + 3, title_lbl, curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 2, "─" * (box_w - 4))
		form.put_text(stdscr, 0, sx + 3, sy + 4, f" Folder Name : [ {name_field.show(36)}] ", curses.color_pair(3), name_field, True)
		if err_msg:
			stdscr.addstr(sy + 6, sx + 3, f"{err_msg:<{box_w - 6}}"[:box_w - 6], curses.color_pair(2) | curses.A_BOLD)

		footer = " [ENTER] Create | [ESC] Cancel "
		stdscr.addstr(sy + 8, sx + max(2, (box_w - len(footer)) // 2), footer, curses.A_REVERSE)
		form.footer(sx + max(2, (box_w - len(footer)) // 2), sy + 8, footer)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k, _ = form.read_text(stdscr)
		if k < 0:
			continue
		err_msg = ""
		if k == 27:
			app_state["command_buffer"] = "Make Subdir cancelled."
			return False
		elif k in (10, 13):
			raw_nm = name_field.text.strip()
			if mode == "DNP":
				ok, msg = SubdirCreatorEngine.create_dnp_subdir(panel.get("vfs_handler"), raw_nm)
			else:
				ok, msg = SubdirCreatorEngine.create_host_subdir(panel, raw_nm)
			if not ok:
				err_msg = msg
				continue
			FileCopyEngine.refresh_after_host_change(app_state, target_side)
			if panel.get("vfs_handler"):
				panel["free_sectors_count"] = getattr(panel["vfs_handler"], "free_sectors_count", panel.get("free_sectors_count", 0))
			app_state["command_buffer"] = msg
			return True
		else:
			name_field.text_key(k)

def tui_show_archive_progress(stdscr, cur_num, total_num, text):
	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 54, 5
	sx, sy = max(0, (max_x - box_w) // 2), max(0, (max_y - box_h) // 2)
	stdscr.attron(curses.color_pair(4))
	stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
	for r in range(1, box_h - 1):
		stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
	stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
	stdscr.addstr(sy + 1, sx + 2, f"MAKING ARCHIVE ({cur_num} OF {total_num})", curses.A_BOLD)
	stdscr.addstr(sy + 3, sx + 2, f"{str(text)[:32]} - please wait...")
	stdscr.attroff(curses.color_pair(4))
	stdscr.refresh()

def tui_create_archive_wizard(stdscr, app_state, target_side):
	"""The Make Archive pop-up: pick a type, type a name, and the archive is made in this panel from the other one."""
	import textwrap
	panel = app_state[target_side]
	info = ArchiveCreateEngine.get_dialog(app_state, target_side)
	rows, sel = info["rows"], info["first_row"]
	name_field, message = TextField(info["name"], 255, allowed=ArchiveCreateEngine.is_name_char), ""
	form = FieldForm()
	box_w, box_h = 68, 21
	max_y, max_x = stdscr.getmaxyx()
	sx, sy = max(0, (max_x - box_w) // 2), max(0, (max_y - box_h) // 2)

	while True:
		form.start(sx + 1, sx + box_w - 1)
		stdscr.attron(curses.color_pair(4))
		stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
		for r in range(1, box_h - 1):
			stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
		stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
		stdscr.addstr(sy + 1, sx + 3, f"MAKE ARCHIVE IN {target_side.upper()} PANEL", curses.color_pair(4) | curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 3, info["source_text"][:box_w - 6])
		stdscr.addstr(sy + 3, sx + 3, info["free_text"][:box_w - 6])
		stdscr.addstr(sy + 4, sx + 2, "─" * (box_w - 4))
		for idx, row in enumerate(rows):
			attr = curses.color_pair(3) if idx == sel else curses.color_pair(4)
			mark = " " if row["enabled"] else "x"
			form.put_text(stdscr, idx, sx + 3, sy + 5 + idx, f" {mark} {row['label']:<{box_w - 10}} ", attr if row["enabled"] else attr | curses.A_DIM)
		stdscr.addstr(sy + 13, sx + 2, "─" * (box_w - 4))
		note = message or rows[sel]["note"]
		note_attr = curses.color_pair(2) | curses.A_BOLD if message else curses.color_pair(4)
		for idx, line in enumerate(textwrap.wrap(note, box_w - 8)[:3]):
			stdscr.addstr(sy + 14 + idx, sx + 3, line, note_attr)
		form.put_text(stdscr, -1, sx + 3, sy + 17, f" Name : [ {name_field.show(47)}] ", curses.color_pair(3), name_field, True)
		footer = " [UP/DN] Type | [ENTER] Make archive | [ESC] Cancel "
		stdscr.addstr(sy + 19, sx + (box_w - len(footer)) // 2, footer, curses.A_REVERSE)
		form.footer(sx + (box_w - len(footer)) // 2, sy + 19, footer)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k, clicked = form.read_text(stdscr)
		if clicked is not None and clicked >= 0:
			sel, message = clicked, ""
		if k < 0 or k > 0x1FF:
			continue
		message = ""
		if k == 27:
			app_state["command_buffer"] = "Create Archive cancelled."
			return False
		if k == curses.KEY_UP:
			sel = (sel - 1) % len(rows)
		elif k == curses.KEY_DOWN:
			sel = (sel + 1) % len(rows)
		elif k in (10, 13, 459, curses.KEY_ENTER):
			if not rows[sel]["enabled"]:
				message = rows[sel]["note"]
				continue
			done, result = ArchiveCreateEngine.create(
				app_state, target_side, rows[sel]["key"], name_field.text,
				lambda file_name: tui_prompt_overwrite(stdscr, file_name),
				lambda text: tui_confirm_delete(stdscr, text),
				lambda cur, total, text: tui_show_archive_progress(stdscr, cur, total, text),
			)
			if done or not result.startswith("ERROR"):
				app_state["command_buffer"] = result
				return done
			message = result
		else:
			name_field.limit = ArchiveCreateEngine.max_name_length(rows[sel]["key"], panel)
			name_field.text_key(k)

def tui_program_file_wizard(stdscr, app_state, v_ctx, export):
	"""Asks for the name of an exported listing or a converted program, and writes the file. Returns (done, message)."""
	import textwrap
	info = ProgramViewEngine.get_dialog(app_state, v_ctx, export)
	targets, at, message = info["targets"], 0, ""
	name_field, form = TextField(info["name"], 255, allowed=ArchiveCreateEngine.is_name_char), FieldForm()
	if not targets:
		return False, "There is no folder or disk image that can be written to in either panel."
	box_w, box_h = 68, 17
	max_y, max_x = stdscr.getmaxyx()
	sx, sy = max(0, (max_x - box_w) // 2), max(0, (max_y - box_h) // 2)
	stdscr.timeout(100)

	while True:
		name_field.set_limit(ProgramViewEngine.name_limit(targets[at], export))
		form.start(sx + 1, sx + box_w - 1)
		stdscr.attron(curses.color_pair(4))
		stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
		for r in range(1, box_h - 1):
			stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
		stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
		stdscr.addstr(sy + 1, sx + 3, info["title"], curses.color_pair(4) | curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 2, "─" * (box_w - 4))
		for idx, line in enumerate([row for note in info["notes"] for row in textwrap.wrap(note, box_w - 8)][:3]):
			stdscr.addstr(sy + 3 + idx, sx + 3, line)
		form.put_text(stdscr, 7, sx + 3, sy + 7, f"Goes to  {ProgramViewEngine.target_text(targets[at])}"[:box_w - 6], curses.color_pair(4))
		form.put_text(stdscr, 9, sx + 3, sy + 9, f" Name : [ {name_field.show(47)}] ", curses.color_pair(3), name_field, True)
		saved_as = ProgramViewEngine.final_name(name_field.text, targets[at], export) if name_field.text.strip() else ""
		for idx, line in enumerate(textwrap.wrap(message or f"Will be saved as: {saved_as}", box_w - 8)[:3]):
			stdscr.addstr(sy + 11 + idx, sx + 3, line, curses.color_pair(2) | curses.A_BOLD if message else curses.color_pair(4))
		footer = " [ENTER] Save |" + (" [TAB] Other place |" if len(targets) > 1 else "") + " [ESC] Cancel "
		stdscr.addstr(sy + 15, sx + (box_w - len(footer)) // 2, footer, curses.A_REVERSE)
		form.footer(sx + (box_w - len(footer)) // 2, sy + 15, footer)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k, clicked = form.read_text(stdscr)
		if clicked == 7:
			k = 9
		if k < 0 or k > 0x1FF:
			continue
		message = ""
		if k == 27:
			return False, "Export cancelled." if export else "Convert cancelled."
		if k == 9:
			at = (at + 1) % len(targets)
		elif k in (10, 13, 459, curses.KEY_ENTER):
			done, message = ProgramViewEngine.save(
				app_state, v_ctx, export, name_field.text, targets[at],
				lambda file_name: tui_prompt_overwrite(stdscr, file_name),
			)
			if done:
				return True, message
			stdscr.erase()
		else:
			name_field.text_key(k)

def tui_browse_vice(stdscr, path):
	"""Lets the user go to the folder with x64sc. Returns that folder, or "" if cancelled."""
	browser, message = ViceBrowser(ViceEngine.browse_start(path)), ""
	box_w, box_h = 68, 22 # As large as the settings window, which it covers
	max_y, max_x = stdscr.getmaxyx()
	sx, sy = max(0, (max_x - box_w) // 2), max(0, (max_y - box_h) // 2)
	height = box_h - 8
	while True:
		stdscr.attron(curses.color_pair(4))
		stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
		for r in range(1, box_h - 1):
			stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
		stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
		stdscr.addstr(sy + 1, sx + 3, "GO TO THE FOLDER WITH X64SC", curses.color_pair(4) | curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 3, browser.title(box_w - 6))
		stdscr.addstr(sy + 3, sx + 2, "─" * (box_w - 4))
		top, shown = browser.visible(height)
		for idx, (label, kind, _) in enumerate(shown):
			attr = curses.color_pair(3) if top + idx == browser.at else curses.color_pair(4) | (curses.A_BOLD if kind == "USE" else 0)
			# Letters that this terminal can't show must not stop the list
			safe = label.encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8", "replace")
			stdscr.addstr(sy + 4 + idx, sx + 3, f" {safe[:box_w - 8]:<{box_w - 8}} ", attr)
		stdscr.addstr(sy + box_h - 4, sx + 3, message[:box_w - 6], curses.color_pair(4) | curses.A_BOLD)
		footer = " [UP/DN] Move | [ENTER] Open or pick | [ESC] Cancel "
		stdscr.addstr(sy + box_h - 2, sx + (box_w - len(footer)) // 2, footer, curses.A_REVERSE)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k = EditorMouse.text_getch(stdscr)
		if k == getattr(curses, "KEY_MOUSE", 409):
			try:
				_, x, y, _, bstate = curses.getmouse()
			except Exception:
				continue
			kinds = EditorMouse.text_kinds(bstate)
			if "wheel_up" in kinds or "wheel_down" in kinds:
				browser.move(-3 if "wheel_up" in kinds else 3)
				continue
			if "press" not in kinds:
				continue
			if y == sy + box_h - 2:
				k = EditorMouse.text_label_key(footer, x - sx - (box_w - len(footer)) // 2)
			elif sx < x < sx + box_w - 1 and 0 <= y - sy - 4 < len(shown):
				browser.at, k = top + y - sy - 4, 10
			else:
				continue
		if k < 0 or k > 0x1FF:
			continue
		message = ""
		if k == 27:
			return ""
		if k == curses.KEY_UP:
			browser.move(-1)
		elif k == curses.KEY_DOWN:
			browser.move(1)
		elif k == curses.KEY_PPAGE:
			browser.move(-height)
		elif k == curses.KEY_NPAGE:
			browser.move(height)
		elif k == curses.KEY_HOME:
			browser.move(-len(browser.entries))
		elif k == curses.KEY_END:
			browser.move(len(browser.entries))
		elif k in (8, 127, 263, curses.KEY_BACKSPACE):
			message = browser.up()
		elif k in (10, 13, 459, curses.KEY_ENTER):
			picked, message = browser.choose()
			if picked and not message:
				return picked

def tui_vice_disk_dialog(stdscr, app_state, disk):
	"""Asks how to start VICE with a disk image, and does it. Returns a message."""
	import textwrap
	rows, sel = ViceEngine.START_CHOICES, 0
	box_w, box_h = 68, 15
	max_y, max_x = stdscr.getmaxyx()
	sx, sy = max(0, (max_x - box_w) // 2), max(0, (max_y - box_h) // 2)
	while True:
		stdscr.attron(curses.color_pair(4))
		stdscr.addstr(sy, sx, "┌" + "─" * (box_w - 2) + "┐")
		for r in range(1, box_h - 1):
			stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")
		stdscr.addstr(sy + box_h - 1, sx, "└" + "─" * (box_w - 2) + "┘")
		stdscr.addstr(sy + 1, sx + 3, f"OPEN IN VICE: {disk['name'][:46]}", curses.color_pair(4) | curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 2, "─" * (box_w - 4))
		for idx, row in enumerate(rows):
			stdscr.addstr(sy + 4 + idx, sx + 3, f" {idx + 1}. {row[0]:<{box_w - 11}} ", curses.color_pair(3) if idx == sel else curses.color_pair(4))
		for idx, line in enumerate(textwrap.wrap(ViceEngine.disk_notes(app_state, disk), box_w - 8)[:3]):
			stdscr.addstr(sy + 9 + idx, sx + 3, line)
		footer = " [UP/DN] Choose | [ENTER] Start VICE | [ESC] Cancel "
		stdscr.addstr(sy + 13, sx + (box_w - len(footer)) // 2, footer, curses.A_REVERSE)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k = EditorMouse.text_getch(stdscr)
		if k == getattr(curses, "KEY_MOUSE", 409):
			x, y = EditorMouse.text_click() or (-1, -1)
			if y == sy + 13:
				k = EditorMouse.text_label_key(footer, x - sx - (box_w - len(footer)) // 2)
			else:
				k = ord("1") + y - sy - 4 if sx < x < sx + box_w - 1 and 0 <= y - sy - 4 < len(rows) else -1
		if k == 27:
			return "VICE was not started."
		if k == curses.KEY_UP:
			sel = (sel - 1) % len(rows)
		elif k == curses.KEY_DOWN:
			sel = (sel + 1) % len(rows)
		elif ord("1") <= k < ord("1") + len(rows):
			return ViceEngine.open_disk(app_state, disk, *rows[k - ord("1")][1:])
		elif k in (10, 13, 459, curses.KEY_ENTER):
			return ViceEngine.open_disk(app_state, disk, *rows[sel][1:])

def tui_run_in_vice(stdscr, app_state, side):
	"""Runs the highlighted program, or asks how to start the highlighted disk image."""
	disk = ViceEngine.highlighted_disk(app_state[side])
	app_state["command_buffer"] = tui_vice_disk_dialog(stdscr, app_state, disk) if disk else ViceEngine.run_file(app_state, side)

def tui_file_info_modal(stdscr, app_state, target_side):
	panel = app_state[target_side]
	info = FileInfoEngine.inspect_selected_item(panel)
	if not info:
		app_state["command_buffer"] = "ALERT: Highlight a valid file or entry to inspect."
		return False

	type_opts = FileInfoEngine.CBM_TYPE_OPTIONS
	cur_tb = info.get("raw_type_byte")
	type_idx = next((i for i, o in enumerate(type_opts) if o["byte"] == cur_tb), 0)
	selecting_type = False
	show_chain = False
	chain_list, loop_ts = [], None
	chain_scroll = 0
	status_banner = ""

	# Actions: 0 = Change File Type (if allowed), 1 = Display File Chain (if allowed), 2 = Close
	actions = []
	if info["can_change_type"]:
		actions.append("CHANGE_TYPE")
	if info["can_trace_chain"]:
		actions.append("SHOW_CHAIN")
	actions.append("CLOSE")
	act_idx = 0

	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 68, 21
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)

	while True:
		stdscr.attron(curses.color_pair(4))
		for r in range(box_h):
			if r == 0:
				stdscr.addstr(sy + r, sx, "┌" + "─" * (box_w - 2) + "┐")
			elif r == box_h - 1:
				stdscr.addstr(sy + r, sx, "└" + "─" * (box_w - 2) + "┘")
			else:
				stdscr.addstr(sy + r, sx, "│" + " " * (box_w - 2) + "│")

		stdscr.addstr(sy + 1, sx + 3, f"FILE INFO INSPECTOR ({info['format']})", curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 2, "─" * (box_w - 4))

		meta_lines = [
			f" File Name     : {info['name'][:44]}",
			f" Size (Bytes)  : {info['byte_size']:,} bytes",
			f" Size (Blocks) : {info['cbm_blocks']} CBM blocks",
			f" Assumed Load  : {info['load_str']}",
			f" Memory Range  : {info['range_str']}",
			f" File Type     : {info['type_str']}",
		]
		for idx, m_txt in enumerate(meta_lines):
			stdscr.addstr(sy + 3 + idx, sx + 3, f"{m_txt:<{box_w - 6}}"[:box_w - 6])

		# Action Buttons Row
		btn_x = sx + 3
		for idx, act in enumerate(actions):
			lbl = "[ Change File Type ]" if act == "CHANGE_TYPE" else ("[ Display File Chain ]" if act == "SHOW_CHAIN" else "[ Close ]")
			attr = curses.color_pair(3) if (act_idx == idx and not selecting_type) else curses.color_pair(4)
			stdscr.addstr(sy + 10, btn_x, lbl, attr)
			btn_x += len(lbl) + 2

		# Inline File Type Selector Dropdown
		if selecting_type:
			stdscr.addstr(sy + 12, sx + 3, f" Select New Type : < {type_opts[type_idx]['label']} >  [ENTER=Apply] ", curses.color_pair(3))
		elif show_chain:
			if loop_ts:
				warn_txt = f"File Loop detected at Track {loop_ts[0]:02d} Sector {loop_ts[1]:02d}"
				stdscr.addstr(sy + 12, sx + 3, f"{warn_txt:<{box_w - 6}}"[:box_w - 6], curses.color_pair(2) | curses.A_BOLD)
			else:
				stdscr.addstr(sy + 12, sx + 3, f" Chain Complete: {len(chain_list)} sector(s) (No loops) ", curses.A_BOLD)

			# Format chain into wrapped rows of 5 T/S pairs per line
			hops = [f"T{t:02d}:S{s:02d}" for t, s in chain_list]
			if loop_ts:
				hops.append(f"-> LOOP T{loop_ts[0]:02d}:S{loop_ts[1]:02d}!")
			wrapped_rows = [" -> ".join(hops[i : i + 5]) for i in range(0, len(hops), 5)]
			for r_i in range(4):
				line_txt = wrapped_rows[chain_scroll + r_i] if (chain_scroll + r_i) < len(wrapped_rows) else ""
				stdscr.addstr(sy + 13 + r_i, sx + 3, f" {line_txt:<{box_w - 7}}"[:box_w - 6])

		if status_banner:
			stdscr.addstr(sy + 17, sx + 3, f"{status_banner:<{box_w - 6}}"[:box_w - 6], curses.A_BOLD)

		footer = " [L/R] Select | [UP/DN] Scroll | [ENTER] Run | [ESC] Close "
		stdscr.addstr(sy + 19, sx + max(2, (box_w - len(footer)) // 2), footer[:box_w - 4], curses.A_REVERSE)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k = stdscr.getch()
		status_banner = ""
		if k == 27:
			if selecting_type:
				selecting_type = False
				continue
			return True

		if selecting_type:
			if k in (curses.KEY_LEFT, curses.KEY_UP):
				type_idx = (type_idx - 1) % len(type_opts)
			elif k in (curses.KEY_RIGHT, curses.KEY_DOWN, 32):
				type_idx = (type_idx + 1) % len(type_opts)
			elif k in (10, 13):
				new_b = type_opts[type_idx]["byte"]
				ok, msg = FileInfoEngine.change_cbm_file_type(panel, info, new_b)
				selecting_type = False
				status_banner = msg
				if ok:
					info = FileInfoEngine.inspect_selected_item(panel) or info
		else:
			if k == curses.KEY_LEFT:
				act_idx = (act_idx - 1) % len(actions)
			elif k == curses.KEY_RIGHT:
				act_idx = (act_idx + 1) % len(actions)
			elif k == curses.KEY_UP and show_chain and chain_scroll > 0:
				chain_scroll -= 1
			elif k == curses.KEY_DOWN and show_chain:
				chain_scroll += 1
			elif k in (10, 13):
				chosen = actions[act_idx]
				if chosen == "CHANGE_TYPE":
					selecting_type = True
				elif chosen == "SHOW_CHAIN":
					chain_list, loop_ts = FileInfoEngine.trace_file_chain(info)
					chain_scroll = 0
					show_chain = True
				else:
					return True

def tui_rename_item_wizard(stdscr, app_state, target_side):
	panel = app_state[target_side]
	files = panel.get("file_list", [])
	h_idx = panel.get("highlight_index", 0)
	if not files or h_idx >= len(files):
		app_state["command_buffer"] = "ALERT: Nothing selected to rename."
		return False
	old_nm = files[h_idx].get("name", "")
	if old_nm == ".." or files[h_idx].get("type_display") == "SYSTEM":
		app_state["command_buffer"] = "ALERT: Cannot rename system or parent '..' entry."
		return False

	is_vfs = bool(panel.get("is_in_container") and panel.get("vfs_handler")) and not getattr(panel["vfs_handler"], "has_pc_names", False)
	max_len = 16 if is_vfs else 48
	raw_nm = RenameEngine.stored_name(panel) if is_vfs else None
	form = FieldForm()
	name_field = TextField(
		(old_nm if not is_vfs else PetsciiName.from_bytes(raw_nm) if raw_nm else old_nm.replace("_", " ").lower())[:max_len], max_len, str.lower if is_vfs else None,
		lambda char: char not in '\\/:*?"<>|', wide=not is_vfs,
	)
	err_msg = ""
	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 62, 11
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)

	while True:
		form.start(sx, sx + box_w)
		stdscr.attron(curses.color_pair(4))
		for r in range(box_h):
			if r == 0:
				stdscr.addstr(sy + r, sx, "+" + "-" * (box_w - 2) + "+")
			elif r == box_h - 1:
				stdscr.addstr(sy + r, sx, "+" + "-" * (box_w - 2) + "+")
			else:
				stdscr.addstr(sy + r, sx, "|" + " " * (box_w - 2) + "|")
		stdscr.addstr(sy + 1, sx + 3, f"RENAME: '{old_nm[:36]}'", curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 2, "-" * (box_w - 4))
		form.put_text(stdscr, 0, sx + 3, sy + 4, f" New Name : [ {name_field.show(36)}] ", curses.color_pair(3), name_field, True)
		if err_msg:
			stdscr.addstr(sy + 6, sx + 3, f"{err_msg:<{box_w - 6}}"[:box_w - 6], curses.color_pair(2) | curses.A_BOLD)
		if is_vfs:
			PetsciiPicker.draw_preview_text(stdscr, sy + 5, sx + 3, name_field, curses.color_pair(4))
		footer = " [ENTER] Rename | [F2] PETSCII | [ESC] Cancel " if is_vfs else " [ENTER] Rename | [ESC] Cancel "
		stdscr.addstr(sy + 8, sx + max(2, (box_w - len(footer)) // 2), footer, curses.A_REVERSE)
		form.footer(sx + max(2, (box_w - len(footer)) // 2), sy + 8, footer)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k, _ = form.read_text(stdscr)
		if k < 0:
			continue
		err_msg = ""
		if k == 27:
			app_state["command_buffer"] = "Rename cancelled."
			return False
		elif k in (10, 13):
			ok, msg = RenameEngine.rename_selected_item(panel, name_field.text)
			if not ok:
				err_msg = msg
				continue
			app_state["command_buffer"] = msg
			return True
		elif k == curses.KEY_F0 + 2:
			if is_vfs:
				PetsciiPicker(name_field, "New Name").run_text(stdscr)
				TUIRenderer.paint_complete_screen(stdscr, app_state)
		else:
			name_field.text_key(k)

def tui_rename_disk_wizard(stdscr, app_state, target_side, do_format=False):
	"""Asks for a disk name and ID, then renames the disk or, with do_format, formats it."""
	panel = app_state[target_side]
	if not RenameEngine.can_rename_disk_header(panel):
		app_state["command_buffer"] = "ERROR: Active disk/partition header cannot be modified."
		return False
	h = panel["vfs_handler"]
	fmt = getattr(h, "format_type", "D64")
	cur_lbl, cur_id = RenameEngine.stored_header(h)
	form = FieldForm()
	fields = (TextField(cur_lbl[:16], 16, str.lower), TextField(cur_id[:2], 2, str.upper))
	fld = 0
	max_y, max_x = stdscr.getmaxyx()
	box_w, box_h = 62, 13
	sx = max(0, (max_x - box_w) // 2)
	sy = max(0, (max_y - box_h) // 2)

	while True:
		form.start(sx, sx + box_w)
		stdscr.attron(curses.color_pair(4))
		for r in range(box_h):
			if r == 0 or r == box_h - 1:
				stdscr.addstr(sy + r, sx, "+" + "-" * (box_w - 2) + "+")
			else:
				stdscr.addstr(sy + r, sx, "|" + " " * (box_w - 2) + "|")
		stdscr.addstr(sy + 1, sx + 3, f"FORMAT {fmt} DISK" if do_format else f"RENAME {fmt} DISK HEADER & ID", curses.A_BOLD)
		stdscr.addstr(sy + 2, sx + 2, "-" * (box_w - 4))
		r0 = f" Disk Label (16 max): [ {fields[0].show(16)}] "
		r1 = f" Disk ID    (2 max) : [ {fields[1].show(2)}] "
		form.put_text(stdscr, 0, sx + 3, sy + 4, r0, curses.color_pair(3) if fld == 0 else curses.color_pair(4), fields[0], fld == 0)
		form.put_text(stdscr, 1, sx + 3, sy + 6, r1, curses.color_pair(3) if fld == 1 else curses.color_pair(4), fields[1], fld == 1)
		PetsciiPicker.draw_preview_text(stdscr, sy + 8, sx + 3, fields[fld], curses.color_pair(4))
		footer = f" [UP/DN] Field | [ENTER] {'Format' if do_format else 'Save'} | [F2] PETSCII | [ESC] Cancel "
		stdscr.addstr(sy + 10, sx + max(2, (box_w - len(footer)) // 2), footer, curses.A_REVERSE)
		form.footer(sx + max(2, (box_w - len(footer)) // 2), sy + 10, footer)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()

		k, clicked = form.read_text(stdscr)
		if clicked is not None:
			fld = clicked
		if k < 0:
			continue
		if k == 27:
			app_state["command_buffer"] = "Format Disk cancelled." if do_format else "Disk header rename cancelled."
			return False
		elif k == curses.KEY_F0 + 2:
			PetsciiPicker(fields[fld], ("Disk Label", "Disk ID")[fld]).run_text(stdscr)
			TUIRenderer.paint_complete_screen(stdscr, app_state)
		elif k in (curses.KEY_UP, curses.KEY_DOWN, 9):
			fld = 1 - fld
		elif k in (10, 13):
			if do_format:
				if not tui_confirm_delete(stdscr, "Warning: formatting erases everything on this disk image. This cannot be undone. Format it?"):
					app_state["command_buffer"] = "Format Disk cancelled."
					return False
				_, msg = ImageCreatorEngine.format_disk(panel, fields[0].text, fields[1].text)
			else:
				_, msg = RenameEngine.rename_disk_header(panel, fields[0].text, fields[1].text)
			app_state["command_buffer"] = msg
			return True
		else:
			fields[fld].text_key(k)

def tui_d81_names_dialog(stdscr, start_track, end_track):
	"""Asks for the names of a new 1581 partition. Returns (file name, disk label, ID), or None if cancelled."""
	curses.curs_set(0)
	form, active = FieldForm(), 0
	fields = (
		(" Partition Filename : ", TextField("PARTITION", 16, allowed=lambda char: char not in '\\/:*?"<>|')),
		(" Volume Disk Label  : ", TextField("PART TITLE", 16)),
		(" 2-Char Disk ID     : ", TextField("82", 2)),
	)
	while True:
		stdscr.erase()
		stdscr.box()
		width = stdscr.getmaxyx()[1]
		form.start(0, width)
		stdscr.addstr(1, 2, f"STEP 3: NAME THE NEW PARTITION (TRACKS {start_track} TO {end_track})", curses.A_BOLD)
		stdscr.addstr(2, 2, "─" * (width - 4))
		for idx, (label, field) in enumerate(fields):
			attr = curses.color_pair(3) if idx == active else curses.color_pair(4)
			form.put_text(stdscr, idx, 4, 4 + idx * 2, f"{label}[ {field.show(field.limit)}] ".ljust(50), attr, field, idx == active)
		footer = " [UP/DN] Field | [ENTER] Create | [ESC] Cancel "
		stdscr.addstr(11, 4, footer, curses.A_REVERSE)
		form.footer(4, 11, footer)
		stdscr.refresh()

		k, clicked = form.read_text(stdscr)
		if clicked is not None:
			active = clicked
		if k == 27:
			return None
		if k in (curses.KEY_UP, curses.KEY_DOWN, 9):
			active = (active + (-1 if k == curses.KEY_UP else 1)) % 3
		elif k in (10, 13, curses.KEY_ENTER):
			return tuple(field.text.strip() or default for (_, field), default in zip(fields, ("PARTITION", "PART TITLE", "82")))
		elif k >= 0:
			fields[active][1].text_key(k)

def tui_ask_line(stdscr, prompt, limit, color):
	"""Asks for a line of text near the bottom of the screen. Returns None if cancelled."""
	rows, cols = stdscr.getmaxyx()
	form, field, y = FieldForm(), TextField("", limit), min(29, rows - 2)
	while True:
		form.start(0, cols)
		form.put_text(stdscr, 0, 2, y, f"{prompt}[ {field.show(limit)}]".ljust(75)[:cols - 4], curses.color_pair(color), field, True)
		stdscr.refresh()
		k, _ = form.read_text(stdscr)
		if k == 27:
			return None
		if k in (10, 13, curses.KEY_ENTER):
			return field.text
		if k >= 0:
			field.text_key(k)

def main_orchestration_loop(stdscr):
	"""Main baseline launch controller coordinating curses events or handing off to Pygame."""
	curses.curs_set(0)
	stdscr.timeout(100)
	TUIRenderer.initialize_colors()
	stdscr.keypad(True)
	try:
		curses.mousemask(curses.ALL_MOUSE_EVENTS)
	except Exception:
		pass
	try:
		curses.mousemask(curses.ALL_MOUSE_EVENTS)
		curses.flushinp()
	except Exception:
		pass
	if os.name == "nt":
		try:
			import ctypes
			k32 = ctypes.windll.kernel32
			h_in = k32.GetStdHandle(-10) # STD_INPUT_HANDLE
			mode = ctypes.c_uint32()
			if k32.GetConsoleMode(h_in, ctypes.byref(mode)):
				# Clear ENABLE_QUICK_EDIT_MODE (0x0040), set ENABLE_MOUSE_INPUT (0x0010) & ENABLE_EXTENDED_FLAGS (0x0080)
				new_mode = (mode.value & ~0x0040) | 0x0010 | 0x0080
				k32.SetConsoleMode(h_in, new_mode)
		except Exception:
			pass

	initial_path = os.getcwd()
	app_state = {
		"visual_mode": "STANDARD",
		"menu_mode": "PANELS",
		"active_side": "left",
		"command_buffer": "System Bootstrapped. Press [F2/F9/M] for Actions.",
		"left": {
			"current_path": initial_path, "backed_host_path": initial_path,
			"archive_root": "", "is_in_container": False, "vfs_handler": None, "disk_label_msg": None,
			"file_list": HostSystemScanner.scan_directory(initial_path),
			"free_space_msg": TUIController.get_host_free_space_string(initial_path),
			"highlight_index": 0, "top_visible_row": 0
		},
		"right": {
			"current_path": initial_path, "backed_host_path": initial_path,
			"archive_root": "", "is_in_container": False, "vfs_handler": None, "disk_label_msg": None,
			"file_list": HostSystemScanner.scan_directory(initial_path),
			"free_space_msg": TUIController.get_host_free_space_string(initial_path),
			"highlight_index": 0, "top_visible_row": 0
		}
	}

	# Initialize dynamic system settings matrix states persistently from disk config maps
	saved_profile = ConfigurationManager.load_application_settings()
	app_state["visual_mode"] = saved_profile.get("visual_mode", "STANDARD")

	import textwrap
	while True:
		# --- NATIVE TUI TEXT FILE CONTENT PAGER CONTROLLER (AUTHENTIC ORIGINAL EXTRACTION) ---
		if app_state.get("menu_mode") == "VIEWER":
			v_ctx = app_state.get("viewer_runtime_context", {})
			raw_payload = v_ctx.get("payload", b"")
			disp_m = v_ctx.get("display_mode", "PROMPT")
			stdscr.erase(); h, w = stdscr.getmaxyx()
			
			# --- VIEW DESIGN LAYER A: REPRODUCE CHOSEN TRANSLATION PROMPT ---
			if disp_m == "PROMPT":
				stdscr.attron(curses.A_REVERSE)
				stdscr.addstr(0, 0, f" 📂 VFS UNIFIED VIEW: '{v_ctx.get('file_name','').upper()}' ".ljust(w - 1)[:w-1])
				stdscr.attroff(curses.A_REVERSE)
				stdscr.addstr(3, 4, "SELECT VIEWING DISPLAY LAYOUT REPRESENTATION MODE:")
				stdscr.addstr(5, 6, "1. Modern Standard ASCII format representation")
				stdscr.addstr(6, 6, "2. Authentic Commodore PETSCII to ANSI/Unicode Translation")
				stdscr.addstr(7, 6, "3. Pure Style C64 Pro Mono TTF PUA Quadrant Mapping")
				stdscr.addstr(8, 6, "4. Advanced 16-Byte Hexadecimal & ASCII Buffer Code Dump")
				no_basic = ProgramViewEngine.program(v_ctx)["kind"] == "NONE"
				stdscr.addstr(10, 6, "5. BASIC program listing (with export to a text file)", curses.A_DIM if no_basic else 0)
				stdscr.addstr(11, 6, "6. Machine language disassembly")
				stdscr.addstr(13, 6, "7. Convert this text listing into a BASIC program (.prg)", 0 if no_basic else curses.A_DIM)
				stdscr.addstr(15, 4, f"This file: {ProgramViewEngine.summary(v_ctx)}"[:w - 5])
				for idx, line in enumerate(textwrap.wrap(v_ctx.get("notice", ""), max(20, w - 8))[:2]):
					stdscr.addstr(17 + idx, 4, line, curses.A_BOLD)
				stdscr.addstr(20, 4, "Select mode (1-7) or press [ESC] to abort: ")
				stdscr.refresh()
				
				t_key = EditorMouse.text_getch(stdscr)
				if t_key == getattr(curses, "KEY_MOUSE", 409):
					x, y = EditorMouse.text_click() or (-1, -1)
					option = {5: "1", 6: "2", 7: "3", 8: "4", 10: "5", 11: "6", 13: "7"}.get(y) if 4 <= x < 72 else None
					t_key = ord(option) if option else 27 if y == 20 and 4 <= x < 72 else -1
				if t_key > 0:
					v_ctx["notice"] = ""
				if t_key == 27: 
					app_state["menu_mode"] = "PANELS"
				elif t_key == ord('1'): v_ctx["display_mode"] = "ASCII"; v_ctx["lowercase_toggle"] = True
				elif t_key == ord('2'): v_ctx["display_mode"] = "ANSI_PETSCII"; v_ctx["lowercase_toggle"] = True
				elif t_key == ord('3'): v_ctx["display_mode"] = "PUA_PETSCII"; v_ctx["lowercase_toggle"] = True
				elif t_key == ord('4'): v_ctx["display_mode"] = "HEX_DUMP"; v_ctx["scroll_row"] = 0
				elif t_key in (ord('5'), ord('6')):
					v_ctx["notice"] = ProgramViewEngine.open(v_ctx, "BASIC_LIST" if t_key == ord('5') else "ML_LIST")
				elif t_key == ord('7'):
					v_ctx["notice"] = ProgramViewEngine.import_problem(v_ctx)
					if not v_ctx["notice"]:
						done, v_ctx["notice"] = tui_program_file_wizard(stdscr, app_state, v_ctx, False)
						if done:
							app_state["command_buffer"] = v_ctx["notice"]
							app_state["menu_mode"] = "PANELS"
							stdscr.clear()
				continue
				
			# --- VIEW DESIGN LAYER B: AUTHENTIC 40/80-COLUMN STREAM RASTER ---
			C64_ANSI_COLOR_MAP = {
				144: "0", 5: "15", 28: "124", 159: "87", 156: "127", 30: "34", 31: "19", 158: "220",
				129: "130", 149: "94", 150: "210", 151: "240", 152: "245", 153: "121", 154: "117", 155: "250"
			}
			rendered_rows = []
			current_line_text = ""
			col_counter = 0
			current_fg = "15"
			program_view = disp_m in ProgramViewEngine.MODES
			if disp_m != "HEX_DUMP" and not program_view and "columns" not in v_ctx:
				v_ctx["columns"] = PETSCIIAnsiMap.guess_columns(raw_payload, disp_m == "ASCII")
			columns = v_ctx.get("columns", 40)
			if disp_m in ("ANSI_PETSCII", "PUA_PETSCII"):
				# Laying out a large file takes a moment, so it is kept until the number of columns changes
				if v_ctx.get("layout_columns") != columns:
					v_ctx["layout"] = PETSCIIAnsiMap.lay_out(raw_payload, columns)
					v_ctx["layout_columns"] = columns
				if not v_ctx.get("case_known"):
					v_ctx["case_known"] = True
					v_ctx["lowercase_toggle"] = PETSCIIAnsiMap.starts_lowercase(raw_payload, v_ctx["layout"])
			lowercase_mode = v_ctx.get("lowercase_toggle", True)
			wide_fits = w >= columns * 2 + 3
			wide_mode = disp_m == "ANSI_PETSCII" and wide_fits and v_ctx.get("wide_toggle", False)
			
			def local_ansi_seq(fg, bg="0"):
				return f"\x1b[0;48;5;{bg};38;5;{fg}m"
				
			current_line_text += local_ansi_seq(current_fg)
			idx = 2 if len(raw_payload) > 2 and raw_payload == 0x01 and raw_payload == 0x08 else 0
			
			if disp_m in ("ANSI_PETSCII", "PUA_PETSCII"):
				first_row = v_ctx.get("scroll_row", 0)
				for row_no, row_cells in enumerate(v_ctx["layout"]):
					if not first_row <= row_no < first_row + h: # Not on the screen now
						rendered_rows.append("")
						continue
					line_text = ""
					last_look = None
					for cell in row_cells:
						code, reverse_mode, color_code = cell or (0x20, False, 5)
						current_fg = C64_ANSI_COLOR_MAP.get(color_code, "15")
						if disp_m == "ANSI_PETSCII":
							cells = PETSCIIAnsiMap.cells(code, lowercase_mode, reverse_mode, wide_mode)
						else:
							cells = [(chr((0xE100 if lowercase_mode else 0xE000) + (0x0200 if reverse_mode else 0) + code), False)]
						for char_glyph, swapped in cells:
							look = (current_fg, swapped)
							if look != last_look:
								line_text += local_ansi_seq("0", current_fg) if swapped else local_ansi_seq(current_fg)
								last_look = look
							line_text += char_glyph
					rendered_rows.append(line_text + "\033[0m")

			while disp_m == "ASCII" and idx < len(raw_payload):
				b = raw_payload[idx]; idx += 1
				if b in (10, 13):
					rendered_rows.append(current_line_text.ljust(columns) + "\033[0m")
					current_line_text = local_ansi_seq(current_fg); col_counter = 0
					if b == 13 and idx < len(raw_payload) and raw_payload[idx] == 10: idx += 1
					continue
				# FIXED TWO-WAY CASING: Shifts native uppercase capital text bytes down to standard lowercase words!
				if lowercase_mode and 65 <= b <= 90:
					char_str = chr(b + 32) # Shift capital letters down to lowercase slots
				elif not lowercase_mode and 97 <= b <= 122:
					char_str = chr(b - 32) # Shift lowercase letters up to capital slots
				else:
					char_str = chr(b) if 32 <= b <= 126 else "."
				current_line_text += char_str
				col_counter += 1
				if col_counter == columns:
					rendered_rows.append(current_line_text + "\033[0m")
					current_line_text = local_ansi_seq(current_fg); col_counter = 0

			# FIXED LOCATION: Compiles your raw file data blocks cleanly into a 16-byte hex structure
			if disp_m == "HEX_DUMP":
				rendered_rows = []
				for base_offset in range(0, len(raw_payload), 16):
					chunk = raw_payload[base_offset : base_offset + 16]
					hex_str = " ".join(f"{b:02X}" for b in chunk).ljust(47)
					ascii_str = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
					row_line = f"\x1b[0;38;5;3m${base_offset:04X}:  \x1b[0;38;5;15m{hex_str}  \x1b[0;38;5;14m{ascii_str}"
					rendered_rows.append(row_line)
			elif program_view:
				first_row = v_ctx.get("scroll_row", 0)
				kind_colors = {"N": "3", "B": "14", "T": "15", "C": "121", "A": "210"}
				for row_no, row_parts in enumerate(ProgramViewEngine.rows(v_ctx, w - 2)):
					on_screen = first_row <= row_no < first_row + h
					rendered_rows.append("".join(f"\x1b[0;38;5;{kind_colors[kind]}m{text}" for kind, text in row_parts) if on_screen else "")
			elif disp_m == "ASCII" and current_line_text:
				rendered_rows.append(current_line_text + "\033[0m")
				
			if not rendered_rows: rendered_rows = ["--- EMPTY ---"]
			
			# --- VIEW DESIGN LAYER C: NATIVE CONSOLE INTERACTION BLITTING ---
			total_rows = len(rendered_rows)
			current_top_row = v_ctx.get("scroll_row", 0)

			if disp_m == "HEX_DUMP":
				status_str = "HEXADECIMAL: BINARY"
				mode_lbl = "HEX BUF VIEW"
			else:
				status_str = "LOWERCASE: TEXT" if lowercase_mode else "UPPERCASE: GRAPHICS"
				mode_lbl = disp_m

			filename = v_ctx.get("file_name", "UNKNOWN")
			line1 = f" Casing Status: {status_str:<20} | Total Rows: {total_rows:<5}".ljust(w - 1)[:w - 1]
			if disp_m == "HEX_DUMP":
				line2 = " [HOME/END]: Top/Bottom │ [Q] or [ESC] : Return to Menu Layout panes ".ljust(w - 1)[:w - 1]
			elif program_view:
				line1 = f" {ProgramViewEngine.summary(v_ctx)} | Total Rows: {total_rows}".ljust(w - 1)[:w - 1]
				if disp_m == "BASIC_LIST":
					mode_lbl = f"BASIC, {ProgramViewEngine.style_name(v_ctx)} style"
					line2 = f" [C]: {'petcat' if v_ctx.get('magazine', True) else 'Magazine'} Style │ [E]: Export to Text File │ [HOME/END] │ [ESC]: Return "
				else:
					mode_lbl = "DISASSEMBLY"
					line2 = f" Text: {ProgramViewEngine.text_codes(v_ctx)} │ [C]: {ProgramViewEngine.text_codes(v_ctx, True)} │ [HOME/END]: Top/Bottom │ [ESC]: Return "
				line2 = line2.ljust(w - 1)[:w - 1]
			else:
				col_key = f"[8]: {40 if columns == 80 else 80} Columns"
				if disp_m == "ANSI_PETSCII":
					width_key = f"[W]: {'Normal' if wide_mode else 'Double'} Width" + ("" if wide_fits else f" (at {columns * 2 + 3}+)")
					line2 = f" [C]: Casing │ {width_key} │ {col_key} │ [ESC]: Return "
				else:
					line2 = f" [C]: Toggle Active Casing Mode │ {col_key} │ [Q] or [ESC] : Return "
				line2 = line2.ljust(w - 1)[:w - 1]
			# A picture wider than the terminal starts at the very edge, and scrolls sideways if that is not enough
			picture_width = 0 if disp_m == "HEX_DUMP" or program_view else columns * (2 if wide_mode else 1)
			left_margin, right_limit = (0, w) if picture_width > w - 2 else (1, w - 1)
			max_side_scroll = max(0, picture_width - w)
			side_scroll = min(v_ctx.get("scroll_col", 0), max_side_scroll)
			scroll_keys = "Scroll Up/Down/Left/Right" if max_side_scroll else "Scroll Up/Down"
			line3 = f" [ARROWS/WHEEL]: {scroll_keys} │ Viewing Virtual File: '{filename.upper()}' ({mode_lbl})".ljust(w - 1)[:w - 1]

			stdscr.erase()
			try:
				stdscr.addstr(0, 0, line1, curses.A_REVERSE)
				stdscr.addstr(1, 0, line2, curses.A_REVERSE)
				stdscr.addstr(2, 0, line3, curses.A_REVERSE)
			except curses.error:
				pass

			# Initialize explicit, fixed pair IDs (10..17) independent of platform COLOR_* values
			use_256 = getattr(curses, "COLORS", 8) >= 256
			if use_256:
				# Register exact 256-color C64 palette pairs (pairs 20..37)
				c64_256_codes = [0, 15, 124, 87, 127, 34, 19, 220, 130, 94, 210, 240, 245, 121, 117, 250, 3, 14]
				code_to_pair = {}
				for idx_c, c_num in enumerate(c64_256_codes):
					pid = 20 + idx_c
					try:
						curses.init_pair(pid, c_num, 0)
						code_to_pair[str(c_num)] = (pid, False)
					except Exception:
						pass
			else:
				fixed_palette = [
					(10, curses.COLOR_BLACK),
					(11, curses.COLOR_RED),
					(12, curses.COLOR_GREEN),
					(13, curses.COLOR_YELLOW),
					(14, curses.COLOR_BLUE),
					(15, curses.COLOR_MAGENTA),
					(16, curses.COLOR_CYAN),
					(17, curses.COLOR_WHITE),
				]
				for pid, c_val in fixed_palette:
					try:
						curses.init_pair(pid, c_val, curses.COLOR_BLACK)
					except Exception:
						pass
				code_to_pair = {
					"0":   (10, False),
					"15":  (17, True),
					"124": (11, False),
					"87":  (16, True),
					"127": (15, False),
					"34":  (12, False),
					"19":  (14, False),
					"220": (13, True),
					"130": (13, False),
					"94":  (11, False),
					"210": (11, True),
					"240": (17, False),
					"245": (17, False),
					"121": (12, True),
					"117": (14, True),
					"250": (17, False),
					"3":   (13, True),
					"14":  (16, True),
				}

			plain_blocks = disp_m == "ANSI_PETSCII" and PETSCIIAnsiMap.needs_plain()
			import re
			ansi_token_re = re.compile(r'\x1b\[([0-9;]*)m')

			view_height = max(5, h - 5)
			display_end = min(current_top_row + view_height, total_rows)
			for idx_r, r in enumerate(range(current_top_row, display_end)):
				raw_line = rendered_rows[r]
				parts = ansi_token_re.split(raw_line)
				cur_col = left_margin
				hidden = side_scroll
				cur_attr = curses.color_pair(code_to_pair.get("15", (17, True))[0])
				for p_idx, token in enumerate(parts):
					if p_idx % 2 == 1:
						codes = token.split(";")
						fg_code = "15"
						bg_code = "0"
						for c_i in range(len(codes) - 2):
							if codes[c_i] == "38" and codes[c_i + 1] == "5":
								fg_code = codes[c_i + 2]
							elif codes[c_i] == "48" and codes[c_i + 1] == "5":
								bg_code = codes[c_i + 2]
						# When reverse_mode is active (line 207), bg_code holds the C64 color and fg_code is "0"
						active_c_code = bg_code if (bg_code != "0" and fg_code == "0") else fg_code
						pid, is_bold = code_to_pair.get(active_c_code, (17, True))
						cur_attr = curses.color_pair(pid)
						if is_bold:
							cur_attr |= curses.A_BOLD
						if bg_code != "0" and bg_code != fg_code:
							cur_attr |= curses.A_REVERSE
					else:
						if not token:
							continue
						if hidden:
							cut = min(hidden, len(token))
							token = token[cut:]
							hidden -= cut
							if not token:
								continue
						avail = right_limit - cur_col
						if avail <= 0:
							break
						seg = token[:avail]
						safe_seg = PETSCIIAnsiMap.plain(seg) if plain_blocks else seg
						try:
							stdscr.addstr(3 + idx_r, cur_col, safe_seg, cur_attr)
						except curses.error:
							pass
						cur_col += len(seg)

			try:
				stdscr.addstr(3 + view_height, 0, "─" * max(1, w - 1))
				if v_ctx.get("notice"):
					stdscr.addstr(4 + view_height, 1, v_ctx["notice"][:w - 3], curses.A_BOLD)
			except curses.error:
				pass

			stdscr.keypad(True)
			stdscr.refresh()
			stdscr.timeout(-1)

			ch = EditorMouse.text_getch(stdscr)
			if ch == getattr(curses, "KEY_MOUSE", 409):
				try:
					_, click_x, click_y, _, bstate = curses.getmouse()
				except Exception:
					continue
				if bstate & getattr(curses, "BUTTON4_PRESSED", 0x00010000):
					v_ctx["scroll_row"] = max(0, current_top_row - 3)
				elif bstate & getattr(curses, "BUTTON5_PRESSED", 0x00200000):
					# Stops when the last row is in view, but never jumps back if the keys went further
					v_ctx["scroll_row"] = max(current_top_row, min(current_top_row + 3, total_rows - view_height))
				ch = EditorMouse.text_label_key(line2, click_x) if click_y == 1 and "press" in EditorMouse.text_kinds(bstate) else -1
				if ch < 0:
					continue
			if ch in (0, 224):
				ext = stdscr.getch()
				if ext == 72:
					ch = curses.KEY_UP
				elif ext == 80:
					ch = curses.KEY_DOWN
				elif ext == 75:
					ch = curses.KEY_LEFT
				elif ext == 77:
					ch = curses.KEY_RIGHT
				elif ext == 73:
					ch = curses.KEY_PPAGE
				elif ext == 81:
					ch = curses.KEY_NPAGE
				elif ext == 71:
					ch = curses.KEY_HOME
				elif ext == 79:
					ch = curses.KEY_END
			if ch >= 0:
				v_ctx["notice"] = ""

			if ch in (curses.KEY_UP, getattr(curses, "KEY_A2", -2)):
				if current_top_row > 0:
					v_ctx["scroll_row"] = current_top_row - 1
			elif ch in (curses.KEY_DOWN, getattr(curses, "KEY_C2", -2)):
				if current_top_row + 1 < total_rows:
					v_ctx["scroll_row"] = current_top_row + 1
			elif ch == curses.KEY_PPAGE:
				v_ctx["scroll_row"] = max(0, current_top_row - view_height)
			elif ch == curses.KEY_NPAGE:
				v_ctx["scroll_row"] = min(max(0, total_rows - 1), current_top_row + view_height)
			elif ch in (curses.KEY_HOME, getattr(curses, "KEY_A1", -2)):
				v_ctx["scroll_row"] = 0
			elif ch in (curses.KEY_END, getattr(curses, "KEY_C1", -2)):
				v_ctx["scroll_row"] = max(0, total_rows - view_height)
			elif disp_m == "BASIC_LIST" and ch in (ord('c'), ord('C')):
				# Lines can take up a different number of rows now, so stay at about the same place
				v_ctx["magazine"] = not v_ctx.get("magazine", True)
				v_ctx["scroll_row"] = current_top_row * len(ProgramViewEngine.rows(v_ctx, w - 2)) // max(1, total_rows)
			elif disp_m == "ML_LIST" and ch in (ord('c'), ord('C')):
				ProgramViewEngine.next_text_codes(v_ctx)
			elif disp_m == "BASIC_LIST" and ch in (ord('e'), ord('E')):
				_, v_ctx["notice"] = tui_program_file_wizard(stdscr, app_state, v_ctx, True)
				stdscr.clear()
			elif ch in (27, ord('q'), ord('Q')):
				stdscr.timeout(100)
				stdscr.clear()
				app_state["menu_mode"] = "PANELS"
			elif ch in (ord('c'), ord('C')):
				v_ctx["lowercase_toggle"] = not v_ctx.get("lowercase_toggle", True)
			elif ch in (ord('w'), ord('W')) and disp_m == "ANSI_PETSCII" and wide_fits:
				v_ctx["wide_toggle"] = not v_ctx.get("wide_toggle", False)
			elif ch == ord('8') and disp_m != "HEX_DUMP" and not program_view:
				v_ctx["columns"] = 40 if columns == 80 else 80
				v_ctx["scroll_row"] = v_ctx["scroll_col"] = 0
			elif ch in (curses.KEY_LEFT, curses.KEY_RIGHT):
				v_ctx["scroll_col"] = max(0, min(max_side_scroll, side_scroll + (8 if ch == curses.KEY_RIGHT else -8)))
			continue

		
		# --- IF NOT IN VIEWER, THE STANDARD CODES RESUME DOWN BELOW ---


		# FIXED: Enforce a strict boundary preventing Pygame from hijacking 
		# or overwriting native text viewports while an active file view track is running!
		if app_state["visual_mode"] == "PETSCII" and app_state.get("menu_mode") not in ["VIEWER", "EDITOR", "PYGAME_VIEWER"]:
			if pygame is None:
				app_state["visual_mode"] = "STANDARD"
				app_state["command_buffer"] = "ALERT: The graphical mode needs pygame, which is not installed."
				continue
			if not curses.isendwin():
				curses.def_prog_mode()
				curses.endwin()
			app_state["menu_mode"] = "PYGAME_PANELS"
			PygameVisualEngine.launch_graphical_mirror(app_state, stdscr)
			if curses.isendwin():
				curses.reset_prog_mode()
			curses.noecho()
			curses.cbreak()
			stdscr.keypad(True)
			curses.curs_set(0)
			app_state["visual_mode"] = "STANDARD"
			app_state["menu_mode"] = "PANELS"
			stdscr.clear()
			stdscr.refresh()



		# Standard Curses painting matrix loops
		# --- UNIFIED NATIVE CURSES VIEWPORT ROUTER MATRIX ---
		current_tui_view = app_state.get("menu_mode")
		if current_tui_view == "EDITOR":
			TUISectorEditorRenderer.paint_editor_workspace(stdscr, app_state["editor_state"])
				# --- UNIFIED NATIVE CURSES VIEWPORT ROUTER MATRIX ---
		current_tui_view = app_state.get("menu_mode")
		if current_tui_view == "EDITOR":
			TUISectorEditorRenderer.paint_editor_workspace(stdscr, app_state["editor_state"])
		elif current_tui_view == "BAM_EDITOR":
			TUIBAMEditorRenderer.paint_bam_editor_workspace(stdscr, app_state.get("bam_editor_state", {}))
		elif current_tui_view == "GCR_VIEWER":
			# FIXED: Hook up our low-level diagnostic tool straight into your rendering core!
			TUIRendererGCRViewer = app_state.get("gcr_viewer_state", {})
			TUIGCRViewerRenderer.paint_gcr_viewer_workspace(stdscr, TUIRendererGCRViewer)
		elif current_tui_view == "VIEWER":
			v_ctx = app_state.get("viewer_runtime_context", {})
		elif current_tui_view == "VIEWER":
			v_ctx = app_state.get("viewer_runtime_context", {})
			payload = v_ctx.get("payload", b"")
			start_r = v_ctx.get("scroll_row", 0)
			
			# Safe assignment tracking configurations
			disp_m = v_ctx.get("display_mode", "PROMPT")
			
			stdscr.erase()
			stdscr.attron(curses.color_pair(2))


			
			# If the user is looking at the initial picker prompt, bypass text drawing maps
			if disp_m == "PROMPT":
				pass
			else:
				# Calculate active casing indicators dynamically straight from your layout context keys
				is_lowercase = v_ctx.get("lowercase_toggle", True)
				status_text = "LOWERCASE: TEXT" if is_lowercase else "UPPERCASE: GRAPHICS"
				
				# Render a crisp, custom header bar tailored exclusively for active file pagers
				stdscr.addstr(1, 2, f"TUI FILE VIEW ACTIVE: {v_ctx.get('file_name', 'UNKNOWN').upper()} │ Casing Status: {status_text}", curses.A_BOLD)
				stdscr.addstr(2, 2, f"Translation Mode: {disp_m} │ [ARROWS] Scroll │ [C] Toggle Casing │ [ESC] Exit View", curses.A_NORMAL)
				stdscr.addstr(3, 2, "─" * 76)
			
			text_lines = []
			if disp_m == "TUI_ASCII":
				try: text_lines = payload.decode('utf-8', errors='replace').splitlines()
				except Exception: text_lines = ["[! ERROR: File stream unreadable via text drivers ]"]
			elif disp_m == "TUI_PETSCII_ANSI":
				for chunk_off in range(0, len(payload), 40):
					raw_chunk = payload[chunk_off : chunk_off + 40]
					cleaned_bytes = bytearray([b for b in raw_chunk if b >= 32 and not (128 <= b <= 159)])
					text_lines.append(PETSCIIDecoder.decode_name(cleaned_bytes))
					
			elif disp_m == "PUA_PETSCII": # Match your authentic original layout engine strings perfectly
				is_lowercase = v_ctx.get("lowercase_toggle", True)
				for chunk_off in range(0, len(payload), 40):
					raw_chunk = payload[chunk_off : chunk_off + 40]
					decoded_chars = []
					for b in raw_chunk:
						if b == 0x20 or b == 0xA0:
							decoded_chars.append(" ")
							continue
						if b < 32 or (128 <= b <= 159):
							continue
						
						# Apply your original character sets bitwise shifts dynamically
						if is_lowercase:
							if 65 <= b <= 90: decoded_chars.append(chr(0xEE00 + b - 64))
							elif 97 <= b <= 122: decoded_chars.append(chr(0xEE00 + b - 96))
							elif 193 <= b <= 218: decoded_chars.append(chr(0xEE00 + b - 128))
							else: decoded_chars.append(chr(0xEE00 + b))
						else:
							if 65 <= b <= 90: decoded_chars.append(chr(0xEE00 + b))
							elif 97 <= b <= 122: decoded_chars.append(chr(0xEE00 + b - 32))
							elif 193 <= b <= 218: decoded_chars.append(chr(0xEE00 + b - 64))
							else: decoded_chars.append(chr(0xEE00 + b))
					
					# FIXED: Indent string collection cleanly inside your parent loop boundaries
					text_lines.append("".join(decoded_chars))

					
			elif disp_m == "TUI_HEX":
				for chunk_off in range(0, len(payload), 16):
					row_bytes = payload[chunk_off : chunk_off + 16]
					hex_part = " ".join(f"{b:02X}" for b in row_bytes)
					ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in row_bytes)
					text_lines.append(f"${chunk_off:04X}: {hex_part:<48} │ {ascii_part}")

			# Print your compiled rows safely offset below your custom header panel
			content_row_offset = 4 if disp_m != "PROMPT" else 3
			for l_idx in range(min(20, len(text_lines) - start_r)):
				stdscr.addstr(content_row_offset + l_idx, 2, text_lines[start_r + l_idx][:76])
				
			stdscr.refresh()
			
			# Isolated input listeners for scrolling and keyboard hotkeys
			stdscr.timeout(100)
			try:
				v_key = stdscr.getch()
				if v_key == 27 or v_key == ord('q') or v_key == ord('Q'):
					app_state["menu_mode"] = "PANELS"
				elif v_key == curses.KEY_DOWN and start_r < len(text_lines) - 20:
					v_ctx["scroll_row"] = start_r + 1
				elif v_key == curses.KEY_UP and start_r > 0:
					v_ctx["scroll_row"] = start_r - 1
				elif v_key == ord('c') or v_key == ord('C'):
					# Capture character toggles to shift your active text layers instantly
					v_ctx["lowercase_toggle"] = not v_ctx.get("lowercase_toggle", True)
			except KeyboardInterrupt:
				app_state["menu_mode"] = "PANELS"
		else:
			# Default: draw standard dual sidebar dashboards
			TUIRenderer.paint_complete_screen(stdscr, app_state)
		
		# --- FIXED STEP 1: NATIVE CURSES DROPDOWN MENUS OVERLAY CONTROLLER ---
		if app_state["menu_mode"] == "MENU":
			active_side_key = app_state["active_side"]
			panel_dict = app_state[active_side_key]
			m_header_idx = app_state.get("active_menu_header_idx", 0)
			m_item_idx = app_state.get("active_menu_item_idx", 0)
			TUIDropDownMenu.draw_menu_card(stdscr, m_header_idx, m_item_idx, panel_dict, app_state)

		key_stroke = -1
		if app_state.pop("_auto_exec_menu", False):
			key_stroke = 10
		else:
			if app_state["menu_mode"] == "MENU":
				stdscr.refresh()
				stdscr.timeout(-1)
			else:
				stdscr.timeout(100)
		TUIController.forget_old_anchor(app_state["left"], app_state["right"])
		win_shift_click = None
		if os.name == "nt" and app_state.get("menu_mode") == "PANELS":
			try:
				import ctypes
				from ctypes import wintypes
				u32 = ctypes.windll.user32
				u32.GetAsyncKeyState.restype = ctypes.c_short
				if u32.GetAsyncKeyState(0x10) < 0: # Physical Shift key held
					k32 = ctypes.windll.kernel32
					h_in = k32.GetStdHandle(-10)
					class _COORD(ctypes.Structure):
						_fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]
					class _MOUSE_EVENT_RECORD(ctypes.Structure):
						_fields_ = [
							("dwMousePosition", _COORD),
							("dwButtonState", wintypes.DWORD),
							("dwControlKeyState", wintypes.DWORD),
							("dwEventFlags", wintypes.DWORD),
						]
					class _EVENT_UNION(ctypes.Union):
						_fields_ = [("MouseEvent", _MOUSE_EVENT_RECORD), ("_pad", wintypes.DWORD * 4)]
					class _INPUT_RECORD(ctypes.Structure):
						_fields_ = [("EventType", wintypes.WORD), ("Event", _EVENT_UNION)]
					rec = _INPUT_RECORD()
					n_read = wintypes.DWORD(0)
					if k32.PeekConsoleInputW(h_in, ctypes.byref(rec), 1, ctypes.byref(n_read)) and n_read.value == 1:
						if rec.EventType == 0x0002: # MOUSE_EVENT
							me = rec.Event.MouseEvent
							if (me.dwButtonState & 0x0001) and me.dwEventFlags == 0: # Left button press
								k32.ReadConsoleInputW(h_in, ctypes.byref(rec), 1, ctypes.byref(n_read))
								win_shift_click = (int(me.dwMousePosition.X), int(me.dwMousePosition.Y))
			except Exception:
				pass

		if win_shift_click is not None:
			mx, my = win_shift_click
			max_r, max_c = stdscr.getmaxyx()
			mid_c = max_c // 2
			if 4 <= my < max_r - 4:
				clicked_side = "left" if mx < mid_c else "right"
				app_state["active_side"] = clicked_side
				p_dict = app_state[clicked_side]
				files_len = len(p_dict.get("file_list", []))
				start_y = 5 if (p_dict["current_path"].startswith("VFS://") and p_dict.get("disk_label_msg")) else 4
				clicked_idx = p_dict.get("top_visible_row", 0) + (my - start_y)
				if 0 <= clicked_idx < files_len:
					anc = p_dict.setdefault("_sel_anchor", p_dict.get("highlight_index", 0))
					lo_i, hi_i = min(anc, clicked_idx), max(anc, clicked_idx)
					for r_sel, it_r in enumerate(p_dict["file_list"]):
						if it_r.get("name") not in ("..", "SYSTEM"):
							it_r["selected"] = (lo_i <= r_sel <= hi_i)
					p_dict["highlight_index"] = clicked_idx
			continue

		in_editor = app_state.get("menu_mode") in EditorMouse.EDITOR_MODES
		if in_editor != app_state.get("_editor_mouse", False):
			app_state["_editor_mouse"] = in_editor
			EditorMouse.set_text_mouse(in_editor)

		if key_stroke == -1:
			try:
				if in_editor and hasattr(stdscr, "getch_or_wheel"):
					key_stroke = stdscr.getch_or_wheel(buttons=True)
				elif app_state.get("menu_mode") == "PANELS":
					key_stroke = getattr(stdscr, "getch_or_wheel", stdscr.getch)()
				else:
					key_stroke = stdscr.getch()
			except KeyboardInterrupt:
				break
		if key_stroke != -1:
			import time
			now_ts = time.monotonic()
			last_k = app_state.get("_last_tui_key", -1)
			last_ts = app_state.get("_last_tui_key_ts", 0.0)
			guarded_keys = (10, 13, 343, curses.KEY_F0 + 3, curses.KEY_F0 + 5, curses.KEY_F0 + 6, curses.KEY_F0 + 7, curses.KEY_F0 + 8, curses.KEY_DC)
			if key_stroke == last_k and key_stroke in guarded_keys and (now_ts - last_ts) < 0.35:
				continue
			app_state["_last_tui_key"] = key_stroke
			app_state["_last_tui_key_ts"] = now_ts

		if in_editor and key_stroke == getattr(curses, "KEY_MOUSE", 409):
			try:
				_, mx, my, _, bstate = curses.getmouse()
			except Exception:
				continue
			kinds = EditorMouse.text_kinds(bstate)
			if app_state["menu_mode"] == "BAM_EDITOR":
				option = None
				for kind in kinds:
					option = EditorMouse.bam_event(app_state.get("bam_editor_state", {}), kind, mx, my) or option
			else:
				option = EditorMouse.sector_press(app_state.get("editor_state", {}), mx, my) if "press" in kinds else None
			if option is None:
				continue
			key_stroke = ord(option) # Goes on as if the key was pressed

		if key_stroke == getattr(curses, "KEY_MOUSE", 409):
				try:
					_, mx, my, _, bstate = curses.getmouse()
					max_r, max_c = stdscr.getmaxyx()
					mid_c = max_c // 2
					
					# 0. Mouse Wheel Scrolling (Up / Down) over Left or Right Panel
					b4 = getattr(curses, "BUTTON4_PRESSED", 0x00010000)
					b5 = getattr(curses, "BUTTON5_PRESSED", 0x00200000)
					if (bstate & b4) or (bstate & b5):
						wheel_side = "left" if mx < mid_c else "right"
						app_state["active_side"] = wheel_side
						direction = "UP" if (bstate & b4) else "DOWN"
						for _ in range(3):
							TUIController.process_scrolling_movement(app_state[wheel_side], direction, (max_r, max_c))
						continue

					# Right-click selects a range of files
					right_click_mask = 0
					for button_name in ("BUTTON3_PRESSED", "BUTTON3_CLICKED", "BUTTON3_DOUBLE_CLICKED"):
						right_click_mask |= getattr(curses, button_name, 0)
					if bstate & right_click_mask:
						if app_state.get("menu_mode") == "PANELS" and 4 <= my < max_r - 4:
							clicked_side = "left" if mx < mid_c else "right"
							app_state["active_side"] = clicked_side
							p_dict = app_state[clicked_side]
							start_y = 5 if (p_dict["current_path"].startswith("VFS://") and p_dict.get("disk_label_msg")) else 4
							if my >= start_y:
								TUIController.select_range_to(p_dict, p_dict.get("top_visible_row", 0) + my - start_y)
						continue
					left_click_mask = (
						getattr(curses, "BUTTON1_PRESSED", 0x0002)
						| getattr(curses, "BUTTON1_CLICKED", 0x0004)
						| getattr(curses, "BUTTON1_DOUBLE_CLICKED", 0x0008)
					)
					if not (bstate & left_click_mask):
						continue

					# 1. Top Menu Bar Clicks (Row 0)
					if my == 0:
						header_ranges = [(0, 2, 9), (1, 10, 17), (2, 18, 28), (3, 29, 39), (4, 40, 48)]
						for h_id, c_start, c_end in header_ranges:
							if c_start <= mx < c_end:
								app_state["menu_mode"] = "MENU"
								app_state["active_menu_header_idx"] = h_id
								app_state["active_menu_item_idx"] = 0
								break
						continue

					# 2. Active Dropdown Menu Card Clicks
					if app_state.get("menu_mode") == "MENU":
						m_hdr = app_state.get("active_menu_header_idx", 0)
						menu_cols = {0: 2, 1: 10, 2: 18, 3: 29, 4: 40}
						sx = menu_cols.get(m_hdr, 2)
						if sx <= mx <= sx + 54 and 2 <= my < 2 + len(TUIDropDownMenu.build_menu_items(m_hdr, app_state)):
							app_state["active_menu_item_idx"] = my - 2
							key_stroke = 10	 # Trigger Enter on the clicked dropdown item
						else:
							app_state["menu_mode"] = "PANELS"
							continue

					# 3. Bottom Hotkey Bar Clicks (Row max_r - 1)
					elif my == max_r - 1:
						slot = mx // 9
						if slot == 1: # 2 Left
							key_stroke = curses.KEY_F0 + 2
						elif slot == 8: # 9 Right
							key_stroke = curses.KEY_F0 + 9
						elif slot == 2:			# 3 View
							app_state["menu_mode"] = "MENU"
							app_state["active_menu_header_idx"] = 1
							app_state["active_menu_item_idx"] = 0
							key_stroke = 10
						elif slot == 3:			# 4 Edit (Sector Editor)
							app_state["menu_mode"] = "MENU"
							app_state["active_menu_header_idx"] = 0 if app_state["active_side"] == "left" else 4
							app_state["active_menu_item_idx"] = 1
							key_stroke = 10
						elif slot == 4:			# 5 Copy
							key_stroke = curses.KEY_F0 + 5
						elif slot == 5: # 6 RenMov
							key_stroke = curses.KEY_F0 + 6
						elif slot == 6: # 7 Mkdir
							key_stroke = curses.KEY_F0 + 7
						elif slot == 7:			# 8 Delete
							key_stroke = curses.KEY_F0 + 8
						elif slot == 9:			# 10 Quit
							key_stroke = curses.KEY_F0 + 10
						else:
							continue

					# 4. Left / Right Panel File Row Clicks
					elif 4 <= my < max_r - 4 and app_state.get("menu_mode") == "PANELS":
						clicked_side = "left" if mx < mid_c else "right"
						was_same_side = (app_state["active_side"] == clicked_side)
						app_state["active_side"] = clicked_side
						p_dict = app_state[clicked_side]
						files_len = len(p_dict.get("file_list", []))
						start_y = 5 if (p_dict["current_path"].startswith("VFS://") and p_dict.get("disk_label_msg")) else 4
						track_h = max(1, (max_r - 4) - start_y)

						# Midnight Commander style scrollbar click / drag on the panel's right border
						border_col = (mid_c - 1) if clicked_side == "left" else (max_c - 1)
						if mx == border_col and files_len > 0:
							ratio = max(0.0, min(1.0, (my - start_y) / max(1, track_h - 1)))
							target_idx = int(round(ratio * (files_len - 1)))
							p_dict["highlight_index"] = target_idx
							p_dict["top_visible_row"] = max(0, min(max(0, files_len - track_h), target_idx - (track_h // 2)))
							continue

						clicked_idx = p_dict.get("top_visible_row", 0) + (my - start_y)
						if 0 <= clicked_idx < files_len:
							clicked_item = p_dict["file_list"][clicked_idx]
							is_double = bool(bstate & getattr(curses, "BUTTON1_DOUBLE_CLICKED", 0x0008))
							already_selected = was_same_side and (p_dict.get("highlight_index") == clicked_idx)
							is_ctrl_c = bool(bstate & getattr(curses, "BUTTON_CTRL", 0x02000000))
							is_shift_c = bool(bstate & getattr(curses, "BUTTON_SHIFT", 0x04000000))
							if os.name == "nt":
								try:
									import ctypes
									u32 = ctypes.windll.user32
									u32.GetAsyncKeyState.restype = ctypes.c_short
									is_ctrl_c = is_ctrl_c or (u32.GetAsyncKeyState(0x11) < 0)
									is_shift_c = is_shift_c or (u32.GetAsyncKeyState(0x10) < 0)
								except Exception:
									pass

							if is_ctrl_c:
								p_dict["highlight_index"] = clicked_idx
								p_dict["_sel_anchor"] = clicked_idx
								if clicked_item.get("name") not in ("..", "SYSTEM"):
									clicked_item["selected"] = not bool(clicked_item.get("selected"))
								continue
							elif is_shift_c:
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
								if is_double:
									key_stroke = 10
								else:
									continue
							elif is_double or already_selected:
								key_stroke = 10
							else:
								continue
						else:
							continue
					else:
						continue
				except Exception:
					continue

		# --- NATIVE FULLSCREEN CURSES SECTOR EDITOR INTERCEPT ROUTINE ---
		if app_state.get("menu_mode") == "EDITOR":
			# FIXED: Pulled tracking context uniformly out of our synchronized data register state
			ctx = app_state.get("editor_state", {})
			c_off = ctx.get("cursor_offset", 0)
			active_p_key = app_state["active_side"]
			panel_obj = app_state[active_p_key]
			active_handler = ctx.get("vfs_handler")

			if key_stroke == ord('q') or key_stroke == ord('Q') or key_stroke == 27:
				app_state["menu_mode"] = "PANELS"
				app_state["command_buffer"] = "Returned cleanly from Sector Editor."
				continue
			elif key_stroke == curses.KEY_LEFT:
				ctx["cursor_offset"] = (c_off - 1) % 256; continue
			elif key_stroke == curses.KEY_RIGHT:
				ctx["cursor_offset"] = (c_off + 1) % 256; continue
			elif key_stroke == curses.KEY_UP:
				ctx["cursor_offset"] = (c_off - 16) % 256; continue
			elif key_stroke == curses.KEY_DOWN:
				ctx["cursor_offset"] = (c_off + 16) % 256; continue
			elif key_stroke in [ord('+'), ord('=')]:
				if active_handler:
					try:
						fmt = ctx.get("format_type", "D64")
						ct, cs = ctx["track"], ctx["sector"]
						
						# Compute sector limits for the current track index natively
						total_sectors = ImageGeometryRegistry.get_sectors_in_track(fmt, ct)
						
						ns = cs + 1
						nt = ct
						if ns >= total_sectors:
							ns = 0
							nt += 1
						
						# Enforce the hard ceiling boundaries of the active drive chassis profile
						if nt <= ctx["max_track"]:
							ctx["track"], ctx["sector"] = nt, ns
							ctx["buffer"] = bytearray(active_handler.read_virtual_sector(nt, ns))
							ctx["cursor_offset"] = 0
							ctx["status_msg"] = f"SUCCESS: Stepped forward to Track {nt} Sector {ns}."
						else:
							ctx["status_msg"] = "ALERT: Upper partition threshold boundary reached. Cannot step forward."
					except Exception as e:
						ctx["status_msg"] = f"NAV FAULT: {str(e)}"
				else:
					ctx["status_msg"] = "DRV ERROR: Active Virtual Filesystem driver profile not initialized."
				continue

			elif key_stroke == ord('-'):
				if active_handler:
					try:
						fmt = ctx.get("format_type", "D64")
						ct, cs = ctx["track"], ctx["sector"]
						
						ps = cs - 1
						nt = ct
						if ps < 0:
							nt -= 1
							if nt >= 1:
								# Dynamically determine the maximum sector envelope for the new track
								ps = ImageGeometryRegistry.get_sectors_in_track(fmt, nt) - 1
						
						# Enforce the absolute lower boundary floor (Track 1, Sector 0)
						if nt >= 1 and ps >= 0:
							ctx["track"], ctx["sector"] = nt, ps
							ctx["buffer"] = bytearray(active_handler.read_virtual_sector(nt, ps))
							ctx["cursor_offset"] = 0
							ctx["status_msg"] = f"SUCCESS: Stepped backward to Track {nt} Sector {ps}."
						else:
							ctx["status_msg"] = "ALERT: Lower hardware track boundary reached. Cannot step backward."
					except Exception as e:
						ctx["status_msg"] = f"NAV FAULT: {str(e)}"
				else:
					ctx["status_msg"] = "DRV ERROR: Active Virtual Filesystem driver profile not initialized."
				continue
			elif key_stroke == ord('j') or key_stroke == ord('J'):
				if active_handler:
					try:
						# FIXED: Natively resolve bounds relative to the current image file format type (D64, DNP, etc.)
						fmt = ctx.get("format_type", "D64")
						
						tgt_track = ctx["buffer"][ctx["cursor_offset"]]
						tgt_sector = ctx["buffer"][(ctx["cursor_offset"] + 1) % 256]
						
						# Dynamically calculate sector limits for this track using the current format profile
						max_sectors_limit = ImageGeometryRegistry.get_sectors_in_track(fmt, tgt_track)
						
						if 1 <= tgt_track <= ctx["max_track"] and 0 <= tgt_sector < max_sectors_limit:
							ctx["buffer"] = bytearray(active_handler.read_virtual_sector(tgt_track, tgt_sector))
							ctx["track"], ctx["sector"] = tgt_track, tgt_sector
							ctx["cursor_offset"] = 0
							ctx["status_msg"] = f"SUCCESS: Followed sector pointer warp link to Track {tgt_track} Sector {tgt_sector}."
						else:
							ctx["status_msg"] = f"ALERT: Byte pointer T:{tgt_track} S:{tgt_sector} references out-of-bounds sectors."
					except Exception as e:
						ctx["status_msg"] = f"NAV FAULT: Pointer chase action failed. {str(e)}"
				else:
					ctx["status_msg"] = "DRV ERROR: Active Virtual Filesystem driver profile not initialized."
				continue

			elif key_stroke == ord('r') or key_stroke == ord('R'):
				typed = tui_ask_line(stdscr, "READ THIS SECTOR (Track,Sector): ", 12, 3)
				if typed is None:
					ctx["status_msg"] = "Read cancelled."
				elif active_handler:
					try:
						# FIXED: Parse parameters using dynamic format types (D64 vs DNP)
						fmt = ctx.get("format_type", "D64")
						
						raw_input_str = typed.strip()
						t_str, s_str = raw_input_str.split(",")
						nt, ns = int(t_str.strip()), int(s_str.strip())
						
						# Dynamically compute geometry parameters directly from your mounted chassis specifications
						if 1 <= nt <= ctx["max_track"] and 0 <= ns < ImageGeometryRegistry.get_sectors_in_track(fmt, nt):
							ctx["track"], ctx["sector"] = nt, ns
							ctx["buffer"] = bytearray(active_handler.read_virtual_sector(nt, ns))
							ctx["cursor_offset"] = 0
							ctx["status_msg"] = f"READ REKICK SUCCESS: Loaded Sector T:{nt} S:{ns}."
						else:
							ctx["status_msg"] = f"ALERT: Coordinates T:{nt} S:{ns} invalid for {fmt} geometry profile."
					except Exception:
						ctx["status_msg"] = "FAIL: Invalid entry formatting parameters. Try format: 18,1"
				else:
					ctx["status_msg"] = "DRV ERROR: Active Virtual Filesystem driver profile not initialized."
				
				stdscr.clear()
				continue

			elif key_stroke == ord('t') or key_stroke == ord('T'):
				inp = tui_ask_line(stdscr, "INJECT STRING DATA CHARACTERS: ", 30, 5)
				if inp:
					for i, char in enumerate(inp): ctx["buffer"][(c_off + i) % 256] = ord(char) & 0xFF
					ctx["status_msg"] = "SUCCESS: String bytes written to block memory buffer."
				continue
			elif key_stroke == ord('@'):
				inp = tui_ask_line(stdscr, "OVERWRITE CELL HEX BYTE (e.g. A0): ", 2, 5)
				if inp is None:
					ctx["status_msg"] = "Nothing was changed."
					continue
				try:
					inp = inp.strip()
					ctx["buffer"][c_off] = int(inp, 16) & 0xFF
					ctx["status_msg"] = f"SUCCESS: Offset ${c_off:02X} updated to ${inp.upper()}."
				except Exception: ctx["status_msg"] = "FAIL: Invalid hex byte execution parameters."
				continue
			elif key_stroke == ord('w') or key_stroke == ord('W'):
				# Always the disk the editor was opened on, whichever panel it is in
				active_disk_plugin = active_handler

				if active_disk_plugin is not None:
					# FIXED: Pull everything directly from the true live 'ctx' object already in scope!
					current_t = ctx.get("track", 18)
					current_s = ctx.get("sector", 0)
					modified_buffer = ctx.get("buffer")

						
					if modified_buffer and len(modified_buffer) == 256:

						# Execute direct virtual sector commit pass!
						success = active_disk_plugin.write_virtual_sector(current_t, current_s, modified_buffer)
						
						if success:
							if success == "NO_CHANGE":
								# Guard matched! Display a warning message reporting that no changes were detected
								ctx["status_msg"] = f"NOTICE: Sector T:{current_t} S:{current_s} is unchanged. File save skipped."
							else:
								# True change committed!
								ctx["status_msg"] = f"SUCCESS: Sector T:{current_t} S:{current_s} modified and saved permanently!"
							app_state["command_buffer"] = ctx["status_msg"]
						else:
							ctx["status_msg"] = f"ERROR: VFS handler rejected the write pass for Track {current_t} Sector {current_s}."
							app_state["command_buffer"] = ctx["status_msg"]

					else:
						# Diagnostic ticker update to report if buffer variables are missing or size-mismatched
						buf_len = len(modified_buffer) if modified_buffer else "None"
						app_state["command_buffer"] = f"FAULT: Write aborted. Buffer key mismatch or invalid size ({buf_len} bytes)."
				else:
					app_state["command_buffer"] = "FAULT: No active virtual disk container mounted to modify."
				continue

		# --- NATIVE FULLSCREEN CURSES BAM EDITOR INTERCEPT ROUTINE ---
		if app_state.get("menu_mode") == "BAM_EDITOR":
			ctx = app_state.get("bam_editor_state", {})
			if not ctx:
				app_state["menu_mode"] = "PANELS"
				continue

			active_handler = ctx.get("vfs_handler")
			cur_t = ctx.get("cursor_track", 1)
			cur_s = ctx.get("cursor_sector", 0)
			max_t = ctx.get("max_track", 35)

			# Handle integer and string keystrokes cleanly from your main loop architecture
			try:
				key_char = chr(key_stroke) if isinstance(key_stroke, int) and 32 <= key_stroke <= 126 else ""
			except Exception:
				key_char = ""

			# Q or ESC returns to the dual-pane workspace panels view
			if key_stroke == ord('q') or key_stroke == ord('Q') or key_stroke == 27:
				app_state["menu_mode"] = "PANELS"
				app_state["command_buffer"] = "Returned cleanly from BAM Editor."
				continue

			elif key_stroke == curses.KEY_UP:
				if cur_s > 0:
					ctx["cursor_sector"] -= 1
					EditorMouse.bam_show_cursor(ctx)
				continue

			elif key_stroke == curses.KEY_DOWN:
				current_track_max = ctx["sector_map"].get(cur_t, 21)
				if cur_s < current_track_max - 1:
					ctx["cursor_sector"] += 1
					EditorMouse.bam_show_cursor(ctx)
				continue

			elif key_stroke == curses.KEY_LEFT:
				if cur_t > 1:
					ctx["cursor_track"] -= 1
					# HARDWARE AUTO-ADJUST: Prevent cursor out-of-bounds when shifting onto shorter track boundaries!
					target_track_max = ctx["sector_map"].get(ctx["cursor_track"], 21)
					if ctx["cursor_sector"] >= target_track_max:
						ctx["cursor_sector"] = target_track_max - 1
					EditorMouse.bam_show_cursor(ctx)
				continue

			elif key_stroke == curses.KEY_RIGHT:
				if cur_t < max_t:
					ctx["cursor_track"] += 1
					# HARDWARE AUTO-ADJUST: Same horizontal clamp safety check
					target_track_max = ctx["sector_map"].get(ctx["cursor_track"], 21)
					if ctx["cursor_sector"] >= target_track_max:
						ctx["cursor_sector"] = target_track_max - 1
					EditorMouse.bam_show_cursor(ctx)
				continue

			elif key_stroke == ord(' ') or key_char == ' ':
				# SPACE BAR: Target the abstract manager state object to toggle bits natively!
				bam_mgr = ctx.get("bam_manager")
				if bam_mgr:
					bam_mgr.toggle_sector(cur_t, cur_s)
					ctx["dirty"] = True
				continue

			elif key_stroke in (ord('r'), ord('R')) or key_char in ('r', 'R'):
				bam_mgr = ctx.get("bam_manager")
				if bam_mgr and hasattr(bam_mgr, "reverse_bam"):
					bam_mgr.reverse_bam()
					ctx["dirty"] = True
				continue

			elif key_stroke == ord('w') or key_char == 'w' or key_char == 'W':
				# INTERCEPT THE W KEY COMMIT WRITE PASS ACTION ROUTINE!
				bam_mgr = ctx.get("bam_manager")
				if bam_mgr:
					max_y, max_x = stdscr.getmaxyx()
					prompt_y = max_y // 2
					prompt_x = max_x // 2 - 25
					
					stdscr.attron(curses.A_BOLD)
					stdscr.addstr(prompt_y - 2, prompt_x, "+" + "-" * 50 + "+")
					stdscr.addstr(prompt_y - 1, prompt_x, "| WRITE CHANGES TO DISK IMAGE CANVASES?            |")
					stdscr.addstr(prompt_y,		prompt_x, "| Are you sure you want to write BAM updates?      |")
					answers = "  [Y] Yes  │  [N] No  "
					stdscr.addstr(prompt_y + 1, prompt_x, f"|{answers:^50}|")
					stdscr.addstr(prompt_y + 2, prompt_x, "+" + "-" * 50 + "+")
					stdscr.attroff(curses.A_BOLD)
					stdscr.refresh()
					
					conf_key = ""
					while conf_key not in ('y', 'Y', 'n', 'N', chr(27)):
						try:
							c_stroke = EditorMouse.text_getch(stdscr)
							if c_stroke == getattr(curses, "KEY_MOUSE", 409):
								x, y = EditorMouse.text_click() or (-1, -1)
								answers_x = prompt_x + 1 + (50 - len(answers)) // 2
								c_stroke = EditorMouse.text_label_key(answers, x - answers_x) if y == prompt_y + 1 else -1
							conf_key = chr(c_stroke) if 32 <= c_stroke <= 126 or c_stroke == 27 else ""
						except Exception:
							continue
							
					if conf_key in ('y', 'Y'):
						# User confirmed! Tell BAM manager to pack the bit arrays and write back to disk!
						bam_mgr.flush_bam_changes_to_media()
						active_handler = bam_mgr.driver
						if active_handler:
							if hasattr(active_handler, "mount"):
								active_handler.mount()
							if hasattr(active_handler, "list_directory"):
								active_handler.list_directory()
							new_free = bam_mgr.count_free_blocks(use_historical=False)
							active_handler.free_sectors_count = new_free
							t_side = app_state.get("active_side", "left")
							t_panel = app_state.get(t_side, {})
							t_panel["file_list"] = getattr(active_handler, "file_list", [])
							t_panel["free_sectors_count"] = new_free
							t_panel["disk_label_msg"] = getattr(active_handler, "disk_label_msg", "")
						ctx["dirty"] = False
						app_state["command_buffer"] = "SUCCESS: BAM maps written securely to disk container files metadata."
					else:
						app_state["command_buffer"] = "Write operation aborted cleanly by user selection."
						
					stdscr.clear()
				continue
				
		# --- NATIVE FULLSCREEN CURSES GCR TRACK STREAM VIEWER INTERCEPT ---
		if app_state.get("menu_mode") == "GCR_VIEWER":
			ctx = app_state.get("gcr_viewer_state", {})
			if not ctx:
				app_state["menu_mode"] = "PANELS"
				continue

			active_handler = ctx.get("vfs_handler")
			cur_track = ctx.get("track", 18)
			scroll_offset = ctx.get("scroll_offset", 0)
			raw_gcr_len = len(ctx.get("raw_stream", b""))

			try:
				key_char = chr(key_stroke) if isinstance(key_stroke, int) and 32 <= key_stroke <= 126 else ""
			except Exception:
				key_char = ""

			# Q or ESC returns to the dual-pane workspace panels view
			if key_stroke == ord('q') or key_stroke == ord('Q') or key_stroke == 27:
				app_state["menu_mode"] = "PANELS"
				app_state["command_buffer"] = "Returned cleanly from Low-Level GCR Bitstream Viewer."
				continue

			# Page Down / Arrow Down - Scroll text stream forward
			elif key_stroke == curses.KEY_DOWN or key_stroke == ord('s') or key_stroke == ord('S'):
				if scroll_offset + 16 < raw_gcr_len:
					ctx["scroll_offset"] += 16
				continue
				
			# Page Up / Arrow Up - Scroll text stream backward
			elif key_stroke == curses.KEY_UP or key_stroke == ord('w') or key_stroke == ord('W'):
				if scroll_offset - 16 >= 0:
					ctx["scroll_offset"] -= 16
				continue	
				
			# Page Down keys - Skip forward by a full expanded screen block
			elif key_stroke == curses.KEY_NPAGE:
				# 32 rows * 16 bytes per row = 512 bytes per screen jump block pass
				if scroll_offset + 512 < raw_gcr_len:
					ctx["scroll_offset"] += 512
				continue

			# Page Up keys - Skip backward by a full expanded screen block
			elif key_stroke == curses.KEY_PPAGE:
				if scroll_offset - 512 >= 0:
					ctx["scroll_offset"] -= 512
				else:
					ctx["scroll_offset"] = 0
				continue

			# Plus Key (+) - Increment target position by a 0.5 physical half-track step
			elif key_stroke in (ord('+'), ord('=')):
				if cur_track < 42.5:
					ctx["track"] = cur_track + 0.5
					if active_handler and hasattr(active_handler, "get_raw_gcr_track_stream"):
						track_data, _ = active_handler.get_raw_gcr_track_stream(ctx["track"])
						ctx["raw_stream"] = bytearray(track_data)
					ctx["scroll_offset"] = 0
				continue

			# Minus Key (-) - Decrement target position by a 0.5 physical half-track step
			elif key_stroke in (ord('-'), ord('_')):
				if cur_track > 1.0:
					ctx["track"] = cur_track - 0.5
					if active_handler and hasattr(active_handler, "get_raw_gcr_track_stream"):
						track_data, _ = active_handler.get_raw_gcr_track_stream(ctx["track"])
						ctx["raw_stream"] = bytearray(track_data)
					ctx["scroll_offset"] = 0
				continue

		# FIXED: Core Event Router — Handles ESC for menus/directories, passes Q/F10 to native code rows
		if key_stroke == ord('q') or key_stroke == ord('Q') or key_stroke == 27:
			if app_state.get("menu_mode") == "MENU":
				app_state["menu_mode"] = "PANELS"  # Safe close dropdown overlay layers cleanly
			else:
				active_side = app_state.get("active_side", "left")
				active_panel = app_state[active_side]
				
				# Natively step out of active virtual containers back to host OS filesystem paths safely
				if active_panel.get("is_in_container"):
					SharedVFSController.leave_container(active_panel)
					app_state["command_buffer"] = "VFS Dropped: Returned cleanly to host filesystem views."
			continue  # Block handled safely, re-kick the orchestration loop refresh cycle

		# Exit routine passes (Enforces	 F10 breaking gates)
		if key_stroke == (curses.KEY_F0 + 10):
			# If a menu card is open, Escape closes the menu instead of killing the program!
			if app_state["menu_mode"] == "MENU":
				app_state["menu_mode"] = "PANELS"
				continue
			break

		active_side = app_state["active_side"]
		panel = app_state[active_side]
		if key_stroke == (curses.KEY_F0 + 3):
			app_state["menu_mode"] = "MENU"
			app_state["active_menu_header_idx"] = 1
			app_state["active_menu_item_idx"] = 0
			key_stroke = 10

		# --- FIXED STEP 1: RESTORE STABLE MENU CHOICE ROUTING MATRIX ---
		if app_state["menu_mode"] == "MENU":
			# FIXED: Dynamically capture the true live active panel context state natively right on input loop pass!
			# This stops stale .lnx metadata profile properties from locking out your C64 features.
			active_p_side = app_state.get("active_side", "left")
			m_idx = app_state.get("active_menu_header_idx", 0)
			i_idx = app_state.get("active_menu_item_idx", 0)
			menu_side = "left" if m_idx == 0 else "right" if m_idx == 4 else active_p_side
			live_panel_state = app_state[menu_side]
			menu_handler = live_panel_state.get("vfs_handler")
			
			# Evaluate current menu target panel parameters cleanly
			show_editor = live_panel_state.get("is_in_container", False) and menu_handler is not None and not live_panel_state.get("no_sector_editor", False) and getattr(menu_handler, "format_type", "") not in ("D2M", "D4M", "DHD")
			
			items = TUIDropDownMenu.build_menu_items(m_idx, app_state)
			if not items:
				items = [" Close Sub-Menu "]

			if key_stroke == curses.KEY_LEFT:
				app_state["active_menu_header_idx"] = (m_idx - 1) % 5
				app_state["active_menu_item_idx"] = 0
				continue
			elif key_stroke == curses.KEY_RIGHT:
				app_state["active_menu_header_idx"] = (m_idx + 1) % 5
				app_state["active_menu_item_idx"] = 0
				continue
			elif key_stroke == curses.KEY_UP:
				app_state["active_menu_item_idx"] = (i_idx - 1) % len(items)
				continue
			elif key_stroke == curses.KEY_DOWN:
				app_state["active_menu_item_idx"] = (i_idx + 1) % len(items)
				continue
			elif key_stroke == 10 or key_stroke == 13 or key_stroke == 343:
				if i_idx < 0 or i_idx >= len(items):
					app_state["menu_mode"] = "PANELS"
					continue
				if "─────" in items[i_idx]:
					continue
				# Close the menu overlay since an action choice has been made
				
				# FIXED: Standardized variable name assignment to 'app_state' to eliminate the NameError crash
				if app_state.get("visual_mode") != "PETSCII":
					if m_idx == 3 and i_idx == 0:
						TUIDropDownMenu.show_settings_popup(stdscr, app_state)
						continue
					elif m_idx == 2:
						SharedVFSController.run_command_menu(app_state, i_idx, lambda msg: tui_show_copy_progress(stdscr, 1, 1, msg))
						continue
					elif m_idx == 3 and i_idx == 1:
						TUIDropDownMenu.show_dev_mode_popup(stdscr, app_state)
						continue
					elif m_idx == 3 and i_idx == 3:
						TUIDropDownMenu.show_credits_popup(stdscr)
						continue
					elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Rescan Directory" in items[i_idx]:
						target_side = "left" if m_idx == 0 else "right"
						app_state["menu_mode"] = "PANELS"
						app_state["command_buffer"] = FileCopyEngine.rescan_panel(
							app_state[target_side], target_side, lambda msg: tui_confirm_delete(stdscr, msg)
						)
						continue
					elif (m_idx == 0 or m_idx == 4) and i_idx == 1 and show_editor:
						# View Sector Editor action chosen
						# FIXED: Explicitly target the configuration dictionary matching the chosen menu index
						target_side = "left" if m_idx == 0 else "right"
						menu_panel = app_state[target_side]
						# Strictly verify that THIS specific panel actually contains an active mounted image container
						if menu_panel.get("is_in_container") and not menu_panel.get("no_sector_editor", False):
							handler_instance = menu_panel.get("vfs_handler")
							driver_class_name = handler_instance.__class__.__name__.upper()
							# FIXED: Queries the active panel's VFS handler directly for its encapsulated format type!
							fmt_type = getattr(handler_instance, "format_type", "D64")
							start_t = handler_instance.default_dir_track
							start_s = handler_instance.default_dir_sector
							max_t = handler_instance.max_tracks_limit
							
							# FIXED: Names the storage state dictionary exactly what your Curses engine looks up to paint the screen panels!
							app_state["editor_state"] = {
								"archive_name": menu_panel["current_path"].split("//")[-1], 
								"format_type": fmt_type,
								"track": start_t, 
								"sector": start_s, 
								"max_track": max_t,
								"cursor_offset": 0, 
								"edit_mode": "NAV", 
								"status_msg": f"Sector Editor Active. Viewing {fmt_type} Hardware Canvas Profile Map.",
								"vfs_handler": handler_instance,
								"buffer": bytearray(handler_instance.read_virtual_sector(start_t, start_s))
							}
							app_state["menu_mode"] = "EDITOR"
							continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "View GCR Stream" in items[i_idx]:
						target_side = "left" if m_idx == 0 else "right"
						menu_panel = app_state[target_side]
						handler_instance = menu_panel.get("vfs_handler")
						
						if menu_panel.get("is_in_container") and getattr(handler_instance, "format_type", "") == "G64":
							# Capture raw binary track 18 data stream immediately upon entry
							start_track = 18
							if hasattr(handler_instance, "get_raw_gcr_track_stream"):
								track_data, _ = handler_instance.get_raw_gcr_track_stream(start_track)
								raw_bytes = bytearray(track_data)
							else:
								raw_bytes = bytearray()
							
							app_state["gcr_viewer_state"] = {
								"archive_name": menu_panel["current_path"].split("//")[-1],
								"track": start_track,
								"scroll_offset": 0,
								"raw_stream": raw_bytes,
								"vfs_handler": handler_instance
							}
							app_state["menu_mode"] = "GCR_VIEWER"
							continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Create Image" in items[i_idx]:
						target_side = "left" if m_idx == 0 else "right"
						app_state["menu_mode"] = "PANELS"
						tui_create_image_wizard(stdscr, app_state, target_side)
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Open Disk in VICE" in items[i_idx]:
						app_state["menu_mode"] = "PANELS"
						disk = ViceEngine.mounted_disk(app_state["left" if m_idx == 0 else "right"])
						if disk:
							app_state["command_buffer"] = tui_vice_disk_dialog(stdscr, app_state, disk)
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Switch to C" in items[i_idx]:
						app_state["menu_mode"] = "PANELS"
						app_state["command_buffer"] = CPMFileSystem.switch_panel(app_state["left" if m_idx == 0 else "right"])
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Copy CP/M System" in items[i_idx]:
						app_state["menu_mode"] = "PANELS"
						app_state["command_buffer"] = CPMFileSystem.run_copy_system(
							app_state, "left" if m_idx == 0 else "right", lambda msg: tui_confirm_delete(stdscr, msg)
						)
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Recover CMD Image" in items[i_idx]:
						app_state["menu_mode"] = "PANELS"
						tui_recovery_dialog(stdscr, app_state, "left" if m_idx == 0 else "right")
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Create Archive" in items[i_idx]:
						app_state["menu_mode"] = "PANELS"
						tui_create_archive_wizard(stdscr, app_state, "left" if m_idx == 0 else "right")
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Make Subdir" in items[i_idx]:
						target_side = "left" if m_idx == 0 else "right"
						app_state["menu_mode"] = "PANELS"
						res = tui_make_subdir_wizard(stdscr, app_state, target_side)
						if res != "LAUNCH_D81_WIZARD":
							continue					   
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Disk image copy" in items[i_idx]:
						src_side = "left" if m_idx == 0 else "right"
						app_state["menu_mode"] = "PANELS"
						dc_show, dc_ok, _, dc_warn = DiskCopyEngine.get_disk_copy_menu_state(app_state, src_side)
						if not dc_ok:
							app_state["command_buffer"] = "ALERT: Target side disk image is Read-Only."
							continue
						if dc_warn and not tui_confirm_delete(stdscr, "Warning copying from .G64 to .D64 may result in missing format data inside the .D64 or a non-working .D64. Still proceed?"):
							app_state["command_buffer"] = "Disk image copy cancelled."
							continue
						id_choices = DiskCopyEngine.get_zipcode_id_choices(app_state, src_side)
						new_id = tui_choose_disk_id(stdscr, id_choices) if id_choices else None
						if id_choices and new_id is None:
							app_state["command_buffer"] = "Disk image copy cancelled."
							continue
						_, msg = DiskCopyEngine.execute_disk_copy(
							app_state, src_side,
							progress_cb=lambda m: tui_show_copy_progress(stdscr, 1, 1, m),
							disk_id=new_id
						)
						app_state["command_buffer"] = msg
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Validate Disk" in items[i_idx]:
						target_side = "left" if m_idx == 0 else "right"
						app_state["menu_mode"] = "PANELS"
						if tui_confirm_delete(stdscr, "Validate Disk? Unclosed splat files will be scratched and BAM rebuilt."):
							_, msg = DiskValidatorEngine.validate_disk(app_state[target_side])
							app_state["command_buffer"] = msg
						else:
							app_state["command_buffer"] = "Validate Disk cancelled."
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Rename Disk / ID" in items[i_idx]:
						target_side = "left" if m_idx == 0 else "right"
						app_state["menu_mode"] = "PANELS"
						tui_rename_disk_wizard(stdscr, app_state, target_side)
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Reorder Files" in items[i_idx]:
						app_state["menu_mode"] = "PANELS"
						order = DirectoryOrder(app_state["left" if m_idx == 0 else "right"])
						app_state["command_buffer"] = order.run_text(stdscr, lambda text: tui_confirm_delete(stdscr, text))
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Format Disk" in items[i_idx]:
						app_state["menu_mode"] = "PANELS"
						tui_rename_disk_wizard(stdscr, app_state, "left" if m_idx == 0 else "right", do_format=True)
						continue
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Import " in items[i_idx] and "Partition" in items[i_idx]:
						src_side = "left" if m_idx == 0 else "right"
						pt_side = "right" if src_side == "left" else "left"
						app_state["menu_mode"] = "PANELS"
						_, _, imp_ok, imp_lbl = DiskCopyEngine.get_partition_xfer_menu_state(app_state, src_side)
						if not imp_ok:
							app_state["command_buffer"] = f"ALERT: {imp_lbl.strip()}"
							continue
						s_p = app_state[src_side]
						s_it = s_p["file_list"][s_p["highlight_index"]]
						def_nm = os.path.splitext(s_it.get("name", "IMPORT"))[0].upper()[:16]
						form = FieldForm()
						name_field = TextField(def_nm, 16, str.upper, lambda char: char not in '\\/:*?"<>|')
						my_i, mx_i = stdscr.getmaxyx()
						bx_i, by_i = max(0, (mx_i - 58) // 2), max(0, (my_i - 9) // 2)
						chosen_nm = None
						while True:
							form.start(bx_i, bx_i + 58)
							stdscr.attron(curses.color_pair(4))
							for r_i in range(9):
								stdscr.addstr(by_i + r_i, bx_i, ("+" + "-" * 56 + "+") if r_i in (0, 8) else ("|" + " " * 56 + "|"))
							stdscr.addstr(by_i + 1, bx_i + 3, "IMPORT DISK IMAGE AS NEW PARTITION", curses.A_BOLD)
							stdscr.addstr(by_i + 3, bx_i + 3, f" Source : {s_it.get('name', '')[:38]}")
							form.put_text(stdscr, 0, bx_i + 3, by_i + 5, f" Partition Name: [ {name_field.show(16)}] ", curses.color_pair(3), name_field, True)
							stdscr.addstr(by_i + 7, bx_i + 12, " [ENTER] Import | [ESC] Cancel ", curses.A_REVERSE)
							form.footer(bx_i + 12, by_i + 7, " [ENTER] Import | [ESC] Cancel ")
							stdscr.attroff(curses.color_pair(4))
							stdscr.refresh()
							ki, _ = form.read_text(stdscr)
							if ki == 27:
								break
							elif ki in (10, 13):
								chosen_nm = name_field.text.strip()
								break
							elif ki >= 0:
								name_field.text_key(ki)
						if not chosen_nm:
							app_state["command_buffer"] = "Partition import cancelled."
							continue
						_, msg = DiskCopyEngine.import_image_to_partition(
							app_state, pt_side, new_part_name=chosen_nm,
							progress_cb=lambda m: tui_show_copy_progress(stdscr, 1, 1, m)
						)
						app_state["command_buffer"] = msg
						continue

					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items):
						sel_txt = items[i_idx]
						target_side = "left" if m_idx == 0 else "right"
						t_panel = app_state[target_side]
						t_handler = t_panel.get("vfs_handler")
						if "Create New Partition" in sel_txt:
							app_state["menu_mode"] = "PANELS"
							tui_cmd_partition_wizard(stdscr, app_state, target_side)
							continue
						elif "Set Device Number" in sel_txt:
							app_state["menu_mode"] = "PANELS"
							number = tui_choose_device_number(stdscr, CMDPartitionManager.get_device_number(t_handler))
							if number is None:
								app_state["command_buffer"] = "The device number was not changed."
								continue
							_, msg = CMDPartitionManager.set_device_number(t_handler, number)
							FileCopyEngine._refresh_panel_view(t_panel)
							app_state["command_buffer"] = msg
							continue
						elif "Set Default Partition" in sel_txt:
							app_state["menu_mode"] = "PANELS"
							if not CMDPartitionManager.get_default_choices(t_handler):
								app_state["command_buffer"] = "ALERT: There is no partition to set as the default yet."
								continue
							fl = t_panel.get("file_list", [])
							hi = t_panel.get("highlight_index", 0)
							start_id = fl[hi].get("sector") if fl and hi < len(fl) else None
							new_id = tui_choose_default_partition(stdscr, t_handler, "SET DEFAULT PARTITION", start_id=start_id)
							if new_id is None:
								app_state["command_buffer"] = "Set Default Partition cancelled."
								continue
							_, msg = CMDPartitionManager.set_default_partition(t_handler, new_id)
							FileCopyEngine._refresh_panel_view(t_panel)
							app_state["command_buffer"] = msg
							continue
						elif "Delete Partition" in sel_txt:
							app_state["menu_mode"] = "PANELS"
							fl = t_panel.get("file_list", [])
							hi = t_panel.get("highlight_index", 0)
							if fl and hi < len(fl) and fl[hi].get("name") not in ("..", "SYSTEM"):
								p_item = fl[hi]
								if tui_confirm_delete(stdscr, f"Delete partition '{p_item['name']}'?"):
									new_id = None
									if CMDPartitionManager.needs_new_default(t_handler, p_item.get("sector", -1)):
										new_id = tui_choose_default_partition(stdscr, t_handler, f"DELETING THE DEFAULT '{p_item['name']}': CHOOSE A NEW ONE", exclude_id=p_item["sector"])
										if new_id is None:
											app_state["command_buffer"] = "Delete cancelled: no new default partition was chosen."
											continue
									_, msg = CMDPartitionManager.delete_partition(t_handler, p_item.get("sector", -1), new_id)
									FileCopyEngine._refresh_panel_view(t_panel)
									app_state["command_buffer"] = msg
							else:
								app_state["command_buffer"] = "ALERT: Highlight a user partition to delete."
							continue
						elif "Partition Cleanup" in sel_txt:
							app_state["menu_mode"] = "PANELS"
							if tui_confirm_delete(stdscr, "Compact all partitions & remove gaps?"):
								_, msg = CMDPartitionManager.cleanup_partitions(t_handler)
								FileCopyEngine._refresh_panel_view(t_panel)
								app_state["command_buffer"] = msg
							continue
						elif "Export partition to Disk image" in sel_txt:
							app_state["menu_mode"] = "PANELS"
							fl_e = t_panel.get("file_list", [])
							hi_e = t_panel.get("highlight_index", 0)
							exp_fmt = None
							if fl_e and hi_e < len(fl_e) and fl_e[hi_e].get("type_display") == "41":
								my_e, mx_e = stdscr.getmaxyx()
								bx_e, by_e = max(0, (mx_e - 52) // 2), max(0, (my_e - 7) // 2)
								stdscr.attron(curses.color_pair(4))
								for r_e in range(7):
									stdscr.addstr(by_e + r_e, bx_e, ("+" + "-" * 50 + "+") if r_e in (0, 6) else ("|" + " " * 50 + "|"))
								stdscr.addstr(by_e + 1, bx_e + 3, "EXPORT 1541 PARTITION FORMAT", curses.A_BOLD)
								stdscr.addstr(by_e + 3, bx_e + 3, " [D] Standard .D64   |   [G] GCR .G64   |   [ESC] ")
								stdscr.attroff(curses.color_pair(4))
								stdscr.refresh()
								while True:
									ke = stdscr.getch()
									if ke == 27:
										exp_fmt = "CANCEL"
										break
									elif ke in (ord('d'), ord('D')):
										exp_fmt = "D64"
										break
									elif ke in (ord('g'), ord('G')):
										exp_fmt = "G64"
										break
							if exp_fmt == "CANCEL":
								app_state["command_buffer"] = "Partition export cancelled."
								continue
							_, msg = DiskCopyEngine.export_partition_to_image(
								app_state, target_side, export_ext=exp_fmt,
								confirm_overwrite_fn=lambda fn: tui_prompt_overwrite(stdscr, fn),
								progress_cb=lambda m: tui_show_copy_progress(stdscr, 1, 1, m)
							)
							app_state["command_buffer"] = msg
							continue

					# =========================================================================
					# 🎯 CONTEXT INTERCEPT: CHOSEN DROP-DOWN ACTION IS PARTITION CREATION 🎯
					# This checks if the text string of the selected row index equals our wizard token.
					# =========================================================================
					# FIXED: Targets row index 3 directly, removing the undefined menu_items variable dependency!
					if (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "Create 1581 Partition" in items[i_idx]:
						# FIXED: Safely resolve and bind the active target side panel before pulling the handler!
						target_side = "left" if m_idx == 0 else "right"
						menu_panel = app_state[target_side]
						
						handler_instance = menu_panel.get("vfs_handler")
						if handler_instance and getattr(handler_instance, "format_type", "") == "D81":
							
							curses.curs_set(1) # Restore cursor visibility for field text entry fields
							
							# STAGE A: QUERY DYNAMIC DRIVE ACCESSIBLE GEOMETRY MATRIX
							eligible_tracks_matrix = handler_instance.get_partition_creation_track_matrix()
							
							active_track_cursor = 1
							for t in range(1, 81):
								if eligible_tracks_matrix.get(t) == ".":
									active_track_cursor = t
									break

							# --- PHASE 1 BOARD LOOP: ACQUIRE VALID STARTING TRACK ---
							start_track_selection = None
							aborted_d81_wizard = False
							while True:
								stdscr.erase()
								max_y, max_x = stdscr.getmaxyx()
								stdscr.box()
								stdscr.addstr(1, 2, "🔨 COMMODORE 1581 VIRTUAL PARTITION ARCHITECT ENGINE", curses.A_BOLD)
								stdscr.addstr(2, 2, "─" * (max_x - 4))
								stdscr.addstr(4, 2, "👉 STEP 1: Select Your Partition Starting Track Coordinate Boundary")
								stdscr.addstr(5, 2, "   (Use LEFT/RIGHT arrow keys, press [ENTER] to confirm selection lock-in)")

								window_start_t = max(1, min(69, active_track_cursor - 6))
								
								# FIXED: Exact column-indexed X alignment (immune to Unicode glyph width differences)
								stdscr.addstr(7, 2, " " * (max_x - 4))
								stdscr.addstr(8, 2, " " * (max_x - 4))
								stdscr.addstr(9, 2, " " * (max_x - 4))
								stdscr.addstr(7, 2, "Track: ", curses.A_BOLD)
								stdscr.addstr(8, 2, "State: ")

								for col_idx, t in enumerate(range(window_start_t, window_start_t + 12)):
									col_x = 9 + (col_idx * 4)
									stdscr.addstr(7, col_x, f" T{t:02d}", curses.A_BOLD)
									state_marker = eligible_tracks_matrix.get(t, "X")
									stdscr.addstr(8, col_x, f"\x20\x20{state_marker}\x20")
									if t == active_track_cursor:
										stdscr.addstr(9, col_x + 2, "^", curses.A_BLINK | curses.A_BOLD)

								stdscr.addstr(12, 2, "[.] = Free Track Available   [X] = Allocated / Fails 3-Track Look-Ahead Limit", curses.A_DIM)
								stdscr.addstr(14, 2, f"💡 Active Track Focus: Track {active_track_cursor} | Eligible: {'YES' if eligible_tracks_matrix.get(active_track_cursor) == '.' else 'NO'}")
								stdscr.refresh()
								
								ch = stdscr.getch()
							
								if ch == curses.KEY_LEFT and active_track_cursor > 1:
									active_track_cursor -= 1
								elif ch == curses.KEY_RIGHT and active_track_cursor < 80:
									active_track_cursor += 1
								elif ch in [10, 13, curses.KEY_ENTER]:
									if eligible_tracks_matrix.get(active_track_cursor) == ".":
										start_track_selection = active_track_cursor
										break
									else:
										stdscr.addstr(16, 2, "❌ ERROR: Target track is locked or lacks 3 sequential tracks look-ahead depth!", curses.color_pair(2) | curses.A_BOLD)
										stdscr.refresh()
										curses.napms(1200)
								elif ch == 27:
									curses.flushinp()
									curses.curs_set(0)
									stdscr.nodelay(False)
									stdscr.timeout(100)
									stdscr.clear()
									stdscr.refresh()
									app_state["menu_mode"] = "PANELS"
									app_state["command_buffer"] = "Create 1581 Partition cancelled."
									aborted_d81_wizard = True
									break
							if aborted_d81_wizard:
								continue

							# --- PHASE 2 BOARD LOOP: ACQUIRE VALID ENDING TRACK CEILING ---
							min_end_t = start_track_selection + 2
							active_end_cursor = min_end_t
							
							# === FIXED STEP 2: RAW ALLOCATION ENDING BOUNDARY CEILING PROBER === [1.13]
							end_eligible_matrix = {t: "X" for t in range(1, 81)}
							
							# Query the pure sector allocation matrix from the plugin (stripping the look-ahead rules)
							active_t_ctx = getattr(handler_instance, "current_dir_track", 40)
							max_parent_ceiling = 80 if active_t_ctx == 40 else getattr(handler_instance, "current_partition_end_track", 80)
							
							for t in range(min_end_t, max_parent_ceiling + 1):
								if t == 40:
									break # Track 40 is a hard physical wall for any partition spans
									
								# Inspect raw sub-BAM block allocation counters for this track [1.13]
								bam_sec = 1 if t <= 40 else 2
								log_t = t if t <= 40 else (t - 40)
								bam_data = handler_instance.read_virtual_sector(active_t_ctx, bam_sec)
								
								if not bam_data or len(bam_data) < 256:
									break
									
								t_offset = 16 + ((log_t - 1) * 6)
								free_sectors_count = int(bam_data[t_offset])
								
								# If we hit an un-cleared track that has data, the ceiling drops here [1.13]
								if free_sectors_count < 40:
									break
									
								end_eligible_matrix[t] = "."
									
							while True:
								stdscr.erase()
								stdscr.box()
								stdscr.addstr(1, 2, "🔨 COMMODORE 1581 VIRTUAL PARTITION ARCHITECT ENGINE", curses.A_BOLD)
								stdscr.addstr(2, 2, "─" * (max_x - 4))
								stdscr.addstr(4, 2, f"👉 STEP 2: Select Your Partition Ending Track Ceiling (Starting Track: {start_track_selection})")
								stdscr.addstr(5, 2, "   (Use LEFT/RIGHT arrow keys, press [ENTER] to confirm layout lock-in)")

								window_end_t = max(1, min(69, active_end_cursor - 6))
								
								# FIXED: Exact column-indexed X alignment (immune to Unicode glyph width differences)
								stdscr.addstr(7, 2, " " * (max_x - 4))
								stdscr.addstr(8, 2, " " * (max_x - 4))
								stdscr.addstr(9, 2, " " * (max_x - 4))
								stdscr.addstr(7, 2, "Track: ", curses.A_BOLD)
								stdscr.addstr(8, 2, "State: ")

								for col_idx, t in enumerate(range(window_end_t, window_end_t + 12)):
									col_x = 9 + (col_idx * 4)
									stdscr.addstr(7, col_x, f" T{t:02d}", curses.A_BOLD)
									state_marker = end_eligible_matrix.get(t, "X")
									stdscr.addstr(8, col_x, f"\x20\x20{state_marker}\x20")
									if t == active_end_cursor:
										stdscr.addstr(9, col_x + 2, "^", curses.A_BLINK | curses.A_BOLD)
								
								total_span_tracks = (active_end_cursor - start_track_selection) + 1
								calculated_blocks_size = (total_span_tracks - 1) * 40
								
								stdscr.addstr(12, 2, f"📊 Footprint Span: Tracks {start_track_selection} to {active_end_cursor} ({total_span_tracks} Total Tracks)")
								stdscr.addstr(13, 2, f"📊 Estimated Capacity Yield: {calculated_blocks_size} Blocks Free data space.")
								stdscr.refresh()
								
								ch = stdscr.getch()

								if ch == curses.KEY_LEFT and active_end_cursor > min_end_t:
									active_end_cursor -= 1
								elif ch == curses.KEY_RIGHT and end_eligible_matrix.get(active_end_cursor + 1) == ".":
									active_end_cursor += 1
								elif ch in [10, 13, curses.KEY_ENTER]:
									if end_eligible_matrix.get(active_end_cursor) == ".":
										end_track_selection = active_end_cursor
										break
								elif ch == 27:
									curses.flushinp()
									curses.curs_set(0)
									stdscr.nodelay(False)
									stdscr.timeout(100)
									stdscr.clear()
									stdscr.refresh()
									app_state["menu_mode"] = "PANELS"
									app_state["command_buffer"] = "Create 1581 Partition cancelled."
									aborted_d81_wizard = True
									break
							if aborted_d81_wizard:
								continue

							# --- PHASE 3 BOARD LOOP: METADATA DATA TEXT PROMPTS ---
							new_names = tui_d81_names_dialog(stdscr, start_track_selection, end_track_selection)
							if new_names is None:
								stdscr.clear()
								app_state["menu_mode"] = "PANELS"
								app_state["command_buffer"] = "Create 1581 Partition cancelled."
								continue
							p_filename, p_label, p_id = new_names

							# --- PHASE 4 EXECUTION BLOCK: COMMIT TRACK BYTES ---
							stdscr.clear()
							stdscr.box()
							stdscr.addstr(3, 2, "🚀 INITIALIZING PHYSICAL HARDWARE FORMAT OPERATIONS...", curses.A_BLINK | curses.A_BOLD)
							stdscr.refresh()
							
							success = handler_instance.create_1581_partition_sectors(start_track_selection, end_track_selection, p_filename, p_label, p_id)
							
							if success:
								stdscr.addstr(5, 2, "🏆 SUCCESS: 1581 Partition formed and linked cleanly into directory files!", curses.color_pair(5) | curses.A_BOLD)
							else:
								stdscr.addstr(5, 2, "❌ CRITICAL ERROR: Hardware allocation compilation block processing loop failed!", curses.color_pair(2) | curses.A_BOLD)
								
							stdscr.refresh()
							curses.napms(2000)
							curses.curs_set(0)
							
							# Reset menu context flags and force-refresh active file listings
							handler_instance.list_directory()
							menu_panel["file_list"] = handler_instance.file_list
							app_state["menu_mode"] = "PANELS"
							continue
				# =========================================================================
						else:
							app_state["command_buffer"] = f"CRITICAL: Cannot open editor. The {target_side.upper()} panel has NO disk mounted."
							continue
					elif (m_idx == 0 or m_idx == 4) and 0 <= i_idx < len(items) and "View BAM Editor" in items[i_idx]:
						target_side = "left" if m_idx == 0 else "right"
						menu_panel = app_state[target_side]
						
						if menu_panel.get("is_in_container") and not menu_panel.get("no_sector_editor", False):
							handler_instance = menu_panel.get("vfs_handler")
							
							# FIXED: Resolve the active directory track to dynamically load sub-BAM sectors! [1.13]
							active_bam_track = 40
							if handler_instance and getattr(handler_instance, "format_type", "") == "D81":
								active_bam_track = getattr(handler_instance, "current_dir_track", 40)
							
							# Instantiating our updated manager subsystem engine passing the localized target track
							bam_mgr = BAMManager(handler_instance, bam_track=active_bam_track)
							fmt_type = bam_mgr.params["format_type"]
							
							# FIXED: Assign the dynamic max track limit straight from our bounded manager instance!
							max_t = bam_mgr.params["max_tracks"]
							
							app_state["bam_editor_state"] = {
								"archive_name": menu_panel["current_path"].split("//")[-1],
								"format_type": fmt_type,
								"cursor_track": 1,
								"cursor_sector": 0,
								"top_visible_sector": 0,
								"left_visible_track": 1,
								"max_track": max_t,	 # Secure boundary clamp mapping lock
								"sector_map": bam_mgr.params["sector_map"],
								"bam_manager": bam_mgr,
								"status_msg": f"BAM Editor Active. Viewing partition T{active_bam_track} Grid buffer." if active_bam_track != 40 else f"BAM Editor Active. Viewing unified {fmt_type} Grid buffer.",
								"dirty": False
							}
							app_state["menu_mode"] = "BAM_EDITOR"
							continue
						else:
							app_state["command_buffer"] = f"CRITICAL: Cannot open BAM editor. The {target_side.upper()} panel has no disk mounted."
							continue

					# COLUMN SELECTION MATRIX PASS 2: File Operations (View File Viewer HUD)
					elif m_idx == 1:
						target_side = "left" if app_state["active_side"] == "left" else "right"
						panel_obj = app_state[target_side]
						ledger = panel_obj.get("file_list", [])
						h_index = panel_obj.get("highlight_index", 0)
						
						if ledger and h_index < len(ledger):
							sel_file = ledger[h_index]
							
							# FIXED: Allows opening the dropdown list box whether you are browsing a virtual image OR a local host drive file!
							if i_idx == 0: # "View File" selection executed
								try:
									if panel_obj.get("is_in_container") and panel_obj.get("vfs_handler"):
										vfs_node = sel_file["vfs_meta"]
										FileCopyEngine.take_read_problems(panel_obj["vfs_handler"])
										payload = panel_obj["vfs_handler"].extract_file_bytes(vfs_node)
										problem = FileCopyEngine.take_read_problems(panel_obj["vfs_handler"])
									else:
										# Stream straight off your local hard drive file!
										problem = ""
										full_host_file_path = os.path.join(panel_obj["current_path"], sel_file["name"])
										with open(full_host_file_path, 'rb') as host_file_stream:
											payload = host_file_stream.read()
											
									app_state["viewer_runtime_context"] = {
										"file_name": sel_file["name"], 
										"payload": payload, 
										"notice": f"WARNING: {problem}" if problem else "",
										"display_mode": "PROMPT", 
										"scroll_row": 0, 
										"lowercase_toggle": True
									}
									app_state["menu_mode"] = "VIEWER"
									continue
								except Exception as err:
									app_state["command_buffer"] = f"LOAD FAULT: {str(err)}"
									app_state["menu_mode"] = "PANELS"
									continue
							elif i_idx == 1: # "Copy File" selection executed
								app_state["menu_mode"] = "PANELS"
								FileCopyEngine.execute_copy(
									app_state,
									lambda fn: tui_prompt_overwrite(stdscr, fn),
									lambda c, t, fn: tui_show_copy_progress(stdscr, c, t, fn)
								)
								continue
							elif i_idx == 2: # "Rename" selection executed
								app_state["menu_mode"] = "PANELS"
								tui_rename_item_wizard(stdscr, app_state, app_state.get("active_side", "left"))
								continue
							elif i_idx == 3: # "Delete" selection executed
								app_state["menu_mode"] = "PANELS"
								FileDeleteEngine.execute_delete(
									app_state,
									lambda msg: tui_confirm_delete(stdscr, msg)
								)
								continue
							elif i_idx == 4: # "File Info" selection executed
								app_state["menu_mode"] = "PANELS"
								tui_file_info_modal(stdscr, app_state, app_state.get("active_side", "left"))
								continue
							elif i_idx == 5 and "Run in VICE" in items[i_idx]:
								app_state["menu_mode"] = "PANELS"
								tui_run_in_vice(stdscr, app_state, target_side)
								continue
			app_state["menu_mode"] = "PANELS"



		# --- NATIVE TUI TEXT FILE CONTENT PAGER CONTROLLER ---

		# --- FIXED STEP 2: STABLE DUAL SIDEPANELS BROWSING KEYMAPS ---
		if key_stroke == 9: # TAB Key swaps active focus tracks
			app_state["active_side"] = "right" if active_side == "left" else "left"
		elif key_stroke in (curses.KEY_UP, getattr(curses, "KEY_SR", 337), getattr(curses, "KEY_A2", -2), 547, 566):
			is_shift = key_stroke in (getattr(curses, "KEY_SR", 337), 547, 566)
			if hasattr(curses, "PDC_get_key_modifiers") and (curses.PDC_get_key_modifiers() & 0x01):
				is_shift = True
			if not is_shift and os.name == "nt":
				try:
					import ctypes
					u32 = ctypes.windll.user32
					is_shift = bool((u32.GetAsyncKeyState(0x10) & 0x8000) or (u32.GetKeyState(0x10) & 0x8000))
				except Exception:
					pass
			fl_s = panel.get("file_list", [])
			old_i = panel.get("highlight_index", 0)
			TUIController.process_scrolling_movement(panel, "UP", stdscr.getmaxyx())
			new_i = panel.get("highlight_index", 0)
			if is_shift and fl_s:
				anc = panel.setdefault("_sel_anchor", old_i)
				lo_r, hi_r = min(anc, new_i), max(anc, new_i)
				for idx_r, it_r in enumerate(fl_s):
					if it_r.get("name") not in ("..", "SYSTEM"):
						it_r["selected"] = (lo_r <= idx_r <= hi_r)
			else:
				panel.pop("_sel_anchor", None)
		elif key_stroke in (curses.KEY_DOWN, getattr(curses, "KEY_SF", 336), getattr(curses, "KEY_C2", -2), 548, 525):
			is_shift = key_stroke in (getattr(curses, "KEY_SF", 336), 548, 525)
			if hasattr(curses, "PDC_get_key_modifiers") and (curses.PDC_get_key_modifiers() & 0x01):
				is_shift = True
			if not is_shift and os.name == "nt":
				try:
					import ctypes
					u32 = ctypes.windll.user32
					is_shift = bool((u32.GetAsyncKeyState(0x10) & 0x8000) or (u32.GetKeyState(0x10) & 0x8000))
				except Exception:
					pass
			fl_s = panel.get("file_list", [])
			old_i = panel.get("highlight_index", 0)
			TUIController.process_scrolling_movement(panel, "DOWN", stdscr.getmaxyx())
			new_i = panel.get("highlight_index", 0)
			if is_shift and fl_s:
				anc = panel.setdefault("_sel_anchor", old_i)
				lo_r, hi_r = min(anc, new_i), max(anc, new_i)
				for idx_r, it_r in enumerate(fl_s):
					if it_r.get("name") not in ("..", "SYSTEM"):
						it_r["selected"] = (lo_r <= idx_r <= hi_r)
			else:
				panel.pop("_sel_anchor", None)
		elif key_stroke in (32, curses.KEY_IC, 0): # INSERT / Ctrl+Space toggles; plain SPACE selects single & clears others
			fl_s = panel.get("file_list", [])
			hi_s = panel.get("highlight_index", 0)
			is_ctrl_sp = (key_stroke in (curses.KEY_IC, 0))
			if not is_ctrl_sp and os.name == "nt":
				try:
					import ctypes
					u32 = ctypes.windll.user32
					u32.GetAsyncKeyState.restype = ctypes.c_short
					is_ctrl_sp = (u32.GetAsyncKeyState(0x11) < 0)
				except Exception:
					pass
			if not is_ctrl_sp:
				for f_clr in fl_s:
					f_clr.pop("selected", None)
			if 0 <= hi_s < len(fl_s) and fl_s[hi_s].get("name") not in ("..", "SYSTEM"):
				fl_s[hi_s]["selected"] = True if not is_ctrl_sp else (not bool(fl_s[hi_s].get("selected")))
				panel["_sel_anchor"] = hi_s
			TUIController.process_scrolling_movement(panel, "DOWN", stdscr.getmaxyx())
		elif key_stroke in (curses.KEY_HOME, getattr(curses, "KEY_SHOME", 391), 543):
			is_shift = key_stroke in (getattr(curses, "KEY_SHOME", 391), 543)
			if hasattr(curses, "PDC_get_key_modifiers") and (curses.PDC_get_key_modifiers() & 0x01):
				is_shift = True
			if not is_shift and os.name == "nt":
				try:
					import ctypes
					u32 = ctypes.windll.user32
					is_shift = bool((u32.GetAsyncKeyState(0x10) & 0x8000) or (u32.GetKeyState(0x10) & 0x8000))
				except Exception:
					pass
			fl_s = panel.get("file_list", [])
			if is_shift and fl_s:
				anc = panel.setdefault("_sel_anchor", panel.get("highlight_index", 0))
				lo_r, hi_r = min(anc, 0), max(anc, 0)
				for idx_r, it_r in enumerate(fl_s):
					if it_r.get("name") not in ("..", "SYSTEM"):
						it_r["selected"] = (lo_r <= idx_r <= hi_r)
			else:
				panel.pop("_sel_anchor", None)
				for f_clr in fl_s:
					f_clr.pop("selected", None)
			panel["highlight_index"] = 0
			panel["top_visible_row"] = 0
		elif key_stroke in (curses.KEY_END, getattr(curses, "KEY_SEND", 386), 538):
			is_shift = key_stroke in (getattr(curses, "KEY_SEND", 386), 538)
			if hasattr(curses, "PDC_get_key_modifiers") and (curses.PDC_get_key_modifiers() & 0x01):
				is_shift = True
			if not is_shift and os.name == "nt":
				try:
					import ctypes
					u32 = ctypes.windll.user32
					is_shift = bool((u32.GetAsyncKeyState(0x10) & 0x8000) or (u32.GetKeyState(0x10) & 0x8000))
				except Exception:
					pass
			fl_s = panel.get("file_list", [])
			if is_shift and fl_s:
				anc = panel.setdefault("_sel_anchor", panel.get("highlight_index", 0))
				end_i = len(fl_s) - 1
				lo_r, hi_r = min(anc, end_i), max(anc, end_i)
				for idx_r, it_r in enumerate(fl_s):
					if it_r.get("name") not in ("..", "SYSTEM"):
						it_r["selected"] = (lo_r <= idx_r <= hi_r)
			else:
				panel.pop("_sel_anchor", None)
				for f_clr in fl_s:
					f_clr.pop("selected", None)
			if fl_s:
				panel["highlight_index"] = len(fl_s) - 1
				vis_h = max(1, stdscr.getmaxyx()[0] - 9)
				panel["top_visible_row"] = max(0, len(fl_s) - vis_h)
		elif key_stroke == curses.KEY_PPAGE:
			for _ in range(16):
				TUIController.process_scrolling_movement(panel, "UP", stdscr.getmaxyx())
		elif key_stroke == curses.KEY_NPAGE:
			for _ in range(16):
				TUIController.process_scrolling_movement(panel, "DOWN", stdscr.getmaxyx())
		elif key_stroke == 10 or key_stroke == 13 or key_stroke == 343: # Enter pressed on directory panels rows
			# FIXED: All old duplicated code sections are swept out to run off our pristine, unified driver center core!
			active_side_key = app_state["active_side"]
			SharedVFSController.execute_file_activation(
				app_state, active_side_key,
				lambda msg: tui_show_copy_progress(stdscr, 1, 1, msg)
			)
			continue
		elif key_stroke in (ord('m'), ord('M'), curses.KEY_F0 + 2, curses.KEY_F0 + 9):
			if app_state["visual_mode"] == "STANDARD":
				app_state["menu_mode"] = "MENU"
				app_state["active_menu_header_idx"] = 4 if key_stroke == (curses.KEY_F0 + 9) else 0
				app_state["active_menu_item_idx"] = 0
			else:
				app_state["visual_mode"] = "PETSCII"
		elif key_stroke == (curses.KEY_F0 + 5):
			FileCopyEngine.execute_copy(
				app_state,
				lambda fn: tui_prompt_overwrite(stdscr, fn),
				lambda c, t, fn: tui_show_copy_progress(stdscr, c, t, fn)
			)
			continue
		elif key_stroke in (curses.KEY_F0 + 8, curses.KEY_DC):
			FileDeleteEngine.execute_delete(
				app_state,
				lambda msg: tui_confirm_delete(stdscr, msg)
			)
			continue
		elif key_stroke == (curses.KEY_F0 + 4):
			t_side = app_state.get("active_side", "left")
			t_panel = app_state[t_side]
			if (
				t_panel.get("is_in_container") and not t_panel.get("no_sector_editor", False)
				and getattr(t_panel.get("vfs_handler"), "format_type", "") not in ("D2M", "D4M", "DHD")
			):
				app_state["menu_mode"] = "MENU"
				app_state["active_menu_header_idx"] = 0 if t_side == "left" else 4
				app_state["active_menu_item_idx"] = 1
				app_state["_auto_exec_menu"] = True
			else:
				app_state["command_buffer"] = CPMFileSystem.no_editor_text(app_state)
			continue
		elif key_stroke == (curses.KEY_F0 + 7):
			t_side = app_state.get("active_side", "left")
			t_panel = app_state[t_side]
			h_inst = t_panel.get("vfs_handler")
			if t_panel.get("is_in_container") and h_inst and getattr(h_inst, "format_type", "") == "D81":
				if getattr(h_inst, "read_only", False) or t_panel.get("read_only_container", False):
					app_state["command_buffer"] = "ERROR: Target 1581 image is read-only."
					continue
				app_state["menu_mode"] = "MENU"
				app_state["active_menu_header_idx"] = 0 if t_side == "left" else 4
				app_state["active_menu_item_idx"] = 3
				app_state["_auto_exec_menu"] = True
				continue
			else:
				tui_make_subdir_wizard(stdscr, app_state, t_side)
				continue
		elif key_stroke == (curses.KEY_F0 + 30):
			tui_rename_disk_wizard(stdscr, app_state, app_state.get("active_side", "left"))
			continue
		elif key_stroke == (curses.KEY_F0 + 6):
			tui_rename_item_wizard(stdscr, app_state, app_state.get("active_side", "left"))
			continue
		elif key_stroke == 7: # Ctrl+G (Get File Info)
			tui_file_info_modal(stdscr, app_state, app_state.get("active_side", "left"))
			continue


