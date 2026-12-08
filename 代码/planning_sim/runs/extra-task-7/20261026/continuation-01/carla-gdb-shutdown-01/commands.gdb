set pagination off
set confirm off
set debuginfod enabled off
set print thread-events off
set print frame-arguments scalars
set disable-randomization off
handle SIGINT nostop noprint pass
handle SIGTERM nostop noprint pass
handle SIGSEGV stop print pass
run
printf "\nET7_FIRST_STOP\n"
bt 40
info registers rip rsp
handle SIGSEGV nostop noprint pass
continue
quit
