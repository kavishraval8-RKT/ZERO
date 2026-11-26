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
async def test_zero_mcu_uart(dut):
    dut._log.info("Starting ZERO-MCU Phase 2B test (RAM, Stack, GPIO, UART TX)")

    clock = Clock(dut.clk, 100, units="ns")  # 10 MHz
    cocotb.start_soon(clock.start())

    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1

    # Program: compute 15+20=35 via CALL, store/load RAM, write 35 to GPIO, send 'Z' (0x5A) over UART, HLT
    program = [
        enc_i(0x1, 1, 15),      # 0: LDI R1, 15
        enc_i(0x1, 2, 20),      # 1: LDI R2, 20
        enc_call(9),            # 2: CALL 9
        enc_i(0xD, 3, 0x00),    # 3: ST R3, [0x00]
        enc_i(0xC, 4, 0x00),    # 4: LD R4, [0x00]
        enc_i(0xD, 4, 0x80),    # 5: ST R4, [0x80]  (GPIO_OUT = 35)
        enc_i(0x1, 5, 0x5A),    # 6: LDI R5, 'Z' (0x5A)
        enc_i(0xD, 5, 0x82),    # 7: ST R5, [0x82]  (trigger UART TX)
        0xF000,                 # 8: HLT
        enc_r(0x2, 3, 1, 2),    # 9: ADD R3, R1, R2
        enc_ret(),              # 10: RET
    ]

    # Step up to ST R5, [0x82] (10 instructions including CALL/ADD/RET)
    for _ in range(10):
        await step_instruction(dut, program)

    gpio_val = int(dut.uio_out.value) & 0x3F
    assert gpio_val == 35, f"Expected GPIO_OUT=35, got {gpio_val}"

    # Decode 8N1 UART frame on uio_out[6] (CLKS_PER_BIT = 87)
    clks_per_bit = 87
    # Wait for start bit (low)
    for _ in range(20):
        if ((int(dut.uio_out.value) >> 6) & 1) == 0:
            break
        await RisingEdge(dut.clk)
    assert ((int(dut.uio_out.value) >> 6) & 1) == 0, "UART start bit not detected"

    # Move to middle of start bit, then sample 8 data bits LSB-first
    await ClockCycles(dut.clk, clks_per_bit // 2)
    rx_byte = 0
    for bit_i in range(8):
        await ClockCycles(dut.clk, clks_per_bit)
        bit_val = (int(dut.uio_out.value) >> 6) & 1
        rx_byte |= (bit_val << bit_i)

    # Check stop bit (high)
    await ClockCycles(dut.clk, clks_per_bit)
    stop_bit = (int(dut.uio_out.value) >> 6) & 1

    dut._log.info(f"UART decoded byte: 0x{rx_byte:02X} ('{chr(rx_byte)}'), stop_bit={stop_bit}")
    assert rx_byte == 0x5A, f"Expected UART byte 0x5A ('Z'), got 0x{rx_byte:02X}"
    assert stop_bit == 1, "Expected UART stop bit = 1"