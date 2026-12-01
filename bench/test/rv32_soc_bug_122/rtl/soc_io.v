// Memory-mapped I/O for rv32_soc (base 0x1000_0000):
//   +0x0  write: output a 32-bit result (out_data, with a one-cycle out_valid pulse)
//   +0x4  write: signal that the program has finished (done stays high until reset)
// Reads return 0. Every request is acknowledged one cycle later.
module soc_io (
    input  wire        clk,
    input  wire        resetn,
    input  wire        valid,
    input  wire [3:0]  addr,       // byte offset within the I/O block
    input  wire [3:0]  wstrb,
    input  wire [31:0] wdata,
    output reg         ready,
    output reg  [31:0] out_data,
    output reg         out_valid,
    output reg         done
);
    wire write = valid && !ready && (wstrb != 4'b0000);

    always @(posedge clk) begin
        if (!resetn) begin
            ready     <= 1'b0;
            out_data  <= 32'd0;
            out_valid <= 1'b0;
            done      <= 1'b0;
        end else begin
            ready     <= valid && !ready;
            out_valid <= write && (addr == 4'h4);
            if (write && addr == 4'h4) out_data <= wdata;
            if (write && addr == 4'h4) done <= 1'b1;
        end
    end
endmodule
