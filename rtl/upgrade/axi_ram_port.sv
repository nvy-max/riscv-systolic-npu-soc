// SPDX-License-Identifier: Apache-2.0
// Single-transaction endpoint for the dedicated DMA link. delay_i inserts
// idle cycles per data beat. Keep the setting constant during each test.
module axi_ram_port (
    input logic clk, rst,
    input logic [3:0] delay_i,
    output logic mem_en, mem_we,
    output logic [11:0] mem_idx,
    output logic [31:0] mem_wdata,
    input logic [31:0] mem_rdata,
    input logic arvalid, awvalid, wvalid, rready, bready,
    input logic [31:0] araddr, awaddr, wdata,
    input logic [7:0] arlen, awlen,
    input logic [2:0] arsize, awsize,
    input logic [1:0] arburst, awburst,
    input logic [3:0] wstrb,
    input logic wlast,
    output logic arready, awready, wready, rvalid, bvalid,
    output logic [31:0] rdata,
    output logic [1:0] rresp, bresp,
    output logic rlast
);
    typedef enum logic [1:0] {IDLE,READ,WRITE,ACK} state_t;
    state_t state;
    logic [11:0] index_q;
    logic [7:0] remain;
    logic [3:0] pause_q;
    logic invalid, final_r;

    function automatic logic illegal(input logic [31:0] a,input logic [7:0] len,
                                     input logic [2:0] sz,input logic [1:0] burst);
        illegal = a<32'h10001000 || a>=32'h10003000 || a[1:0]!=0 ||
                  len>15 || sz!=2 || burst!=1 ||
                  ({1'b0,a[11:2]}+{3'b0,len})>=11'd1024;
    endfunction
    assign arready=state==IDLE;
    // The dedicated master cannot issue AR and AW concurrently.
    assign awready=state==IDLE;
    assign wready=state==WRITE && pause_q==0;
    assign bvalid=state==ACK;
    assign bresp=invalid ? 2'b10 : 2'b00;
    assign rresp=bresp;
    assign rlast=final_r;
    assign mem_idx=index_q;
    assign mem_wdata=wdata;
    assign mem_we=wready && wvalid && wstrb==15;
    wire fetch=state==READ && (!rvalid || rready) && !final_r && pause_q==0;
    assign mem_en=!invalid && (fetch || mem_we);
    always_ff @(posedge clk) begin
        if(!rst) begin
            state<=IDLE; pause_q<=0; remain<=0; invalid<=0;
            index_q<=0; final_r<=0; rvalid<=0; rdata<=0;
        end else begin
            if(pause_q!=0) pause_q<=pause_q-1'b1;
            case(state)
                IDLE: if(arvalid) begin
                    state<=READ;
                    index_q<=araddr[13:2]; remain<=arlen; pause_q<=delay_i;
                    invalid<=illegal(araddr,arlen,arsize,arburst);
                end else if(awvalid) begin
                    state<=WRITE;
                    index_q<=awaddr[13:2]; remain<=awlen; pause_q<=delay_i;
                    invalid<=illegal(awaddr,awlen,awsize,awburst);
                end
                READ: begin
                    if(rvalid && rready) begin
                        rvalid<=0;
                        if(final_r) begin final_r<=0; state<=IDLE; end
                    end
                    if(fetch) begin
                        rdata<=mem_rdata; rvalid<=1; final_r<=remain==0;
                        remain<=remain-1'b1; index_q<=index_q+1'b1; pause_q<=delay_i;
                    end
                end
                WRITE: if(wready && wvalid) begin
                    if(wlast!=(remain==0) || wstrb!=15) invalid<=1;
                    if(remain==0) state<=ACK;
                    else begin
                        remain<=remain-1'b1; index_q<=index_q+1'b1; pause_q<=delay_i;
                    end
                end
                ACK: if(bready) state<=IDLE;
            endcase
        end
    end
endmodule
