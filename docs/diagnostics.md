# Diagnostics

`make install` adds a `Diagnostics` drawer to `system`. Set `DIAGNOSTICS=0` to leave it out.

| Program | Use |
|---|---|
| xSysInfo 0.12.0 | Lists the hardware and measures CPU, memory and drive speed |
| SysInfo 4.4 | Gives speeds which can be compared with published ones |
| AmigaTestKit 1.21 | Tests memory, floppy drives, controllers, video and audio. Reboot afterwards. The ADF is for a machine which cannot start from its card |
| Hardware Report | Saves a full xSysInfo report as `state:Reports/Hardware.txt` |
| Check Furia | A600 only. Checks that the parts of the card are detected and switched on |

## Check a Furia EC020

1. Run **Check Furia** from a cold start. Every line should say `PASS`. The card adds 8 MB of fast RAM by itself. Another 1.5 MB appears by itself on some cards, and FuriaTune's `addmem` option adds it on others. The PCMCIA mode, started by holding Ctrl and both Amiga keys for three seconds, removes 4 MB.
2. Run **SysInfo** and choose Speed. The manual of the card shows these figures with `FuriaTune shadowrom ide on` active.

| Measurement | Manual |
|---|---|
| Dhrystones | 5717 |
| Speed against an A600 | 10.80 |
| MIPS | 5.96 |
| MFLOPS | 0.81 |
| CPU clock | 31.60 MHz |

3. Run **AmigaTestKit**, choose the memory test and let it make several passes over all memory. Errors can come from a bad contact, the power supply or a memory chip.
4. Repeat the first step once the machine is warm. Results which change with temperature point to the contacts between the card and the CPU, or to aged capacitors.

## Check a CD32 with a TF360

1. Run **xSysInfo**. It should show a 68LC060 at 50 MHz, 128 MB of fast RAM and 2 MB of chip RAM. With the custom ROM it shows OS 3.2.2 and ROM 47.96, because the ROM keeps the 3.2 version number. It shows a 68882 when the FPU emulator is active.
2. Run a program which needs an FPU. The demo When We Ride On Our Enemies by Skarla is one. If it is in your collection, start it from a Shell:

```
Stack 100000
CD user:Demos/W/WhenWeRideAGA
Ride.exe
```
