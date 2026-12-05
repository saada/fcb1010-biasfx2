#!/usr/bin/env bash
# Log Qtractor's ERR/B/Q and its driver's ERR every second while benches run (D43). Stop by PID.
stdbuf -oL pw-top -b | stdbuf -oL awk '
  $1=="R" && $NF!="Qtractor" && $(NF-1)!="+" {drv=$9}
  $NF=="Qtractor" && $(NF-1)=="+" {printf "%s,%s,%s,%s\n", strftime("%H:%M:%S"), $9, drv, $8; fflush()}'
