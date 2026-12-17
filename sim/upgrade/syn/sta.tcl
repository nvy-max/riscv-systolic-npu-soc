# Nangate typical units: ns and fF. Single ideal clock, no extracted wire loads.
set period $::env(PERIOD_NS)
read_liberty $::env(LIB)
read_verilog mapped.v
link_design npu_top
create_clock -name core -period $period [get_ports clk]
set_clock_transition 0.05 [get_clocks core]
set ports {}
foreach p [all_inputs] {
    if {[get_property $p name] ne "clk"} { lappend ports $p }
}
set_input_delay  -clock core -max 0.20 $ports
set_input_delay  -clock core -min 0.00 $ports
set_output_delay -clock core -max 0.20 [all_outputs]
set_output_delay -clock core -min 0.00 [all_outputs]
set_input_transition 0.05 $ports
set_load 5.0 [all_outputs]
puts "PERIOD_NS $period"
puts "REGISTERS [llength [all_registers -cells]]"
if {$::env(ANALYSIS) eq "timing"} {
    # Only functional paths. Synchronous rst is active low.
    set_case_analysis 1 [get_ports rst]
    check_setup -verbose
    puts SETUP_BEGIN
    report_checks -path_delay max -sort_by_slack -digits 6 -format full_clock -fields {slew capacitance} -no_line_splits
    puts SETUP_END
    puts HOLD_BEGIN
    report_checks -path_delay min -sort_by_slack -digits 6 -format full_clock -no_line_splits
    puts HOLD_END
    puts DRC_BEGIN
    report_check_types -max_transition -min_period -min_pulse_width -all_violators -digits 6 -no_line_splits
    puts DRC_END
} else {
    # Power uses static activity/duty, in a fresh process. In OpenSTA 2.0.17
    # report_power can crash after set_case_analysis 0 on the 8x8 netlist.
    set level $::env(RST_LEVEL)
    puts "RST_LEVEL $level"
    set_power_activity -input -activity 0.1 -duty 0.5
    set_power_activity -input_ports [get_ports rst] -activity 0.0 -duty $level
    report_power -digits 8
}
exit
