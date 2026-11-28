CXX = g++
MPICXX = mpic++

CXXFLAGS = -std=c++17 -O3 -ffp-contract=off -Wall -Wextra

all: heat heat_mpi_1d heat_mpi_2d

heat: src/heat_serial.cpp
	$(CXX) $(CXXFLAGS) $< -o $@

heat_mpi_1d: src/heat_mpi_1d.cpp
	$(MPICXX) $(CXXFLAGS) $< -o $@

clean:
	rm -f heat heat_mpi_1d

.PHONY: all clean

heat_mpi_1d_debug: src/heat_mpi_1d_debug.cpp
	$(MPICXX) $(CXXFLAGS) $< -o $@
heat_mpi_2d: src/heat_mpi_2d.cpp
	$(MPICXX) $(CXXFLAGS) $< -o $@
