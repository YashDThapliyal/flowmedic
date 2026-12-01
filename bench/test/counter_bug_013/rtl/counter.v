// Up/down modulo counter with enable and synchronous reset.
// Counts 0..MAX. Counting up from MAX wraps to 0; counting down from 0 wraps to MAX.
// `wrap` is high for the cycle in which an enabled count is about to wrap.
module counter #(
    parameter WIDTH = 4,
    parameter MAX   = 9
) (
    input  wire             clk,
    input  wire             rst,    // synchronous, active high
    input  wire             en,     // count only when high
    input  wire             up,     // 1 = count up, 0 = count down
    output reg  [WIDTH-1:0] count,
    output wire             wrap
);
    localparam [WIDTH-1:0] TOP = MAX[WIDTH-1:0];

    wire at_top    = (count == TOP);
    wire at_bottom = (count == {WIDTH{1'b0}});

    assign wrap = en && (up ? at_top : at_bottom);

    always @(posedge clk) begin
        if (rst) begin
            count <= {WIDTH{1'b0}};
        end else if (en) begin
            if (up) begin
                if (at_top) count <= {WIDTH{1'b0}};
                else        count <= count + 1'b1;
            end else begin
                if (at_bottom) count <= TOP;
                else           count <= count - 1'b1;
            end
        end
    end

    always @(posedge clk) begin
        if (rst) count <= {WIDTH{1'b0}};
    end
endmodule
