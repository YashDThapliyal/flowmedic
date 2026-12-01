// Seconds stopwatch (00..59) built from a prescaler and two chained BCD digits.
// One second = DIV clock cycles. `run` starts/pauses; `clear` resets the time.
// `minute` pulses when 59 rolls over to 00.
module stopwatch #(
    parameter DIV = 4
) (
    input  wire       clk,
    input  wire       rst,
    input  wire       run,
    input  wire       clear,
    output wire [3:0] ones,
    output wire [3:0] tens,
    output wire       minute
);
    wire restart = rst || clear;
    wire tick;
    wire ones_carry;

    prescaler #(.DIV(DIV)) u_prescaler (
        .clk(clk), .rst(restart), .en(run), .tick(tick)
    );

    bcd_digit #(.MAX(5)) u_ones (
        .clk(clk), .rst(restart), .inc(tick), .digit(ones), .carry(ones_carry)
    );

    bcd_digit #(.MAX(9)) u_tens (
        .clk(clk), .rst(restart), .inc(ones_carry), .digit(tens), .carry(minute)
    );
endmodule
