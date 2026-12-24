# Building flash images

Use Docker with BuildKit and GNU Make on Linux. The Docker host needs access to the private archive and output directory. Runtime containers use the current UID and GID plus group 3001. No physical device is required.

## Install

```sh
make install PROFILE=a600-furia
make install PROFILE=cd32-tf360
```

Choose an integer `SIZE_MIB` that fits your card. Each build creates a new sparse file named after its profile. Output needs hard-link support. Set `OUTPUT` to a fresh absolute directory to repeat a build. The default is the ignored `build/` directory in the checkout.

The first MiB contains the RDB. The bootable `flash` partition occupies 304 MiB. The remainder is `flash2`. Both use DOS3 FFS with 4096-byte blocks. The default 1024 MiB image leaves unused space on larger cards.

## Private inputs

Keep the archive outside the checkout. The [profile definitions](../amirebound.py) use paths relative to `ARCHIVE`, which defaults to `/synology/scratch-archive/retro/commodore/amiga`. The archive is mounted read-only, networking is disabled during installation and temporary files live in memory. The images contain licensed material and the CD32 image includes the personal IBrowse key.

Run `make check PROFILE=cd32-tf360` or `make check PROFILE=a600-furia` to verify input SHA-256 digests without installing. For a new archive only, generate the manifest once from trusted originals in the archive root.

```sh
mkdir -p manifests
find hardware licenses os roms software -type f -exec sha256sum {} + > manifests/inputs.sha256
```

## Installation choices

The Python installer reads the licensed 3.2 CD and applies the cumulative 3.2.3 update directly. It uses the distribution disks to assemble the English PAL hard-drive installation, including GlowIcons, the hard-drive startup scripts, compressed updates, PAL monitor and machine-specific ROM modules. It preserves Amiga file protection using FS-UAE sidecars while staging. With the existing physical ROMs, loading updated modules can cause an extra startup reset.

The installer checks Workbench files and the selected ROM modules against the publisher's InstallCheck manifests before adding profile software. It checks the PAL driver in its active location and excludes the temporary editor backup `T/ed-backup`. The distribution MD5 records are compatibility checks. The private SHA-256 manifest pins the input archives.

The A600 uses the CPU libraries on the 3.2 MMULibs disk. FuriaTune is available in C. The CD32 uses libraries from MMULib 47.12, including softieee.library 40.7, and the standalone SoftIEEE executable. SetPatch loads the CPU support. No duplicate SoftIEEE launch is added.

The CD32 uses the full Roadshow 1.15 installer payload, MUI 5, AmiSSL 6.2 and IBrowse 3.1 with the non-FPU JavaScript library. [IBrowse key eligibility](https://www.ibrowse.info/download.php) depends on the original license tier. Copying a 2.5 key does not grant a license upgrade.

The serial WiFi bridge must already be configured. Roadshow starts SLIP on serial unit 0 at 115200 baud, using 192.168.240.2/24, gateway 192.168.240.1 and DNS 8.8.8.8. No wireless credentials are stored in the profile.

## Verification

Run the [offline FS-UAE boot check](../boot/README.md) with the private ROMs to capture the startup sequence.

Boot a copy of each image first. Confirm Workbench starts from flash, flash2 mounts and the system cold boots with the installed ROMs. On the physical CD32 check the Slip interface, gateway reachability, DNS, HTTPS and IBrowse registration. CI uses synthetic floppies and reads back files and protection flags from generated images.

## Separate media and packing commands

`make prepare PROFILE=cd32-tf360` exports a private kit of ADFs, the emulation ROM, extracted installers and a profile overlay. To pack a custom system instead, place the installed directory under `build/cd32-tf360/system` with `S/Startup-Sequence`, then run `make pack PROFILE=cd32-tf360`. The packer applies the kit overlay in the image and supports FS-UAE `.uaem` metadata and an adjacent `system.xdfmeta`. The automated install uses neither previously exported kits nor old card images.
