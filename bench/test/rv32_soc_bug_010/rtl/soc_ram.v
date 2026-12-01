// On-chip RAM for rv32_soc: WORDS x 32 bits, byte write enables.
// A request (valid) is acknowledged one cycle later with ready; read data comes with ready.
module soc_ram #(
    parameter WORDS = 512,
    parameter AW    = 9
) (
    input  wire          clk,
    input  wire          valid,
    input  wire [AW-1:0] addr,     // word address
    input  wire [3:0]    wstrb,    // 0 = read
    input  wire [31:0]   wdata,
    output reg  [31:0]   rdata,
    output reg           ready
);
    reg [31:0] mem [0:WORDS-1];

    always @(posedge clk) begin
        ready <= 1'b0;
        if (valid && !ready) begin
            ready <= 1'b1;
            rdata <= mem[addr];
            if (wstrb[0]) mem[addr][ 7: 0] <= wdata[ 7: 0];
            if (wstrb[1]) mem[addr][15: 8] <= wdata[ 7: 0];
            if (wstrb[2]) mem[addr][23:16] <= wdata[23:16];
            if (wstrb[3]) mem[addr][31:24] <= wdata[31:24];
        end
    end
endmodule
