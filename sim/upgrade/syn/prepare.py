"""Pinned x86_64 tools for Ubuntu 26.04. No root or system package changes."""
from hashlib import sha256
import os
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

PREFIX = Path(os.getenv('PPA_PREFIX', '~/eda-tools/npu45')).expanduser().resolve()
LIB = PREFIX / 'lib/NangateOpenCellLibrary_typical.lib'
LIB_SHA = '8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1'
ORFS = 'ff78c063b944b2da1a5aa9f3f013dd06bba656ce'
SV_SHA = 'b80a8ac6212aa72a196d9d6129cda35f16dbfa799ec61848c46321f845b6b635'
PACKAGES = {
    'yosys': ('y/yosys/yosys_0.52-2_amd64.deb',
              'e435ad95e0599d6f7a69fb5b229c822bd826662678367bbea26003473d6a61ae'),
    'yosys-abc': ('y/yosys/yosys-abc_0.52-2_amd64.deb',
                  '82e3e3d5f6498c10260eaaaf72ae418e28c03679edfbc02e3c6e2e03e585a45e'),
    'opensta': ('o/opensta/opensta_0~20191111gitc018cb2+dfsg-1.1_amd64.deb',
                '9ec29cc74cc66cd82e6fa85aad2d3897c6315aa26adbc380892416e7a5e87a1b'),
}


def verified(path, digest):
    if not path.exists():
        return False
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise SystemExit(f'Unexpected SHA-256 for {path}. Check the file or set a fresh PPA_PREFIX.')
    return True


def fetch(path, url, digest):
    if verified(path, digest):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as d:
        tmp = Path(d) / 'download'
        subprocess.run(['curl', '-fsSL', '--retry', '3', '--max-time', '180', url, '-o', tmp], check=True)
        verified(tmp, digest)
        tmp.replace(path)


def prepare():
    if platform.machine() != 'x86_64' or platform.system() != 'Linux':
        raise SystemExit('Use WSL2 Ubuntu x86_64.')
    cache = PREFIX / 'pkg'
    for name, (rel, digest) in PACKAGES.items():
        package = cache / (name + '.deb')
        fetch(package, 'https://archive.ubuntu.com/ubuntu/pool/universe/' + rel, digest)
        subprocess.run(['dpkg-deb', '-x', package, PREFIX], check=True)
    sv = PREFIX / 'bin/sv2v'
    if not verified(sv, SV_SHA):
        archive = cache / 'sv2v-Linux.zip'
        fetch(archive, 'https://github.com/zachjs/sv2v/releases/download/v0.0.13/sv2v-Linux.zip',
              '552799a1d76cd177b9b4cc63a3e77823a3d2a6eb4ec006569288abeff28e1ff8')
        sv.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive) as bundle:
            sv.write_bytes(bundle.read('sv2v-Linux/sv2v'))
        verified(sv, SV_SHA)
    sv.chmod(0o755)
    fetch(LIB, 'https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/'
          f'{ORFS}/flow/platforms/nangate45/lib/{LIB.name}', LIB_SHA)
    for path, flag in [(sv, '--version'), (PREFIX/'usr/bin/yosys', '-V'), (PREFIX/'usr/bin/sta', '-version')]:
        subprocess.run([path, flag], check=True)
    print('PPA_TOOLS_OK', LIB_SHA)


if __name__ == '__main__':
    prepare()
