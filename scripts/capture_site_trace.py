"""Optional trace refresh. After make all, run with WSL Python from any directory.
The extra simulation top observes the existing bench. It never drives the DUT.
"""
import csv
import io
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SIM = ROOT / "sim/upgrade"
OUT = ROOT / "build/site-probe"
FW = SIM / "build/soc4/fw.mem"
FIELDS = ("dim push pop count bankA bankB owner active sleep irq ack dma sp "
          "ar r aw w b matrix beat data a bmat before").split()
PROBE = r"""
module site_probe;
    soc_tb #(.ARRAY_SIZE(4)) tb();
    `define N tb.dut.u_npu
    `define D tb.dut
    always @(posedge tb.clk) if (tb.rst) begin
        if (tb.seq==1 || tb.seq==33) begin
            $display("EDGE %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %08x %032x %032x %0128x",
                tb.seq==1 ? 4 : 8,
                `N.accept ? (1+`N.data_i[31:29]) : 0,
                `N.pop ? (1+`N.head[31:29]) : 0, `N.count,
                `N.state[0], `N.state[1], `N.exec_bank, `D.compute_active,
                `D.sleeping, `D.irq_o, `N.ack[0], `D.dma_active, `N.sp_bank,
                {`D.arvalid,`D.arready}, {`D.rvalid,`D.rready},
                {`D.awvalid,`D.awready}, {`D.wvalid,`D.wready}, {`D.bvalid,`D.bready},
                `N.ab_sel, `N.dma.beat, `D.rvalid ? `D.rdata : `D.wdata,
                `N.tiles.a[`N.exec_bank], `N.tiles.b[`N.exec_bank], `N.tiles.product);
        end
    end
endmodule
"""
MAKE = """
site_probe:
	$(VL) --binary --timing -j 2 --Mdir $(PROBE) --top-module site_probe $(SOC) soc_tb.sv $(PROBE)/site_probe.sv
"""


def capture():
    if not FW.exists():
        raise SystemExit("Run make all first to prepare the SoC and RV32IM firmware.")
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / 'site_probe.sv').write_text(PROBE)
    subprocess.run(['make', '-f', 'Makefile', '-f', '-', f'PROBE={OUT}', 'site_probe'],
                   input=MAKE, cwd=SIM, check=True, text=True)
    log = subprocess.check_output([OUT / 'Vsite_probe', f'+firmware={FW}',
                                   f'+rom_words={len(FW.read_text().splitlines())}',
                                   '+delay=0'], text=True, cwd=SIM)
    if 'SOC_PASS N=4 delay=0' not in log:
        raise ValueError('SoC simulation did not complete')
    data = io.StringIO()
    writer = csv.writer(data, lineterminator='\n')
    writer.writerow(FIELDS)
    for dim in ('4', '8'):
        rows = [s.split()[1:] for s in log.splitlines() if s.startswith('EDGE '+dim+' ')]
        start = next(i for i, row in enumerate(rows) if int(row[1]))
        stop = next(i for i, row in enumerate(rows) if i >= start and int(row[10]))
        for row in rows[start:stop+1]:
            if len(row) != len(FIELDS):
                raise ValueError('Monitor column mismatch')
            writer.writerow(row)
        print('SOC_TRACE', dim, stop-start+1, 'cycles')
    Path(__file__).with_name('soc_trace.csv').write_bytes(data.getvalue().encode('ascii'))


if __name__ == '__main__':
    capture()
