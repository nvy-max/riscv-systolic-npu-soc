"""Fetch only the selected ORFS Nangate45 platform data at the synthesis revision."""
from pathlib import Path
import hashlib
import subprocess
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve().parent
PDK = HERE / 'tools/nangate45'
REV = 'ff78c063b944b2da1a5aa9f3f013dd06bba656ce'
URL = f'https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/{REV}/flow/platforms/nangate45/'
BLOBS = {
    'FreePDK45.lyt': '7dae3144ffa1c024e042632114bc00ae701531e3',
    'LICENSE': 'f433b1a53f5b830a205fd2df78e2b34974656c7b',
    'config.mk': '06517bf4792ef7ca6a6232a319adf9972cabbf3e',
    'fastroute.tcl': '7f6d9a242fa466f3aef3c7ae249133c71d02ba17',
    'gds/NangateOpenCellLibrary.gds': 'fc108ab24b7721b755409d7d82de81025d2f0c9d',
    'global_connect.tcl': 'c1c6284ca35b8aa47521d061d14cd26ea94c757a',
    'grid_strategy-M1-M4-M7.tcl': '3021bc542c2ac4aa7eacc65b7c77159575e79727',
    'lef/NangateOpenCellLibrary.macro.mod.lef': 'b9ff5073223361e1ba883286d260c598c8217b23',
    'lef/NangateOpenCellLibrary.tech.lef': 'db9ccc17e72a9f574264928dce8c89eda6c79f98',
    'make_tracks.tcl': '0411a74b728031740c943d88d5ad9b543f98d75d',
    'rcx_patterns.rules': '85806baf6b28bf27d8d648648a6da31cdea71a81',
    'setRC.tcl': '5df1dbaea2dfa466e6e638be6153b4365d1a66c0',
    'tapcell.tcl': 'edd4e1d15bee86862839374078811930c6267c1e',
}


def get(name):
    dest = PDK / name
    dest.parent.mkdir(exist_ok=True, parents=True)
    if not dest.is_file():
        tmp = dest.with_suffix(dest.suffix+'.part')
        subprocess.run(['curl', '-fsSL', '--retry', '3', '--max-time', '90', URL+name, '-o', tmp], check=True)
    else:
        tmp = dest
    data = tmp.read_bytes()
    if hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest() != BLOBS[name]:
        raise SystemExit(f'Unexpected ORFS blob: {tmp}')
    if tmp != dest:
        tmp.replace(dest)


if __name__ == '__main__':
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(get, BLOBS))
    print('NANGATE45_OK', REV)
