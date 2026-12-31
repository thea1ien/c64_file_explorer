verify_and_bootstrap_dependencies()


VFSDriverRegistry.register_format(".d64", D64FileSystemPlugin)


VFSDriverRegistry.register_format(".d71", D71FileSystemPlugin)


VFSDriverRegistry.register_format(".dnp", DNPFileSystemPlugin)


VFSDriverRegistry.register_format(".dhd", DHDFileSystemPlugin)


VFSDriverRegistry.register_format(".d2m", D2MFileSystemPlugin)


VFSDriverRegistry.register_format(".d4m", D4MFileSystemPlugin)


VFSDriverRegistry.register_format(".lnx", LNXFileSystemPlugin)


VFSDriverRegistry.register_format(".sdl", LNXFileSystemPlugin)


VFSDriverRegistry.register_format(".arc", ARCFileSystemPlugin)


VFSDriverRegistry.register_format(".sda", ARCFileSystemPlugin)


VFSDriverRegistry.register_format(".sfx", ARCFileSystemPlugin)


VFSDriverRegistry.register_format(".lha", ARCFileSystemPlugin)


VFSDriverRegistry.register_format(".lzh", ARCFileSystemPlugin)


VFSDriverRegistry.register_format(".wra", WRAFileSystemPlugin)


VFSDriverRegistry.register_format(".wr3", WRAFileSystemPlugin)


VFSDriverRegistry.register_format(".cvt", CVTFileSystemPlugin)


VFSDriverRegistry.register_format(".g98", CVTFileSystemPlugin)


VFSDriverRegistry.register_format(".lbr", LBRFileSystemPlugin)


VFSDriverRegistry.register_format(".ark", ARKFileSystemPlugin)


VFSDriverRegistry.register_format(".zip", ZIPFileSystemPlugin)


VFSDriverRegistry.register_format(".d81", D81FileSystemPlugin)


VFSDriverRegistry.register_format(".g64", G64FileSystemPlugin)


if __name__ == "__main__":
	curses.wrapper(main_orchestration_loop)


