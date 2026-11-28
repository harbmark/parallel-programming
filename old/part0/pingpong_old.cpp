
#include <mpi.h>
#include <iostream>
#include <vector>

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

    for (int bytes : {1, 1024, 1024 * 1024}) {
        std::vector<char> buffer(bytes, 'a');
        int iterations = bytes >= 1024 * 1024 ? 100 : 1000;

        MPI_Barrier(MPI_COMM_WORLD);

        if (rank == 0) {
            double start = MPI_Wtime();

            for (int i = 0; i < iterations; i++) {
                MPI_Send(buffer.data(), bytes, MPI_CHAR,
                         1, 0, MPI_COMM_WORLD);
                MPI_Recv(buffer.data(), bytes, MPI_CHAR,
                         1, 0, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
            }

            double elapsed = MPI_Wtime() - start;

            std::cout << "Size: " << bytes
                      << " bytes | Latency: "
                      << elapsed / (2.0 * iterations) * 1e6
                      << " us | Bandwidth: "
                      << (2.0 * bytes * iterations) / (elapsed * 1e6)
                      << " MB/s\n";
        } else {
            for (int i = 0; i < iterations; i++) {
                MPI_Recv(buffer.data(), bytes, MPI_CHAR,
                         0, 0, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
                MPI_Send(buffer.data(), bytes, MPI_CHAR,
                         0, 0, MPI_COMM_WORLD);
            }
        }
    }

    MPI_Finalize();
    return 0;
}
