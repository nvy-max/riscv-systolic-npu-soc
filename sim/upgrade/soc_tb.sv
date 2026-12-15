module soc_tb #(parameter integer ARRAY_SIZE=4);
    bit clk, rst;
    logic [3:0] delay_i;
    wire [1:0] gpio;
    wire compute_active, dma_active;
    wire unused_over, unused_succ, unused_halted, unused_tx, unused_tdo;
    wire unused_mosi, unused_ss, unused_spi;
    tinyriscv_npu_dma_top #(.ARRAY_SIZE(ARRAY_SIZE)) dut(
        .clk, .rst, .delay_i, .compute_active, .dma_active,
        .over(unused_over), .succ(unused_succ), .halted_ind(unused_halted),
        .uart_debug_pin(1'b0), .uart_tx_pin(unused_tx), .uart_rx_pin(1'b1), .gpio,
        .jtag_TCK(1'b0), .jtag_TMS(1'b0), .jtag_TDI(1'b0), .jtag_TDO(unused_tdo),
        .spi_miso(1'b0), .spi_mosi(unused_mosi), .spi_ss(unused_ss), .spi_clk(unused_spi)
    );
    always #5 clk<=~clk;
    string firmware;
    integer rom_words;
    integer mac=0, busy=0, both=0, beats=0, sleeps=0, seq=0, interrupts=0;
    integer preload=0;
    `define M dut.u_ram._ram
    always @(posedge clk) if(rst) begin
        if(compute_active) mac<=mac+1;
        if(dma_active) busy<=busy+1;
        if(compute_active && dma_active) both<=both+1;
        if(compute_active && dut.rvalid && dut.rready) preload<=preload+1;
        if((dut.rvalid && dut.rready)||(dut.wvalid && dut.wready)) beats<=beats+1;
        if(dut.sleeping) sleeps<=sleeps+1;
        if(dut.s7_we_o && dut.s7_addr_o==32'h110) interrupts<=interrupts+1;
        if(dut.mem_en && dut.m0_req_i && (dut.mem_we || dut.m0_we_i)
           && dut.m0_addr_i[31:14]==18'h4000 && dut.m0_addr_i[13:2]==dut.mem_idx)
            $fatal(1,"RAM ownership");
        if(`M[1]!=seq) begin
            if(`M[1]!=seq+1 || interrupts!=`M[6] || sleeps==0 ||
               mac!=((`M[2]+ARRAY_SIZE-1)/ARRAY_SIZE)**3*(3*ARRAY_SIZE-2) ||
               beats!=((`M[2]+ARRAY_SIZE-1)/ARRAY_SIZE)**3*(3*ARRAY_SIZE*ARRAY_SIZE/2))
                $fatal(1,"counts seq=%d IRQ=%d sleep=%d mac=%d beats=%d",seq,interrupts,sleeps,mac,beats);
            $display("SOC_ROW %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %08x",
                ARRAY_SIZE,`M[2],delay_i,`M[3],`M[7],`M[4],`M[5],mac,busy,both,beats,interrupts,sleeps,preload,`M[8]);
            // Pool + 0x800. Dump only the completed result, outside the timing window.
            $write("SOC_OUT");
            for(integer u=0;u<((`M[2]<ARRAY_SIZE)?ARRAY_SIZE*ARRAY_SIZE:`M[2]*`M[2]);u++)
                $write(" %08x",`M[1536+u]);
            $display("");
            seq<=seq+1; mac<=0; busy<=0; both<=0; beats<=0; sleeps<=0; interrupts<=0; preload<=0;
        end
    end
    initial begin
        if(!$value$plusargs("firmware=%s",firmware) ||
            !$value$plusargs("rom_words=%d",rom_words) ||
            !$value$plusargs("delay=%d",delay_i) || rom_words>4096) $fatal(1,"args");
        $readmemh(firmware,dut.u_rom._rom,0,rom_words-1);
        repeat(4) @(negedge clk);
        rst=1;
        repeat(12000000) begin
            @(negedge clk);
            if(`M[0]==32'h4e505546)
                $fatal(1,"firmware fail %d irq=%d pending=%x cause=%x token=%x fault=%x",`M[12],`M[9],`M[10],`M[11],dut.u_npu.token,dut.u_npu.fault);
            if(`M[0]==32'h4e505550) begin
                if (unused_over || unused_succ) $fatal(1,"bad completion pins");
                $display("SOC_PASS N=%0d delay=%0d rows=%0d",ARRAY_SIZE,delay_i,seq);
                $finish;
            end
        end
        $fatal(1,"timeout pc=%x fault=%x irq=%d pending=%x sleep=%d",dut.m1_addr_i,dut.u_npu.fault,`M[9],dut.u_npu.pending,sleeps);
    end
endmodule
