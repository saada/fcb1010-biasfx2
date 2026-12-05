#!/usr/bin/env bash
# Background load while benches run (D43): Plex transcodes, package temperature, load average.
echo "time,plex_transcoders,plex_cpu_pct,pkg_temp_c,load1"
while true; do
  n=$(pgrep -c "Plex Transcoder"); c=$(ps -C "Plex Transcoder" -o pcpu= | awk '{s+=$1} END {print s+0}')
  t=$(( $(cat /sys/class/thermal/thermal_zone8/temp) / 1000 )); l=$(cut -d' ' -f1 /proc/loadavg)
  echo "$(date +%H:%M:%S),$n,$c,$t,$l"; sleep 5
done
