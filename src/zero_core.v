`default_nettype none

module zero_core (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        exec_en,
    input  wire [15:0] instr_in,
    output reg  [7:0]  pc_out,
    output wire [7:0]  port_out     // [7]=PWM, [6]=UART_TX, [5:0]=GPIO_OUT
);

    // Registers & Flags
    reg [7:0] regs [1:7];
    reg       flag_z;
    reg       flag_c;

    // 32-Byte Internal RAM & 5-Bit Stack Pointer
    reg [7:0] ram [0:31];
    reg [4:0] sp;

    // Memory-Mapped Peripherals
    reg [5:0] gpio_out;
    reg [7:0] timer_cnt;
    reg [7:0] timer_cmp;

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

    // Hardware UART Transmitter (MMIO 0x82)
    wire uart_tx_pin;
    wire uart_busy;
    wire uart_start = exec_en && (opcode == 4'hD) && (imm8 == 8'h82) && !uart_busy;

    uart_tx #(
        .CLKS_PER_BIT(87)
    ) u_uart_tx (
        .clk      (clk),
        .rst_n    (rst_n),
        .tx_start (uart_start),
        .tx_data  (val_st),
        .tx_out   (uart_tx_pin),
        .tx_busy  (uart_busy)
    );

    wire pwm_out = (timer_cnt < timer_cmp);
    assign port_out = {pwm_out, uart_tx_pin, gpio_out};

    // Combinational Memory / MMIO Read Mux
    reg [7:0] mem_rdata;
    always @(*) begin
        if (imm8 < 8'h20)
            mem_rdata = ram[imm8[4:0]];
        else if (imm8 == 8'h80)
            mem_rdata = {2'b00, gpio_out};
        else if (imm8 == 8'h81)
            mem_rdata = timer_cnt;
        else if (imm8 == 8'h82)
            mem_rdata = {7'b0, uart_busy};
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
            gpio_out  <= 6'd0;
            timer_cnt <= 8'd0;
            timer_cmp <= 8'd0;
            for (i = 1; i < 8; i = i + 1)  regs[i] <= 8'd0;
            for (i = 0; i < 32; i = i + 1) ram[i]  <= 8'd0;
        end else begin
            timer_cnt <= timer_cnt + 8'd1;

            if (exec_en) begin
                case (opcode)
                    4'h0: pc_out <= pc_out + 8'd1;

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
                        else if (imm8 == 8'h80) gpio_out       <= val_st[5:0];
                        else if (imm8 == 8'h81) timer_cmp      <= val_st;
                        pc_out <= pc_out + 8'd1;
                    end

                    // Stack & Subroutines
                    4'hE: begin
                        case (rd)
                            3'b000: begin // CALL
                                ram[sp] <= pc_out + 8'd1;
                                sp      <= sp - 5'd1;
                                pc_out  <= imm8;
                            end
                            3'b001: begin // RET
                                pc_out  <= ram[sp + 5'd1];
                                sp      <= sp + 5'd1;
                            end
                            3'b010: begin // PUSH
                                ram[sp] <= val_rs1;
                                sp      <= sp - 5'd1;
                                pc_out  <= pc_out + 8'd1;
                            end
                            3'b011: begin // POP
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