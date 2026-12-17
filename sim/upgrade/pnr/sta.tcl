# Use a fresh timing context for each mode so reset case analysis cannot affect power.
source ../../common.tcl
set post [expr {$::env(NETLIST) ne "pre"}]
set extracted [expr {$::env(NETLIST) eq "post"}]
set legacy [expr {![llength [info commands read_db]]}]
if {$legacy} {
    if {$post} {
        read_verilog routed.v
    } else {
        read_verilog ../4/physical.v
    }
    link_design npu_top
    if {$extracted} { read_spef npu_top.spef }
} elseif {$post} {
    read_db final.odb
    read_spef npu_top.spef
} else {
    read_lef $platform/lef/NangateOpenCellLibrary.tech.lef
    read_lef $platform/lef/NangateOpenCellLibrary.macro.mod.lef
    read_verilog ../4/physical.v
    link_design npu_top
}
set timing [expr {$::env(MODE) eq "timing"}]
constrain $::env(PERIOD_NS) $post $timing
puts "REGISTERS [llength [all_registers -cells]]"
puts "PERIOD_NS $::env(PERIOD_NS)"
if {$timing} {
    if {$post} {
        if {!$legacy} {report_parasitic_annotation -report_unannotated}
        report_clock_skew -setup -digits 6
    }
    check_setup -verbose
    foreach delay_type {max min} {
        puts "PATH_${delay_type}_BEGIN"
        report_checks -path_delay $delay_type -sort_by_slack -digits 7 -format full_clock_expanded \
            -fields {capacitance slew input_pin net} -no_line_splits
        puts "PATH_${delay_type}_END"
    }
    puts CHECKS_BEGIN
    if {$legacy} {
        report_check_types -max_transition -min_period -min_pulse_width -all_violators -digits 6 -no_line_splits
    } else {
        report_check_types -max_slew -max_capacitance -min_period -min_pulse_width -violators -digits 6 -no_line_splits
    }
    puts CHECKS_END
} else {
    set_power_activity -input -activity 0.1 -duty 0.5
    set_power_activity -input_ports [get_ports rst] -activity 0 -duty 1
    report_power -digits 8
}
puts ANALYSIS_PASS
