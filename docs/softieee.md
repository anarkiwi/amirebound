# Fast SoftIEEE library

`softieee/` contains a clean-room `softieee.library` for 68LC060 systems. It replaces only the arithmetic library. The vendor SoftIEEE program still traps FPU instructions and decodes them. [FastFPU](fastfpu.md) replaces both. The implementation is based on the published library interface, the Motorola manuals and black-box comparison. It contains no vendor code.

## Use

```sh
make install PROFILE=cd32-tf360 FAST_SOFTIEEE=1
```

The vendor library remains the default. To update an existing system, run `make softieee`, back up `LIBS:softieee.library`, copy `build/softieee/softieee.library` over it and reboot. `Version softieee.library` reports 40.100 for this build. Restore the backup to go back.

## Design

- `basic.S` has fast paths for normalized operands and zeros in the operations that dominate FPU programs.
- `softieee.c` handles NaNs, infinities, denormals, packed decimal and the elementary functions, which use tables with short series. Large trigonometric arguments use exact reduction.
- `entry.S` provides the library interface. Every opener has private FPCR and FPSR state.
- `tables.py` generates the tables and `hunk.py` converts the ELF build into an AmigaOS executable.

Basic arithmetic, square root and conversions are correctly rounded in every rounding mode and precision. The tests compare them with exact rational results. Elementary functions are tested to within 2 units in the last place against multiprecision results.

## Speed

Compare any two builds with

```sh
make softieee
python -m softieee.compare REFERENCE build/softieee/softieee.library --driver build/softieee/driver
```

These are median 68k instructions per library call against softieee.library 40.7. They are not cycle counts and exclude the trap handler, which both libraries share.

| Operation | 40.7 | This library | Ratio |
|---|--:|--:|--:|
| Add | 166 | 65 | 2.5 |
| Subtract | 182 | 68 | 2.7 |
| Multiply, single operands | 333 | 69 | 4.8 |
| Multiply, extended operands | 349 | 134 | 2.6 |
| Divide, single operands | 479 | 127 | 3.8 |
| Compare | 113 | 31 | 3.6 |
| Truncate to integer | 125 | 48 | 2.6 |
| Load single | 135 | 24 | 5.6 |
| Store single | 142 | 38 | 3.8 |
| Square root | 1812 | 522 | 3.5 |
| Sine | 4688 | 2210 | 2.1 |
| Exponential | 2134 | 1101 | 1.9 |
| Power | 6568 | 2689 | 2.4 |

Packed decimal output is slower than in 40.7.

A trapped instruction also pays for the SoftIEEE exception handler, which this library does not change. The next table compares the time of whole trapped instructions with extended operands in FS-UAE. The emulator is not cycle accurate, so treat the ratios as estimates for real hardware.

| Instruction | Speedup |
|---|--:|
| `fadd` | 1.1 |
| `fcmp` | 1.1 |
| `fintrz` | 1.1 |
| `fmul` | 1.2 |
| `fsqrt` | 1.4 |
| `fdiv` | 1.5 |
| `fmove.s` to memory | 1.5 |
| `fsin` | 1.9 |

The library has not been timed on a physical 68LC060. FS-UAE 3.1.66 builds the wrong stack frame for the 68060 floating-point disabled exception. It stacks the faulting PC in place of the next PC and changes `(An)+` and `-(An)` registers too early. Unpatched, it can hang FPU programs with either library.

## Differences from 40.7

- Results that 40.7 rounds or flags incorrectly follow the Motorola manuals. Examples are inexact flags on integer rounding, directed rounding on overflow, and power and logarithms near difficult arguments.
- Byte and word stores that are out of range saturate and signal an operand error.
- `ExtToGeneric` honours the documented packed decimal k-factor.
