`default_nettype none

module spi_master (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       start,
    input  wire [7:0] tx_data,
    output reg  [7:0] rx_data,
    output reg        busy,
    output reg        sclk,
    output wire       mosi,
    input  wire       miso
);

    reg [7:0] shift_reg;
    reg [3:0] bit_cnt;
    reg       clk_div;

    assign mosi = shift_reg[7];

    always @(posedge clk) begin
        if (!rst_n) begin
            busy      <= 1'b0;
            sclk      <= 1'b0;
            clk_div   <= 1'b0;
            bit_cnt   <= 4'd0;
            shift_reg <= 8'd0;
            rx_data   <= 8'd0;
        end else if (!busy) begin
            sclk <= 1'b0;
            if (start) begin
                shift_reg <= tx_data;
                busy      <= 1'b1;
                bit_cnt   <= 4'd0;
                clk_div   <= 1'b0;
            end
        end else begin
            clk_div <= ~clk_div;
            if (clk_div) begin
                if (!sclk) begin
                    // Rising edge: sample MISO
                    sclk <= 1'b1;
                end else begin
                    // Falling edge: shift in MISO & advance bit
                    sclk      <= 1'b0;
                    shift_reg <= {shift_reg[6:0], miso};
                    if (bit_cnt == 4'd7) begin
                        rx_data <= {shift_reg[6:0], miso};
                        busy    <= 1'b0;
                    end else begin
                        bit_cnt <= bit_cnt + 4'd1;
                    end
                end
            end
        end
    end

endmodule