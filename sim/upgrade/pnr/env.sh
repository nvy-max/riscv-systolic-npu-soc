# Sourced from pnr; keep the shared-library path local to OpenROAD.
BASE="$(pwd)"
export LIB="${PPA_PREFIX:-$HOME/eda-tools/npu45}/lib/NangateOpenCellLibrary_typical.lib"
export OMP_NUM_THREADS=2 MALLOC_ARENA_MAX=2 OPENBLAS_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export QT_QPA_PLATFORM=offscreen
export PYTHONPATH="$BASE/tools/klpy"
KPY="${KPY:-$(command -v python3.13 || printf '%s' "$HOME/miniconda3/bin/python")}"
ORD="$BASE/tools/ord4/usr/bin/openroad"
ord() (
    ulimit -c 0
    ulimit -v 6200000
    export LD_LIBRARY_PATH="$BASE/tools/ord4/opt/or-tools/lib:$BASE/tools/qt/usr/lib/x86_64-linux-gnu:$BASE/tools/pythonlib"
    /usr/bin/time -f 'OpenROAD peak_kib=%M seconds=%e' "$ORD" -threads 2 -no_init -exit "$@"
)
