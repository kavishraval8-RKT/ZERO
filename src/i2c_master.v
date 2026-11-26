`default_nettype none

module i2c_master #(
    parameter Q_CLKS = 25 // 10 MHz / (4 * 25) = 100 kHz I2C
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [2:0] cmd,       // 1=START, 2=STOP, 3=WRITE, 4=READ
    input  wire       cmd_start,
    input  wire [7:0] tx_data,
    output reg  [7:0] rx_data,
    output reg        ack_n,     // 0 = ACK received, 1 = NACK
    output reg        busy,
    input  wire       sda_in,
    output reg        sda_oe,    // 1 = pull SDA low, 0 = release
    output reg        scl_oe     // 1 = pull SCL low, 0 = release
);

    reg [2:0] active_cmd;
    reg [4:0] q_cnt;
    reg [1:0] phase;
    reg [3:0] bit_cnt;
    reg [7:0] shift_reg;

    wire q_tick = (q_cnt == Q_CLKS - 1);

    always @(posedge clk) begin
        if (!rst_n) begin
            busy       <= 1'b0;
            active_cmd <= 3'd0;
            q_cnt      <= 5'd0;
            phase      <= 2'd0;
            bit_cnt    <= 4'd0;
            shift_reg  <= 8'd0;
            rx_data    <= 8'd0;
            ack_n      <= 1'b1;
            sda_oe     <= 1'b0;
            scl_oe     <= 1'b0;
        end else if (!busy) begin
            if (cmd_start && (cmd >= 3'd1 && cmd <= 3'd4)) begin
                busy       <= 1'b1;
                active_cmd <= cmd;
                shift_reg  <= tx_data;
                q_cnt      <= 5'd0;
                phase      <= 2'd0;
                bit_cnt    <= 4'd0;
            end
        end else begin
            if (!q_tick) begin
                q_cnt <= q_cnt + 5'd1;
            end else begin
                q_cnt <= 5'd0;
                phase <= phase + 2'd1;

                case (active_cmd)
                    3'd1: begin // START: SDA falls while SCL high
                        if (phase == 2'd0) begin sda_oe <= 1'b0; scl_oe <= 1'b0; end
                        if (phase == 2'd1) begin sda_oe <= 1'b1; scl_oe <= 1'b0; end
                        if (phase == 2'd2) begin sda_oe <= 1'b1; scl_oe <= 1'b1; busy <= 1'b0; end
                    end
                    3'd2: begin // STOP: SDA rises while SCL high
                        if (phase == 2'd0) begin sda_oe <= 1'b1; scl_oe <= 1'b1; end
                        if (phase == 2'd1) begin sda_oe <= 1'b1; scl_oe <= 1'b0; end
                        if (phase == 2'd2) begin sda_oe <= 1'b0; scl_oe <= 1'b0; busy <= 1'b0; end
                    end
                    3'd3: begin // WRITE 8 bits + read ACK
                        if (phase == 2'd0) begin
                            scl_oe <= 1'b1;
                            sda_oe <= (bit_cnt < 4'd8) ? ~shift_reg[7] : 1'b0;
                        end else if (phase == 2'd1) begin
                            scl_oe <= 1'b0; // SCL high
                        end else if (phase == 2'd2) begin
                            if (bit_cnt == 4'd8) ack_n <= sda_in;
                        end else begin
                            scl_oe <= 1'b1;
                            if (bit_cnt == 4'd8) begin
                                busy <= 1'b0;
                            end else begin
                                shift_reg <= {shift_reg[6:0], 1'b0};
                                bit_cnt   <= bit_cnt + 4'd1;
                            end
                        end
                    end
                    3'd4: begin // READ 8 bits + send NACK
                        if (phase == 2'd0) begin
                            scl_oe <= 1'b1;
                            sda_oe <= 1'b0; // release SDA (also sends NACK on bit 8)
                        end else if (phase == 2'd1) begin
                            scl_oe <= 1'b0;
                        end else if (phase == 2'd2) begin
                            if (bit_cnt < 4'd8) shift_reg <= {shift_reg[6:0], sda_in};
                        end else begin
                            scl_oe <= 1'b1;
                            if (bit_cnt == 4'd8) begin
                                rx_data <= shift_reg;
                                busy    <= 1'b0;
                            end else begin
                                bit_cnt <= bit_cnt + 4'd1;
                            end
                        end
                    end
                    default: busy <= 1'b0;
                endcase
            end
        end
    end

endmodule