`default_nettype none

module zero_core (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        exec_en,
    input  wire [15:0] instr_in,
    output reg  [7:0]  pc_out,
    output wire [7:0]  port_out     // [7] = Hardware PWM, [6:0] = GPIO_OUT
);

    // Registers & Flags
    reg [7:0] regs [1:7];
    reg       flag_z;
    reg       flag_c;

    // 32-Byte Internal RAM & 5-Bit Stack Pointer
    reg [7:0] ram [0:31];
    reg [4:0] sp;

    // Memory-Mapped Peripherals
    reg [6:0] gpio_out;
    reg [7:0] timer_cnt;
    reg [7:0] timer_cmp;

    wire pwm_out = (timer_cnt < timer_cmp);
    assign port_out = {pwm_out, gpio_out};

    // Instruction Decode
    wire [3:0] opcode = instr_in[15:12];
    wire [2:0] rd     = instr_in[11:9];
    wire [2:0] rs1    = instr_in[8:6];
    wire [2:0] rs2    = instr_in[5:3];
    wire [7:0] imm8   = instr_in[7:0];

    // Register Reads (R0 = 0)
    wire [7:0] val_rs1 = (rs1 == 3'd0) ? 8'd0 : regs[rs1];
    wire [7:0] val_rs2 = (rs2 == 3'd0) ? 8'd0 : regs[rs2];
    wire [7:0] val_st  = (rd  == 3'd0) ? 8'd0 : regs[rd];

    // Combinational Memory / MMIO Read Mux
    reg [7:0] mem_rdata;
    always @(*) begin
        if (imm8 < 8'h20)
            mem_rdata = ram[imm8[4:0]];
        else if (imm8 == 8'h80)
            mem_rdata = {1'b0, gpio_out};
        else if (imm8 == 8'h81)
            mem_rdata = timer_cnt;
        else
            mem_rdata = 8'd0;
    end

    // Combinational ALU
    reg [8:0] alu_res;
    always @(*) begin
        alu_res = 9'd0;
        case (opcode)
            4'h1: alu_res = {1'b0, imm8};
            4'h2: alu_res = {1'b0, val_rs1} + {1'b0, val_rs2};
            4'h3: alu_res = {1'b0, val_rs1} - {1'b0, val_rs2};
            4'h4: alu_res = {1'b0, val_rs1 & val_rs2};
            4'h5: alu_res = {1'b0, val_rs1 | val_rs2};
            4'h6: alu_res = {1'b0, val_rs1 ^ val_rs2};
            4'h7: alu_res = {1'b0, val_rs1 << rs2};
            4'h8: alu_res = {1'b0, val_rs1 >> rs2};
            default: alu_res = 9'd0;
        endcase
    end

    integer i;
    always @(posedge clk) begin
        if (!rst_n) begin
            pc_out    <= 8'd0;
            sp        <= 5'd31;
            flag_z    <= 1'b0;
            flag_c    <= 1'b0;
            gpio_out  <= 7'd0;
            timer_cnt <= 8'd0;
            timer_cmp <= 8'd0;
            for (i = 1; i < 8; i = i + 1)  regs[i] <= 8'd0;
            for (i = 0; i < 32; i = i + 1) ram[i]  <= 8'd0;
        end else begin
            // Free-running hardware timer (ticks every clock cycle)
            timer_cnt <= timer_cnt + 8'd1;

            if (exec_en) begin
                case (opcode)
                    4'h0: pc_out <= pc_out + 8'd1; // NOP

                    // ALU & Immediate
                    4'h1, 4'h2, 4'h3, 4'h4, 4'h5, 4'h6, 4'h7, 4'h8: begin
                        if (rd != 3'd0) regs[rd] <= alu_res[7:0];
                        if (opcode != 4'h1) flag_z <= (alu_res[7:0] == 8'd0);
                        if (opcode == 4'h2 || opcode == 4'h3) flag_c <= alu_res[8];
                        pc_out <= pc_out + 8'd1;
                    end

                    // Branches
                    4'h9: pc_out <= imm8;
                    4'hA: pc_out <= flag_z  ? imm8 : (pc_out + 8'd1);
                    4'hB: pc_out <= !flag_z ? imm8 : (pc_out + 8'd1);

                    // LD Rd, [Addr8]
                    4'hC: begin
                        if (rd != 3'd0) regs[rd] <= mem_rdata;
                        flag_z <= (mem_rdata == 8'd0);
                        pc_out <= pc_out + 8'd1;
                    end

                    // ST Rs, [Addr8]
                    4'hD: begin
                        if (imm8 < 8'h20)       ram[imm8[4:0]] <= val_st;
                        else if (imm8 == 8'h80) gpio_out       <= val_st[6:0];
                        else if (imm8 == 8'h81) timer_cmp      <= val_st;
                        pc_out <= pc_out + 8'd1;
                    end

                    // Stack & Subroutines (CALL, RET, PUSH, POP)
                    4'hE: begin
                        case (rd)
                            3'b000: begin // CALL Addr8
                                ram[sp] <= pc_out + 8'd1;
                                sp      <= sp - 5'd1;
                                pc_out  <= imm8;
                            end
                            3'b001: begin // RET
                                pc_out  <= ram[sp + 5'd1];
                                sp      <= sp + 5'd1;
                            end
                            3'b010: begin // PUSH Rs1
                                ram[sp] <= val_rs1;
                                sp      <= sp - 5'd1;
                                pc_out  <= pc_out + 8'd1;
                            end
                            3'b011: begin // POP Rd (stored in rs1 field)
                                if (rs1 != 3'd0) regs[rs1] <= ram[sp + 5'd1];
                                sp      <= sp + 5'd1;
                                pc_out  <= pc_out + 8'd1;
                            end
                            default: pc_out <= pc_out + 8'd1;
                        endcase
                    end

                    // HLT
                    4'hF: pc_out <= pc_out;
                    default: pc_out <= pc_out + 8'd1;
                endcase
            end
        end
    end

endmodule