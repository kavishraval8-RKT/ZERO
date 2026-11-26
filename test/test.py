# SPDX-FileCopyrightText: © 2024 Tiny Tapeout
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, FallingEdge


def enc_i(op, rd, imm8):
    return ((op & 0xF) << 12) | ((rd & 0x7) << 9) | (imm8 & 0xFF)


def enc_r(op, rd, rs1, rs2):
    return ((op & 0xF) << 12) | ((rd & 0x7) << 9) | ((rs1 & 0x7) << 6) | ((rs2 & 0x7) << 3)


async def cpu_runner(dut, program):
    """Continuously serves 16-bit instructions to ZERO over the 8-bit ui_in bus."""
    while True:
        pc = int(dut.uo_out.value)
        instr = program[pc] if pc < len(program) else 0xF000

        dut.ui_in.value = instr & 0xFF
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)

        dut.ui_in.value = (instr >> 8) & 0xFF
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)


async def reset_dut(dut):
    clock = Clock(dut.clk, 100, unit="ns")  # 10 MHz
    cocotb.start_soon(clock.start())
    dut.ena.value = 1
    dut.ui_in.value = 0
    # Idle high on UART_RX (bit 7) and I2C_SDA (bit 4)
    dut.uio_in.value = (1 << 7) | (1 << 4)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1


@cocotb.test()
async def test_spi_master(dut):
    """Verify SPI Master pulls CS_N low and clocks out 0xA5 on MOSI."""
    await reset_dut(dut)

    program = [
        enc_i(0x1, 1, 0x00),    # 0: LDI R1, 0
        enc_i(0xD, 1, 0x86),    # 1: ST R1, [0x86] (SPI_CS_N = 0)
        enc_i(0x1, 2, 0xA5),    # 2: LDI R2, 0xA5
        enc_i(0xD, 2, 0x85),    # 3: ST R2, [0x85] (start SPI TX)
        0xF000,                 # 4: HLT
    ]
    cocotb.start_soon(cpu_runner(dut, program))

    # Wait for CS_N (uio_out[3]) to go low
    for _ in range(50):
        if ((int(dut.uio_out.value) >> 3) & 1) == 0:
            break
        await RisingEdge(dut.clk)
    assert ((int(dut.uio_out.value) >> 3) & 1) == 0, "SPI CS_N never went low"

    # Sample 8 MOSI bits (uio_out[0]) on rising edges of SCLK (uio_out[2])
    rx_mosi = 0
    prev_sclk = 0
    bits = 0
    for _ in range(200):
        await RisingEdge(dut.clk)
        out_val = int(dut.uio_out.value)
        sclk = (out_val >> 2) & 1
        mosi = out_val & 1
        if sclk == 1 and prev_sclk == 0:
            rx_mosi = (rx_mosi << 1) | mosi
            bits += 1
            if bits == 8:
                break
        prev_sclk = sclk

    dut._log.info(f"SPI MOSI captured: 0x{rx_mosi:02X}")
    assert bits == 8 and rx_mosi == 0xA5, f"Expected SPI 0xA5, got 0x{rx_mosi:02X}"


@cocotb.test()
async def test_uart_rx_echo(dut):
    """Send 'K' (0x4B) to UART_RX; ZERO polls, reads it, and echoes it on UART_TX."""
    await reset_dut(dut)

    program = [
        enc_i(0xC, 1, 0x84),    # 0: LD R1, [0x84] (poll UART_RX_STAT)
        enc_i(0xA, 0, 0),       # 1: JZ 0          (loop until valid)
        enc_i(0xC, 2, 0x83),    # 2: LD R2, [0x83] (read UART_RX)
        enc_i(0xD, 2, 0x82),    # 3: ST R2, [0x82] (echo to UART_TX)
        0xF000,                 # 4: HLT
    ]
    cocotb.start_soon(cpu_runner(dut, program))

    clks_per_bit = 87
    tx_char = 0x4B  # 'K'

    # Drive 8N1 frame onto uio_in[7] (UART_RX)
    frame = [0] + [(tx_char >> i) & 1 for i in range(8)] + [1]
    for bit in frame:
        dut.uio_in.value = (bit << 7) | (1 << 4)
        await ClockCycles(dut.clk, clks_per_bit)

    # Wait for echoed start bit (low) on uio_out[6] (UART_TX)
    for _ in range(200):
        if ((int(dut.uio_out.value) >> 6) & 1) == 0:
            break
        await RisingEdge(dut.clk)
    assert ((int(dut.uio_out.value) >> 6) & 1) == 0, "UART_TX echo start bit not seen"

    await ClockCycles(dut.clk, clks_per_bit // 2)
    rx_byte = 0
    for i in range(8):
        await ClockCycles(dut.clk, clks_per_bit)
        rx_byte |= (((int(dut.uio_out.value) >> 6) & 1) << i)

    await ClockCycles(dut.clk, clks_per_bit)
    stop_bit = (int(dut.uio_out.value) >> 6) & 1

    dut._log.info(f"UART RX->TX echoed: 0x{rx_byte:02X} ('{chr(rx_byte)}'), stop={stop_bit}")
    assert rx_byte == tx_char and stop_bit == 1, f"Expected 0x4B, got 0x{rx_byte:02X}"


@cocotb.test()
async def test_i2c_master(dut):
    """Verify I2C Master generates START, writes 0x50, and generates STOP."""
    await reset_dut(dut)

    program = [
        enc_i(0x1, 4, 1),       # 0: LDI R4, 1 (busy bit mask)
        enc_i(0x1, 1, 0x50),    # 1: LDI R1, 0x50
        enc_i(0xD, 1, 0x87),    # 2: ST R1, [0x87] (I2C_DATA = 0x50)
        enc_i(0x1, 2, 1),       # 3: LDI R2, 1 (CMD = START)
        enc_i(0xD, 2, 0x88),    # 4: ST R2, [0x88]
        enc_i(0xC, 3, 0x88),    # 5: LD R3, [0x88]
        enc_r(0x4, 3, 3, 4),    # 6: AND R3, R3, R4 (mask busy bit)
        enc_i(0xB, 0, 5),       # 7: JNZ 5
        enc_i(0x1, 2, 3),       # 8: LDI R2, 3 (CMD = WRITE)
        enc_i(0xD, 2, 0x88),    # 9: ST R2, [0x88]
        enc_i(0xC, 3, 0x88),    # 10: LD R3, [0x88]
        enc_r(0x4, 3, 3, 4),    # 11: AND R3, R3, R4
        enc_i(0xB, 0, 10),      # 12: JNZ 10
        enc_i(0x1, 2, 2),       # 13: LDI R2, 2 (CMD = STOP)
        enc_i(0xD, 2, 0x88),    # 14: ST R2, [0x88]
        0xF000,                 # 15: HLT
    ]
    cocotb.start_soon(cpu_runner(dut, program))

    def get_i2c():
        # Open-drain: oe=1 pulls line low (0), oe=0 releases line high (1)
        oe = int(dut.uio_oe.value)
        scl = 0 if ((oe >> 5) & 1) else 1
        sda = 0 if ((oe >> 4) & 1) else 1
        return scl, sda

    # 1. Wait for START (SDA falls while SCL is high)
    prev_scl, prev_sda = get_i2c()
    saw_start = False
    for _ in range(300):
        await RisingEdge(dut.clk)
        scl, sda = get_i2c()
        if scl == 1 and prev_sda == 1 and sda == 0:
            saw_start = True
            break
        prev_scl, prev_sda = scl, sda
    assert saw_start, "I2C START condition not detected"

    # 2. Sample 8 data bits on SCL rising edges
    i2c_byte = 0
    bits = 0
    prev_scl, prev_sda = get_i2c()
    for _ in range(1500):
        await RisingEdge(dut.clk)
        scl, sda = get_i2c()
        if scl == 1 and prev_scl == 0:
            if bits < 8:
                i2c_byte = (i2c_byte << 1) | sda
                bits += 1
            else:
                break  # 9th clock = ACK cycle
        prev_scl, prev_sda = scl, sda

    # 3. Wait for STOP (SDA rises while SCL is high)
    saw_stop = False
    prev_scl, prev_sda = get_i2c()
    for _ in range(500):
        await RisingEdge(dut.clk)
        scl, sda = get_i2c()
        if scl == 1 and prev_sda == 0 and sda == 1:
            saw_stop = True
            break
        prev_scl, prev_sda = scl, sda

    dut._log.info(f"I2C captured: START={saw_start}, byte=0x{i2c_byte:02X}, STOP={saw_stop}")
    assert bits == 8 and i2c_byte == 0x50, f"Expected I2C 0x50, got 0x{i2c_byte:02X}"
    assert saw_stop, "I2C STOP condition not detected"