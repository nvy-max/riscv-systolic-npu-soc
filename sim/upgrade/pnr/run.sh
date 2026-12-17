#!/usr/bin/env bash
# Serial, N=4 only. Run from the pnr directory.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
stage() {
    local s=$1
    echo "OpenROAD $s, target utilization $UTIL%"
    ord "../../$s.tcl" > "$s.log" 2>&1 || { tail -25 "$s.log"; return 1; }
    grep -q "^${s^^}_PASS" "$s.log" || return 1
    tail -2 "$s.log"
}
timing() {
    local tool=$1 source=$2 mode=$3 period=$4 label=$5
    local log="${tool}_${source}_${label}.log"
    export NETLIST="$source" MODE="$mode" PERIOD_NS="$period"
    if [[ $tool == legacy ]]; then
        "${PPA_PREFIX:-$HOME/eda-tools/npu45}/usr/bin/sta" -no_init -exit ../../sta.tcl > "$log" 2>&1
    else
        ord ../../sta.tcl > "$log" 2>&1
    fi
    if grep -Eq '^(Error:|\[ERROR)' "$log" || ! grep -q ANALYSIS_PASS "$log"; then
        tail -20 "$log"
        return 1
    fi
}
if [[ $1 == route ]]; then
    for pair in '43 0.55' '38 0.50' '35 0.47'; do
        read -r UTIL DENSITY <<< "$pair"
        export UTIL DENSITY
        mkdir -p "$BASE/build/$UTIL"
        cd "$BASE/build/$UTIL"
        stage place
        if ! stage route; then
            if grep -iq 'congestion' route.log && [[ $UTIL != 35 ]]; then continue; fi
            exit 1
        fi
        if [[ -s route.drc && $UTIL != 35 ]]; then continue; fi
        stage finish
        echo "$UTIL" > ../selected
        exit 0
    done
    exit 1
fi
UTIL=$(cat build/selected)
[[ $UTIL =~ ^(43|38|35)$ ]]
cd "build/$UTIL"
case $1 in
    report)
        python3 ../../check_graph.py
        # Controlled comparison: identical final cells and propagated clock, no SPEF.
        timing legacy unannotated timing 5 timing
        timing legacy unannotated power 5 power
        for tool in legacy ord; do
            for design in pre post; do
                timing "$tool" "$design" timing 5 timing
                timing "$tool" "$design" power 5 power
            done
            ps=$(python3 ../../measure.py bracket "$tool")
            timing "$tool" post timing "$(printf '%d.%03d' "$((ps/1000))" "$((ps%1000))")" limit
            ps=$((ps-1))
            timing "$tool" post timing "$(printf '%d.%03d' "$((ps/1000))" "$((ps%1000))")" faster
        done
        python3 ../../measure.py report
        ;;
    render)
        "$KPY" ../../stream.py
        "$KPY" ../../render.py
        ;;
    verify)
        (cd "$BASE/../../.." && sha256sum -c "$BASE/build/rtl.sha256")
        test -s npu_top.gds && test -s npu_top.spef
        python3 ../../measure.py report
        sha256sum npu_top.gds npu_top.spef npu_top.def routed.v > outputs.sha256
        ;;
    *) exit 2;;
esac
