source ../../common.tcl
restore cts.odb
global_route -guide_file route.guide -congestion_iterations 60 -verbose
estimate_parasitics -global_routing
report_worst_slack -max
report_worst_slack -min
write_db global.odb
detailed_route -output_drc route.drc -output_maze route.maze -verbose 1
if {![design_is_routed]} {error "Incomplete routing"}
write_db route.odb
puts ROUTE_PASS
