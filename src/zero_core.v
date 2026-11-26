`default_nettype none

module zero_core (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        exec_en,     // Pulses high when a full 16-bit instruction is ready
    input  wire [15:0] instr_in,    // 16-bit fixed-width instruction
    output reg  [7:0]  pc_out,      // Program Counter (256 instructions in Phase 1)
    output reg  [7:0]  port_out     // 8-bit GPIO / Output port
);

    // Register File: R1 to R7 (R0 is hardwired to 0)
    reg [7:0] regs [1:7];
    reg       flag_z;
    reg       flag_c;

    // Instruction Decode
    wire [3:0] opcode = instr_in[15:12];
    wire [2:0] rd     = instr_in[11:9];
    wire [2:0] rs1    = instr_in[8:6];
    wire [2:0] rs2    = instr_in[5:3];
    wire [7:0] imm8   = instr_in[7:0];

    // Read Operands (R0 always reads as 0)
    wire [7:0] val_rs1 = (rs1 == 3'd0) ? 8'd0 : regs[rs1];
    wire [7:0] val_rs2 = (rs2 == 3'd0) ? 8'd0 : regs[rs2];
    wire [7:0] val_out = (rd  == 3'd0) ? 8'd0 : regs[rd]; // OUT uses bits [11:9]

    // Combinational ALU
    reg [8:0] alu_res;
    always @(*) begin
        alu_res = 9'd0;
        case (opcode)
            4'h1: alu_res = {1'b0, imm8};                       // LDI
            4'h2: alu_res = {1'b0, val_rs1} + {1'b0, val_rs2};  // ADD
            4'h3: alu_res = {1'b0, val_rs1} - {1'b0, val_rs2};  // SUB
            4'h4: alu_res = {1'b0, val_rs1 & val_rs2};          // AND
            4'h5: alu_res = {1'b0, val_rs1 | val_rs2};          // OR
            4'h6: alu_res = {1'b0, val_rs1 ^ val_rs2};          // XOR
            4'h7: alu_res = {1'b0, val_rs1 << rs2};             // SHL
            4'h8: alu_res = {1'b0, val_rs1 >> rs2};             // SHR
            default: alu_res = 9'd0;
        endcase
    end

    integer i;
    always @(posedge clk) begin
        if (!rst_n) begin
            pc_out   <= 8'd0;
            port_out <= 8'd0;
            flag_z   <= 1'b0;
            flag_c   <= 1'b0;
            for (i = 1; i < 8; i = i + 1) begin
                regs[i] <= 8'd0;
            end
        end else if (exec_en) begin
            case (opcode)
                4'h0: pc_out <= pc_out + 8'd1; // NOP

                // ALU & Immediate Writeback
                4'h1, 4'h2, 4'h3, 4'h4, 4'h5, 4'h6, 4'h7, 4'h8: begin
                    if (rd != 3'd0) begin
                        regs[rd] <= alu_res[7:0];
                    end
                    if (opcode != 4'h1) begin
                        flag_z <= (alu_res[7:0] == 8'd0);
                    end
                    if (opcode == 4'h2 || opcode == 4'h3) begin
                        flag_c <= alu_res[8];
                    end
                    pc_out <= pc_out + 8'd1;
                end

                // Control Flow
                4'h9: pc_out <= imm8;                                    // JMP
                4'hA: pc_out <= flag_z  ? imm8 : (pc_out + 8'd1);        // JZ
                4'hB: pc_out <= !flag_z ? imm8 : (pc_out + 8'd1);        // JNZ

                // Output Port
                4'hC: begin
                    port_out <= val_out;
                    pc_out   <= pc_out + 8'd1;
                end

                // Halt
                4'hF: pc_out <= pc_out;

                default: pc_out <= pc_out + 8'd1;
            endcase
        end
    end

endmodule