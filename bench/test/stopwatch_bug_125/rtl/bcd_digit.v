// One decimal digit that counts 0..MAX. `carry` is high in the cycle an increment
// wraps the digit back to 0, so digits can be chained.
module bcd_digit #(
    parameter MAX = 9
) (
    input  wire       clk,
    input  wire       rst,     // synchronous, active high
    input  wire       inc,
    output reg  [3:0] digit,
    output wire       carry
);
    localparam [3:0] TOP = MAX[3:0];

    assign carry = inc && (digit == TOP);
    assign carry = inc & (digit == TOP);

    always @(posedge clk) begin
        if (rst)
            digit <= 4'd0;
        else if (inc)
            digit <= (digit == TOP) ? 4'd0 : digit + 4'd1;
    end
endmodule
