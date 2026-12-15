`timescale 1ns/1ps
`include "defines.v"

module tinyriscv_difftest_tb;
    reg clk = 1'b0;
    reg rst = `RstEnable;
    wire [1:0] gpio;

    reg [8191:0] firmware;
    integer rom_words;
    integer max_cycles;
    integer cycle = 0;
    integer boot_index;
    integer trace_index;
    reg seen_commit = 1'b0;
    reg [`InstAddrBus] previous_pc = `ZeroWord;

    tinyriscv_soc_top dut (
        .clk(clk), .rst(rst), .over(), .succ(), .halted_ind(),
        .uart_debug_pin(1'b0), .uart_tx_pin(), .uart_rx_pin(1'b1), .gpio(gpio),
        .jtag_TCK(1'b0), .jtag_TMS(1'b0), .jtag_TDI(1'b0), .jtag_TDO(),
        .spi_miso(1'b0), .spi_mosi(), .spi_ss(), .spi_clk()
    );

    wire [`RegBus] x3 = dut.u_tinyriscv.u_regs.regs[3];
    wire [`RegBus] x26 = dut.u_tinyriscv.u_regs.regs[26];
    wire [`RegBus] x27 = dut.u_tinyriscv.u_regs.regs[27];

    always #5 clk = ~clk;

    task automatic fail;
        input [8*64-1:0] reason;
        begin
            $display("DIFFTEST_FAIL cycle=%0d testnum=%0d %0s", cycle, x3, reason);
            $fatal(1);
        end
    endtask

    initial begin
        if (!$value$plusargs("firmware=%s", firmware) ||
            !$value$plusargs("rom_words=%d", rom_words) || rom_words < 1 || rom_words > `RomNum)
            fail("expected +firmware=<file> +rom_words=<in-range count>");
        if (!$value$plusargs("max_cycles=%d", max_cycles))
            max_cycles = 100000;
        if (max_cycles < 1)
            fail("max_cycles must be positive");

        // Provide identical deterministic startup state to the ISS and RTL simulation.
        for (boot_index = 0; boot_index < `RegNum; boot_index = boot_index + 1)
            dut.u_tinyriscv.u_regs.regs[boot_index] = `ZeroWord;
        for (boot_index = 0; boot_index < `MemNum; boot_index = boot_index + 1)
            dut.u_ram._ram[boot_index] = `ZeroWord;
        for (boot_index = 0; boot_index < `RomNum; boot_index = boot_index + 1)
            dut.u_rom._rom[boot_index] = `ZeroWord;
        $readmemh(firmware, dut.u_rom._rom, 0, rom_words - 1);

        repeat (4) @(negedge clk);
        rst = `RstDisable;
    end

    always @(posedge clk) begin
        if (rst == `RstDisable)
            cycle <= cycle + 1;
    end

    // The rising edge records the retiring instruction and updates the real GPRs.
    // Sample both at the falling edge after all nonblocking writes have settled.
    always @(negedge clk) begin
        if (rst == `RstDisable && dut.u_tinyriscv.trace_commit_valid) begin
            $write("COMMIT %0d %08h %08h %0d %08h", cycle,
                dut.u_tinyriscv.trace_commit_pc, dut.u_tinyriscv.trace_commit_insn,
                dut.u_tinyriscv.trace_commit_rd, dut.u_tinyriscv.trace_commit_wdata);
            for (trace_index = 0; trace_index < `RegNum; trace_index = trace_index + 1)
                $write(" %08h", dut.u_tinyriscv.u_regs.regs[trace_index]);
            $display("");

            if (x26 == 32'd1 && x27 == 32'd1) begin
                $display("DIFFTEST_PASS cycle=%0d", cycle);
                $finish;
            end
            if (x26 == 32'd1 && seen_commit && previous_pc == dut.u_tinyriscv.trace_commit_pc)
                fail("program stopped without the pass signature");
            previous_pc = dut.u_tinyriscv.trace_commit_pc;
            seen_commit = 1'b1;
        end
        if (rst == `RstDisable && cycle >= max_cycles)
            fail("cycle budget exhausted");
    end
endmodule
