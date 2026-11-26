#!/usr/bin/env python3
"""
Generates a DRC-clean Sky130 met5 GDSII + LEF logo macro spelling 'ZERO'
for Tiny Tapeout 3D die visualization.
"""

import os
import struct

# GDSII excess-64 floating point constants for 1 nm DB units (1e-3 um, 1e-9 m)
GDS_UNITS = b"\x3e\x41\x89\x37\x4b\xc6\xa7\xf0\x39\x44\xb8\x2f\xa0\x9b\x5a\x53"

UNIT = 3000  # 3.0 um grid (well above Sky130 met5 min width/spacing of 1.60 um)
MARGIN = 3 * UNIT
CELL_W = 32 * UNIT  # 96.0 um
CELL_H = 13 * UNIT  # 39.0 um

# 5x7 orthogonal Manhattan block letters (no corner-to-corner kissing)
LETTERS = {
    "Z": [
        (0, 6, 5, 7), (3, 5, 5, 6), (2, 4, 4, 5),
        (1, 3, 3, 4), (0, 2, 2, 3), (0, 1, 2, 2), (0, 0, 5, 1),
    ],
    "E": [
        (0, 0, 1, 7), (0, 6, 5, 7), (0, 3, 4, 4), (0, 0, 5, 1),
    ],
    "R": [
        (0, 0, 1, 7), (0, 6, 5, 7), (4, 3, 5, 7),
        (0, 3, 5, 4), (2, 2, 4, 3), (3, 0, 5, 2),
    ],
    "O": [
        (0, 0, 1, 7), (4, 0, 5, 7), (0, 6, 5, 7), (0, 0, 5, 1),
    ],
}


def gds_rec(header, payload=b""):
    return struct.pack(">HH", 4 + len(payload), header) + payload


def gds_str(header, text):
    raw = text.encode("ascii")
    if len(raw) % 2:
        raw += b"\x00"
    return gds_rec(header, raw)


def gds_box(layer, datatype, x1, y1, x2, y2):
    pts = struct.pack(">10i", x1, y1, x2, y1, x2, y2, x1, y2, x1, y1)
    return (
        gds_rec(0x0800)
        + gds_rec(0x0D02, struct.pack(">h", layer))
        + gds_rec(0x0E02, struct.pack(">h", datatype))
        + gds_rec(0x1003, pts)
        + gds_rec(0x1100)
    )


def build_gds(out_path):
    ts = struct.pack(">12h", 2026, 11, 26, 0, 0, 0, 2026, 11, 26, 0, 0, 0)
    data = bytearray()
    data += gds_rec(0x0002, struct.pack(">h", 600))
    data += gds_rec(0x0102, ts)
    data += gds_str(0x0206, "zero_logo")
    data += gds_rec(0x0305, GDS_UNITS)
    data += gds_rec(0x0502, ts)
    data += gds_str(0x0606, "zero_logo")

    # Sky130 PRBOUNDARY (235/4)
    data += gds_box(235, 4, 0, 0, CELL_W, CELL_H)

    # Sky130 met5 drawing (72/20)
    for idx, ch in enumerate("ZERO"):
        ox = MARGIN + idx * (7 * UNIT)
        oy = MARGIN
        for gx1, gy1, gx2, gy2 in LETTERS[ch]:
            data += gds_box(
                72, 20,
                ox + gx1 * UNIT, oy + gy1 * UNIT,
                ox + gx2 * UNIT, oy + gy2 * UNIT,
            )

    data += gds_rec(0x0700)
    data += gds_rec(0x0400)

    with open(out_path, "wb") as f:
        f.write(data)


def build_lef(out_path):
    w_um = CELL_W / 1000.0
    h_um = CELL_H / 1000.0
    lef = f"""VERSION 5.7 ;
BUSBITCHARS "[]" ;
DIVIDERCHAR "/" ;

MACRO zero_logo
  CLASS COVER ;
  FOREIGN zero_logo 0.000 0.000 ;
  ORIGIN 0.000 0.000 ;
  SIZE {w_um:.3f} BY {h_um:.3f} ;
  SYMMETRY X Y R90 ;
  OBS
    LAYER met5 ;
      RECT 0.000 0.000 {w_um:.3f} {h_um:.3f} ;
  END
END zero_logo

END LIBRARY
"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(lef)


def main():
    os.makedirs("src", exist_ok=True)
    build_gds("src/zero_logo.gds")
    build_lef("src/zero_logo.lef")

    with open("src/zero_logo.v", "w", encoding="utf-8") as f:
        f.write("(* blackbox *)\nmodule zero_logo ();\nendmodule\n")

    # Keep the physical-only overlay away from IOs and die margins.
    with open("src/macro.cfg", "w", encoding="utf-8") as f:
        f.write("u_logo 120.0 90.0 N\n")

    print("Generated src/zero_logo.gds, src/zero_logo.lef, src/zero_logo.v, and src/macro.cfg")


if __name__ == "__main__":
    main()