<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

ZERO is an 8-bit RISC microprocessor with a fixed 16-bit instruction width, 8 general-purpose registers (R0 hardwired to zero), and a combinational ALU supporting arithmetic, bitwise logic, and single-cycle barrel shifting. To fit Tiny Tapeout's 8-bit input bus, the top-level wrapper fetches each 16-bit instruction in two 8-bit halves (low byte, then high byte) before pulsing the core to execute.

## How to test

Reset the chip by pulling `rst_n` low for at least 5 clock cycles, then release it. Read the current Program Counter from `uo_out[7:0]` and drive the corresponding 16-bit instruction onto `ui_in[7:0]` across two consecutive clock cycles (low byte first, high byte second). Executing an `OUT` instruction drives the selected register's value onto `uio_out[7:0]`.

## External hardware

No external hardware is required beyond a host microcontroller (such as the Tiny Tapeout demo board's RP2040/RP2350) to serve instructions to `ui_in[7:0]`.