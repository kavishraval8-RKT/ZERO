# ZERO — 8-Bit RISC Microcontroller (Sky130 ASIC)

[![gds](https://github.com/kavishraval8-RKT/ZERO/actions/workflows/gds.yaml/badge.svg)](https://github.com/kavishraval8-RKT/ZERO/actions/workflows/gds.yaml)
[![docs](https://github.com/kavishraval8-RKT/ZERO/actions/workflows/docs.yaml/badge.svg)](https://github.com/kavishraval8-RKT/ZERO/actions/workflows/docs.yaml)
[![test](https://github.com/kavishraval8-RKT/ZERO/actions/workflows/test.yaml/badge.svg)](https://github.com/kavishraval8-RKT/ZERO/actions/workflows/test.yaml)

**[Open the Interactive 3D Silicon Die Viewer](https://kavishraval8-rkt.github.io/ZERO/)**

[![ZERO GDS layout render](docs/gds_render.png)](https://kavishraval8-rkt.github.io/ZERO/)

The image is the repository's static GDS render. Click it, or use the link above, to open the published interactive viewer. The current RTL and LibreLane configuration do **not** include a custom `met5` ZERO logo macro.

## Project motivation and learning goals

ZERO is a hands-on learning project built to exercise the complete RTL-to-GDSII workflow on a custom 8-bit CPU and its UART, SPI, and I2C peripherals. The work spans behavioral Verilog, cycle-accurate Python verification, logic synthesis, floorplanning, placement, clock-tree synthesis, routing, static timing analysis (STA), and physical signoff. The digital implementation flow uses open-source EDA tools and the SkyWater 130 nm PDK.

## Silicon and architecture

| Property | Specification |
|---|---|
| Process / PDK | SkyWater 130 nm, `sky130A`, Tiny Tapeout LibreLane flow |
| Die allocation | 2 x 2 Tiny Tapeout tiles |
| Core | 8-bit RISC, 16-bit fixed-width instructions, external instruction source |
| Instruction fetch | Two 8-bit transfers over `ui_in[7:0]`, low byte first |
| Nominal clock | 10 MHz system/peripheral clock |
| STA target | 20 ns (`CLOCK_PERIOD` in `src/config.json`, equivalent to 50 MHz) |
| Register file | `R0`–`R7`, each 8 bits; `R0` reads as zero and ignores writes |
| Architectural state | 8-bit `PC`, 5-bit descending `SP`, `STATUS` flags `Z`, `C`, `N`, and global interrupt enable `I` |
| Data memory | 32 bytes at `0x00`–`0x1F`; also used by the hardware stack, with `SP` reset to 31 |
| Peripherals | 8-bit compare timer, 115200-baud-class full-duplex UART, SPI Mode 0 master, 100 kHz open-drain I2C master, timer/UART interrupt controller |

### Block diagram

```mermaid
flowchart TB
    HOST["External host / instruction source"]
    TOP["Tiny Tapeout top<br/>2-phase instruction fetch"]
    CORE["zero_core<br/>R0-R7 register file, ALU, STATUS and IRQ control<br/>32-byte SRAM and descending stack"]
    MMIO["MMIO read/write decode"]

    HOST -->|"ui[7:0]: low byte, then high byte"| TOP
    TOP -->|"instr_in[15:0] + exec_en"| CORE
    CORE -->|"PC on uo[7:0]"| HOST
    CORE --> MMIO

    subgraph PERIPHERALS["Memory-mapped peripherals"]
        direction LR
        TIMER["8-bit timer<br/>compare IRQ"]
        UART["UART<br/>TX + RX"]
        SPI["SPI Mode 0<br/>master"]
        I2C["I2C<br/>open-drain master"]
    end

    MMIO --> TIMER
    MMIO --> UART
    MMIO --> SPI
    MMIO --> I2C
    UART -->|"uio[7] RX / uio[6] TX"| PINS["uio[7:0] pin mux"]
    SPI -->|"MOSI / MISO / SCLK / CS_N"| PINS
    I2C -->|"SDA / SCL"| PINS
```

### Two-cycle instruction fetch

The host uses the current `PC` on `uo_out[7:0]` to select a 16-bit instruction. It sends the low byte first, then the high byte. On the second clock edge the wrapper presents `{ui_in, instr_lo}` to `zero_core` with `exec_en` asserted.

```text
Clock edge:       E0                    E1
fetch_phase:      0  ----------------->  1  ----------------->  0
ui_in[7:0]:       instruction[7:0]      instruction[15:8]
instr_lo:         latch low byte        hold low byte
exec_en:          0                     1 for instruction execution
PC / uo_out:      current PC            incremented or branch target after execution
```

### Instruction word formats

Fields are format-specific. In particular, `imm8` is always `instr_in[7:0]`; it does not occupy the R-type source-register fields.

```text
R-type
  15..12   11..9   8..6   5..3   2..0
 +-------+-------+------+-------+------+
 |Opcode |  Rd   | Rs1  |  Rs2  |unused|
 +-------+-------+------+-------+------+

Shift
  15..12   11..9   8..6     5..3    2..0
 +-------+-------+------+----------+------+
 |Opcode |  Rd   | Rs1  | shift[2:0]|unused|
 +-------+-------+------+----------+------+

Immediate / direct memory
  15..12   11..9   8   7..0
 +-------+-------+---+---------+
 |Opcode | Reg   | 0 | imm8/addr|
 +-------+-------+---+---------+

Branch
  15..12     11..8   7..0
 +-------+----------+---------+
 |Opcode | reserved | target  |
 +-------+----------+---------+

System / stack (opcode 0xE)
  15..12   11..9    payload [8:0]
 +-------+--------+-----------------------+
 |  0xE  | SubOp  | reg, target, or unused|
 +-------+--------+-----------------------+
```

For `PUSH` and `POP`, the register is in bits `[8:6]`; for `CALL` and `JC`, the target is bits `[7:0]` and bit 8 is unused. The remaining system instructions use fixed sub-opcodes.

## Instruction set

`R0` always reads as zero. Instructions that write a register discard writes to `R0`. There is no separate compare instruction: `SUB R0, Rs1, Rs2` computes flags without retaining the difference.

| Mnemonic | Encoding | Operand syntax | RTL operation | Flags |
|---|---|---|---|---|
| `NOP` | `0x0000` | — | Advance `PC` by one instruction | Unchanged |
| `LDI` | `0x1000 \| Rd<<9 \| imm8` | `LDI Rd, imm8` | Load an 8-bit immediate into `Rd` | Unchanged |
| `ADD` | Opcode `0x2` | `ADD Rd, Rs1, Rs2` | `Rd = Rs1 + Rs2` | Set `Z`, `N`, `C` |
| `SUB` | Opcode `0x3` | `SUB Rd, Rs1, Rs2` | `Rd = Rs1 - Rs2` | Set `Z`, `N`, `C` (`C` is the 9-bit subtraction/borrow bit) |
| `AND` | Opcode `0x4` | `AND Rd, Rs1, Rs2` | `Rd = Rs1 & Rs2` | Set `Z`, `N`; preserve `C` |
| `OR` | Opcode `0x5` | `OR Rd, Rs1, Rs2` | `Rd = Rs1 \| Rs2` | Set `Z`, `N`; preserve `C` |
| `XOR` | Opcode `0x6` | `XOR Rd, Rs1, Rs2` | `Rd = Rs1 ^ Rs2` | Set `Z`, `N`; preserve `C` |
| `SHL` | Opcode `0x7` | `SHL Rd, Rs1, shift3` | `Rd = Rs1 << shift3` | Set `Z`, `N`; preserve `C` |
| `SHR` | Opcode `0x8` | `SHR Rd, Rs1, shift3` | `Rd = Rs1 >> shift3` (logical) | Set `Z`, `N`; preserve `C` |
| `JMP` | Opcode `0x9` | `JMP target` | Set `PC = target` | Unchanged |
| `JZ` | Opcode `0xA` | `JZ target` | Branch if `Z=1` | Unchanged |
| `JNZ` | Opcode `0xB` | `JNZ target` | Branch if `Z=0` | Unchanged |
| `LD` | Opcode `0xC` | `LD Rd, addr` | Load from SRAM/MMIO into `Rd` | Set `Z`, `N`; preserve `C` |
| `ST` | Opcode `0xD` | `ST Rs, addr` | Store `Rs` to SRAM/MMIO | Unchanged |
| `CALL` | `0xE000 \| target` | `CALL target` | Push return `PC+1`, then branch | Unchanged |
| `RET` | `0xE200` | `RET` | Pop return address into `PC` | Unchanged |
| `PUSH` | `0xE400 \| Rs<<6` | `PUSH Rs` | Push register value | Unchanged |
| `POP` | `0xE600 \| Rd<<6` | `POP Rd` | Pop into register | Unchanged |
| `RETI` | `0xE800` | `RETI` | Restore `PC` and saved `N/C/Z`; set global `I` | Restore `Z`, `C`, `N`; set `I=1` |
| `EI` | `0xEA00` | `EI` | Enable global interrupts | Set `I=1` |
| `DI` | `0xEC00` | `DI` | Disable global interrupts | Set `I=0` |
| `JC` | `0xEE00 \| target` | `JC target` | Branch if `C=1` | Unchanged |
| `HLT` | `0xF000` | — | Hold `PC` | Unchanged |

`SUB R0, Rs1, Rs2` is a non-destructive compare: the result is discarded because `R0` is hardwired to zero, while `Z`, `N`, and the subtraction bit `C` are updated. `JZ`, `JNZ`, and `JC` can then branch on those flags.

## Memory map and control registers

The instruction address space and data address space are separate. The 8-bit `PC` addresses external instructions; `LD` and `ST` access the internal RAM and MMIO map below.

| Address | Name | Read behavior | Write behavior |
|---|---|---|---|
| `0x00`–`0x1F` | SRAM / stack | Read byte | Write byte |
| `0x20`–`0x7F` | Reserved | Returns `0x00` | Ignored |
| `0x80` | `STATUS` | `{4'b0, I, N, C, Z}` | Write bits `[3:0]` as `I,N,C,Z` |
| `0x81` | `TIMER_CNT` / `TIMER_CMP` | Read current timer count | Set compare value |
| `0x82` | `UART_TX` / `UART_TX_STAT` | Bit 0: TX busy | Start TX with the source register byte |
| `0x83` | `UART_RX` | Read received byte | No effect |
| `0x84` | `UART_RX_STAT` | Bit 0: RX data valid | No effect |
| `0x85` | `SPI_DATA` | Read last received SPI byte | Start an 8-bit transfer |
| `0x86` | `SPI_CTRL` | Bit 0: busy; bit 1: `CS_N` | Bit 0 sets `CS_N` (`0` asserts) |
| `0x87` | `I2C_DATA` | Read received byte | Set transmit byte |
| `0x88` | `I2C_CMD` | Bit 0: busy; bit 1: `ACK_N` | Start command from source register bits `[2:0]` |
| `0x89` | `IRQ_EN` | Bit 0: timer mask; bit 1: UART RX mask | Set source masks from bits `[1:0]` |
| `0x8A` | `IRQ_VEC` | Read vector address | Set the common interrupt vector |
| `0x8B` | `IRQ_STAT` | Bit 0: timer pending; bit 1: UART RX valid | Clear the timer pending flag |
| `0x8C`–`0xFF` | Reserved | Returns `0x00` | Ignored |

### `STATUS` (`0x80`)

| Bit | Name | Meaning |
|---:|---|---|
| 0 | `Z` | Zero result |
| 1 | `C` | ADD carry or SUB result bit 8 |
| 2 | `N` | Result bit 7 |
| 3 | `I` | Global interrupt enable |
| 7:4 | — | Read as zero |

On interrupt entry, hardware pushes the current `PC`, saves `{N,C,Z}` in `saved_flags`, disables global interrupts, and loads `IRQ_VEC` into `PC`. `RETI` restores the saved flags and return `PC`, then sets `I=1`. The saved shadow does not include the previous `I` value.

### Timer and interrupt control

The 8-bit timer increments each clock. If `TIMER_CMP` is nonzero and the count equals it, the counter clears and the timer pending flag is set. The flag remains pending until an `ST` to `IRQ_STAT` (`0x8B`) clears it. Timer interrupts require both global `I=1` and `IRQ_EN[0]=1`.

`IRQ_EN[1]` enables the UART receive interrupt source. Reading `UART_RX` clears `rx_valid`; that valid bit also appears in `IRQ_STAT[1]`. Both interrupt sources use the single vector address in `IRQ_VEC`.

### Serial peripheral details

| Peripheral | Details |
|---|---|
| UART | 8N1, 10 MHz clock, `CLKS_PER_BIT=87` (approximately 115.2 kbaud). TX and RX operate independently. `UART_RX_STAT[0]` is `rx_valid`; reading `UART_RX` clears it. |
| SPI | Mode 0, MSB first. SCLK toggles every two system clocks while busy (2.5 MHz at 10 MHz). `SPI_CTRL[1]` is active-low `CS_N`; firmware controls it explicitly. |
| I2C | 100 kHz at 10 MHz with `Q_CLKS=25`. `I2C_CMD` accepts `1=START`, `2=STOP`, `3=WRITE`, and `4=READ`. Code `5` is not implemented and is ignored. `ACK_N=0` indicates ACK. SDA/SCL are open-drain and require pull-ups. |

## Hardware pinout

The top-level Verilog names are `ui_in`, `uo_out`, `uio_in`, `uio_out`, and `uio_oe`; Tiny Tapeout presents them as `ui`, `uo`, and `uio`.

| Pin | Signal | Direction / behavior |
|---|---|---|
| `ui[7:0]` | Instruction byte | Input; low byte first, high byte second |
| `uo[7:0]` | `PC[7:0]` | Output; current external instruction address |
| `uio[0]` | SPI MOSI | Output |
| `uio[1]` | SPI MISO | Input |
| `uio[2]` | SPI SCLK | Output |
| `uio[3]` | SPI `CS_N` | Output, active low |
| `uio[4]` | I2C SDA | Open drain; `uio_oe=1` pulls low, `0` releases |
| `uio[5]` | I2C SCL | Open drain; `uio_oe=1` pulls low, `0` releases |
| `uio[6]` | UART TX | Output |
| `uio[7]` | UART RX | Input |

`uio_oe` is high for push-pull outputs. It is low for SPI MISO and UART RX. The I2C lines are never driven high internally: they are pulled low when their output-enable bit is high and released otherwise.

## Toolchain, physical design, and verification

### Assembler

[`tools/zero_asm.py`](tools/zero_asm.py) is a two-pass assembler. The first pass collects labels and `.equ` constants; the second encodes up to 256 instructions. It accepts `;` and `#` comments, single-character literals, bracketed direct addresses, and built-in MMIO symbols such as `UART_RX`, `IRQ_VEC`, and `IRQ_EN`.

```sh
python tools/zero_asm.py program.asm
python tools/zero_asm.py program.asm -o prog.hex
```

With no `-o`, it prints a Python listing. With `-o`, it writes one 16-bit hex word per line, suitable for `$readmemh`.

This example enables UART RX interrupts, echoes the received byte, and returns with `RETI`:

```asm
.equ UART_RX_MASK 0x02

    LDI R1, uart_rx_isr
    ST  R1, IRQ_VEC
    LDI R1, UART_RX_MASK
    ST  R1, IRQ_EN
    EI
idle:
    JMP idle

uart_rx_isr:
    LD  R2, UART_RX
    ST  R2, UART_TX
    RETI
```

### Physical design and die viewer

The project is hardened for Sky130A in the Tiny Tapeout LibreLane flow. The current source does not instantiate a `zero_logo` macro and the config does not load a logo GDS or LEF. The interactive viewer link is a documentation link only; it does not alter the design or flow configuration.

### Local open-source EDA environment

The local Windows workstation flow uses WSL2 and Docker Desktop to run the Linux-based tools and mount the project workspace into the container. `IIC-OSIC-TOOLS` supplies the pre-configured design environment, including the SkyWater PDK and standard-cell library.

| Tool / environment | Role in the implementation and verification flow |
|---|---|
| WSL2 + Docker Desktop | Linux kernel environment and containerized workspace mounting on Windows |
| `IIC-OSIC-TOOLS` | Bundled open-source IC design environment with the `sky130A` PDK and digital/analog EDA applications |
| SkyWater `sky130A` / `sky130_fd_sc_hd` | Process design kit and high-density standard-cell library used for mapping and physical implementation |
| Cocotb + Icarus Verilog (`iverilog`) | Python-driven, cycle-accurate testbench and event-driven RTL simulator for ISA, control-flow, flags, interrupts, and serial peripherals |
| Surfer | Waveform viewer for inspecting `.fst`/`.vcd` traces and cycle-level signal interactions |
| LibreLane | RTL-to-GDSII flow orchestration for synthesis, floorplanning, placement, clock-tree synthesis, routing, and signoff checks |
| Yosys | RTL synthesis and technology mapping to `sky130_fd_sc_hd` standard cells |
| OpenROAD | Floorplanning, standard-cell placement, CTS, global/detailed routing, parasitic extraction (SPEF), and setup/hold STA |
| Magic + Netgen | Physical design-rule checking (DRC) and layout-versus-schematic (LVS) verification |
| KLayout | GDSII inspection of the physical layers, including `diff`, `poly`, `li1`, `met1`–`met4`, and power distribution structures |

### Verification

[`test/test.py`](test/test.py) contains five Cocotb tests:

| Test | Coverage |
|---|---|
| `test_spi_master` | CS assertion and SPI MOSI transfer |
| `test_uart_rx_echo` | UART RX, status polling, and TX echo |
| `test_i2c_master` | I2C START, byte write, and STOP |
| `test_uart_irq` | UART RX interrupt, ISR echo, and `RETI` |
| `test_status_and_jc` | Carry flag, `JC`, and `STATUS` readback |

Run the RTL test suite from the `test/` directory:

```sh
make
```

The gate-level variant is selected with `make GATES=yes` when the PDK and generated gate-level netlist are available.

### Inspecting simulation waveforms in Surfer

`make` runs the Cocotb assertions and writes `test/tb.fst`. Surfer is for inspecting those recorded signals; it does not replace the test results in `test/results.xml`.

```sh
cd test
make
surfer tb.fst
```

In Surfer, expand `user_project` -> `u_zero` -> `u_uart_tx` to inspect `tx_start`, `tx_data`, `tx_busy`, `tx_out`, `clk_cnt`, and `bit_idx`. At the top level, `uio_out[6]` is UART TX. For a transmitted byte, check the idle-high line, low start bit, eight LSB-first data bits, and high stop bit; each bit lasts 87 clocks. SPI and I2C activity can be inspected on `uio_out[3:0]` and `uio_oe[5:4]`, respectively.

The `test` GitHub Actions workflow uploads a `test-results` artifact containing `tb.fst` and `results.xml`. Download that artifact from a completed test run and open `tb.fst` in Surfer to inspect CI waveforms.

## RTL-to-GDSII implementation and physical signoff

LibreLane orchestrates the implementation from synthesizable RTL through layout generation. Yosys maps the design into the Sky130 HD cell library; OpenROAD performs floorplanning, placement, CTS, routing, parasitic extraction, and timing analysis. Magic and KLayout run physical checks, and Netgen compares the extracted layout netlist with the synthesized schematic. The figures below document the verification and physical-design stages.

### Post-route signoff metrics

The workspace does not contain `src/runs/wokwi/final/metrics.json`; the table records the supplied post-route signoff snapshot.

| Metric | Signoff value |
|---|---|
| Target process / library | SkyWater 130 nm, `sky130A` / `sky130_fd_sc_hd` |
| Standard cells (excluding fill and tap cells) | 3,112 |
| Routing utilization | 45.210% |
| Routed wire length | 99,024 µm |
| Target clock period | 20.0 ns (50 MHz) |
| Worst setup slack (WNS, typical corner) | +11.095 ns |
| Estimated typical-corner `F_max` | Approximately 112 MHz |
| Clock skew | -0.394 ns |
| Magic DRC violations | 0 |
| KLayout DRC violations | 0 |
| Netgen LVS violations | 0 |

`F_max` is an estimate from the reported critical-path delay; the implementation target remains the 20 ns clock period.

The CI cell-usage report breaks the 3,112 non-fill/non-tap cells down as follows:

| Cell category | Count |
|---|---:|
| Combo logic | 870 |
| Flip-flops | 499 |
| Miscellaneous (`dlygate4sd3`, `conb`) | 464 |
| Multiplexers | 326 |
| NOR | 197 |
| Clock | 166 |
| Buffers | 151 |
| OR | 148 |
| NAND | 127 |
| AND | 115 |
| Inverters | 46 |
| Diodes | 3 |

### Verification and physical-design visual proof

#### 1. Cycle-accurate RTL waveform verification

![Surfer waveform for the UART RX echo test](docs/01_waveform_verification.png.png)

*Surfer trace from `test_uart_rx_echo`: the received `0x4B` byte is captured with `rx_valid` asserted; the polling loop exits when the zero flag clears; the ALU transfers `0x04B`, then `tx_start` initiates the echoed UART frame.*

#### 2. Automated RTL and gate-level verification

![Continuous-integration routing and cell-usage report](docs/02_ci_rtl_and_gl_signoff.png)

*The CI implementation summary shows a green linter result, 45.210% utilization, 99,024 µm of routed wire, and cell usage by category. The cell totals exclude fill and tap cells.*

![Cocotb RTL test results](docs/02_.png)

*The Cocotb result summary reports 5/5 passing tests and zero failures or skips: `test_spi_master`, `test_uart_rx_echo`, `test_i2c_master`, `test_uart_irq`, and `test_status_and_jc`. The GitHub Actions test workflow also checks `results.xml` for failures.*

#### 3. Post-route static timing analysis

![OpenROAD critical path and setup timing report](docs/03_openroad_critical_path.png)

*The highlighted input-to-register setup path starts at `ui_in[7]`. The displayed report shows 9.048 ns arrival against 20.143 ns required, for +11.095 ns setup slack.*

#### 4. Clock-tree synthesis

![OpenROAD post-CTS clock distribution](docs/04_openroad_clock_tree.png.png)

*Post-CTS `clk` distribution across the placed design, with clock routes spanning the metal stack. The reported clock skew is -0.394 ns; the design contains 499 sequential flip-flops.*

#### 5. Placement density

![OpenROAD standard-cell placement density heatmap](docs/05_openroad_density_heatmap.png)

*Placement-density heatmap across the Tiny Tapeout tile, showing the spatial distribution of placed standard cells.*

#### 6. Full-die GDSII

![Full-die Sky130 GDSII layout](docs/06a_klayout_gds_full.png)

*Top-down KLayout view of the hardened `tt_um_kavish_zero_cpu` layout, showing the dense routed design and power-distribution structures across the die.*

#### 7. Standard-cell row inspection

![KLayout close-up of Sky130 standard-cell rows](docs/06b_klayout_stdcells_zoom.png)

*High-magnification KLayout view of standard-cell rows, including `diff`, `poly`, `li1`, metal interconnect, vias, and the `met1` power rails.*

## Architectural trade-offs

1. **External Harvard instruction source.** Instructions arrive through the 8-bit `ui` bus in two transfers. This avoids an on-chip instruction ROM, conserves standard-cell area, and lets a host supply different programs.
2. **Direct 8-bit data addresses.** `LD` and `ST` encode an 8-bit direct address instead of register-indirect addressing, keeping the fixed 16-bit instruction format simple.
3. **Shared data RAM and stack.** The 32-byte SRAM serves both data loads/stores and the downward-growing call/interrupt stack. This minimizes memory area but requires software to share the same capacity.
4. **Peripheral allocation of all `uio` pins.** The eight bidirectional pads are assigned to UART, SPI, and I2C signals rather than exposed as general-purpose GPIO.

## Future improvements

- **On-chip instruction ROM:** Replace host-fed instruction bytes with a synthesized ROM or dense Sky130 ROM macro so the CPU can self-boot and run embedded firmware after reset.
- **More data memory and stack capacity:** Add dedicated scratchpad RAM and deeper stack resources to support longer-lived data and nested subroutines/interrupts.
- **Expanded peripherals:** Add a programmable timer/counter with PWM, edge-triggered external GPIO interrupts, and memory-mapped baud-rate dividers.
- **Timing and microarchitecture:** Pipeline instruction fetch and execution, then optimize the critical input-to-register paths to improve post-route `F_max` and reduce switching activity.
