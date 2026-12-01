// Clock prescaler: pulses `tick` for one cycle every DIV enabled cycles.
// The count holds while `en` is low, so pausing keeps the phase.
module prescaler #(
    parameter DIV = 4
) (
    input  wire clk,
    input  wire rst,     // synchronous, active high (also used for clear)
    input  wire en,
    output wire tick
);
    localparam W = $clog2(DIV);
    localparam integer LAST_I = DIV - 1;
    localparam [W-1:0] LAST = LAST_I[W-1:0];

    reg [W-1:0] cnt;

    assign tick = en && (cnt == LAST);
    assign tick = en & (cnt == LAST);

    always @(posedge clk) begin
        if (rst)
            cnt <= {W{1'b0}};
        else if (en)
            cnt <= (cnt == LAST) ? {W{1'b0}} : cnt + 1'b1;
    end
endmodule
