"""Unpack only prebuilt Qt/Tcl runtime libraries locally. No apt install or postinst."""
from pathlib import Path
import hashlib
import subprocess
from concurrent.futures import ThreadPoolExecutor

tools = Path(__file__).resolve().parent/'tools'
cache = tools/'debs'
cache.mkdir(exist_ok=True, parents=True)
names = ('libdouble-conversion3 libicu78 libmd4c0 libpcre2-16-0 libqt5core5t64 '
         'libqt5dbus5t64 libqt5network5t64 libqt5gui5t64 libqt5widgets5t64 '
         'libqt5charts5 tcl-tclreadline').split()


def download(item):
    name, path, digest = item
    dst = cache / (name+'.deb')
    if not dst.exists():
        tmp = dst.with_suffix('.part')
        subprocess.run(['curl', '-fsSL', '--retry', '3', '--max-time', '180',
                        'https://archive.ubuntu.com/ubuntu/'+path, '-o', tmp], check=True)
    else:
        tmp = dst
    if hashlib.sha256(tmp.read_bytes()).hexdigest() != digest:
        raise SystemExit(f'Digest mismatch on {tmp}')
    if tmp != dst:
        tmp.replace(dst)
    return dst


if __name__ == '__main__':
    index = cache/'manifest'
    if not index.exists():
        data = subprocess.check_output(['apt-cache','--no-all-versions','show',*names],text=True)
        manifest = []
        for section in data.strip().split('\n\n'):
            fields = dict(s.split(': ',1) for s in section.splitlines() if ': ' in s)
            if fields.get('Package') in names:
                manifest.append(' '.join(fields[k] for k in ('Package','Filename','SHA256')))
        if len(manifest) != len(names):
            raise SystemExit('Expected Ubuntu 26.04 amd64 package index')
        index.write_text('\n'.join(manifest)+'\n')
    with ThreadPoolExecutor(3) as pool:
        packages = list(pool.map(download, [l.split() for l in index.read_text().splitlines()]))
    for package in packages:
        subprocess.run(['dpkg-deb','-x',package,tools/'qt'], check=True)
    print('RUNTIME_OK',len(packages))
