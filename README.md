# amirebound

Build private raw AmigaOS 3.2 flash images, with update 3.2.3 or [another one](docs/installation.md#upgrade-amigaos), from licensed installation media with Docker and GNU Make.

| Profile | Hardware | Installed software |
|---|---|---|
| `a600-furia` | A600, Furia | English PAL Workbench, 68020 support, FuriaTune, offline |
| `a600-furia-ecsv2` | A600, Furia, Indivision ECS V2 | As above, plus the Indivision tools |
| `cd32-tf360` | CD32, TF360, 68LC060 | MMULib, SoftIEEE, SLIP, Roadshow 1.15, MUI, AmiSSL 6.2, IBrowse 3.1, DCTelnet |

```sh
make install PROFILE=a600-furia
make install PROFILE=cd32-tf360
make test
```

`make collection` merges games and demos from old backups, and `make selection` picks those a machine can run. See the [library guide](docs/library.md). `make sync` [updates the games on a card](docs/sync.md) and keeps its settings and saves.

`make rom` builds [custom ROMs](docs/roms.md) for these machines, from your own ROM files if you wish. `make release` builds the ROM and the image together.

Images include [system information and hardware tests](docs/diagnostics.md).

Images default to 1024 MiB in `build/`. Set `SIZE_MIB`, `ARCHIVE` and `OUTPUT` as needed. Add `FAST_SOFTIEEE=1` to a `cd32-tf360` build for the faster FPU emulation library of [fpu060](https://github.com/anarkiwi/fpu060), or `FAST_FPU=1` to replace the whole emulator with its FastFPU. See [installation and verification](docs/installation.md). Keep all generated files private.
