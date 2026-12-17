#!/usr/bin/env bash
# Ubuntu 26.04 x86-64 WSL2. Local binary extraction only, never invoke apt install.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
mkdir -p build tools/pythonlib
python3 platform45.py
if [[ ! -f "$LIB" ]] || [[ ! -x "${PPA_PREFIX:-$HOME/eda-tools/npu45}/bin/sv2v" ]]; then
    python3 -B ../syn/prepare.py
fi
if ! "$KPY" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 13))' 2>/dev/null; then
    echo 'Set KPY to a CPython 3.13 interpreter with pip.' >&2
    exit 1
fi
fetch() {
    local target=$1 digest=$2 url=$3
    if [[ ! -f $target ]]; then
        curl -fsSL --retry 4 --max-time 2400 -o "$target.part" "$url"
        echo "$digest  $target.part" | sha256sum -c -
        mv "$target.part" "$target"
    fi
    echo "$digest  $target" | sha256sum -c -
}
fetch tools/official.deb 40ed178396b0276a5d5dfbbe695c9de9aac9088157a6655be02b39a0cef07207 \
    https://github.com/Precision-Innovations/OpenROAD/releases/download/2024-12-14/openroad_2.0-17598-ga008522d8_amd64-ubuntu-22.04.deb
if [[ ! -x $ORD ]]; then dpkg-deb -x tools/official.deb tools/ord4; fi
if [[ ! -e tools/qt/usr/lib/x86_64-linux-gnu/libQt5Charts.so.5 ]]; then python3 runtime.py; fi
fetch tools/tcl.deb 7f8f3cb3ffc348c6954d9a05eb9a7052c96004bb0af16a8690c26498ac043ff1 \
    https://archive.ubuntu.com/ubuntu/pool/universe/t/tclreadline/tcl-tclreadline_2.3.8-1_amd64.deb
if [[ ! -f tools/pythonlib/libtclreadline-2.3.8.so ]]; then
    dpkg-deb -x tools/tcl.deb tools/tcl
    cp -L "$(find tools/tcl -name libtclreadline-2.3.8.so -print -quit)" tools/pythonlib/
fi
if [[ ! -f tools/pythonlib/libpython3.10.so.1.0 ]]; then
    lib="${PY310LIB:-}"
    if [[ -z $lib ]]; then
        lib=$(ldconfig -p 2>/dev/null | awk '$1 == "libpython3.10.so.1.0" && /x86-64/ {print $NF; exit}' || true)
    fi
    if [[ -z $lib ]]; then
        for py in python3.10 "$HOME/.venvs/tinyriscv-digits/bin/python"; do
            command -v "$py" >/dev/null || continue
            candidate=$("$py" -c 'import sysconfig; print(sysconfig.get_config_var("LIBDIR"))')/libpython3.10.so.1.0
            if [[ -f $candidate ]]; then lib=$candidate; break; fi
        done
    fi
    if [[ ! -f $lib ]]; then
        echo 'Set PY310LIB to the path of libpython3.10.so.1.0 for prebuilt OpenROAD.' >&2
        exit 1
    fi
    cp -L "$lib" tools/pythonlib/libpython3.10.so.1.0
fi
wheel=klayout-0.30.14-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
fetch "tools/$wheel" b39d765b9ee054d2bf5355b4d102af44d6980ab5591531266b30a6a1c6864c86 \
    "https://files.pythonhosted.org/packages/a9/b0/7e8257416516017c85d7541509583c5873938247b71b33091145d558ba10/$wheel"
if [[ ! -d tools/klpy/klayout ]]; then
    "$KPY" -m pip install --no-index --no-deps --only-binary=:all: -t tools/klpy "tools/$wheel"
fi
"$KPY" -c 'import klayout.db as d,klayout.lay as l; assert d.__version__=="0.30.14" and l.LayoutView'
echo 'puts OPENROAD_PREBUILT_OK' > build/version.tcl
ord build/version.tcl
