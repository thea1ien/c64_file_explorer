class ConfigurationManager:
	"""Handles robust JSON configuration file operations with version matrix matching."""
	VERSION = "2.3.0" # Added PETSCII picker for names, reordering/sorting files and adding dividers in directories, and right-click to select a range of files
	FILE_NAME = "c64_file_explorer_config.json"
	DEFAULT_CONFIG = {
		"version": VERSION,
		"visual_mode": "STANDARD",
		"respect_cbm_extensions": True,
		"default_cbm_filetype": "PRG",
		"override_cmd_hd_max_size": False,
		"disable_file_delete_warning": False,
		"vice_support": False,
		"vice_path": "",
		"petscii_pro_font": False,
		"custom_cmd_hd_size_str": "8G" # FIXED: Changed from blocks integer to clean humand-readable string token!
	}

	@staticmethod
	def get_config_file_path():
		"""Resolves config path: uses local script-folder config if unfrozen and already present, otherwise OS user config dir."""
		if not getattr(sys, "frozen", False):
			script_dir = os.path.dirname(os.path.abspath(sys.argv[0])) if sys.argv and sys.argv[0] else os.getcwd()
			local_cfg = os.path.join(script_dir, ConfigurationManager.FILE_NAME)
			if os.path.exists(local_cfg):
				return local_cfg

		if sys.platform.startswith("win"):
			base_dir = os.environ.get("APPDATA") or os.path.expanduser("~")
			cfg_dir = os.path.join(base_dir, "C64FileExplorer")
		elif sys.platform == "darwin":
			cfg_dir = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "C64FileExplorer")
		else:
			base_dir = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
			cfg_dir = os.path.join(base_dir, "c64_file_explorer")

		try:
			os.makedirs(cfg_dir, exist_ok=True)
		except Exception:
			return ConfigurationManager.FILE_NAME
		return os.path.join(cfg_dir, ConfigurationManager.FILE_NAME)

	@staticmethod
	def load_application_settings():
		cfg_path = ConfigurationManager.get_config_file_path()
		if not os.path.exists(cfg_path):
			return dict(ConfigurationManager.DEFAULT_CONFIG)
		try:
			with open(cfg_path, "r") as file_stream:
				loaded_data = json.load(file_stream)
			file_version = loaded_data.get("version", "0.0.0")
			if ConfigurationManager.is_version_newer(file_version, ConfigurationManager.VERSION):
				return dict(ConfigurationManager.DEFAULT_CONFIG)
			runtime_config = dict(ConfigurationManager.DEFAULT_CONFIG)
			for key, value in loaded_data.items():
				if key in runtime_config:
					runtime_config[key] = value
			runtime_config["version"] = ConfigurationManager.VERSION
			return runtime_config
		except Exception:
			return dict(ConfigurationManager.DEFAULT_CONFIG)

	@staticmethod
	def save_application_settings(config_dict):
		try:
			cfg_path = ConfigurationManager.get_config_file_path()
			config_dict["version"] = ConfigurationManager.VERSION
			with open(cfg_path, "w") as file_stream:
				json.dump(config_dict, file_stream, indent=4)
			return True
		except Exception:
			return False

	@staticmethod
	def is_version_newer(version_v1, version_v2):
		try:
			v1_parts = [int(x) for x in version_v1.split(".")]
			v2_parts = [int(x) for x in version_v2.split(".")]
			return v1_parts > v2_parts
		except Exception:
			return False

	@staticmethod
	def trigger_program_reboot():
		if getattr(sys, "frozen", False):
			subprocess.Popen([sys.executable] + sys.argv[1:])
			sys.exit(0)
		current_config = ConfigurationManager.load_application_settings()
		target_visual_mode = current_config.get("visual_mode", "STANDARD")
		executable_path = sys.executable.lower().replace("python.exe", "pythonw.exe") if sys.platform.startswith("win") else sys.executable
		if sys.platform.startswith("win"):
			if target_visual_mode == "PETSCII":
				if "python.exe" in executable_path.lower():
					executable_path = executable_path.lower().replace("python.exe", "pythonw.exe")
			else:
				if "pythonw.exe" in executable_path.lower():
					executable_path = executable_path.lower().replace("pythonw.exe", "python.exe")
		subprocess.Popen([executable_path] + sys.argv)
		sys.exit(0)
