`default_nettype none

module zero_core (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        exec_en,
    input  wire [15:0] instr_in,
    output reg  [7:0]  pc_out,
    input  wire [7:0]  uio_in,
    output wire [7:0]  uio_out,
    output wire [7:0]  uio_oe
);

    reg [7:0] regs [1:7];
    reg       flag_z, flag_c, flag_n;
    reg [2:0] saved_flags; // {N, C, Z} saved automatically on IRQ
    reg [7:0] ram [0:31];
    reg [4:0] sp;
    reg [7:0] timer_cnt;
    reg [7:0] timer_cmp;
    reg       spi_cs_n;
    reg [7:0] i2c_tx_reg;

    // Interrupt Controller State
    reg       irq_en;
    reg       irq_en_tmr;
    reg       irq_en_uart;
    reg       tmr_irq_flag;
    reg [7:0] irq_vec;

    wire [3:0] opcode = instr_in[15:12];
    wire [2:0] rd     = instr_in[11:9];
    wire [2:0] rs1    = instr_in[8:6];
    wire [2:0] rs2    = instr_in[5:3];
    wire [7:0] imm8   = instr_in[7:0];

    wire [7:0] val_rs1 = (rs1 == 3'd0) ? 8'd0 : regs[rs1];
    wire [7:0] val_rs2 = (rs2 == 3'd0) ? 8'd0 : regs[rs2];
    wire [7:0] val_st  = (rd  == 3'd0) ? 8'd0 : regs[rd];

    // UART TX & RX
    wire uart_tx_pin, uart_tx_busy;
    wire [7:0] uart_rx_data;
    wire uart_rx_valid;

    wire irq_pending = irq_en && ((irq_en_tmr && tmr_irq_flag) || (irq_en_uart && uart_rx_valid));
    wire cpu_exec    = exec_en && !irq_pending;

    uart_tx #(.CLKS_PER_BIT(87)) u_uart_tx (
        .clk(clk), .rst_n(rst_n),
        .tx_start(cpu_exec && (opcode == 4'hD) && (imm8 == 8'h82) && !uart_tx_busy),
        .tx_data(val_st), .tx_out(uart_tx_pin), .tx_busy(uart_tx_busy)
    );

    uart_rx #(.CLKS_PER_BIT(87)) u_uart_rx (
        .clk(clk), .rst_n(rst_n),
        .rx_in(uio_in[7]),
        .rx_read(cpu_exec && (opcode == 4'hC) && (imm8 == 8'h83)),
        .rx_data(uart_rx_data), .rx_valid(uart_rx_valid)
    );

    // SPI Master
    wire [7:0] spi_rx_data;
    wire spi_busy, spi_sclk, spi_mosi;

    spi_master u_spi (
        .clk(clk), .rst_n(rst_n),
        .start(cpu_exec && (opcode == 4'hD) && (imm8 == 8'h85) && !spi_busy),
        .tx_data(val_st), .rx_data(spi_rx_data), .busy(spi_busy),
        .sclk(spi_sclk), .mosi(spi_mosi), .miso(uio_in[1])
    );

    // I2C Master
    wire [7:0] i2c_rx_data;
    wire i2c_ack_n, i2c_busy, i2c_sda_oe, i2c_scl_oe;

    i2c_master #(.Q_CLKS(25)) u_i2c (
        .clk(clk), .rst_n(rst_n),
        .cmd(val_st[2:0]),
        .cmd_start(cpu_exec && (opcode == 4'hD) && (imm8 == 8'h88) && !i2c_busy),
        .tx_data(i2c_tx_reg), .rx_data(i2c_rx_data),
        .ack_n(i2c_ack_n), .busy(i2c_busy),
        .sda_in(uio_in[4]), .sda_oe(i2c_sda_oe), .scl_oe(i2c_scl_oe)
    );

    // Pin Multiplexing (Open-drain for I2C on uio[5:4])
    assign uio_out = {1'b0, uart_tx_pin, 1'b0, 1'b0, spi_cs_n, spi_sclk, 1'b0, spi_mosi};
    assign uio_oe  = {1'b0, 1'b1, i2c_scl_oe, i2c_sda_oe, 1'b1, 1'b1, 1'b0, 1'b1};

    // MMIO Read Mux
    reg [7:0] mem_rdata;
    always @(*) begin
        if (imm8 < 8'h20)       mem_rdata = ram[imm8[4:0]];
        else if (imm8 == 8'h80) mem_rdata = {4'b0, irq_en, flag_n, flag_c, flag_z};
        else if (imm8 == 8'h81) mem_rdata = timer_cnt;
        else if (imm8 == 8'h82) mem_rdata = {7'b0, uart_tx_busy};
        else if (imm8 == 8'h83) mem_rdata = uart_rx_data;
        else if (imm8 == 8'h84) mem_rdata = {7'b0, uart_rx_valid};
        else if (imm8 == 8'h85) mem_rdata = spi_rx_data;
        else if (imm8 == 8'h86) mem_rdata = {6'b0, spi_cs_n, spi_busy};
        else if (imm8 == 8'h87) mem_rdata = i2c_rx_data;
        else if (imm8 == 8'h88) mem_rdata = {6'b0, i2c_ack_n, i2c_busy};
        else if (imm8 == 8'h89) mem_rdata = {6'b0, irq_en_uart, irq_en_tmr};
        else if (imm8 == 8'h8A) mem_rdata = irq_vec;
        else if (imm8 == 8'h8B) mem_rdata = {6'b0, uart_rx_valid, tmr_irq_flag};
        else                    mem_rdata = 8'd0;
    end

    // ALU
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
            pc_out       <= 8'd0;
            sp           <= 5'd31;
            flag_z       <= 1'b0;
            flag_c       <= 1'b0;
            flag_n       <= 1'b0;
            saved_flags  <= 3'd0;
            timer_cnt    <= 8'd0;
            timer_cmp    <= 8'd0;
            spi_cs_n     <= 1'b1;
            i2c_tx_reg   <= 8'd0;
            irq_en       <= 1'b0;
            irq_en_tmr   <= 1'b0;
            irq_en_uart  <= 1'b0;
            tmr_irq_flag <= 1'b0;
            irq_vec      <= 8'd0;
            for (i = 1; i < 8; i = i + 1)  regs[i] <= 8'd0;
            for (i = 0; i < 32; i = i + 1) ram[i]  <= 8'd0;
        end else begin
            // Hardware Timer with Compare Match IRQ
            if (timer_cmp != 8'd0 && timer_cnt == timer_cmp) begin
                timer_cnt    <= 8'd0;
                tmr_irq_flag <= 1'b1;
            end else begin
                timer_cnt <= timer_cnt + 8'd1;
            end

            if (exec_en) begin
                if (irq_pending) begin
                    // Hardware Interrupt Entry: push PC, save {N,C,Z}, disable IRQs, jump to ISR
                    ram[sp]     <= pc_out;
                    sp          <= sp - 5'd1;
                    saved_flags <= {flag_n, flag_c, flag_z};
                    irq_en      <= 1'b0;
                    pc_out      <= irq_vec;
                end else begin
                    case (opcode)
                        4'h0: pc_out <= pc_out + 8'd1;
                        4'h1, 4'h2, 4'h3, 4'h4, 4'h5, 4'h6, 4'h7, 4'h8: begin
                            if (rd != 3'd0) regs[rd] <= alu_res[7:0];
                            if (opcode != 4'h1) begin
                                flag_z <= (alu_res[7:0] == 8'd0);
                                flag_n <= alu_res[7];
                            end
                            if (opcode == 4'h2 || opcode == 4'h3) flag_c <= alu_res[8];
                            pc_out <= pc_out + 8'd1;
                        end
                        4'h9: pc_out <= imm8;
                        4'hA: pc_out <= flag_z  ? imm8 : (pc_out + 8'd1);
                        4'hB: pc_out <= !flag_z ? imm8 : (pc_out + 8'd1);
                        4'hC: begin
                            if (rd != 3'd0) regs[rd] <= mem_rdata;
                            flag_z <= (mem_rdata == 8'd0);
                            flag_n <= mem_rdata[7];
                            pc_out <= pc_out + 8'd1;
                        end
                        4'hD: begin
                            if (imm8 < 8'h20)       ram[imm8[4:0]] <= val_st;
                            else if (imm8 == 8'h80) {irq_en, flag_n, flag_c, flag_z} <= val_st[3:0];
                            else if (imm8 == 8'h81) timer_cmp      <= val_st;
                            else if (imm8 == 8'h86) spi_cs_n       <= val_st[0];
                            else if (imm8 == 8'h87) i2c_tx_reg     <= val_st;
                            else if (imm8 == 8'h89) begin
                                irq_en_tmr  <= val_st[0];
                                irq_en_uart <= val_st[1];
                            end
                            else if (imm8 == 8'h8A) irq_vec        <= val_st;
                            else if (imm8 == 8'h8B) tmr_irq_flag   <= 1'b0;
                            pc_out <= pc_out + 8'd1;
                        end
                        4'hE: begin
                            case (rd)
                                3'b000: begin ram[sp] <= pc_out + 8'd1; sp <= sp - 5'd1; pc_out <= imm8; end
                                3'b001: begin pc_out <= ram[sp + 5'd1]; sp <= sp + 5'd1; end
                                3'b010: begin ram[sp] <= val_rs1; sp <= sp - 5'd1; pc_out <= pc_out + 8'd1; end
                                3'b011: begin if (rs1 != 3'd0) regs[rs1] <= ram[sp + 5'd1]; sp <= sp + 5'd1; pc_out <= pc_out + 8'd1; end
                                3'b100: begin pc_out <= ram[sp + 5'd1]; sp <= sp + 5'd1; {flag_n, flag_c, flag_z} <= saved_flags; irq_en <= 1'b1; end // RETI
                                3'b101: begin irq_en <= 1'b1; pc_out <= pc_out + 8'd1; end // EI
                                3'b110: begin irq_en <= 1'b0; pc_out <= pc_out + 8'd1; end // DI
                                3'b111: begin pc_out <= flag_c ? imm8 : (pc_out + 8'd1); end // JC
                                default: pc_out <= pc_out + 8'd1;
                            endcase
                        end
                        4'hF: pc_out <= pc_out;
                        default: pc_out <= pc_out + 8'd1;
                    endcase
                end
            end
        end
    end

    wire _unused = &{uio_in[6:5], uio_in[3:2], uio_in[0], 1'b0};

endmodule