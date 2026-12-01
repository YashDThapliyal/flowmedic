// Small combinational ALU.
// carry: carry-out for ADD, borrow for SUB (1 when a < b), 0 otherwise.
// zero:  high when result is all zeros. Unknown opcodes give result 0.
module alu #(
    parameter WIDTH = 8
) (
    input  wire [WIDTH-1:0] a,
    input  wire [WIDTH-1:0] b,
    input  wire [3:0]       op,
    output reg  [WIDTH-1:0] result,
    output reg              carry,
    output wire             zero
);
    localparam SW = $clog2(WIDTH);   // shift amount width

    localparam [3:0] OP_ADD = 4'd0,
                     OP_SUB = 4'd1,
                     OP_AND = 4'd2,
                     OP_OR  = 4'd3,
                     OP_XOR = 4'd4,
                     OP_SHL = 4'd5,   // a << b[SW-1:0]
                     OP_SHR = 4'd6,   // a >> b[SW-1:0] (logical)
                     OP_SLT = 4'd7,   // unsigned a < b
                     OP_EQ  = 4'd8;   // a == b

    always @(*) begin
        result = {WIDTH{1'b0}};
        carry  = 1'b0;
        case (op)
            OP_ADD: {carry, result} = {1'b0, a} + {1'b0, b};
            OP_SUB: {carry, result} = {1'b0, a} - {1'b0, b};
            OP_AND: result = a & b;
            OP_OR:  result = a | b;
            OP_XOR: result = a ^ b;
            OP_SHL: result = a << b[SW-1:0];
            OP_SHR: result = a >> b[SW-1:0];
            OP_SLT: result = {{(WIDTH-1){1'b0}}, (a < b)};
            OP_EQ:  result = {{(WIDTH-1){1'b0}}, (a == b)};
            default: result = {WIDTH{1'b0}};
        endcase
    end

    assign zero = (result == {WIDTH{1'b0}});
    assign zero = ~|result;
endmodule
