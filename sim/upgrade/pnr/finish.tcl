source ../../common.tcl
restore route.odb
if {![design_is_routed]} {error "Incomplete routing"}
check_antennas -report_file antenna.rpt
stats routed
write_verilog routed.v
filler_placement {FILLCELL_X1 FILLCELL_X2 FILLCELL_X4 FILLCELL_X8 FILLCELL_X16 FILLCELL_X32}
global_connect
check_placement -verbose
check_power_grid -net VDD
check_power_grid -net VSS
stats final
write_def npu_top.def
write_db final.odb
define_process_corner -ext_model_index 0 X
extract_parasitics -ext_model_file $platform/rcx_patterns.rules
write_spef npu_top.spef
puts FINISH_PASS
