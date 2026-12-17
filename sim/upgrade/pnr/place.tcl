source ../../common.tcl
read_lef $platform/lef/NangateOpenCellLibrary.tech.lef
read_lef $platform/lef/NangateOpenCellLibrary.macro.mod.lef
read_verilog ../4/physical.v
link_design npu_top
constrain 3.5 0 1
if {[llength [all_registers -cells]] != 2642} { error "unexpected mapped design" }
initialize_floorplan -utilization $::env(UTIL) -aspect_ratio 1.0 -core_space 6 \
    -site FreePDK45_38x28_10R_NP_162NW_34O
source $platform/make_tracks.tcl
source $platform/setRC.tcl
source $platform/fastroute.tcl
source $platform/global_connect.tcl
global_connect
source $platform/tapcell.tcl
global_connect
source $platform/grid_strategy-M1-M4-M7.tcl
pdngen
global_connect
place_pins -hor_layers metal5 -ver_layers metal6
write_db floorplan.odb
set_dont_use {TAPCELL_X1 FILLCELL_X1 AOI211_X1 OAI211_X1}
global_placement -density $::env(DENSITY) -routability_driven
estimate_parasitics -placement
repair_design -slew_margin 10 -cap_margin 10
detailed_placement
check_placement -verbose
estimate_parasitics -placement
stats placed
write_db placed.odb
clock_tree_synthesis -root_buf CLKBUF_X3 -buf_list {CLKBUF_X1 CLKBUF_X2 CLKBUF_X3} \
    -sink_clustering_enable -sink_clustering_size 20 -sink_clustering_max_diameter 50
report_cts
stats cts
set_propagated_clock [all_clocks]
detailed_placement
estimate_parasitics -placement
repair_timing -setup
repair_timing -hold -hold_margin 0.045
detailed_placement
check_placement -verbose
global_connect
estimate_parasitics -placement
report_worst_slack -max
report_worst_slack -min
write_db cts.odb
puts PLACE_PASS
