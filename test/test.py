# SPDX-FileCopyrightText: © 2024 Tiny Tapeout
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, FallingEdge


def enc_i(op, rd, imm8):
    return ((op & 0xF) << 12) | ((rd & 0x7) << 9) | (imm8 & 0xFF)


def enc_r(op, rd, rs1, rs2):
    return ((op & 0xF) << 12) | ((rd & 0x7) << 9) | ((rs1 & 0x7) << 6) | ((rs2 & 0x7) << 3)


def enc_call(addr):
    return (0xE << 12) | (0x0 << 9) | (addr & 0xFF)


def enc_ret():
    return (0xE << 12) | (0x1 << 9)


async def step_instruction(dut, program):
    pc = int(dut.uo_out.value)
    instr = program[pc] if pc < len(program) else 0xF000

    dut.ui_in.value = instr & 0xFF
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)

    dut.ui_in.value = (instr >> 8) & 0xFF
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)


@cocotb.test()
async def test_zero_mcu(dut):
    dut._log.info("Starting ZERO-MCU Phase 2 test (RAM, Stack, CALL/RET, MMIO)")

    clock = Clock(dut.clk, 100, units="ns")
    cocotb.start_soon(clock.start())

    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1

    # Main: R1=15, R2=20, CALL add_sub (addr 6), ST R3->RAM[0], LD R4<-RAM[0], ST R4->GPIO(0x80), HLT
    # Subroutine at addr 6: R3 = R1 + R2 (35), RET
    program = [
        enc_i(0x1, 1, 15),      # 0: LDI R1, 15
        enc_i(0x1, 2, 20),      # 1: LDI R2, 20
        enc_call(6),            # 2: CALL 6
        enc_i(0xD, 3, 0x00),    # 3: ST R3, [0x00]  (store 35 into RAM[0])
        enc_i(0xC, 4, 0x00),    # 4: LD R4, [0x00]  (load 35 from RAM[0])
        enc_i(0xD, 4, 0x80),    # 5: ST R4, [0x80]  (write 35 to GPIO_OUT)
        enc_r(0x2, 3, 1, 2),    # 6: ADD R3, R1, R2 (subroutine body)
        enc_ret(),              # 7: RET            (returns to addr 3)
    ]
    # Note: after addr 5, PC moves to 6 unless we HLT at 6, so let's put HLT at 6 and subroutine at 7:
    program = [
        enc_i(0x1, 1, 15),      # 0: LDI R1, 15
        enc_i(0x1, 2, 20),      # 1: LDI R2, 20
        enc_call(7),            # 2: CALL 7
        enc_i(0xD, 3, 0x00),    # 3: ST R3, [0x00]
        enc_i(0xC, 4, 0x00),    # 4: LD R4, [0x00]
        enc_i(0xD, 4, 0x80),    # 5: ST R4, [0x80]
        0xF000,                 # 6: HLT
        enc_r(0x2, 3, 1, 2),    # 7: ADD R3, R1, R2
        enc_ret(),              # 8: RET
    ]

    for _ in range(10):
        await step_instruction(dut, program)

    gpio_val = int(dut.uio_out.value) & 0x7F
    pc_final = int(dut.uo_out.value)
    dut._log.info(f"Final GPIO_OUT={gpio_val}, PC={pc_final}")

    assert gpio_val == 35, f"Expected GPIO_OUT=35, got {gpio_val}"
    assert pc_final == 6, f"Expected CPU halted at PC=6, got PC={pc_final}"