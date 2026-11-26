/*
 * Copyright (c) 2024 Your Name
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

module tt_um_kavish_zero_cpu (
    input  wire [7:0] ui_in,    // Dedicated inputs: 8-bit instruction bus (Low byte, then High byte)
    output wire [7:0] uo_out,   // Dedicated outputs: Program Counter (PC[7:0])
    input  wire [7:0] uio_in,   // IOs: Input path (unused in Phase 1)
    output wire [7:0] uio_out,  // IOs: Output path (ZERO port_out[7:0])
    output wire [7:0] uio_oe,   // IOs: Enable path (1=output)
    input  wire       ena,      // Always 1 when design is powered
    input  wire       clk,      // System clock
    input  wire       rst_n     // Active-low reset
);

    // 2-phase fetch state: 0 = latch low byte, 1 = combine high byte & execute
    reg       fetch_phase;
    reg [7:0] instr_lo;

    always @(posedge clk) begin
        if (!rst_n) begin
            fetch_phase <= 1'b0;
            instr_lo    <= 8'd0;
        end else begin
            if (!fetch_phase) begin
                instr_lo    <= ui_in;
                fetch_phase <= 1'b1;
            end else begin
                fetch_phase <= 1'b0;
            end
        end
    end

    wire [15:0] full_instr = {ui_in, instr_lo};
    wire        exec_en    = fetch_phase;

    zero_core u_zero (
        .clk      (clk),
        .rst_n    (rst_n),
        .exec_en  (exec_en),
        .instr_in (full_instr),
        .pc_out   (uo_out),
        .uio_in   (uio_in),
        .uio_out  (uio_out),
        .uio_oe   (uio_oe)
    );

    wire _unused = &{ena, 1'b0};

    // Drive all uio pins as outputs for port_out
    
    // Prevent unused signal warnings in Tiny Tapeout CI
    

endmodule