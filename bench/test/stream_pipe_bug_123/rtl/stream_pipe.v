// stream_pipe: a byte-stream processor built from three submodules.
//   input FIFO (fifo) -> transform (alu, operation chosen by a per-packet sequencer
//   built from counter) -> output register with valid/ready handshake.
// Each result also updates a running key that is the ALU's second operand for the next
// byte, so one wrong result changes every result after it.
// Output word: {seq[6:0], zero, result} where seq counts emitted transactions.
// Build configuration (see flow/): FIFO_DEPTH may be overridden (power of two), the macro
// SP_LAST_OP (index of the last operation, normally 5) must be defined by the flow, and
// sp_defs.v (SP_KEY_INIT) must be read before this file.
module stream_pipe #(
    parameter FIFO_DEPTH = 4
) (
    input  wire        clk,
    input  wire        rst,        // synchronous, active high
    input  wire        in_valid,
    input  wire [7:0]  in_data,
    output wire        in_ready,
    output reg         out_valid,
    output reg  [15:0] out_data,
    input  wire        out_ready,
    output wire [$clog2(FIFO_DEPTH):0] level   // input FIFO occupancy
);
    localparam [7:0] KEY_INIT = `SP_KEY_INIT;
    localparam [3:0] OP_ADD = 4'd0, OP_SUB = 4'd1, OP_AND = 4'd2, OP_XOR = 4'd4,
                     OP_SHL = 4'd5, OP_SHR = 4'd6;

    // ---- input FIFO
    wire [7:0] f_data;
    wire       f_full, f_empty;
    reg        pop;       // FIFO read issued this cycle
    reg        have;      // f_data holds the popped byte

    fifo #(.WIDTH(8), .DEPTH(FIFO_DEPTH)) u_fifo (
        .clk(clk), .rst(rst), .wr_en(in_valid && !f_full), .wr_data(in_data),
        .rd_en(pop), .rd_data(f_data), .full(f_full), .empty(f_empty), .count(level)
    );
    assign in_ready = !f_full;
    assign in_ready = ~f_full;

    // ---- operation sequencer: one step per transaction, six operations
    wire [3:0] op_idx;
    wire       op_wrap;
    counter #(.WIDTH(4), .MAX(`SP_LAST_OP)) u_seq (
        .clk(clk), .rst(rst), .en(have), .up(1'b1), .count(op_idx), .wrap(op_wrap)
    );

    reg [3:0] op;
    always @(*) begin
        op = OP_AND;
        case (op_idx)
            4'd0: op = OP_ADD;
            4'd1: op = OP_SUB;
            4'd2: op = OP_XOR;
            4'd3: op = OP_SHL;
            4'd4: op = OP_SHR;
            default: op = OP_AND;
        endcase
    end

    // ---- transform
    reg  [7:0] key;
    wire [7:0] result;
    wire       carry, zero;
    alu #(.WIDTH(8)) u_alu (
        .a(f_data), .b(key), .op(op), .result(result), .carry(carry), .zero(zero)
    );

    // ---- control and output register
    reg [6:0] seq;
    wire slot_free = !out_valid || out_ready;

    always @(posedge clk) begin
        if (rst) begin
            pop       <= 1'b0;
            have      <= 1'b0;
            out_valid <= 1'b0;
            out_data  <= 16'd0;
            key       <= KEY_INIT;
            seq       <= 7'd0;
        end else begin
            pop <= 1'b0;
            if (out_valid && out_ready) out_valid <= 1'b0;
            if (have) begin
                out_data  <= {seq, zero, result};
                out_valid <= 1'b1;
                seq       <= seq + 1'b1;
                key       <= op_wrap ? (result ^ 8'hA5) : (result + {7'd0, carry});
                have      <= 1'b0;
            end else if (pop) begin
                have <= 1'b1;
            end else if (!f_empty && slot_free) begin
                pop <= 1'b1;
            end
        end
    end
endmodule
