# A600 with Indivision ECS V2 and PCMCIA CompactFlash

```sh
make install PROFILE=a600-furia-ecsv2
```

The profile is `a600-furia` plus two private archive inputs. Both keep the layout of the original drawers.

| Input | Contents |
|---|---|
| `hardware/indivision-ecsv2/IndivisionECSv2-1.9.zip` | `IndiVision/` drawer and its icon |
| `hardware/pcmcia-cf/cfd-1.27-fat95.zip` | `CFD/` and `FAT95/` drawers |

## Indivision ECS V2

The configuration tool, flashtool, firmware, presets and rescue disk image go into `SYS:System/IndiVision`. The default configuration is also the saved one in `ENVARC:`. The installer never writes to the board, which keeps its own copy of the settings. Run `IndivisionECSv2` and choose Save to change them.

ECS modes such as Productivity need ECS mode enabled in the tool and a driver from `SYS:Storage/Monitors` moved to `SYS:Devs/Monitors`.

## PCMCIA CompactFlash

`CF0:` is mounted at startup with `compactflash.device` and the fat95 filesystem, for FAT formatted cards. `pcmciacheck`, `pcmciaspeed` and `cfddebug` are in C.

The Furia disables the slot by default. According to the FuriaTune help, holding Ctrl and both Amiga keys for three seconds enables it and disables 4 MB of memory.
