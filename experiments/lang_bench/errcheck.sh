#!/usr/bin/env bash
# Qtractor's and its driver's ERR (xruns) and B/Q from one pw-top sample (experiments D43).
timeout 4 pw-top -b -n 3 2>/dev/null | awk '
  $1=="R" && $NF!="Qtractor" && $(NF-1)!="+" {drv=$9}
  $NF=="Qtractor" && $(NF-1)=="+" {bq=$8; err=$9}
  END {printf "%s qtractor_err=%s driver_err=%s qtractor_bq=%s\n", strftime("%H:%M:%S"), err, drv, bq}'
