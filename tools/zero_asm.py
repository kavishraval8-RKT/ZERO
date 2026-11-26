#!/usr/bin/env python3
"""
ZERO 8-bit MCU Two-Pass Assembler (16-bit RISC ISA)
Usage:
    python zero_asm.py program.asm              # Print Python list + annotated hex
    python zero_asm.py program.asm -o prog.hex  # Export raw hex for $readmemh
"""

import argparse
import re
import sys

# Built-in MMIO peripheral addresses
MMIO_SYMBOLS = {
    "STATUS":       0x80,
    "TIMER_CNT":    0x81,
    "TIMER_CMP":    0x81,
    "UART_TX":      0x82,
    "UART_TX_STAT": 0x82,
    "UART_RX":      0x83,
    "UART_RX_STAT": 0x84,
    "SPI_DATA":     0x85,
    "SPI_CTRL":     0x86,
    "I2C_DATA":     0x87,
    "I2C_CMD":      0x88,
    "IRQ_EN":       0x89,
    "IRQ_VEC":      0x8A,
    "IRQ_STAT":     0x8B,
}

R_TYPE_OPS = {
    "ADD": 0x2,
    "SUB": 0x3,
    "AND": 0x4,
    "OR":  0x5,
    "XOR": 0x6,
}

SHIFT_OPS = {
    "SHL": 0x7,
    "SHR": 0x8,
}

BRANCH_OPS = {
    "JMP": 0x9,
    "JZ":  0xA,
    "JNZ": 0xB,
}


def parse_reg(tok, line_no):
    tok = tok.upper()
    if not re.fullmatch(r"R[0-7]", tok):
        raise ValueError(f"Line {line_no}: Invalid register '{tok}' (expected R0–R7)")
    return int(tok[1])


def parse_val(tok, symbols, line_no, bits=8):
    tok = tok.strip()
    if tok.startswith("[") and tok.endswith("]"):
        tok = tok[1:-1].strip()

    if len(tok) == 3 and tok[0] == "'" and tok[2] == "'":
        val = ord(tok[1])
    elif tok in symbols:
        val = symbols[tok]
    elif tok.upper() in symbols:
        val = symbols[tok.upper()]
    else:
        try:
            val = int(tok, 0)
        except ValueError:
            raise ValueError(f"Line {line_no}: Unknown symbol or invalid number '{tok}'")

    max_val = (1 << bits) - 1
    if not (0 <= val <= max_val):
        raise ValueError(f"Line {line_no}: Value {val} out of {bits}-bit range (0..{max_val})")
    return val


def strip_comment(line):
    in_char = False
    for i, ch in enumerate(line):
        if ch == "'":
            in_char = not in_char
        elif not in_char and ch in (";", "#"):
            return line[:i]
    return line


def assemble(source_text):
    symbols = dict(MMIO_SYMBOLS)
    instructions = []
    pc = 0

    # --- PASS 1: Collect labels, .equ constants, and clean instructions ---
    for line_no, raw_line in enumerate(source_text.splitlines(), start=1):
        clean = strip_comment(raw_line).strip()
        if not clean:
            continue

        if clean.upper().startswith(".EQU "):
            parts = clean.split(None, 2)
            if len(parts) != 3:
                raise ValueError(f"Line {line_no}: Syntax error in .equ")
            symbols[parts[1]] = parse_val(parts[2], symbols, line_no, bits=8)
            continue

        if ":" in clean:
            label, rest = clean.split(":", 1)
            label = label.strip()
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", label):
                raise ValueError(f"Line {line_no}: Invalid label '{label}'")
            symbols[label] = pc
            clean = rest.strip()
            if not clean:
                continue

        parts = clean.split(None, 1)
        mnemonic = parts[0].upper()
        operands = [op.strip() for op in parts[1].split(",")] if len(parts) > 1 else []

        instructions.append((line_no, pc, clean, mnemonic, operands))
        pc += 1
        if pc > 256:
            raise ValueError(f"Line {line_no}: Program exceeds 256-instruction 8-bit PC space")

    # --- PASS 2: Encode 16-bit instructions ---
    machine_code = []
    listing = []

    for line_no, addr, clean, op, args in instructions:
        word = 0

        if op == "NOP":
            word = 0x0000

        elif op == "HLT":
            word = 0xF000

        elif op == "LDI":
            if len(args) != 2:
                raise ValueError(f"Line {line_no}: LDI expects 2 operands (Rd, imm8)")
            rd = parse_reg(args[0], line_no)
            imm = parse_val(args[1], symbols, line_no, bits=8)
            word = (0x1 << 12) | (rd << 9) | imm

        elif op in R_TYPE_OPS:
            if len(args) != 3:
                raise ValueError(f"Line {line_no}: {op} expects 3 operands (Rd, Rs1, Rs2)")
            rd = parse_reg(args[0], line_no)
            rs1 = parse_reg(args[1], line_no)
            rs2 = parse_reg(args[2], line_no)
            word = (R_TYPE_OPS[op] << 12) | (rd << 9) | (rs1 << 6) | (rs2 << 3)

        elif op in SHIFT_OPS:
            if len(args) != 3:
                raise ValueError(f"Line {line_no}: {op} expects 3 operands (Rd, Rs1, shift3)")
            rd = parse_reg(args[0], line_no)
            rs1 = parse_reg(args[1], line_no)
            sh = parse_val(args[2], symbols, line_no, bits=3)
            word = (SHIFT_OPS[op] << 12) | (rd << 9) | (rs1 << 6) | (sh << 3)

        elif op in BRANCH_OPS:
            if len(args) != 1:
                raise ValueError(f"Line {line_no}: {op} expects 1 operand (Addr/Label)")
            target = parse_val(args[0], symbols, line_no, bits=8)
            word = (BRANCH_OPS[op] << 12) | target

        elif op in ("LD", "ST"):
            if len(args) != 2:
                raise ValueError(f"Line {line_no}: {op} expects 2 operands (Reg, [Addr])")
            reg = parse_reg(args[0], line_no)
            target = parse_val(args[1], symbols, line_no, bits=8)
            code = 0xC if op == "LD" else 0xD
            word = (code << 12) | (reg << 9) | target

        elif op == "CALL":
            if len(args) != 1:
                raise ValueError(f"Line {line_no}: CALL expects 1 operand (Addr/Label)")
            target = parse_val(args[0], symbols, line_no, bits=8)
            word = (0xE << 12) | (0x0 << 9) | target

        elif op == "RET":
            word = (0xE << 12) | (0x1 << 9)

        elif op == "PUSH":
            if len(args) != 1:
                raise ValueError(f"Line {line_no}: PUSH expects 1 operand (Rs1)")
            rs1 = parse_reg(args[0], line_no)
            word = (0xE << 12) | (0x2 << 9) | (rs1 << 6)

        elif op == "POP":
            if len(args) != 1:
                raise ValueError(f"Line {line_no}: POP expects 1 operand (Rd)")
            rd = parse_reg(args[0], line_no)
            word = (0xE << 12) | (0x3 << 9) | (rd << 6)

        elif op == "RETI":
            word = (0xE << 12) | (0x4 << 9)

        elif op == "EI":
            word = (0xE << 12) | (0x5 << 9)

        elif op == "DI":
            word = (0xE << 12) | (0x6 << 9)

        elif op == "JC":
            if len(args) != 1:
                raise ValueError(f"Line {line_no}: JC expects 1 operand (Addr/Label)")
            target = parse_val(args[0], symbols, line_no, bits=8)
            word = (0xE << 12) | (0x7 << 9) | target

        else:
            raise ValueError(f"Line {line_no}: Unknown instruction '{op}'")

        machine_code.append(word)
        listing.append((addr, word, clean))

    return machine_code, listing


def main():
    parser = argparse.ArgumentParser(description="Assemble ZERO 8-bit MCU assembly.")
    parser.add_argument("input", help="Input .asm file")
    parser.add_argument("-o", "--output", help="Optional output .hex file")
    args = parser.parse_args()

    try:
        with open(args.input, "r", encoding="utf-8") as f:
            code, listing = assemble(f.read())
    except Exception as e:
        print(f"Assembly Error: {e}", file=sys.stderr)
        sys.exit(1)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            for w in code:
                f.write(f"{w:04X}\n")
        print(f"Wrote {len(code)} instructions to {args.output}")
    else:
        print("program = [")
        for addr, w, clean in listing:
            print(f"    0x{w:04X},  # {addr:3d}: {clean}")
        print("]")


if __name__ == "__main__":
    main()