C64_File_Explorer - A Python program to perform various functions on C64 disk images and files! (v2.1.1)

Users may now download and run a standalone executable instead of installing Python.
Check out the releases page on the right side of the main repo page for executables for Windows x64, Linux x64, macOS Intel and macOS Silicon

NOTE: This program is still in BETA. While some features do work, others do not work at all or may work incorrectly. Before testing this on any image files, please make sure you have a backup just in case!!
If you are simply wanting to run the program, you only need the main file c64_file_explorer.py. Otherwise it's broken up by the individual source
files inside the /src folder. Running the build.py program will combine these into the single program for you to execute. However, the
current c64_file_explorer file should already be the latest version when an update to the program is made.
You will need Python installed on your computer, along with c64_file_explorer.py. You may wish to also install the curses and pygame libraries,
along with Style's C64_Pro_Mono.ttf font (optional).

Currently the program has a dual-pane explorer setup (similar to Norton Commander/Midnight Commander) It currently supports mounting the following C64 disk image formats:
 
	D64 - Standard 1541 disk image storing data at the sector level
 
	G64 - An enhanced 1541 disk image with data stored as GCR encoded data, just like a real 1541 stores  
		  its data 
		  
	D71 - Similar to the D64, except storage for a 1571 disk image at the sector level
 
	D81 - A disk image of a 1581 disk 

	D2M - CMD FD-2000 series disk image

	D4M - CMD FD-4000 series disk image
	
	DNP - CMD (Creative Micro Designs) Native Partition image. Used on various CMD devices, a flexible 
			partition that can be as large as 16mb

	DHD - CMD Hard Drive disk image



Currently working functions:

	Option to create a working .D64, .G64, .D71, .D81, D2M, .D4M, .DNP and .DHD disk image
	
	Windows users can user the explorer panes to back out of the current root drive to a list of available drive letters.
	
	Options for the .d2m, .d4m, and .dhd images to create, delete and clean up supported partitions
	NOTE: The cleanup option is made to relocate all existing partitions, in case a deleted partition left
	a free space between existing partitions.
	
	Able to browse nested disk images, copy inside of them. As a test, I was able to have a CMD-HD .dhd   
	image, which stacked inside of each other: .dhd > .d4m > .d2m > .d81 > .d71 > a .g64 disk image. And  
	copied a file into the .g64 image. It successfully wrote the changes into each image backwards. Why  
	would you need this? Probably not, but it certainly was an achievement to get to this point!
	
	As mentioned above, you can copy files into disk images as well as delete them.
	
	A track/sector editor for all disk images. Supports following sector links by the cursor 
	location. You can enter text or change bytes as a hex value.
	
	Support on DNP's/native partitions including making, deleting and exploring their subdirectories.
	
	Able to make 1581 subdirectory/partitions on 1581 disk images. This is a visual wizard that lets you see 
	where you can start a partition, then choose the ending. You can then go inside that partition and make 
	one or more partitions the are nested inside.
	
	A file info option which lets you see/change a file type (if on a CBM mounted disk image), see the file size
	in both CBM blocks and conventional sizes, see a file (assumed) memory load address as well as the C64 memory
	address range if the file was loaded into the load address, and the file's Track & sector loading chain
	(if on a CBM disk image).
	
	And the BAM editor below will show you the BAM for the partition you are currently in. A BAM (Block 
	Allocation Map editor) - Allows you to examine the BAM on any of the disk image formats (except for DHD 
	which does not have a BAM). You can navigate the BAM, to see sectors that are allocated or not and change 
	them if you wish. The BAM display even supports DNP images. I'm not aware of another utility that does this)
	I've also added a new option to reverse/inverse the current BAM. Any easy way to either mark a completely empty
	BAM to being almost full, or if you accidently confused the USED and FREE sectors.
	
	A validate disk option - Unlike a normal disk valiation, this safely cleans up unclosed "splat" files and
	rebuilds accurate BAM bitmaps while protecting GEOS border/info blocks, REL side-sector chains, VLIR records, 
	and nested DNP/D81 directory boundaries
	
	Some working mouse support, for the files/directories, menus, and bottom bar options with more plans to add
	more support as progress moves forward.
	
	File viewers: 
	ASCII viewer 
	A PETSCII to ANSI viewer (lets you view PETSCII text files including those with 
	PETSCII color grx such as BBS's commonly. It uses ANSI to display so it's not perfect but it does a decent 
	job.) 
	True PETSCII viewer (this requires that you have the C64 Mono Pro.ttf font that was released by Style.
	It must be installed and set as the active font for your terminal) 
	https://style64.org/release/c64-truetype-v1.2.1-style
	
	A HEX display viewer - Allows you to examine a file at the binary level as both hex and text display. 
	
	Currently it also supports .LNX (lynx) archive files, ARC, ,WRA and WR3, SDA and SFX as well as standard zip-code (4pack) 
	and 6-pack archives.
	
	A 1541 (D64 and G64) disk image to 1541 disk image copier (mostly used to copy a whole disk image from a zipcode
	archive to a created .d64 or .g64 disk image.
	
	There also is a graphical (pygame) visual mode, which is intended to have all of the same features as the 
	text/curses standard display. It's primary purpose is to have this be able to handle displaying PETSCII text files 
	without needing to install the C64 Mono Pro.ttf font
	
	Users can use Home and End keys to quickly move to the top or bottom of lists. File selection also is available via Space Bar, CTRL, and SHIFT keys (currently for multiple file copying)
	
	 Import/Export CMD partitions (1541,1571, 1581, and Native) to/from .d64/.g64, .d71, .d81 and .dnp images
	(NOTE: CMD 1541 partitions only support tracks 1-35 with standard sector data. Some .d64/.g64 can contain extended track 36-40 data
	that will be skipped if encountered. Additionally, most .G64 contain custom data that a 1541 partition cannot support)
 
 This is still a work in progress. Some other features I have planned to include: 
 A BASIC program display option plus import/export between a tokenized BASIC program to a print/viewable format
 An ML disassembler viewer
 Support for other archive formats including LBR, and pkzip zip files.
 Integration with Vice emulator (run a PRG file, mount a disk image, or mount + autorun)
 There might be more to come as I progress further along!

 Screenshots:
 TUI mode: Dual-pane explorer windows (currently showing a mounted .G64 disk image on the left pane, and a 
 CMD Hard-drive Native-mode partition mounted on the right pane)
 <img width="938" height="472" alt="image" src="https://github.com/user-attachments/assets/d0539a3c-5edd-4150-98e6-6ff5fef29314" />

TUI mode: Display PETSCII graphics files via PETSCII to ANSI translation:
<img width="932" height="359" alt="image" src="https://github.com/user-attachments/assets/fb777cbb-a5ef-48e6-85db-a21e08d73aa4" />

TUI mode: Displaying the same file but with the C64 Pro Mono.ttf font by Style installed
<img width="932" height="227" alt="image" src="https://github.com/user-attachments/assets/e098dd25-237b-4aa6-98f7-2f212e68f362" />

TUI mode: BAM (Block Allocation Map) Showing a Native-mode partition's BAM that can be edited:
<img width="920" height="441" alt="image" src="https://github.com/user-attachments/assets/a6c4fb5f-088d-4b63-8b6f-f4536ef72918" />

TUI mode: Sector Editor showing a .dnp being edited
<img width="940" height="436" alt="image" src="https://github.com/user-attachments/assets/c29c0a2d-c109-4f93-b09e-af262fec0a94" />

Pygame visual mode: Dual-pane showing a mounted .lnx file on the left and a .d81 mounted and inside a 1581 
partition/subdirectory.
<img width="759" height="485" alt="image" src="https://github.com/user-attachments/assets/6c07fbcc-2daa-4d53-b07e-103a9ef038b6" />

Pygame visual mode: Showing off the Pygame PETSCII file viewer mode (no extra font needed)
<img width="757" height="483" alt="image" src="https://github.com/user-attachments/assets/8d74ddda-1190-4921-8951-87420ffac531" />

