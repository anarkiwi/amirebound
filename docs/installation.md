# Building flash images

Use Docker with BuildKit and GNU Make on Linux. The Docker host needs access to the private archive and output directory. Runtime containers use the current UID and GID plus group 3001. No physical device is required.

## Install

```sh
make install PROFILE=a600-furia
make install PROFILE=cd32-tf360
```

Choose an integer `SIZE_MIB` that fits your card. Each build creates a new sparse file named after its profile. Output needs hard-link support. Set `OUTPUT` to a fresh absolute directory to repeat a build. The default is the ignored `build/` directory in the checkout.

The first MiB contains the RDB. All partitions use 4096-byte FFS blocks and limit transfers to `0x1FE00` bytes, which is safe for every IDE driver.

| Partition | Size | Filesystem | Contents |
|---|---|---|---|
| `system` | 256 MiB, boots | DOS3 | Workbench, drivers and WHDLoad |
| `state` | 256 MiB | DOS7 | WHDLoad saves and your own files |
| `user` | The rest | DOS7 | Games, demos and applications |

DOS7 allows long filenames and needs a 3.2 ROM. `SIZE_MIB=0` makes the smallest image which holds `DATA`. The default 1024 MiB image leaves unused space on larger cards.

## Upgrade AmigaOS

Pass the absolute path of a newer update package as Hyperion publishes it. `make release` builds the ROM and the image from it.

```sh
make release PROFILE=a600-furia UPDATE=/path/to/new-update.lha OUTPUT="$PWD/build/new"
make release PROFILE=cd32-tf360 UPDATE=/path/to/new-update.lha OUTPUT="$PWD/build/new"
```

The update must be cumulative for 3.2. Its version comes from its contents. `UPDATE` also works with `make install`, `make rom`, `make prepare` and `make check`. The build stops if the package lacks a disk or a startup script which it needs, or if the read loop of the A600 driver has changed. The private manifest does not cover a package given this way. The build uses the checksums in the package if it has any, which 3.2.1 and 3.2.2 do not.

To build from a certain ROM, add [`ROM`](roms.md#use-your-own-rom-files). Try the result in the [boot check](../boot/README.md) before you burn or write anything.

## Optional software collection

Pass an absolute directory on the Docker host to either `make install` or `make pack`. Keep `OUTPUT` outside this tree.

```sh
make install PROFILE=cd32-tf360 DATA="$PWD/build/collection" SIZE_MIB=8192 OUTPUT="$PWD/build/card"
```

The directory must already exist. Docker mounts it read-only. Its contents go directly into the root of `user:`. For example, `collection/Games` becomes `user:Games`. Use unpacked files and include any FS-UAE `.uaem` sidecars to preserve protection bits and comments. The packer rejects symlinks and case collisions. Folders in the top two levels get a drawer icon if they have none. Icons in the top three levels are arranged by name in rows which fit a PAL screen. Leave room for filesystem overhead when choosing a size.

The Python CLI accepts `--data PATH` for both commands. Omit the option for an empty `user` partition. To change the collection on a finished card, use [`make sync`](sync.md).

## Private inputs

Keep the archive outside the checkout. The [profile definitions](../amirebound.py) use paths relative to `ARCHIVE`, which defaults to `/synology/scratch-archive/retro/commodore/amiga`. The archive is mounted read-only, networking is disabled during installation and temporary files live in memory. The images contain licensed material and the CD32 image includes the personal IBrowse key.

Run `make check PROFILE=cd32-tf360` or `make check PROFILE=a600-furia` to verify input SHA-256 digests without installing. For a new archive only, generate the manifest once from trusted originals in the archive root.

```sh
mkdir -p manifests
find hardware licenses os roms software -type f -exec sha256sum {} + > manifests/inputs.sha256
```

## Installation choices

The Python installer reads the licensed 3.2 CD and applies the cumulative update directly. It uses the distribution disks to assemble the English PAL hard-drive installation, including GlowIcons, the hard-drive startup scripts, compressed updates, PAL monitor and machine-specific ROM modules. It preserves Amiga file protection using FS-UAE sidecars while staging. If the physical ROM is older than the update, loading its modules can cause extra startup resets. A [custom ROM](roms.md) avoids this on the CD32.

An A600 with a Furia needs a [custom ROM](roms.md). For another A600, burn the `A600` file ending in `.bin` from `ROMs/` in the update to a 27C400 without further byte swapping. The `.rom` file beside it is the same ROM in emulator byte order.

The installer checks Workbench files and the selected ROM modules against the publisher's InstallCheck manifests before adding profile software. It checks the PAL driver in its active location and excludes the temporary editor backup `T/ed-backup`. The distribution MD5 records are compatibility checks. The private SHA-256 manifest pins the input archives.

The A600 uses the CPU libraries on the 3.2 MMULibs disk. FuriaTune is available in C. `a600-furia-ecsv2` adds the [Indivision ECS V2](a600-ecsv2.md) tools. The CD32 uses libraries from MMULib 47.12, including softieee.library 40.7, and the standalone SoftIEEE executable. SetPatch loads the CPU support. No duplicate SoftIEEE launch is added. `FAST_SOFTIEEE=1` replaces softieee.library with the [faster version](https://github.com/anarkiwi/fpu060/blob/main/docs/softieee.md) from fpu060. `FAST_FPU=1` installs [FastFPU](https://github.com/anarkiwi/fpu060/blob/main/docs/fastfpu.md) in place of both SoftIEEE files and starts it after SetPatch.

The CD32 uses the full Roadshow 1.15 installer payload, MUI 5, AmiSSL 6.2 and IBrowse 3.1 with the non-FPU JavaScript library. [IBrowse key eligibility](https://www.ibrowse.info/download.php) depends on the original license tier. Copying a 2.5 key does not grant a license upgrade.

The serial WiFi bridge must already be configured. Roadshow starts SLIP on serial unit 0 at 115200 baud, using 192.168.240.2/24, gateway 192.168.240.1 and DNS 8.8.8.8. No wireless credentials are stored in the profile. The network starts in the background. `Configure WiFi` in the `DCTelnet` drawer opens the settings console of an [esp_slip_router](https://github.com/martin-ger/esp_slip_router) bridge.

## Verification

Run the [offline FS-UAE boot check](../boot/README.md) with the private ROMs to capture the startup sequence.

Boot a copy of each image first. Confirm Workbench starts from system, state and user mount and the system cold boots with the installed ROMs. On the physical CD32 check the Slip interface, gateway reachability, DNS, HTTPS and IBrowse registration. CI uses synthetic floppies and reads back files and protection flags from generated images.

## Separate media and packing commands

`make prepare PROFILE=cd32-tf360` exports a private kit of ADFs, the emulation ROM, extracted installers and a profile overlay. To pack a custom system instead, place the installed directory under `build/cd32-tf360/system` with `S/Startup-Sequence`, then run `make pack PROFILE=cd32-tf360`. The packer applies the kit overlay in the image and supports FS-UAE `.uaem` metadata and an adjacent `system.xdfmeta`. The automated install uses neither previously exported kits nor old card images.

## Recover a private data partition

Build the container with `make image`. To read a trusted RDB backup, run

```sh
mkdir -p build
docker run --rm --network none --read-only --user "$(id -u):$(id -g)" \
    --mount "type=bind,src=$PWD/build,dst=/out" \
    --mount "type=bind,src=$ARCHIVE/images/backups/cd32/cd32.img,dst=/source.img,readonly" \
    --entrypoint python amirebound:local recover.py /source.img /out/recovered
```

Set `ARCHIVE` to the private archive root on the Docker host first. The default partition is `user`. Cards from earlier versions need `--partition flash2`. Use `--partition NAME` for another FFS partition. Recovery needs a fresh destination and space for the unpacked data plus a metadata sidecar for every entry. It writes `data/` and `inventory.jsonl`. Each file has a path, byte count and SHA-256. Recognised WHDLoad slave headers supply memory sizes in bytes, chipset flags and available title and Kickstart information. The version field is the required WHDLoad interface version. Negative expansion memory is optional. Check the release documentation for accelerator and FPU compatibility.

## WHDLoad

For `make install`, set `WHDLOAD` to an absolute directory containing [WHDLoad_dev.lha](https://www.whdload.de/) and optionally a `Kickstarts/` directory with licensed ROMs and their matching `.RTB` files. Pin and verify these private inputs separately. The installer adds WHDLoad, WHDLoadCD32, WHDInfo, DIC, RawDIC and Patcher to C, installs ROM pairs in Devs/Kickstarts and directs saves to `state:Saves`. Back up `state` before replacing a card.

```sh
make install PROFILE=a600-furia WHDLOAD="$PWD/build/runtime" \
    DATA="$PWD/build/selection" OUTPUT="$PWD/build/a600-card" SIZE_MIB=2048
```

Copy complete selected install directories, their drawer icons and sidecars into the selection. Use Workbench's Show All Files for drawers without icons. Keep archived originals separate from updates and test both profiles before deploying.
