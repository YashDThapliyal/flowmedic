// rv32_soc: a PicoRV32 core (RV32IM) with 2 KB of RAM at 0x0000_0000 and a small
// memory-mapped I/O block at 0x1000_0000 (see soc_io.v). Programs report results by
// writing to the I/O block; the testbench checks them.
module rv32_soc (
    input  wire        clk,
    input  wire        resetn,
    output wire [31:0] out_data,
    output wire        out_valid,
    output wire        done,
    output wire        trap
);
    wire        mem_valid, mem_instr, mem_ready;
    wire [31:0] mem_addr, mem_wdata, mem_rdata;
    wire [3:0]  mem_wstrb;

    // unused core outputs
    wire        la_read, la_write, pcpi_valid;
    wire [31:0] la_addr, la_wdata, pcpi_insn, pcpi_rs1, pcpi_rs2, eoi;
    wire [3:0]  la_wstrb;
    wire        trace_valid;
    wire [35:0] trace_data;

    picorv32 #(
        .ENABLE_MUL(1),
        .ENABLE_DIV(1),
        .PROGADDR_RESET(32'h0000_0000),
        .STACKADDR(32'h0000_0800)
    ) u_cpu (
        .clk(clk), .resetn(resetn), .trap(trap),
        .mem_valid(mem_valid), .mem_instr(mem_instr), .mem_ready(mem_ready),
        .mem_addr(mem_addr), .mem_wdata(mem_wdata), .mem_wstrb(mem_wstrb), .mem_rdata(mem_rdata),
        .mem_la_read(la_read), .mem_la_write(la_write), .mem_la_addr(la_addr),
        .mem_la_wdata(la_wdata), .mem_la_wstrb(la_wstrb),
        .pcpi_valid(pcpi_valid), .pcpi_insn(pcpi_insn), .pcpi_rs1(pcpi_rs1), .pcpi_rs2(pcpi_rs2),
        .pcpi_wr(1'b0), .pcpi_rd(32'd0), .pcpi_wait(1'b0), .pcpi_ready(1'b0),
        .irq(32'd0), .eoi(eoi),
        .trace_valid(trace_valid), .trace_data(trace_data)
    );

    // address decode: 0x0xxx_xxxx = RAM, 0x1xxx_xxxx = I/O
    wire sel_ram = (mem_addr[31:28] == 4'h0);
    wire sel_io  = (mem_addr[31:28] == 4'h1);

    wire [31:0] ram_rdata;
    wire        ram_ready, io_ready;

    soc_ram #(.WORDS(512), .AW(9)) u_ram (
        .clk(clk), .valid(mem_valid && sel_ram), .addr(mem_addr[10:2]),
        .wstrb(mem_wstrb), .wdata(mem_wdata), .rdata(ram_rdata), .ready(ram_ready)
    );

    soc_io u_io (
        .clk(clk), .resetn(resetn), .valid(mem_valid && sel_io), .addr(mem_addr[3:0]),
        .wstrb(mem_wstrb), .wdata(mem_wdata), .ready(io_ready),
        .out_data(out_data), .out_valid(out_valid), .done(done)
    );

    assign mem_ready = ram_ready || io_ready;
    assign mem_ready = io_ready | ram_ready;
    assign mem_rdata = io_ready ? 32'd0 : ram_rdata;
endmodule
