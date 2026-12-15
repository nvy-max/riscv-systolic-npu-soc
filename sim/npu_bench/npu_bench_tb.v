`timescale 1ns/1ps

module npu_bench_tb;
    localparam [31:0] BENCH_PASS = 32'h4e505550;
    localparam [31:0] BENCH_FAIL = 32'h4e505546;

    reg clk = 1'b0;
    reg rst = 1'b0;
    wire [1:0] gpio;
    reg [8191:0] firmware;
    integer rom_words;
    integer npu_starts = 0;

    tinyriscv_soc_top dut (
        .clk(clk), .rst(rst), .over(), .succ(), .halted_ind(),
        .uart_debug_pin(1'b0), .uart_tx_pin(), .uart_rx_pin(1'b1), .gpio(gpio),
        .jtag_TCK(1'b0), .jtag_TMS(1'b0), .jtag_TDI(1'b0), .jtag_TDO(),
        .spi_miso(1'b0), .spi_mosi(), .spi_ss(), .spi_clk()
    );

    // Firmware's RAM mailbox at 0x1000_0000. The marker is written last.
    wire [31:0] marker = dut.u_ram._ram[0];
    wire [31:0] cases4 = dut.u_ram._ram[1];
    wire [31:0] software4 = dut.u_ram._ram[2];
    wire [31:0] hardware4 = dut.u_ram._ram[3];
    wire [31:0] cases8 = dut.u_ram._ram[4];
    wire [31:0] software8 = dut.u_ram._ram[5];
    wire [31:0] hardware8 = dut.u_ram._ram[6];
    wire [31:0] compared = dut.u_ram._ram[7];
    wire [31:0] failure_position = dut.u_ram._ram[8];

    always #5 clk = ~clk;

    always @(posedge clk) begin
        if (rst && dut.s7_we_o && dut.s7_addr_o == 32'h0 && dut.s7_data_o[0])
            npu_starts <= npu_starts + 1;
    end

    initial begin
        if (!$value$plusargs("firmware=%s", firmware) ||
            !$value$plusargs("rom_words=%d", rom_words) || rom_words < 1 || rom_words > 4096)
            $fatal(1, "Supply +firmware=<ROM memory file> +rom_words=<1..4096>");
        $readmemh(firmware, dut.u_rom._rom, 0, rom_words - 1);

        repeat (4) @(negedge clk);
        rst = 1'b1;
        while (marker !== BENCH_PASS && marker !== BENCH_FAIL)
            @(negedge clk);

        if (marker === BENCH_FAIL)
            $fatal(1, "NPU_BENCH_FAIL dimension=%0d case=%0d row=%0d col=%0d expected=%08h actual=%08h",
                failure_position[31:24], failure_position[23:16], failure_position[15:8],
                failure_position[7:0], dut.u_ram._ram[9], dut.u_ram._ram[10]);

        if ((^{cases4, software4, hardware4, cases8, software8, hardware8, compared}) === 1'bx ||
            cases4 < 2 || cases8 < 2 || software4 == 0 || hardware4 == 0 || software8 == 0 || hardware8 == 0 ||
            compared != 16 * cases4 + 64 * cases8 || npu_starts != cases4 + 8 * cases8)
            $fatal(1, "NPU_BENCH_FAIL incomplete cycle, element or tile count");

        $display("NPU_CYCLES dimension=4x4 cases=%0d software=%0d hardware=%0d speedup=%0.3fx",
            cases4, software4, hardware4, (1.0 * software4) / hardware4);
        $display("NPU_CYCLES dimension=8x8 cases=%0d software=%0d hardware=%0d speedup=%0.3fx",
            cases8, software8, hardware8, (1.0 * software8) / hardware8);
        $display("NPU_BENCH_PASS compared=%0d npu_starts=%0d", compared, npu_starts);
        $finish;
    end

    initial begin
        repeat (2_000_000) @(negedge clk);
        $fatal(1, "NPU_BENCH_FAIL simulation timeout, starts=%0d marker=%08h", npu_starts, marker);
    end
endmodule
