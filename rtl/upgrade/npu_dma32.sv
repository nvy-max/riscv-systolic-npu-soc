// SPDX-License-Identifier: Apache-2.0
// One burst outstanding. The address is frozen throughout a burst, including
// the case in which every W beat is accepted before AW.
module npu_dma32 #(parameter integer ARRAY_SIZE=4) (
    input logic clk, rst, start, store, bank,
    input logic [10:0] x, y,
    output logic busy, done,
    output logic [7:0] error,
    output logic sp_bank, ab_we, ab_sel,
    output logic [3:0] ab_idx,
    output logic [31:0] ab_word,
    output logic [5:0] c_idx,
    input logic [31:0] c_word,
    output logic arvalid, awvalid, wvalid, rready, bready,
    output logic [31:0] araddr, awaddr, wdata,
    output logic [7:0] arlen, awlen,
    output logic [2:0] arsize, awsize,
    output logic [1:0] arburst, awburst,
    output logic [3:0] wstrb,
    output logic wlast,
    input logic arready, awready, wready, rvalid, bvalid,
    input logic [31:0] rdata,
    input logic [1:0] rresp, bresp,
    input logic rlast
);
    localparam logic [6:0] AB = 7'(ARRAY_SIZE*ARRAY_SIZE/4);
    localparam logic [6:0] CW = 7'(ARRAY_SIZE*ARRAY_SIZE);
    typedef enum logic [2:0] {IDLE, AR, RD, WR, RESP, FIN} phase_t;
    phase_t phase;
    logic [31:0] addr, b_addr;
    logic [6:0] left;
    logic [4:0] beat;
    logic [5:0] offset;
    logic aw_sent, w_sent;
    wire [10:0] page_left = 11'd1024 - {1'b0, addr[11:2]};
    wire [4:0] cap = (left>16) ? 5'd16 : left[4:0];
    wire [4:0] size = (page_left < {6'd0,cap}) ? page_left[4:0] : cap;
    wire [31:0] next_addr = addr + {25'd0,size,2'b00};
    wire last = beat == size - 5'd1;
    wire [5:0] index_word = offset + {1'b0,beat};
    assign busy = phase!=IDLE;
    assign done = phase==FIN;
    assign araddr = addr;
    assign awaddr = addr;
    assign arlen = {3'b0,size}-8'd1;
    assign awlen = arlen;
    assign arburst=2'b01;
    assign awburst=2'b01;
    assign arsize=3'd2;
    assign awsize=3'd2;
    assign arvalid=phase==AR;
    assign rready=phase==RD;
    assign awvalid=phase==WR && !aw_sent;
    assign wvalid=phase==WR && !w_sent;
    assign wdata=c_word;
    assign wstrb=4'hf;
    assign wlast=last;
    assign bready=phase==RESP;
    assign ab_we=rready && rvalid && rresp==0;
    assign ab_word=rdata;
    assign ab_idx=index_word[3:0];
    assign c_idx=index_word;

    always_ff @(posedge clk) begin
        if (!rst) begin
            phase<=IDLE;
            sp_bank<=0; ab_sel<=0; error<=0;
            addr<=0; b_addr<=0; left<=0; beat<=0; offset<=0;
            aw_sent<=0; w_sent<=0;
        end else case (phase)
            IDLE: if(start) begin
                sp_bank<=bank;
                ab_sel<=0;
                addr<=32'h10001000+{19'd0,(store ? y : x),2'b0};
                b_addr<=32'h10001000+{19'd0,y,2'b0};
                left<=store ? CW : AB;
                beat<=0; offset<=0; error<=0; aw_sent<=0; w_sent<=0;
                phase<=store ? WR : AR;
            end
            AR: if(arready) phase<=RD;
            RD: if(rvalid) begin
                if(rresp!=0) error<=8'd4;
                if(rlast!=last) begin
                    error<=8'd5;
                    phase<=FIN;
                end else if(last) begin
                    beat<=0;
                    if(error!=0 || rresp!=0) phase<=FIN;
                    else if(left>{2'b0,size}) begin
                        addr<=next_addr;
                        offset<=offset+{1'b0,size};
                        left<=left-{2'b0,size};
                        phase<=AR;
                    end else if(!ab_sel) begin
                        addr<=b_addr; offset<=0; ab_sel<=1; left<=AB;
                        phase<=AR;
                    end else phase<=FIN;
                end else beat<=beat+1'b1;
            end
            WR: begin
                if(awready) aw_sent<=1;
                if(wready && !w_sent) begin
                    if(last) w_sent<=1;
                    else beat<=beat+1'b1;
                end
                if((aw_sent || awready) && (w_sent || (wready && last))) phase<=RESP;
            end
            RESP: if(bvalid) begin
                if(bresp!=0) begin error<=8'd6; phase<=FIN; end
                else if(left>{2'd0,size}) begin
                    left<=left-{2'b0,size}; offset<=offset+{1'b0,size};
                    addr<=next_addr; beat<=0; aw_sent<=0; w_sent<=0;
                    phase<=WR;
                end else phase<=FIN;
            end
            default: phase<=IDLE;
        endcase
    end
endmodule
