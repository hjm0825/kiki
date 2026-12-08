set confirm off
set pagination off
set print pretty off
set auto-load off
set startup-with-shell off
set disable-randomization off
set debuginfod enabled off
break Geolib::GeoBezier::GeoBezier
commands
silent
printf "BEZIER "
print controls._M_impl._M_start[0]@4
bt 2
continue
end
run
