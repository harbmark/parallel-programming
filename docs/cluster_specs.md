# Cluster specs notes

- vcpus_initial = 4 vCPUs per VM, used for the Part 0-3 work and the 114 main Part 4 strong-scaling runs.
- vcpus_final = 2 vCPUs per VM, after repeated VM freezes; used for the N=8192 P=6 strong runs and all weak-scaling runs.
- ram_gb = configured VM RAM (Ubuntu reports 3.8 GiB usable).
- peak_mem_bw_gbs_vendor = vendor peak for two memory channels at the fastest supported memory (285H: LPDDR5x-8400; 13620H and 1255U: LPDDR5-5200). Not measured; the real value depends on the RAM installed.
- GPUs were not used: Part 5 (optional) was not attempted. VirtualBox VMs cannot access the host GPU, so it would have needed new WSL2 or native-Ubuntu nodes on the two laptops with NVIDIA GPUs (Mark, Matheos), with Maroun as a CPU-only node; there was no time after the Part 4 VM stalls.
