# Custom ROMs

`make rom` rebuilds a Kickstart ROM from your licensed ROM and module disks. The result is private, like the images.

```sh
make rom PROFILE=a600-furia
make rom PROFILE=cd32-tf360
```

The files are in `rom/` under `OUTPUT`. Burn the `burn` file without further byte swapping. The `emulator` file is the main ROM for the [boot check](../boot/README.md).

| Machine | Chip | Starts from | Change |
|---|---|---|---|
| A600 | 27C400 | The ROM in the update | Moves `scsi.device` by two bytes, and `con-handler` out of its way |
| CD32 | 27C800 | 3.2 banks 0 and 1 | Replaces the modules which the startup script of the update would load |

## Use your own ROM files

`UPDATE` selects [another AmigaOS update](installation.md#upgrade-amigaos). `ROM` selects the ROM to start from, as the absolute path of a file or of a folder which holds only its parts.

```sh
make rom PROFILE=cd32-tf360 ROM=/path/to/folder UPDATE=/path/to/new-update.lha
```

The files may be a chip image, two banks, or an emulator image, in either byte order. The checksum of the ROM tells which. Name the parts so that they sort in order. For a CD32 the main ROM is enough, and the extended ROM then comes from the archive.

The modules to change must be those of 3.2 or of the selected update. Modules which are already current stay as they are, so a ROM which needs no change comes out the same.

## A600 with a Furia EC020

The stock 3.2.1 and 3.2.3 ROMs stop at a black screen when a drive is connected. The same driver starts once its read loop is aligned to a longword. Do not load `scsi.device` from disk, because that can undo the alignment.

## CD32 with a TF360

With the 3.2 ROM the startup script loads newer modules and resets the machine. A reset at that point can hang until the reset button is pressed. The custom ROM already has these modules, so the script does not reset. It checks for the newest module of the update, and still loads the modules with an older ROM. `exec.library`, `scsi.device` and the extended ROM stay as they are in 3.2.

This ROM and an image with `FAST_FPU=1` work on CD32s with a TF360 and a 68LC060. If a CD32 starts without the TF360, but shows changing colours with it, clean the contacts and refit the TF360 first.

The CD32 has [one 1 MB chip](https://eab.abime.net/showthread.php?p=541097). Bank 0 is its first half and holds the even words. Bank 1 is its second half and holds the odd words.

## How modules are placed

A module is moved only if the ROM holds it byte for byte as its load file produces it. The load file then relocates every address in it. The largest modules are placed first. If they do not fit, further modules move, starting with the smallest.
