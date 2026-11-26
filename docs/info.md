## How it works

ZERO is an 8-bit RISC microcontroller with a 16-bit fixed-width instruction set. The host supplies each instruction over `ui[7:0]` in two cycles: low byte first, then high byte. The wrapper combines the bytes and enables the core to execute; `uo[7:0]` reports the current program counter.

The core has eight 8-bit registers (`R0` reads as zero), an ALU, 32 bytes of SRAM, and a 5-bit descending stack pointer that resets to 31. The SRAM is shared by data loads/stores and the call/interrupt stack. Arithmetic and logical operations update `STATUS` flags; `STATUS` contains zero (`Z`), carry/borrow (`C`), negative (`N`), and global interrupt enable (`I`).

The memory-mapped peripherals are an 8-bit compare timer, full-duplex UART, SPI Mode 0 master, and open-drain I2C master. Timer and UART receive interrupts share `IRQ_VEC`. On interrupt entry the core pushes the current PC, saves `N/C/Z` in a hardware shadow register, and disables global interrupts; `RETI` restores the PC and flags and re-enables interrupts.

The current revision does not include the previously tried `met5` ZERO logo macro; no logo GDS or LEF is loaded by the design. The published layout can be explored in the [interactive 3D GDS viewer](https://kavishraval8-rkt.github.io/ZERO/).

## How to test

Hold `rst_n` low for at least five rising clock edges, then release it. At each instruction address shown on `uo[7:0]`, drive the low instruction byte on `ui[7:0]` for one clock, followed by the high byte for the next clock. The Cocotb suite in `test/test.py` checks SPI, UART polling/echo, I2C, UART interrupt handling, and `STATUS`/`JC`.

Run the RTL test suite from `test/`:

```sh
make
```

The simulation writes `tb.fst`. Open it in Surfer with `surfer tb.fst` to inspect waveforms; Cocotb assertions and pass/fail status are in `results.xml`. The GitHub Actions `test-results` artifact also includes the waveform and results file. Surfer is a waveform viewer, not a substitute for running the tests.

Custom programs can be assembled with [`tools/zero_asm.py`](../tools/zero_asm.py):

```sh
python tools/zero_asm.py program.asm -o program.hex
```

The assembler supports labels, `.equ` constants, comments, character literals, and built-in MMIO symbols. Its output is one 16-bit instruction word per line.

## External hardware

- **Instruction host or external ROM:** drive `ui[7:0]` with instruction bytes and read the program counter from `uo[7:0]`.
- **USB-UART adapter:** connect adapter RX to `uio[6]` (UART TX) and adapter TX to `uio[7]` (UART RX). UART uses 8N1 framing at approximately 115200 baud with a 10 MHz clock.
- **SPI slave:** connect MOSI, MISO, SCLK, and active-low `CS_N` to `uio[0]`, `uio[1]`, `uio[2]`, and `uio[3]`, respectively. The master uses Mode 0.
- **I2C slave:** connect SDA and SCL to `uio[4]` and `uio[5]`. Both are open-drain and require external pull-up resistors.
