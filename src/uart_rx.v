`default_nettype none

module uart_rx #(
    parameter CLKS_PER_BIT = 87
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       rx_in,
    input  wire       rx_read,
    output reg  [7:0] rx_data,
    output reg        rx_valid
);

    reg rx_s1, rx_s2;
    reg [1:0] state;
    reg [6:0] clk_cnt;
    reg [2:0] bit_idx;
    reg [7:0] shift_reg;

    localparam S_IDLE = 2'd0, S_START = 2'd1, S_DATA = 2'd2, S_STOP = 2'd3;

    always @(posedge clk) begin
        if (!rst_n) begin
            rx_s1     <= 1'b1;
            rx_s2     <= 1'b1;
            state     <= S_IDLE;
            clk_cnt   <= 7'd0;
            bit_idx   <= 3'd0;
            shift_reg <= 8'd0;
            rx_data   <= 8'd0;
            rx_valid  <= 1'b0;
        end else begin
            rx_s1 <= rx_in;
            rx_s2 <= rx_s1;
            if (rx_read) rx_valid <= 1'b0;

            case (state)
                S_IDLE: begin
                    if (!rx_s2) begin
                        state   <= S_START;
                        clk_cnt <= 7'd0;
                    end
                end
                S_START: begin
                    if (clk_cnt == (CLKS_PER_BIT / 2)) begin
                        if (!rx_s2) begin
                            clk_cnt <= 7'd0;
                            bit_idx <= 3'd0;
                            state   <= S_DATA;
                        end else begin
                            state <= S_IDLE;
                        end
                    end else begin
                        clk_cnt <= clk_cnt + 7'd1;
                    end
                end
                S_DATA: begin
                    if (clk_cnt == CLKS_PER_BIT - 1) begin
                        clk_cnt <= 7'd0;
                        shift_reg[bit_idx] <= rx_s2;
                        if (bit_idx == 3'd7) state <= S_STOP;
                        else bit_idx <= bit_idx + 3'd1;
                    end else begin
                        clk_cnt <= clk_cnt + 7'd1;
                    end
                end
                S_STOP: begin
                    if (clk_cnt == CLKS_PER_BIT - 1) begin
                        rx_data  <= shift_reg;
                        rx_valid <= 1'b1;
                        state    <= S_IDLE;
                    end else begin
                        clk_cnt <= clk_cnt + 7'd1;
                    end
                end
            endcase
        end
    end

endmodule