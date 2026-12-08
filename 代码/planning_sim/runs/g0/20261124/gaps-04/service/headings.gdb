set confirm off
set pagination off
set auto-load off
set startup-with-shell off
set disable-randomization off
set debuginfod enabled off
break Geolib::Vec2::paralPoint
commands
silent
printf "PARALLEL anchor=(%.12f,%.12f) yaw=%.12f\n", this->x, this->y, this->th
bt 2
continue
end
run
