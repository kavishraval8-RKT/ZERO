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


async def read_uart_tx(dut, clks_per_bit=87):
    """Wait for a start bit on uio_out[6] and decode one 8N1 UART byte."""
    for _ in range(300):
        if ((int(dut.uio_out.value) >> 6) & 1) == 0:
            break
        await RisingEdge(dut.clk)
    assert ((int(dut.uio_out.value) >> 6) & 1) == 0, "UART_TX start bit not detected"

    await ClockCycles(dut.clk, clks_per_bit // 2)
    rx_byte = 0
    for i in range(8):
        await ClockCycles(dut.clk, clks_per_bit)
        rx_byte |= (((int(dut.uio_out.value) >> 6) & 1) << i)

    await ClockCycles(dut.clk, clks_per_bit)
    stop_bit = (int(dut.uio_out.value) >> 6) & 1
    assert stop_bit == 1, "UART_TX invalid stop bit"
    return rx_byte


@cocotb.test()
async def test_spi_master(dut):
    """Verify SPI Master pulls CS_N low and clocks out 0xA5 on MOSI."""
    await reset_dut(dut)

    program = [
        enc_i(0x1, 1, 0x00),    # 0: LDI R1, 0
        enc_i(0xD, 1, 0x86),    # 1: ST R1, [SPI_CTRL] (CS_N = 0)
        enc_i(0x1, 2, 0xA5),    # 2: LDI R2, 0xA5
        enc_i(0xD, 2, 0x85),    # 3: ST R2, [SPI_DATA] (start SPI TX)
        0xF000,                 # 4: HLT
    ]
    cocotb.start_soon(cpu_runner(dut, program))

    for _ in range(50):
        if ((int(dut.uio_out.value) >> 3) & 1) == 0:
            break
        await RisingEdge(dut.clk)
    assert ((int(dut.uio_out.value) >> 3) & 1) == 0, "SPI CS_N never went low"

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
        enc_i(0xC, 1, 0x84),    # 0: LD R1, [UART_RX_STAT]
        enc_i(0xA, 0, 0),       # 1: JZ 0
        enc_i(0xC, 2, 0x83),    # 2: LD R2, [UART_RX]
        enc_i(0xD, 2, 0x82),    # 3: ST R2, [UART_TX]
        0xF000,                 # 4: HLT
    ]
    cocotb.start_soon(cpu_runner(dut, program))

    clks_per_bit = 87
    tx_char = 0x4B  # 'K'
    frame = [0] + [(tx_char >> i) & 1 for i in range(8)] + [1]
    for bit in frame:
        dut.uio_in.value = (bit << 7) | (1 << 4)
        await ClockCycles(dut.clk, clks_per_bit)

    rx_byte = await read_uart_tx(dut, clks_per_bit)
    dut._log.info(f"UART RX->TX echoed: 0x{rx_byte:02X} ('{chr(rx_byte)}')")
    assert rx_byte == tx_char, f"Expected 0x4B, got 0x{rx_byte:02X}"


@cocotb.test()
async def test_i2c_master(dut):
    """Verify I2C Master generates START, writes 0x50, and generates STOP."""
    await reset_dut(dut)

    program = [
        enc_i(0x1, 4, 1),       # 0: LDI R4, 1 (busy bit mask)
        enc_i(0x1, 1, 0x50),    # 1: LDI R1, 0x50
        enc_i(0xD, 1, 0x87),    # 2: ST R1, [I2C_DATA]
        enc_i(0x1, 2, 1),       # 3: LDI R2, 1 (START)
        enc_i(0xD, 2, 0x88),    # 4: ST R2, [I2C_CMD]
        enc_i(0xC, 3, 0x88),    # 5: LD R3, [I2C_CMD]
        enc_r(0x4, 3, 3, 4),    # 6: AND R3, R3, R4
        enc_i(0xB, 0, 5),       # 7: JNZ 5
        enc_i(0x1, 2, 3),       # 8: LDI R2, 3 (WRITE)
        enc_i(0xD, 2, 0x88),    # 9: ST R2, [I2C_CMD]
        enc_i(0xC, 3, 0x88),    # 10: LD R3, [I2C_CMD]
        enc_r(0x4, 3, 3, 4),    # 11: AND R3, R3, R4
        enc_i(0xB, 0, 10),      # 12: JNZ 10
        enc_i(0x1, 2, 2),       # 13: LDI R2, 2 (STOP)
        enc_i(0xD, 2, 0x88),    # 14: ST R2, [I2C_CMD]
        0xF000,                 # 15: HLT
    ]
    cocotb.start_soon(cpu_runner(dut, program))

    def get_i2c():
        oe = int(dut.uio_oe.value)
        scl = 0 if ((oe >> 5) & 1) else 1
        sda = 0 if ((oe >> 4) & 1) else 1
        return scl, sda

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
                break
        prev_scl, prev_sda = scl, sda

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


@cocotb.test()
async def test_uart_irq(dut):
    """Verify UART_RX hardware interrupt jumps to ISR, echoes '!', and returns via RETI."""
    await reset_dut(dut)

    program = [
        enc_i(0x1, 1, 6),          # 0: LDI R1, 6       (ISR at addr 6)
        enc_i(0xD, 1, 0x8A),       # 1: ST R1, [IRQ_VEC]
        enc_i(0x1, 1, 0x02),       # 2: LDI R1, 0x02    (enable UART_RX IRQ)
        enc_i(0xD, 1, 0x89),       # 3: ST R1, [IRQ_EN]
        (0xE << 12) | (0x5 << 9),  # 4: EI
        enc_i(0x9, 0, 5),          # 5: JMP 5           (idle loop)
        # --- ISR at addr 6 ---
        enc_i(0xC, 2, 0x83),       # 6: LD R2, [UART_RX]
        enc_i(0xD, 2, 0x82),       # 7: ST R2, [UART_TX]
        (0xE << 12) | (0x4 << 9),  # 8: RETI
    ]
    cocotb.start_soon(cpu_runner(dut, program))
    await ClockCycles(dut.clk, 20)

    clks_per_bit = 87
    tx_char = 0x21  # '!'
    frame = [0] + [(tx_char >> i) & 1 for i in range(8)] + [1]
    for bit in frame:
        dut.uio_in.value = (bit << 7) | (1 << 4)
        await ClockCycles(dut.clk, clks_per_bit)

    rx_byte = await read_uart_tx(dut, clks_per_bit)
    dut._log.info(f"IRQ ISR echoed: 0x{rx_byte:02X} ('{chr(rx_byte)}')")
    assert rx_byte == tx_char, f"Expected 0x21, got 0x{rx_byte:02X}"


@cocotb.test()
async def test_status_and_jc(dut):
    """Verify Carry flag, JC branch, and STATUS register (0x80) readback."""
    await reset_dut(dut)

    program = [
        enc_i(0x1, 1, 0xFF),       # 0: LDI R1, 0xFF
        enc_i(0x1, 2, 0x02),       # 1: LDI R2, 0x02
        enc_r(0x2, 3, 1, 2),       # 2: ADD R3, R1, R2 -> 0x01, C=1, Z=0, N=0
        (0xE << 12) | (0x7 << 9) | 6,  # 3: JC 6
        enc_i(0x1, 4, 0xEE),       # 4: LDI R4, 0xEE (skipped on carry)
        enc_i(0x9, 0, 7),          # 5: JMP 7
        enc_i(0xC, 4, 0x80),       # 6: LD R4, [STATUS] -> expects 0x02 (C=1)
        enc_i(0xD, 4, 0x82),       # 7: ST R4, [UART_TX]
        0xF000,                    # 8: HLT
    ]
    cocotb.start_soon(cpu_runner(dut, program))

    rx_byte = await read_uart_tx(dut, 87)
    dut._log.info(f"STATUS register readback via UART_TX: 0x{rx_byte:02X}")
    assert rx_byte == 0x02, f"Expected STATUS 0x02 (Carry set), got 0x{rx_byte:02X}"