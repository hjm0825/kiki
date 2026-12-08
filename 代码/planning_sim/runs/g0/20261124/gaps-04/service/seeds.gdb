set confirm off
set pagination off
set auto-load off
set startup-with-shell off
set disable-randomization off
set debuginfod enabled off
set breakpoint pending on
break srand
commands
silent
printf "SRAND seed=%u\n", (unsigned)$edi
bt 2
continue
end
break rand
commands
silent
printf "RAND\n"
bt 2
continue
end
run
