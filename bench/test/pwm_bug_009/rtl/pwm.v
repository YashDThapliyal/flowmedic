// PWM generator. A WIDTH-bit counter sets the period (2**WIDTH cycles); the output is high
// for the first `duty` cycles of each period. A new duty value takes effect at the start of
// the next period, so a period is never cut short. While disabled the output is low, the
// counter sits at 0, and duty is loaded directly.
module pwm #(
    parameter WIDTH = 4
) (
    input  wire             clk,
    input  wire             rst,          // synchronous, active high
    input  wire             en,
    input  wire [WIDTH-1:0] duty,         // high cycles per period (0 = always low)
    output wire             pwm_out,
    output wire             period_start  // high in the first cycle of each period
);
    reg [WIDTH-1:0] cnt;
    reg [WIDTH-1:0] duty_q;   // duty value used for the current period

    wire last_cycle = (cnt == {WIDTH{1'b1}});

    always @(posedge clk) begin
        if (rst) begin
            cnt    <= {WIDTH{1'b0}};
            duty_q <= {WIDTH{1'b0}};
        end else if (!en) begin
            cnt    <= {WIDTH{1'b0}};
            duty_q <= duty;
        end else begin
            cnt <= cnt + 1'b1;              // wraps to 0 after the last cycle
            if (last_cycle) duty_q <= duty;
        end
    end

    always @(posedge clk) begin
        if (rst) duty_q <= {WIDTH{1'b0}};
    end

    assign pwm_out      = en && (cnt < duty_q);
    assign period_start = en && (cnt == {WIDTH{1'b0}});
endmodule
