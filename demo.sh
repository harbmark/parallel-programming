#!/usr/bin/env bash
# Live demo: one command. Starts the dashboard on the launching VM; open
# http://localhost:8000 in the laptop's browser (VirtualBox port forwarding
# 8000 -> 8000, see README "Live demo"). From the page: check the cluster,
# run Cases 1 and 2 across the VMs (checked bit for bit against serial, with
# heat maps and timings), and change N, P or the decomposition on request.
#
#   ./demo.sh                 the cluster (docs/hosts_safe)
#   ./demo.sh --local         rehearsal on one machine
#   ./demo.sh --port 8080     another port
set -euo pipefail
cd "$(dirname "$0")"
[ -x ./heat ] && [ -x ./heat_mpi_1d ] && [ -x ./heat_mpi_2d ] || make
exec python3 demo/dashboard.py "$@"
