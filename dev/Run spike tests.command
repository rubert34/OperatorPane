#!/bin/bash
# Double-click: run the spike test suite (stock profile, reset). Results: dev/logs/summary.txt
"$(dirname "$0")/launch.sh" --suite
echo; echo "Done. Results in dev/logs/summary.txt"
