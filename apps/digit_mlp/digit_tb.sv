// SPDX-License-Identifier: Apache-2.0
// Observe a real ROM boot and RAM writes. No test data injected into the CPU or DMA.
module digit_tb;
    `include "layout.svh"
    bit clk, rst;
    wire [1:0] gpio;
    wire compute_active, dma_active;
    wire unused_over, unused_succ, unused_halted, unused_tx, unused_tdo;
    wire unused_mosi, unused_ss, unused_spi;
    tinyriscv_npu_dma_top #(.ARRAY_SIZE(8)) dut (
        .clk, .rst, .delay_i(4'd0), .compute_active, .dma_active,
        .over(unused_over), .succ(unused_succ), .halted_ind(unused_halted),
        .uart_debug_pin(1'b0), .uart_tx_pin(unused_tx), .uart_rx_pin(1'b1), .gpio,
        .jtag_TCK(1'b0), .jtag_TMS(1'b0), .jtag_TDI(1'b0), .jtag_TDO(unused_tdo),
        .spi_miso(1'b0), .spi_mosi(unused_mosi), .spi_ss(unused_ss), .spi_clk(unused_spi)
    );
    always #5 clk<=~clk;
    string firmware;
    integer rom_words, engine;
    integer mac=0, dma=0, overlap=0, beats=0, sleeps=0, irqs=0, seq=0, prefetch=0;
    `define M dut.u_ram._ram

    always @(posedge clk) if (rst) begin
        if(compute_active) mac<=mac+1;
        if(dma_active) dma<=dma+1;
        if(compute_active && dma_active) overlap<=overlap+1;
        if(compute_active && dut.rvalid && dut.rready) prefetch<=prefetch+1;
        if((dut.rvalid && dut.rready)||(dut.wvalid && dut.wready)) beats<=beats+1;
        if(dut.sleeping) sleeps<=sleeps+1;
        if(dut.s7_we_o && dut.s7_addr_o==32'h110) irqs<=irqs+1;
        if(dut.mem_en && dut.m0_req_i && (dut.mem_we || dut.m0_we_i)
           && dut.m0_addr_i[31:14]==18'h4000 && dut.m0_addr_i[13:2]==dut.mem_idx)
            $fatal(1,"RAM ownership");
        if(`M[1]!=seq) begin
            if(`M[1]!=seq+1 || engine!=`M[13] || irqs!=`M[15] ||
               irqs!=engine*20 || mac!=engine*880 || beats!=engine*3840 ||
               (engine==1 && (sleeps==0 || prefetch==0)) ||
               (engine==0 && (dma!=0 || sleeps!=0)))
                $fatal(1,"seq=%0d irqs=%0d mac=%0d beats=%0d sleep=%0d prefetch=%0d",
                       seq,irqs,mac,beats,sleeps,prefetch);
            $display("BATCH %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",
                     engine,`M[2],`M[3],`M[14],`M[4],`M[5],`M[6],`M[7],`M[8],
                     mac,dma,overlap,beats,sleeps,irqs,prefetch);
            for(integer r=0; r<`M[2]; r++) begin
                $write("OUTPUT %0d %0d %0d",`M[3]+r,`M[16+r],`M[24+r]);
                for(integer j=0; j<32; j++)
                    $write(" %08x",`M[BASE_Z1+64*(j/8)+8*r+j%8]);
                for(integer w=0; w<8; w++)
                    $write(" %08x",`M[BASE_H+16*(w/2)+2*r+w%2]);
                for(integer j=0; j<16; j++)
                    $write(" %08x",`M[BASE_Z2+64*(j/8)+8*r+j%8]);
                for(integer w=0; w<4; w++)
                    $write(" %08x",`M[BASE_Q+16*(w/2)+2*r+w%2]);
                $display("");
            end
            seq<=seq+1;
            mac<=0; dma<=0; overlap<=0; beats<=0; sleeps<=0; irqs<=0; prefetch<=0;
        end
    end

    initial begin
        if(!$value$plusargs("firmware=%s",firmware) ||
           !$value$plusargs("rom_words=%d",rom_words) ||
           !$value$plusargs("engine=%d",engine) || rom_words>4096) $fatal(1,"arguments");
        $readmemh(firmware,dut.u_rom._rom,0,rom_words-1);
        repeat(4) @(negedge clk);
        rst=1;
        repeat(16000000) begin
            @(negedge clk);
            if(`M[0]==32'h4e505546) $fatal(1,"firmware failed reason=%0d fault=%x",`M[12],dut.u_npu.fault);
            if(`M[0]==32'h4e505550) begin
                if(seq!=PAGE_IMAGES+PAGE_IMAGES/8 || unused_over || unused_succ) $fatal(1,"incomplete");
                $display("DIGIT_SOC_PASS engine=%0d batches=%0d",engine,seq);
                $finish;
            end
        end
        $fatal(1,"timeout seq=%0d pc=%x fault=%x",seq,dut.m1_addr_i,dut.u_npu.fault);
    end
endmodule
