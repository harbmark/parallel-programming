#include <mpi.h>
#include <iostream>
#include <vector>
#include <iomanip>

int main(int argc, char** argv) {
    MPI_Init(&argc, &argv);

    int rank, size;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);

    if (size != 2) {
        if (rank == 0)
            std::cerr << "Run with exactly 2 MPI processes\n";
        MPI_Finalize();
        return 1;
    }

    if (rank == 0)
        std::cout << "bytes,iterations,latency_us,bandwidth_MBps\n";

    for (int bytes = 16 * 1024 * 1024; bytes <= 16 * 1024 * 1024; bytes *= 2) {
        std::vector<char> buffer(bytes, 'a');

        int iterations;
        if (bytes <= 1024)
            iterations = 100;
        else if (bytes <= 65536)
            iterations = 30;
        else if (bytes <= 1048576)
            iterations = 10;
        else
            iterations = 1;

        MPI_Barrier(MPI_COMM_WORLD);

        double start = MPI_Wtime();

        for (int i = 0; i < iterations; i++) {
            if (rank == 0) {
                MPI_Send(buffer.data(), bytes, MPI_CHAR, 1, 0, MPI_COMM_WORLD);
                MPI_Recv(buffer.data(), bytes, MPI_CHAR, 1, 0,
                         MPI_COMM_WORLD, MPI_STATUS_IGNORE);
            } else {
                MPI_Recv(buffer.data(), bytes, MPI_CHAR, 0, 0,
                         MPI_COMM_WORLD, MPI_STATUS_IGNORE);
                MPI_Send(buffer.data(), bytes, MPI_CHAR, 0, 0, MPI_COMM_WORLD);
            }
        }

        if (rank == 0) {
            double elapsed = MPI_Wtime() - start;
            double latency = elapsed / (2.0 * iterations);
            double bandwidth = bytes / (latency * 1e6);

            std::cout << bytes << ","
                      << iterations << ","
                      << std::fixed << std::setprecision(3)
                      << latency * 1e6 << ","
                      << bandwidth << "\n";
        }
    }

    MPI_Finalize();
    return 0;
}
