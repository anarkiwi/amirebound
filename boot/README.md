# Inspect a boot under FS-UAE

From the checkout, run one of the following with the raw image path on the Docker host.

```sh
boot/run.sh a600-furia "$PWD/build/a600-furia.img" 25
boot/run.sh cd32-tf360 "$PWD/build/cd32-tf360.img" 25
```

Both inputs mount read-only. The emulator runs offline in Xvfb. Inspect the PNG sequence and emulator logs under `build/boot/<profile>/`. Set `OUTPUT` to another absolute directory for repeat runs. Override `ARCHIVE` to change the ROM source, or set `KICKSTART` to the absolute path of an emulator image from `make rom`. Keep all captures private.

The duration argument sets the number of seconds to capture at one frame per second. A successful capture alone says nothing about the installed software. Check for a Workbench desktop after ROM updates, with the system, state and user volumes visible and no startup errors. Increase the duration for slow hosts.

The script checks FS-UAE's log for all three RDB partitions. It uses an A600 with a 68EC020 for Furia and a CD32 with a 68LC060 for TF360. Both have 2 MiB of chip RAM and 8 MiB of fast RAM. This tests CPU and OS boot. Physical accelerator behavior, CD media and serial WiFi still require hardware tests.

For CD32, keep both original AmigaShop bank files under `roms/cd32/3.2/ks_cd32_from_amigashop/`. The container interleaves the two 16-bit banks, checks the extended ROM against FS-UAE's expected CD32 checksum and holds it only in temporary memory. It uses the 512 KiB UAE main ROM for Kickstart.

FS-UAE 3.1.66 handles FPU instructions on a 68LC060 differently from the MC68060 manual, which stops [FastFPU](https://github.com/anarkiwi/fpu060). The container builds it with a [patch](fs-uae-68lc060.patch).
