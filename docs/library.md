# Game and demo library

`library.py` merges the WHDLoad titles of any number of backups into one collection, then unpacks the titles a machine can run. The backups are only needed once.

## Import

```sh
make collection COLLECTION=/private/library \
    SOURCES="/private/cd32.img /private/a600.img /private/recovered.tar.zst /private/Elf.lha"
```

Paths are absolute, contain no spaces and have distinct file names. Import more sources at any time by running it again with the same collection. Run one import at a time.

| Source | Formats |
|---|---|
| Disk images | Partition tables with FFS or PFS3 volumes |
| Archives | tar, optionally compressed with zstd, gzip, bzip2 or xz, zip and LhA |
| Directories | Files with optional FS-UAE `.uaem` sidecars |

A title is the outermost drawer holding a WHDLoad slave, with its icon. Files elsewhere are not imported. The command counts them by folder, which shows what a source holds besides WHDLoad titles. Disk images need space for their contents in `OUTPUT` while they are read.

The collection has one zip file per title in `titles/` and an index in `catalog.jsonl`. Copies with the same files are stored once and list every place they came from. Icons, dates and protection bits do not make a copy different, so the first imported icon is kept. Copies which differ in any other file are all kept, including those which only differ in saved games.

Older filesystems limit names to 30 characters, which cuts `.slave` short for 25 character titles. The import restores the suffix, because icons refer to the full name.

## Select

```sh
make selection PROFILE=a600-furia-ecsv2 COLLECTION=/private/library \
    KICKSTARTS=/private/runtime/Kickstarts PREFER=a600.img
make install PROFILE=a600-furia-ecsv2 DATA="$PWD/build/a600-furia-ecsv2-data" \
    WHDLOAD=/private/runtime SIZE_MIB=30000
```

[platforms.toml](../platforms.toml) gives the chipset and memory of each profile. The A600 profiles assume 2 MiB of chip RAM, which needs a trapdoor expansion. Lower `chip_kib` to 1024 without one. A title is included when at least one of its slaves fits, going by the AGA flag, chip RAM, expansion RAM and Kickstart in the slave header. Without `KICKSTARTS` the Kickstart is not checked. The header cannot show every incompatibility, such as a game which fails on a 68060.

Copies of the same kind and drawer name count as one title. The selection takes the playable copy whose slave states the highest version. `PREFER` names the source to use when versions are equal. Titles with different names stay separate, even with the same slave, because slaves are shared by data disks and sequels.

`build/PROFILE-data.json` lists each selected title with its origin, and each skipped title with the reasons.
