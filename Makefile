CXX = g++
MPICXX = mpic++

CXXFLAGS = -std=c++17 -O3 -ffp-contract=off -Wall -Wextra

PROGRAMS = heat heat_mpi_1d heat_mpi_2d

all: $(PROGRAMS)

heat: src/heat_serial.cpp
	$(CXX) $(CXXFLAGS) $< -o $@

heat_mpi_1d: src/heat_mpi_1d.cpp
	$(MPICXX) $(CXXFLAGS) $< -o $@

heat_mpi_2d: src/heat_mpi_2d.cpp
	$(MPICXX) $(CXXFLAGS) $< -o $@

# Optional: strips solver that prints its ghost rows (Case 2, N = 8, one step)
heat_mpi_1d_debug: src/heat_mpi_1d_debug.cpp
	$(MPICXX) $(CXXFLAGS) $< -o $@

clean:
	rm -f $(PROGRAMS) heat_mpi_1d_debug

.PHONY: all clean
