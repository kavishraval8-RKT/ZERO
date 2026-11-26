# SPDX-FileCopyrightText: © 2024 Tiny Tapeout
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, FallingEdge


def enc_i(op, rd, imm8):
    return ((op & 0xF) << 12) | ((rd & 0x7) << 9) | (imm8 & 0xFF)


def enc_r(op, rd, rs1, rs2):
    return ((op & 0xF) << 12) | ((rd & 0x7) << 9) | ((rs1 & 0x7) << 6) | ((rs2 & 0x7) << 3)


def enc_out(rs):
    return (0xC << 12) | ((rs & 0x7) << 9)


async def step_instruction(dut, program):
    pc = int(dut.uo_out.value)
    instr = program[pc] if pc < len(program) else 0xF000

    # Phase 0: drive low byte on falling edge for clean setup time
    dut.ui_in.value = instr & 0xFF
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)

    # Phase 1: drive high byte and execute
    dut.ui_in.value = (instr >> 8) & 0xFF
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)


@cocotb.test()
async def test_zero_cpu(dut):
    dut._log.info("Starting ZERO 8-bit CPU test")

    # 10 MHz clock (100 ns period)
    clock = Clock(dut.clk, 100, units="ns")
    cocotb.start_soon(clock.start())

    # Reset
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1

    # Test program: R1=10, R2=25, R3=R1+R2 (35), R4=R3<<1 (70), OUT R4, HLT
    program = [
        enc_i(0x1, 1, 10),      # 0: LDI R1, 10
        enc_i(0x1, 2, 25),      # 1: LDI R2, 25
        enc_r(0x2, 3, 1, 2),    # 2: ADD R3, R1, R2  -> 35
        enc_r(0x7, 4, 3, 1),    # 3: SHL R4, R3, 1   -> 70
        enc_out(4),             # 4: OUT R4          -> uio_out = 70
        0xF000,                 # 5: HLT
    ]

    for _ in range(len(program)):
        await step_instruction(dut, program)

    result = int(dut.uio_out.value)
    pc_final = int(dut.uo_out.value)
    dut._log.info(f"Final uio_out={result}, PC={pc_final}")

    assert result == 70, f"Expected uio_out=70, got {result}"
    assert pc_final == 5, f"Expected CPU halted at PC=5, got PC={pc_final}"