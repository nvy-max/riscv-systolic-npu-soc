# All paths below are relative to build/<initial utilization>/.
set platform [file normalize ../../tools/nangate45]
set lib $::env(LIB)
set ::env(MIN_ROUTING_LAYER) metal2
set ::env(MIN_CLK_ROUTING_LAYER) metal4
set ::env(MAX_ROUTING_LAYER) metal10
set ::env(TAP_CELL_NAME) TAPCELL_X1
read_liberty $lib

proc constrain {period propagated functional} {
    create_clock -name core -period $period [get_ports clk]
    set_clock_transition 0.05 [get_clocks core]
    set ports {}
    foreach p [all_inputs] {
        if {[get_property $p name] ne "clk"} { lappend ports $p }
    }
    set_input_delay -clock core -max 0.20 $ports
    set_input_delay -clock core -min 0.00 $ports
    set_output_delay -clock core -max 0.20 [all_outputs]
    set_output_delay -clock core -min 0.00 [all_outputs]
    set_input_transition 0.05 $ports
    set_load 5.0 [all_outputs]
    if {$propagated} { set_propagated_clock [all_clocks] }
    if {$functional} { set_case_analysis 1 [get_ports rst] }
}

proc stats {phase} {
    set b [ord::get_db_block]
    set d [$b getDbUnitsPerMicron]
    set f [open $phase.cells w]
    foreach i [$b getInsts] {
        set m [$i getMaster]
        puts $f "[$m getName] [$m getWidth] [$m getHeight] [$i getName]"
    }
    close $f
    set f [open $phase.rect w]
    puts $f "dbu $d"
    foreach rect {DieArea CoreArea} {
        set r [$b get$rect]
        puts $f "$rect [$r xMin] [$r yMin] [$r xMax] [$r yMax]"
    }
    close $f
}

proc restore {file} {
    global platform
    read_db $file
    constrain 3.5 1 1
    source $platform/setRC.tcl
    source $platform/fastroute.tcl
}
