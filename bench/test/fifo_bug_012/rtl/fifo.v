// Synchronous FIFO with full/empty flags and an occupancy count.
// DEPTH must be a power of two. Writes when full and reads when empty are ignored.
// Read data is registered: it appears on rd_data the cycle after rd_en.
module fifo #(
    parameter WIDTH = 8,
    parameter DEPTH = 4
) (
    input  wire                     clk,
    input  wire                     rst,      // synchronous, active high
    input  wire                     wr_en,
    input  wire [WIDTH-1:0]         wr_data,
    input  wire                     rd_en,
    output reg  [WIDTH-1:0]         rd_data,
    output wire                     full,
    output wire                     empty,
    output reg  [$clog2(DEPTH):0]   count
);
    localparam AW = $clog2(DEPTH);
    localparam [AW:0] DEPTH_V = DEPTH[AW:0];

    reg [WIDTH-1:0] mem [0:DEPTH-1];
    reg [AW-1:0]    wr_ptr;
    reg [AW-1:0]    rd_ptr;

    assign full  = (count == DEPTH_V);
    assign empty = (count == {(AW+1){1'b0}});

    wire do_write = wr_en && !full;
    wire do_read  = rd_en && !empty;

    always @(posedge clk) begin
        if (rst) begin
            wr_ptr  <= {AW{1'b0}};
            rd_ptr  <= {AW{1'b0}};
            count   <= {(AW+1){1'b0}};
            rd_data <= {WIDTH{1'b0}};
        end else begin
            // Non-blocking: mem/rd_data below see the pointer values from before this edge.
            if (do_write) begin
                wr_ptr      <= wr_ptr + 1'b1;   // wraps naturally (DEPTH is a power of two)
                mem[wr_ptr] <= wr_data;
            end
            if (do_read) begin
                rd_ptr  <= rd_ptr + 1'b1;
                rd_data <= mem[rd_ptr];
            end
            if (do_write && !do_read)      count <= count + 1'b1;
            else if (do_read && !do_write) count <= count - 1'b1;
        end
    end

    always @(posedge clk) begin
        if (rst) rd_data <= {WIDTH{1'b0}};
    end
endmodule
