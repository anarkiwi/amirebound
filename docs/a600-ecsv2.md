# A600 with Indivision ECS V2

```sh
make install PROFILE=a600-furia-ecsv2
```

The profile is `a600-furia` plus the private archive input `hardware/indivision-ecsv2/IndivisionECSv2-1.9.zip`, which holds the `IndiVision/` drawer and its icon.

The configuration tool, flashtool, firmware, presets and rescue disk image go into `SYS:System/IndiVision`. The default configuration is also the saved one in `ENVARC:`. The installer never writes to the board, which keeps its own copy of the settings. Run `IndivisionECSv2` and choose Save to change them.

ECS modes such as Productivity need ECS mode enabled in the tool and a driver from `SYS:Storage/Monitors` moved to `SYS:Devs/Monitors`.
