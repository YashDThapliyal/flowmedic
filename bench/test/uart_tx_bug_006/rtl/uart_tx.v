// UART transmitter: 8 data bits, no parity, 1 stop bit, LSB first.
// Each bit lasts CLKS_PER_BIT clock cycles (must be >= 2). The line idles high.
// Pulse `start` for one cycle while idle to send `data`; `done` pulses when the stop bit ends.
module uart_tx #(
    parameter CLKS_PER_BIT = 4
) (
    input  wire       clk,
    input  wire       rst,     // synchronous, active high
    input  wire       start,
    input  wire [7:0] data,
    output reg        tx,
    output wire       busy,
    output reg        done
);
    localparam CW = $clog2(CLKS_PER_BIT);
    localparam integer  LAST_I = CLKS_PER_BIT - 1;
    localparam [CW-1:0] LAST = LAST_I[CW-1:0];   // last cycle of a bit

    localparam [1:0] IDLE  = 2'd0,
                     START = 2'd1,
                     DATA  = 2'd2,
                     STOP  = 2'd3;

    reg [1:0]    state;
    reg [CW-1:0] clk_cnt;   // cycles spent in the current bit
    reg [2:0]    bit_idx;   // which data bit is on the line
    reg [7:0]    shreg;     // data still to send, LSB goes out first

    assign busy = (state != IDLE);
    wire bit_end = (clk_cnt == LAST);

    always @(posedge clk) begin
        if (rst) begin
            state   <= IDLE;
            tx      <= 1'b1;
            clk_cnt <= {CW{1'b0}};
            bit_idx <= 3'd0;
            shreg   <= 8'd0;
            done    <= 1'b0;
        end else begin
            done <= 1'b0;
            clk_cnt <= bit_end ? {CW{1'b0}} : clk_cnt + 1'b1;
            case (state)
                IDLE: begin
                    clk_cnt <= {CW{1'b0}};
                    bit_idx <= 3'd0;
                    if (start) begin
                        shreg <= data;
                        tx    <= 1'b0;          // start bit
                        state <= START;
                    end
                end
                START: if (bit_end) begin
                    shreg <= {1'b0, shreg[7:1]};
                    tx    <= shreg[0];          // old shreg: non-blocking
                    state <= DATA;
                end
                DATA: if (bit_end) begin
                    if (bit_idx == 3'd7) begin
                        tx    <= 1'b1;          // stop bit
                        state <= STOP;
                    end else begin
                        shreg   <= {1'b0, shreg[7:1]};
                        tx      <= shreg[0];
                        bit_idx <= bit_idx + 1'b1;
                    end
                end
                STOP: if (bit_end) begin
                    done  <= 1'b1;
                    state <= IDLE;
                end
                default: state <= IDLE;
            endcase
        end
    end

    always @(posedge clk) begin
        if (rst) bit_idx <= 3'd0;
    end
endmodule
