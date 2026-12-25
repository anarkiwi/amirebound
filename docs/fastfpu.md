# FastFPU

`FastFPU` is a clean-room FPU emulator for 68LC060 systems. It replaces the SoftIEEE exception handler as well as `softieee.library`. It is based on the Motorola manuals, the published Exec interfaces and black-box behaviour. It contains no vendor code.

## Use

```sh
make install PROFILE=cd32-tf360 FAST_FPU=1
```

SoftIEEE remains the default. The option cannot be combined with `FAST_SOFTIEEE=1`, whose arithmetic is already included.

The image has no `LIBS:softieee.library`, so `680x0.library` does not start the vendor emulator. `C:FastFPU` runs straight after `SetPatch` in `S:Startup-Sequence`.

To change an existing system:

1. Run `make softieee` and copy `build/softieee/FastFPU` to `C:`.
2. Rename `LIBS:softieee.library`.
3. Add `C:FastFPU` after `SetPatch` in `S:Startup-Sequence` and reboot.

Undo steps 2 and 3 to go back. If a system does not start, boot without a startup sequence from the early startup menu first.

`FastFPU` reports a 68881 and 68882 in `AttnFlags`. `FastFPU HIDDEN` leaves the flags alone. It refuses to start without a 68060 family CPU or when an FPU is already reported.

## Design

- `handler.S` decodes the common arithmetic, loads, stores and branches and calls the arithmetic routines directly.
- `emulator.c` handles everything else: `fmovem`, control registers, conditional instructions, `fsave` and `frestore`, enabled exceptions, tracing and all 68020 addressing modes.
- `basic.S` and `softieee.c` are the arithmetic of the [library](softieee.md).
- `traps.py` runs the handler in tests on frames like those of a 68LC060.

Each task gets its own FPU registers when it first uses the FPU. They are in the memory list of the task, so Exec frees them when the task ends. Exec is not patched.

## Speed

These are timed loops of 200,000 iterations with extended operands in a patched FS-UAE, less the loop overhead. The emulator is not cycle accurate, so treat the ratios as estimates for real hardware.

| Instruction | Speedup over SoftIEEE |
|---|--:|
| `fcmp` | 6.5 |
| `fadd` | 6.0 |
| `fintrz` | 5.9 |
| `fdiv` | 4.9 |
| `fmul` | 4.3 |
| `fmove.s` to memory | 3.7 |
| `fsqrt` | 2.7 |
| `fsin` | 2.6 |

## Limits

- It has not been tested on a physical 68LC060.
- Instructions are emulated in supervisor mode. Interrupts stay enabled, but tasks are not switched during an instruction. The elementary functions take longest.
- Supervisor code that uses the FPU in a task without FPU registers shares one set of registers.
- MuRedox needs `softieee.resource` and does not work with it.
- MuForce attributes an invalid access by an FPU instruction to the emulator.
- Unpatched FS-UAE 3.1.66 builds the wrong exception frame for a 68LC060. See [the library notes](softieee.md#speed).
