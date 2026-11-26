`default_nettype none

module uart_tx #(
    parameter CLKS_PER_BIT = 87  // 10 MHz / 115200 baud ≈ 87 clocks/bit
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       tx_start,
    input  wire [7:0] tx_data,
    output wire       tx_out,
    output reg        tx_busy
);

    reg [6:0] clk_cnt;
    reg [3:0] bit_idx;
    reg [9:0] shift_reg; // {stop_bit(1), data[7:0], start_bit(0)}

    assign tx_out = tx_busy ? shift_reg[0] : 1'b1;

    always @(posedge clk) begin
        if (!rst_n) begin
            tx_busy   <= 1'b0;
            clk_cnt   <= 7'd0;
            bit_idx   <= 4'd0;
            shift_reg <= 10'h3FF;
        end else begin
            if (!tx_busy) begin
                if (tx_start) begin
                    shift_reg <= {1'b1, tx_data, 1'b0};
                    tx_busy   <= 1'b1;
                    clk_cnt   <= 7'd0;
                    bit_idx   <= 4'd0;
                end
            end else begin
                if (clk_cnt == CLKS_PER_BIT - 1) begin
                    clk_cnt   <= 7'd0;
                    shift_reg <= {1'b1, shift_reg[9:1]};
                    if (bit_idx == 4'd9) begin
                        tx_busy <= 1'b0;
                    end else begin
                        bit_idx <= bit_idx + 4'd1;
                    end
                end else begin
                    clk_cnt <= clk_cnt + 7'd1;
                end
            end
        end
    end

endmodule