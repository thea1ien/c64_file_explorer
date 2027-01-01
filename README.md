C64_File_Explorer - A Python program to perform various functions on C64 disk images and files! (v2.5.0)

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
	location. You can enter text or change bytes as a hex value. With the mouse, click a byte (or its character)
	to put the cursor there, and click the [+], [-] and [J] options to go to the next or previous sector or to 
	follow a sector link.
	
	Support on DNP's/native partitions including making, deleting and exploring their subdirectories.
	
	Able to make 1581 subdirectory/partitions on 1581 disk images. This is a visual wizard that lets you see 
	where you can start a partition, then choose the ending. You can then go inside that partition and make 
	one or more partitions the are nested inside.
	
	A file info option which lets you see/change a file type (if on a CBM mounted disk image), see the file size
	in both CBM blocks and conventional sizes, see a file (assumed) memory load address as well as the C64 memory
	address range if the file was loaded into the load address, and the file's Track & sector loading chain
	(if on a CBM disk image).
	
	CMD HD device number - A real CMD HD stores the device number it starts with on the drive itself. The bottom of the panel
	shows it when a .dhd is open (DEV), next to the default partition. "Set Device Number" in the Left and Right menus changes it
	(8 to 29, like CMD's HD-TOOLS), and you can choose it when you create a .dhd (12 is CMD's default). It matters when the image
	is written to a real drive. VICE ignores it, and uses the number you attach the image to. If you change the drive's settings
	with HD-TOOLS inside of VICE, check the number afterwards, as VICE shows its own number to HD-TOOLS. FD drives don't store a
	number.
	
	And the BAM editor below will show you the BAM for the partition you are currently in. A BAM (Block 
	Allocation Map editor) - Allows you to examine the BAM on any of the disk image formats (except for DHD 
	which does not have a BAM). You can navigate the BAM, to see sectors that are allocated or not and change 
	them if you wish. The scroll bars show where you are, and can be clicked or dragged with the mouse. Clicking
	a sector puts the cursor there, double-clicking it toggles it between used and unused, and the mouse wheel scrolls
	through the sectors. The options at the bottom (Toggle, Reverse, Write, Exit) can be clicked too. The BAM display even supports DNP images. I'm not aware of another utility that does this)
	I've also added a new option to reverse/inverse the current BAM. Any easy way to either mark a completely empty
	BAM to being almost full, or if you accidently confused the USED and FREE sectors.
	
	A GCR editor for .G64 images ("View/Edit GCR Stream" in the Left and Right menus) - Shows how the disk is really recorded, and
	can change it. Nothing is written to the image until you choose Write to Image, and every change can be undone.
	Track overview: the density, length, sync marks and good or bad sectors of every track, with half-tracks and anything unusual
	Blocks: everything between two sync marks, with its position and sync length in bits, the size of the gap after it, and if it
	is the header or the data of a sector. A bad checksum or bad GCR can be deliberate, as part of a copy protection
	Block: the GCR bytes next to what they decode to, or disassembled at a start address of your choice
	Alignment map: where a sector starts on each track, and if the tracks are lined up with each other
	Whole track: all bytes as they are stored in the image, with the sync marks
	Edit: type over the GCR bytes, the decoded bytes or the text of a block, or over any byte of the whole track. A checksum is only
	corrected if you ask for it, as a wrong one can be part of a copy protection. A track always keeps its length
	Rotate: move the start of a track by bytes or degrees, or start it at a block. Line up: rotate all tracks so that a sector starts
	at the same place on each of them, or a number of degrees after the track before
	
	If both panels show the same folder or the same disk image, a change made in one of them shows up in the other one too.
	
	A validate disk option - Unlike a normal disk valiation, this safely cleans up unclosed "splat" files and
	rebuilds accurate BAM bitmaps while protecting GEOS border/info blocks, REL side-sector chains, VLIR records, 
	and nested DNP/D81 directory boundaries
	
	Mouse support for the files/directories, menus, bottom bar options, settings, viewers, and the BAM and sector editors.
	Text fields (file names, disk names, IDs, paths and so on) have a cursor: click a field to put it there, or use Left/Right, Home and
	End. Typing inserts at the cursor, Backspace deletes in front of it and DEL the character under it.
	
	File viewers: 
	ASCII viewer 
	A PETSCII to ANSI viewer (lets you view PETSCII text files including those with 
	PETSCII color grx such as BBS's commonly. It uses ANSI to display so it's not perfect but it does a decent 
	job.) 
	True PETSCII viewer (this requires that you have the C64 Mono Pro.ttf font that was released by Style.
	It must be installed and set as the active font for your terminal) 
	https://style64.org/release/c64-truetype-v1.2.1-style
	
	The ASCII and PETSCII viewers work out whether a file was made for 40 or 80 columns. If the guess is wrong, press 8
	to switch. Files that do not say whether they need the lowercase or the uppercase/graphics character set are opened
	with the one that fits best, and C switches. In the PETSCII to ANSI viewer, W doubles the width of each character, for proportions closer to a real C64.
	
	The options in the viewer menu and in the top or bottom lines of the viewers can also be clicked with the mouse.
	In all viewers, the arrow keys, Page Up/Down, Home/End and the mouse wheel scroll through files longer than the screen.
	
	A HEX display viewer - Allows you to examine a file at the binary level as both hex and text display. 
	
	A BASIC listing viewer - Shows the BASIC program in a file. The viewer menu tells if a file has BASIC, BASIC followed by
	machine language or data, or no BASIC at all. C switches between two styles: capital letters with names like {CLR}, {RVS ON} and
	{3 DOWN}, as printed in magazines, and the style of the petcat program that comes with VICE. BASIC V2 (C64/VIC-20), V3.5
	(Plus/4) and V7 (C128) are recognized.
	E exports the listing to a text file on the computer.
	
	Convert a text listing into a BASIC program - Turns a text file with a listing, in either style, into a tokenized .prg
	that runs on a C64 or in VICE. It can be written to a folder or straight into a disk image. Keyword abbreviations and
	? for PRINT work too.
	
	A machine language (6502/6510) disassembly viewer - Uses the load address of the file, so that the addresses are the real ones.
	BASIC in front of the code is skipped, and undocumented instructions are marked with *.
	The bytes are also shown as text at the right, so that you can spot messages and screen data between the code. C switches
	that text between ASCII, PETSCII and screen codes (the form in which text is stored in the C64's screen memory).
	
	Currently it also supports .LNX (lynx) archive files, LBR (library files), ARK (ARKive, read-only), PKZIP .ZIP (read-only), ARC, LHA, WRA and WR3, and the
	self-extracting SDA, SDL (Lynx) and SFX, as well as standard zip-code (4pack) and 6-pack archives.

	Create Archive (in the Left and Right menus): makes an archive in that panel from the files you selected in the other
	panel. Types: .arc, .lnx, .lbr, .lha, .sfx and .wr3. An .sfx that is too large to run on a C128 in 128 mode is refused.
	It can also pack a whole 1541 disk (a mounted .d64, .g64 or 1541 partition) as a zip-code 4-pack or 6-pack. It stops
	where the real Zip-Code would stop with an error, and warns you first if some of the disk's data can't be kept.
	REL files can be stored in .arc and .lnx, the only types that keep the record length (for the .lnx, use Lynx XV on the C64:
	Ultimate Lynx 3 can't unpack REL files). GEOS files are stored in Convert (.cvt) format, except in .wr3, which
	holds them as real GEOS files, like Wraptor does.

	Recover CMD Image (in the Left and Right menus, when a .d2m, .d4m or .dhd file is highlighted, even one that doesn't open):
	repairs damaged CMD images. The image itself is never changed, everything is saved to a copy or a folder. It corrects missing
	or extra bytes inside of the image, builds a lost partition table, headers and block maps again, and repairs HDOS in the
	system partition of a hard drive image (1.92). Disk images that are stored as files are not mistaken for partitions.
	It can also save every partition as a disk image, find lost or deleted files and folders (also CP/M files in a 1581 CP/M
	partition), and save or use a partition table file. At the end it shows what was repaired, and which files are probably
	damaged or incomplete. Print buffer and foreign partitions can only be found through a partition table.

	CP/M disks - When a mounted .d64, .g64, .d71, .d81 or CMD partition is a CP/M disk, the program recognizes it, and the Left or
	Right menu has Switch to CP/M Mode. The panel then shows the CP/M files, which you can view, copy, rename and delete like any others,
	between CP/M disks, folders on the computer, and Commodore disk images and archives. Switch to CBM Mode goes back.
	Four formats are supported: CP/M 2.2 of the C64 (1541), and CP/M 3.0 of the C128 on 1541, 1571 and 1581 disks. All were tested with
	the real CP/M in VICE.
	CP/M names have 8 letters and an ending of 3, so longer names are shortened. Before anything is copied, the program checks if all
	files fit, both in space and in directory entries (one for each 16 KB of a file, or 32 KB on a 1571 disk). If not, it says what is
	missing and doesn't change the disk. The bottom line of the panel shows how much of both is free.
	CP/M stores the length of a file only in steps of 128 bytes, so a copied file can be up to 127 bytes longer. Text is copied as it is,
	without changing PETSCII to ASCII. Files are written for user 0. Files of other users are marked with U1 to U15.
	Create Image also makes empty CP/M disks in the four formats. They don't contain the CP/M system, as that belongs to Commodore. To make one
	start CP/M, open it in CP/M mode with a CP/M disk of yours that can start CP/M in the other panel, and choose Copy CP/M System from
	Other Panel. For a 1581 disk, the other one must be a 1581 disk too. For C128 1541 and 1571 disks, either type will do.
	Importing a CP/M disk of the C128 (.d81) into a .dhd makes a CP/M partition, so that a C128 can boot from it.

	CP/M archives - Open like the Commodore ones, read-only. Commodore and CP/M programs use the endings .lbr, .arc and .ark for
	different formats, so the program looks at what is in the file to know which one it is. Supported are CP/M libraries (.lbr, from NULU
	and LU), .arc and .ark archives (from ARK on CP/M or ARC on MS-DOS), and single packed files (squeezed, crunched and LZH, with a Q, Z or
	Y in the middle of the ending, such as .DQC, .DZC and .DYC). Packed files inside of a library are shown with their original name, and
	are unpacked when you view or copy them, for example straight to a CP/M disk in the other panel. The type column shows how a file is
	packed: SQZ, CRU, LZH or PAK. The size is the packed one, except in .arc and .ark. A damaged file is not copied, and the message
	tells you why. Files packed with the old CRUNCH 1 are not supported.

	REL (relative) files - Can be copied between all disk image types, and out of .arc, .sda, .lnx and .ark archives. Record length
	and index are made to fit the disk they go to. On the computer they become .r00 files, the format that VICE and other
	emulators use, and copying an .r00 file into a disk image makes a real REL file again. A disk with 1541 or 1571 format holds
	at most 720 data blocks per REL file, like the real drives.
	
	VICE emulator support (off by default). Turn it on under Options > Settings, then type the path to the folder where x64sc is,
	or use Browse to go there. x128 is expected in the same folder. When it is on, the menus have two more options:
	Run in VICE (File menu) - Runs the highlighted program, also from inside a disk image or archive. Programs that load at the start
	of BASIC on a C128 ($1C01 or $4001) start in x128, all others in x64sc. A program inside a .d64, .g64, .d71 or .d81 starts with that disk
	in drive 8 (write-protected), so that it can load its other files. .t64, .tap and .crt files can be started too.
	If a disk image is highlighted (.d64, .g64, .d71, .d81, .d2m, .d4m or .dhd), you choose between C64 and C128, and between attaching the
	disk only or also starting its first program.
	Open Disk in VICE (Left and Right menus) - The same choices for the disk image that is open in that panel.
	VICE can save to a disk that you open this way, so the disk is closed in the panels first. A disk inside an archive or another disk
	image is opened as a copy, and changes made to it in VICE are not kept.
	Drive 8 gets the matching drive type for that run only. Your own VICE settings are not changed. The CMD drives need their ROM files to be
	set up in VICE.
	
	A 1541 (D64 and G64) disk image to 1541 disk image copier (mostly used to copy a whole disk image from a zipcode
	archive to a created .d64 or .g64 disk image.
	
	A Format Disk option for .d64, .g64, .d71, .d81 and .dnp images (and CMD partitions), with your own disk name and ID
	
	There also is a graphical (pygame) visual mode, which is intended to have all of the same features as the 
	text/curses standard display. It's primary purpose is to have this be able to handle displaying PETSCII text files 
	without needing to install the C64 Mono Pro.ttf font
	
	Users can use Home and End keys to quickly move to the top or bottom of lists. File selection also is available via Space Bar, CTRL, and SHIFT keys (currently for multiple file copying)
	To select a range of files with the mouse, click the first file and then right-click the last one. Shift+click does the same,
	but Windows Terminal and some other terminals use Shift+click for selecting text and don't pass it on.
	
	PETSCII characters in names: press F2 while renaming a file, a CMD partition or a disk (or while formatting one) to choose from all PETSCII
	characters, like an on-screen keyboard. This allows names such as those used for directory artwork. A preview shows how the name looks on
	the C64, in uppercase/graphics or lowercase. In text mode, F3 switches between look-alike characters and the C64 Pro Mono font. 
	Renaming keeps the exact characters of the old name that you don't change, and so does copying from one disk to another.
	
	Reorder Files (in the Left and Right menus, for .d64, .g64, .d71, .d81 and .dnp images and CMD partitions): move files up and down
	the directory with the keys or by dragging them with the mouse, or sort them from A to Z or Z to A. Nothing is written to the disk until you save.
	D adds a dividing line (a DEL entry with 0 blocks, stored like Maverick's Directory Editor does it), Shift+D one made of any PETSCII
	character or text, and X removes one. Sorting keeps the dividers in place and sorts the files between them.
	
	 Import/Export CMD partitions (1541,1571, 1581, and Native) to/from .d64/.g64, .d71, .d81 and .dnp images
	(NOTE: CMD 1541 partitions only support tracks 1-35 with standard sector data. Some .d64/.g64 can contain extended track 36-40 data
	that will be skipped if encountered. Additionally, most .G64 contain custom data that a 1541 partition cannot support)
 
 This is still a work in progress. Some other features I have planned to include: 
 Support for other archive formats.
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

