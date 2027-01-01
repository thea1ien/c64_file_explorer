class TUIDropDownMenu:
	"""Renders action column overlays, drop-down cards, and setting windows."""

	SHORTCUT_MAP = {
		"Make Subdir": "F7",
		"Create 1581 Partition": "F7",
		"View File": "F3",
		"Copy File": "F5",
		"Rename": "F6",
		"Rename Disk / ID": "CTRL+F6",
		"Delete": "F8",
		"File Info": "CTRL+G",
	}

	@staticmethod
	def format_aligned_menu_items(raw_items):
		"""Formats menu rows with a clean aligned '│ SHORTCUT' column on the right."""
		parsed = []
		max_lbl = 0
		max_key = 0
		for raw in raw_items:
			if "─────" in raw:
				parsed.append((raw, None))
				continue
			lbl = raw.rstrip()
			sc = TUIDropDownMenu.SHORTCUT_MAP.get(lbl.strip(), "")
			max_lbl = max(max_lbl, len(lbl))
			max_key = max(max_key, len(sc))
			parsed.append((lbl, sc))

		formatted = []
		for lbl, sc in parsed:
			if sc is None:
				formatted.append(lbl)
			elif max_key > 0:
				key_col = sc.ljust(max_key) if sc else (" " * max_key)
				formatted.append(f"{lbl.ljust(max_lbl)} │ {key_col} ")
			else:
				formatted.append(f"{lbl.ljust(max_lbl)} ")
		return formatted

	@staticmethod
	def build_menu_items(menu_idx, global_tui_state=None, panel_state=None):
		"""Single source of truth for Left, File, Command, Options, and Right menus across TUI & Pygame."""
		current_view_side = "left" if menu_idx == 0 else "right" if menu_idx == 4 else global_tui_state.get("active_side", "left") if global_tui_state else "left"
		true_panel = global_tui_state[current_view_side] if global_tui_state else (panel_state or {})
		show_sector_editor = true_panel.get("is_in_container", False) and not true_panel.get("no_sector_editor", False) and getattr(true_panel.get("vfs_handler"), "format_type", "") not in ("D2M", "D4M", "DHD")

		menu_items = []
		if menu_idx == 0 or menu_idx == 4:
			if show_sector_editor:
				handler = true_panel.get("vfs_handler")
				fmt = getattr(handler, "format_type", "HOST") if handler else "HOST"
				menu_items = [" Rescan Directory ", " View Sector Editor "]
				if fmt in DiskValidatorEngine.SUPPORTED_FORMATS: # Archives have no block map
					menu_items.append(" View BAM Editor ")
				if fmt == "G64":
					menu_items.append(" View/Edit GCR Stream ")
				if fmt == "D81":
					menu_items.append(" Create 1581 Partition ")
			else:
				menu_items = [" Rescan Directory "]
			cpm_label = CPMFileSystem.switch_label(true_panel)
			if cpm_label:
				menu_items.append(cpm_label)
				if CPMFileSystem.boot_source(global_tui_state, current_view_side):
					menu_items.append(" Copy CP/M System from Other Panel ")
			if ImageCreatorEngine.is_panel_writable(true_panel):
				menu_items.append(" Create Image ")
				menu_items.append(" Create Archive ")
			if RecoveryDialog.can_recover(true_panel):
				menu_items.append(" Recover CMD Image ")
			if CMDPartitionManager.is_cmd_pt_view(true_panel):
				menu_items.extend([" Create New Partition ", " Set Default Partition ", " Delete Partition ", " Partition Cleanup "])
				device = CMDPartitionManager.get_device_number(true_panel.get("vfs_handler"))
				if device is not None:
					menu_items.append(f" Set Device Number (now {device}) ")
			show_exp, show_imp, _, imp_lbl = DiskCopyEngine.get_partition_xfer_menu_state(global_tui_state, "left" if menu_idx == 0 else "right")
			if show_exp:
				menu_items.append(" Export partition to Disk image ")
			if show_imp:
				menu_items.append(imp_lbl)
			if SubdirCreatorEngine.get_panel_mkdir_mode(true_panel) is not None:
				menu_items.append(" Make Subdir ")
			dc_show, _, dc_lbl, _ = DiskCopyEngine.get_disk_copy_menu_state(global_tui_state, "left" if menu_idx == 0 else "right")
			if dc_show:
				menu_items.append(dc_lbl)
			if DiskValidatorEngine.can_validate_panel(true_panel):
				menu_items.append(" Validate Disk ")
			if RenameEngine.can_rename_disk_header(true_panel):
				menu_items.append(" Rename Disk / ID ")
			if DirectoryOrder.can_reorder(true_panel):
				menu_items.append(" Reorder Files ")
			if ImageCreatorEngine.can_format_disk(true_panel):
				menu_items.append(" Format Disk ")
			if ViceEngine.enabled() and ViceEngine.mounted_disk(true_panel):
				menu_items.append(" Open Disk in VICE ")
		elif menu_idx == 1:
			menu_items = [" View File ", " Copy File ", " Rename ", " Delete ", " File Info "]
			if ViceEngine.enabled():
				menu_items.append(" Run in VICE ")
		elif menu_idx == 2:
			menu_items = [" Mount Archive ", " Run Script Macro "]
		elif menu_idx == 3:
			menu_items = [" Settings ", " Dev Mode ", " ─────────────── ", " Credits Info "]
		return TUIDropDownMenu.format_aligned_menu_items(menu_items)

	@staticmethod
	def draw_menu_card(stdscr, menu_idx, active_item_idx, panel_state, global_tui_state=None):
		menu_columns = {0: 2, 1: 10, 2: 18, 3: 29, 4: 40}
		start_x = menu_columns[menu_idx]
		start_y = 1
		
		# FIXED: Determine which underlying panel data array matches this specific menu column card index
		current_view_side = "left" if menu_idx == 0 else "right" if menu_idx == 4 else global_tui_state.get("active_side", "left") if global_tui_state else "left"
		true_panel = global_tui_state[current_view_side] if global_tui_state else panel_state
		
		handler = true_panel.get("vfs_handler")		
		is_virtual = true_panel.get("is_in_container", False)
		no_editor_flag = true_panel.get("no_sector_editor", False)
		show_sector_editor = true_panel.get("is_in_container", False) and not true_panel.get("no_sector_editor", False) and getattr(true_panel.get("vfs_handler"), "format_type", "") not in ("D2M", "D4M", "DHD")

		menu_items = []
		menu_items = TUIDropDownMenu.build_menu_items(menu_idx, global_tui_state, panel_state)

		# FIXED: Guard check and geometry dimension variables restored cleanly! [1.26]
		if not menu_items: 
			return None
			
		card_width = max(len(x) for x in menu_items) + 2
		card_height = len(menu_items) + 2

		stdscr.attron(curses.color_pair(4))
		for r in range(card_height):
			curr_y = start_y + r
			if r == 0: 
				stdscr.addstr(curr_y, start_x, "┌" + "─" * (card_width - 2) + "┐")
			elif r == card_height - 1: 
				stdscr.addstr(curr_y, start_x, "└" + "─" * (card_width - 2) + "┘")
			else:
				stdscr.addstr(curr_y, start_x, "│" + " " * (card_width - 2) + "│")
				item_text = menu_items[r - 1]
				display_text = f"{item_text:<{card_width - 2}}"
				if (r - 1) == active_item_idx:
					stdscr.attron(curses.color_pair(3))
					stdscr.addstr(curr_y, start_x + 1, display_text)
					stdscr.attroff(curses.color_pair(3))
					stdscr.attron(curses.color_pair(4))
				else:
					if "───" in item_text: 
						stdscr.addstr(curr_y, start_x + 1, "─" * (card_width - 2))
					else: 
						stdscr.addstr(curr_y, start_x + 1, display_text)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()
		return menu_items

	@staticmethod
	def show_settings_popup(stdscr, global_tui_state):
		max_rows, max_cols = stdscr.getmaxyx()
		box_w, box_h = 68, 22
		start_x = (max_cols - box_w) // 2
		start_y = (max_rows - box_h) // 2

		config = ConfigurationManager.load_application_settings()
		curr_mode = config.get("visual_mode", "STANDARD")
		curr_ext = config.get("respect_cbm_extensions", True)
		curr_type = config.get("default_cbm_filetype", "PRG")
		curr_override = config.get("override_cmd_hd_max_size", False)
		curr_disable_del_warn = config.get("disable_file_delete_warning", False)

		curr_vice = bool(config.get("vice_support", False))
		form = FieldForm()
		path_field = TextField(str(config.get("vice_path", "") or ""), 400, wide=True)
		vice_seen, vice_note = None, (False, "")

		orig_size_str = str(config.get("custom_cmd_hd_size_str", "8G")).strip().upper()
		size_field = TextField(orig_size_str, 8, str.upper, lambda char: char.isdigit() or char in "MGB")
		active_row_idx = 0

		while True:
			form.start(start_x, start_x + box_w)
			stdscr.attron(curses.color_pair(4))
			for r in range(box_h):
				curr_y = start_y + r
				if r == 0:
					stdscr.addstr(curr_y, start_x, "┌" + "─" * (box_w - 2) + "┐")
				elif r == box_h - 1:
					stdscr.addstr(curr_y, start_x, "└" + "─" * (box_w - 2) + "┘")
				else:
					stdscr.addstr(curr_y, start_x, "│" + " " * (box_w - 2) + "│")

			stdscr.addstr(start_y + 1, start_x + 4, f" GLOBAL EXPLORER CONFIGURATION INTERFACE (v{ConfigurationManager.VERSION})", curses.A_BOLD)
			stdscr.addstr(start_y + 2, start_x + 2, "─" * (box_w - 4))

			t0 = "[X]" if curr_mode == "PETSCII" else "[ ]"
			r0 = f" {t0} Switch visual mode to PETSCII "
			s0 = curses.color_pair(3) if active_row_idx == 0 else curses.color_pair(4)
			stdscr.addstr(start_y + 4, start_x + 4, f"{r0:<{box_w - 8}}", s0)

			t1 = "[X]" if curr_ext else "[ ]"
			r1 = f" {t1} Respect CBM file name extensions (.prg/.seq) "
			s1 = curses.color_pair(3) if active_row_idx == 1 else curses.color_pair(4)
			stdscr.addstr(start_y + 5, start_x + 4, f"{r1:<{box_w - 8}}", s1)

			r2 = f" [ ] Default Fallback Filetype Selector: < {curr_type} > "
			s2 = curses.color_pair(3) if active_row_idx == 2 else curses.color_pair(4)
			stdscr.addstr(start_y + 6, start_x + 4, f"{r2:<{box_w - 8}}", s2)

			t3 = "[X]" if curr_override else "[ ]"
			r3 = f" {t3} Override CMD-HD Max Size Setting "
			s3 = curses.color_pair(3) if active_row_idx == 3 else curses.color_pair(4)
			stdscr.addstr(start_y + 7, start_x + 4, f"{r3:<{box_w - 8}}", s3)

			r4 = f"     ↳ Target Disk Image Max Size: [ {size_field.show(8)}] "
			s4 = curses.color_pair(3) if active_row_idx == 4 else curses.color_pair(4)
			if not curr_override:
				stdscr.addstr(start_y + 8, start_x + 4, f"{r4:<{box_w - 8}}", curses.A_DIM | s4)
			else:
				form.put_text(stdscr, 4, start_x + 4, start_y + 8, f"{r4:<{box_w - 8}}", s4, size_field, active_row_idx == 4)

			help_text = "     Accepts 'G' or 'GB' for gigabytes and 'MB' for megabytes."
			stdscr.addstr(start_y + 9, start_x + 4, f"{help_text:<{box_w - 8}}", curses.color_pair(4) | curses.A_DIM)

			t5 = "[X]" if curr_disable_del_warn else "[ ]"
			r5 = f" {t5} Disable file delete warning "
			s5 = curses.color_pair(3) if active_row_idx == 5 else curses.color_pair(4)
			stdscr.addstr(start_y + 11, start_x + 4, f"{r5:<{box_w - 8}}", s5)

			vice_path = path_field.text
			if vice_seen != (curr_vice, vice_path): # Looking for the files on every key press would be slow on a network drive
				vice_seen = (curr_vice, vice_path)
				vice_note = ViceEngine.status(vice_path) if curr_vice else (False, "")
			for row_v, y_v, text_v in (
				(6, 13, f" {'[X]' if curr_vice else '[ ]'} VICE emulator support "),
				(7, 14, f"     ↳ Path: [ {path_field.show(43)}] "),
				(8, 15, "     ↳ [ Browse... ] "),
			):
				attr_v = curses.color_pair(3) if active_row_idx == row_v else curses.color_pair(4)
				form.put_text(
					stdscr, row_v, start_x + 4, start_y + y_v, f"{text_v:<{box_w - 8}}", attr_v if row_v == 6 or curr_vice else attr_v | curses.A_DIM,
					path_field if row_v == 7 else None, active_row_idx == 7,
				)
			stdscr.addstr(start_y + 16, start_x + 4, f"       {vice_note[1]}"[:box_w - 8].ljust(box_w - 8), curses.color_pair(4) | (0 if vice_note[0] else curses.A_BOLD))

			footer_text = " [UP/DN] Move │ [ENTER/SPACE] Toggle/Edit │ [Q/ESC] Save & Exit "
			footer_x = start_x + ((box_w - len(footer_text)) // 2)
			stdscr.attron(curses.color_pair(4))
			stdscr.addstr(start_y + 18, footer_x, footer_text, curses.A_REVERSE)
			stdscr.attroff(curses.color_pair(4))
			stdscr.refresh()

			popup_key = EditorMouse.text_getch(stdscr)
			if popup_key == getattr(curses, "KEY_MOUSE", 409):
				try:
					_, mx, my, _, bstate = curses.getmouse()
					if "press" not in EditorMouse.text_kinds(bstate):
						continue
					import time
					now_m = time.monotonic()
					if (now_m - global_tui_state.get("_last_settings_click_ts", 0.0)) < 0.25:
						continue
					global_tui_state["_last_settings_click_ts"] = now_m
					row_map = {
						start_y + 4: 0,
						start_y + 5: 1,
						start_y + 6: 2,
						start_y + 7: 3,
						start_y + 8: 4,
						start_y + 11: 5,
						start_y + 13: 6,
					}
					if curr_vice:
						row_map.update({start_y + 14: 7, start_y + 15: 8})
					if start_x <= mx < start_x + box_w and my in row_map:
						active_row_idx = row_map[my]
						form.click(mx, my) # Puts the cursor where a text was clicked
						if active_row_idx in (4, 7):
							continue
						popup_key = 10
					elif my == start_y + 18 or not (start_x <= mx < start_x + box_w and start_y <= my < start_y + box_h):
						popup_key = 27
					else:
						continue
				except Exception:
					continue

			# In the path field, all letters belong to the path
			if active_row_idx == 7 and path_field.text_key(popup_key):
				continue
			setting_rows = 9 if curr_vice else 7

			if popup_key in [27, ord('q'), ord('Q')]:
				if curr_mode == "PETSCII" and pygame is None and not tui_offer_pygame_install(stdscr, global_tui_state):
					curr_mode = "STANDARD"
				global_tui_state["visual_mode"] = curr_mode

				raw_final_str = size_field.text.strip().upper()
				if not raw_final_str:
					raw_final_str = "8G"

				digit_chars = [c for c in raw_final_str if c.isdigit()]
				unit_chars = [c for c in raw_final_str if not c.isdigit() and c in ['M', 'G', 'B']]

				try:
					scalar_val = int("".join(digit_chars)) if digit_chars else 8
				except ValueError:
					scalar_val = 8

				computed_blocks = 16777216
				if 'M' in unit_chars:
					computed_blocks = (scalar_val * 1048576) // 512
				else:
					computed_blocks = (scalar_val * 1073741824) // 512

				if computed_blocks < 40960:
					computed_blocks = 40960
					raw_final_str = "20MB"

				if computed_blocks > 16777216:
					computed_blocks = 16777216
					raw_final_str = "8G"

				saved_payload = {
					"version": ConfigurationManager.VERSION,
					"visual_mode": curr_mode,
					"respect_cbm_extensions": curr_ext,
					"default_cbm_filetype": curr_type,
					"override_cmd_hd_max_size": curr_override,
					"custom_cmd_hd_size_str": raw_final_str,
					"custom_cmd_hd_blocks_value": computed_blocks,
					"disable_file_delete_warning": curr_disable_del_warn,
					"vice_support": curr_vice,
					"vice_path": vice_path.strip(),
					"petscii_pro_font": PetsciiPicker.uses_pro_font(),
				}
				ConfigurationManager.save_application_settings(saved_payload)
				break

			elif popup_key in [curses.KEY_UP, ord('w'), ord('W')]:
				active_row_idx = (active_row_idx - 1) % setting_rows
			elif popup_key in [curses.KEY_DOWN, ord('s'), ord('S')]:
				active_row_idx = (active_row_idx + 1) % setting_rows

			elif active_row_idx == 4 and curr_override:
				size_field.text_key(popup_key)

			elif popup_key in (10, 13, 32):
				if active_row_idx == 0:
					curr_mode = "PETSCII" if curr_mode == "STANDARD" else "STANDARD"
				elif active_row_idx == 1:
					curr_ext = not curr_ext
				elif active_row_idx == 2:
					curr_type = "SEQ" if curr_type == "PRG" else "PRG"
				elif active_row_idx == 3:
					curr_override = not curr_override
				elif active_row_idx == 5:
					curr_disable_del_warn = not curr_disable_del_warn
				elif active_row_idx == 6:
					curr_vice = not curr_vice
				elif active_row_idx == 8:
					path_field.text = tui_browse_vice(stdscr, vice_path) or vice_path


	@staticmethod
	def show_dev_mode_popup(stdscr, global_tui_state):
		"""Interactive live state inspector & boolean flag toggler for left/right panels."""
		max_rows, max_cols = stdscr.getmaxyx()
		box_w, box_h = 74, 21
		start_x = max(0, (max_cols - box_w) // 2)
		start_y = max(0, (max_rows - box_h) // 2)

		inspect_side = global_tui_state.get("active_side", "left")
		selected_row = 0

		toggle_keys = [
			"is_in_container",
			"read_only_container",
			"no_sector_editor",
		]

		while True:
			p = global_tui_state[inspect_side]
			handler = p.get("vfs_handler")
			h_name = handler.__class__.__name__ if handler else "None (Host OS)"
			h_fmt = getattr(handler, "format_type", "HOST") if handler else "HOST"
			h_ro = getattr(handler, "read_only", False) if handler else False
			h_no_se = getattr(handler, "no_sector_editor", False) if handler else False

			rows = [
				("Target Panel Side", f"< {inspect_side.upper()} >  (Press ENTER/SPACE to switch)", True),
				("panel['is_in_container']", str(p.get("is_in_container", False)), False),
				("panel['read_only_container']", str(p.get("read_only_container", False)), True),
				("panel['no_sector_editor']", str(p.get("no_sector_editor", False)), True),
				("handler.read_only", str(h_ro), handler is not None),
				("handler.no_sector_editor", str(h_no_se), handler is not None),
				("vfs_handler Class", h_name, False),
				("handler.format_type", str(h_fmt), False),
				("current_path", str(p.get("current_path", ""))[:42], False),
				("backed_host_path", str(p.get("backed_host_path", ""))[:42], False),
			]

			stdscr.attron(curses.color_pair(4))
			for r in range(box_h):
				curr_y = start_y + r
				if r == 0:
					stdscr.addstr(curr_y, start_x, "┌" + "─" * (box_w - 2) + "┐")
				elif r == box_h - 1:
					stdscr.addstr(curr_y, start_x, "└" + "─" * (box_w - 2) + "┘")
				else:
					stdscr.addstr(curr_y, start_x, "│" + " " * (box_w - 2) + "│")

			stdscr.addstr(start_y + 1, start_x + 3, " DEV MODE: LIVE PANEL & VFS STATE INSPECTOR", curses.A_BOLD)
			stdscr.addstr(start_y + 2, start_x + 2, "─" * (box_w - 4))

			for idx, (label, val, editable) in enumerate(rows):
				tag = "[TOGGLE]" if editable else "[READ]  "
				line_txt = f" {tag} {label:<28}: {val}"
				attr = curses.color_pair(3) if idx == selected_row else (curses.color_pair(4) if editable else curses.color_pair(4) | curses.A_DIM)
				stdscr.addstr(start_y + 4 + idx, start_x + 3, f"{line_txt:<{box_w - 6}}", attr)

			footer = " [UP/DN] Select │ [ENTER/SPACE] Toggle Value │ [Q/ESC] Close "
			stdscr.addstr(start_y + box_h - 3, start_x + ((box_w - len(footer)) // 2), footer, curses.A_REVERSE)
			stdscr.attroff(curses.color_pair(4))
			stdscr.refresh()

			key = stdscr.getch()
			if key in (27, ord('q'), ord('Q')):
				break
			elif key == curses.KEY_UP:
				selected_row = (selected_row - 1) % len(rows)
			elif key == curses.KEY_DOWN:
				selected_row = (selected_row + 1) % len(rows)
			elif key in (10, 13, curses.KEY_ENTER, ord(' ')):
				if selected_row == 0:
					inspect_side = "right" if inspect_side == "left" else "left"
				elif selected_row in (2, 3): # Changing is_in_container by hand would leave the panel half mounted
					k = toggle_keys[selected_row - 1]
					p[k] = not bool(p.get(k, False))
				elif selected_row == 4 and handler is not None:
					handler.read_only = not bool(getattr(handler, "read_only", False))
				elif selected_row == 5 and handler is not None:
					handler.no_sector_editor = not bool(getattr(handler, "no_sector_editor", False))


	@staticmethod
	def show_credits_popup(stdscr):
		max_rows, max_cols = stdscr.getmaxyx()
		box_w, box_h = 58, 10
		start_x = (max_cols - box_w) // 2
		start_y = (max_rows - box_h) // 2

		stdscr.attron(curses.color_pair(4))
		for r in range(box_h):
			curr_y = start_y + r
			if r == 0: 
				stdscr.addstr(curr_y, start_x, "┌" + "─" * (box_w - 2) + "┐")
			elif r == box_h - 1: 
				stdscr.addstr(curr_y, start_x, "└" + "─" * (box_w - 2) + "┘")
			else: 
				stdscr.addstr(curr_y, start_x, "│" + " " * (box_w - 2) + "│")
		stdscr.addstr(start_y + 2, start_x + 4, " C64 File Explorer ", curses.A_BOLD)
		stdscr.addstr(start_y + 4, start_x + 6, "Designed by The Alien & The Explorer AI (Gemini) ", curses.color_pair(5) | curses.A_BOLD)
		stdscr.addstr(start_y + 5, start_x + 18, "https://lv426bbs.com", curses.A_UNDERLINE)
		stdscr.addstr(start_y + 8, start_x + (box_w - 30) // 2, " Press ANY KEY to return safely...", curses.A_BLINK)
		stdscr.attroff(curses.color_pair(4))
		stdscr.refresh()
		stdscr.getch()


