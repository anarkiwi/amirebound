# Preparing a flash card image

## Inputs

Use Docker with BuildKit and GNU Make. The Docker daemon must have access to the archive and output paths. The container runs as the current user with supplementary group 3001. The default output directory is the ignored `build/` directory.

Keep the archive outside the checkout. The Docker build context includes only code, tests and dependency configuration. Runtime preparation mounts the archive read-only and disables networking. Protect the output like the archive. It contains licensed software, ROMs and potentially a personal key.

The profile paths in [amirebound.py](../amirebound.py) are relative to the archive root. The private `manifests/inputs.sha256` lists SHA-256 digests and relative names in sha256sum format. Make a new manifest only from trusted originals. For example, in a private archive with the same layout, run the following once from its root.

```sh
mkdir -p manifests
find hardware licenses os recovered roms software -type f -exec sha256sum {} + > manifests/inputs.sha256
```

## Prepare

```sh
make prepare PROFILE=a600-furia
make prepare PROFILE=cd32-tf360
```

Each command checks the selected profile and creates a new kit. To rebuild, choose a fresh `OUTPUT` directory or move the previous kit aside. Backups and games are never build inputs.

### CD32 package selection

Each profile uses its own kit and image filename. Use the same `PROFILE` for prepare and pack.

- `cd32-tf360` uses the recovered CPU files and the original registered Roadshow installer.
- `cd32-tf360-updated` uses the full installer nested in Roadshow 1.15, IBrowse 2.5.9 and AmiSSL 5.27.
- `cd32-tf360-ibrowse3` selects IBrowse 3.1 with AmiSSL 6.2. Check [key eligibility](https://www.ibrowse.info/download.php) before relying on registration. Only the full 68K/PPC 2.5 license includes this major upgrade.

Both updated variants take the four libraries from MMULib 47.12 and the SoftIEEE program from the standalone package. This selects softieee.library 40.7, while the standalone package contains library 40.6. Keep profile choices separate during hardware testing.

## Native installation

This step uses the supplied Amiga installers. It is currently interactive. Use a directory-backed Amiga emulator with Amiga file protection support. Keep the two machines' systems separate.

1. Create an empty `system` directory inside the kit and mount it as the writable Amiga volume `flash`. Use the kit's `kickstart.rom` as the main ROM. The CD32 file is a 512 KiB Kickstart, separate from the CD32 extended ROM. An emulator configured for full CD32 emulation may require the extended ROM separately.
2. Boot `3.2/Install3.2.adf`, install the English system to `flash` and supply the requested disks from `3.2/`. Select the matching machine modules and CPU support. Use a 68020 for the Furia or a 68060 without a hardware FPU for the TF360.
3. Cold boot the installed system. Allow at least 2 MiB free and run the English installer on `3.2.3/Update3.2.3.adf`. Supply disks from `3.2.3/`. Install the matching modules for disk-based ROM updates, then remove the disks and reboot. An extra boot can occur with older physical ROMs. The 3.2.3 update accepts 3.2 directly.
4. For the CD32, mount `installers` separately. Run Install_Roadshow, Install-MUI, Install-AmiSSL and Install-IBrowse from their respective drawers. Install to the system volume with MUI, AmiSSL and IBrowse in its root. Use the registered Roadshow distribution and enable its network startup. Check that `S:User-Startup` executes `S:Network-Startup`. Keep only Slip active under `DEVS:NetInterfaces` once packed.
5. Shut down the emulator. Preserve any Amiga metadata sidecars. The packer expects `system/S/Startup-Sequence` and supports FS-UAE `.uaem` metadata and a sibling `system.xdfmeta`.

## Pack

```sh
make pack PROFILE=a600-furia SIZE_MIB=1024
make pack PROFILE=cd32-tf360 SIZE_MIB=1024
```

Choose an integer size in MiB that fits the target medium. The example creates a 1 GiB image. A 1 MiB RDB area precedes the 304 MiB bootable `flash` partition. The remaining space becomes `flash2`. Both use DOS3 FFS with 4096-byte blocks. Output needs hard-link support and a new filename.

Packing merges the kit's `overlay` on the Amiga filesystem without editing the source directory. The A600 gets C:FuriaTune. The CD32 gets the selected CPU libraries and SoftIEEE, the IBrowse key, the SLIP driver and network settings. The packer leaves SoftIEEE startup unchanged. The reference card had no explicit launch in either startup script.

The CD32 expects a separately configured WiFi bridge on serial unit 0 at 115200 baud. SLIP uses 192.168.240.2/24, gateway 192.168.240.1 and DNS 8.8.8.8. Edit the private overlay before packing if the bridge differs.

## Verify

Boot a disposable copy of the output image first. Confirm Workbench starts from flash, flash2 mounts, CPU CHECKINSTALL succeeds and a cold reboot completes with the installed ROMs. For CD32 check the active Slip interface, gateway reachability, DNS resolution and IBrowse registration. Test the FPU-less configuration on hardware before relying on it. CI uses synthetic media and reads back files and protection flags from generated images. It does not run the licensed installers or boot hardware.
