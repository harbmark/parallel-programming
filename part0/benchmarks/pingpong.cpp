#include <mpi.h>
#include <iostream>
#include <vector>
#include <iomanip>
#include <set>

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

    constexpr int KiB = 1024;
    constexpr int MiB = 1024 * 1024;
    constexpr int repeats = 5;

    std::set<int> message_sizes;

    // Standard series required by the project.
    for (int bytes = 8; bytes <= 16 * MiB; bytes *= 2)
        message_sizes.insert(bytes);

    // Dense sampling in the solver-relevant range.
    for (int bytes = 4 * KiB; bytes <= 128 * KiB;
         bytes += 4 * KiB)
        message_sizes.insert(bytes);

    // Exact 1D halo sizes for Part 4.
    message_sizes.insert(4104);
    message_sizes.insert(16392);
    message_sizes.insert(65544);

    if (rank == 0) {
        std::cout
            << "bytes,repeat,iterations,roundtrip_us,"
            << "latency_us,bandwidth_MBps\n";
    }

    for (int bytes : message_sizes) {
        std::vector<char> buffer(bytes, 'a');

        int iterations;

        if (bytes <= 1024)
            iterations = 100;
        else if (bytes <= 65536)
            iterations = 30;
        else if (bytes <= MiB)
            iterations = 10;
        else if (bytes < 8 * MiB)
            iterations = 3;
        else
            iterations = 1;

        auto exchange = [&]() {
            if (rank == 0) {
                MPI_Send(buffer.data(), bytes, MPI_CHAR,
                         1, 0, MPI_COMM_WORLD);

                MPI_Recv(buffer.data(), bytes, MPI_CHAR,
                         1, 0, MPI_COMM_WORLD,
                         MPI_STATUS_IGNORE);
            } else {
                MPI_Recv(buffer.data(), bytes, MPI_CHAR,
                         0, 0, MPI_COMM_WORLD,
                         MPI_STATUS_IGNORE);

                MPI_Send(buffer.data(), bytes, MPI_CHAR,
                         0, 0, MPI_COMM_WORLD);
            }
        };

        // Untimed warm-up for each message size.
        MPI_Barrier(MPI_COMM_WORLD);

        int warmups = (bytes <= 64 * KiB) ? 5 : 1;

        for (int i = 0; i < warmups; ++i)
            exchange();

        for (int repeat = 1; repeat <= repeats; ++repeat) {
            MPI_Barrier(MPI_COMM_WORLD);

            double start = MPI_Wtime();

            for (int i = 0; i < iterations; ++i)
                exchange();

            double elapsed = MPI_Wtime() - start;

            if (rank == 0) {
                double roundtrip = elapsed / iterations;
                double latency = roundtrip / 2.0;
                double bandwidth = bytes / (latency * 1e6);

                std::cout << bytes << ","
                          << repeat << ","
                          << iterations << ","
                          << std::fixed
                          << std::setprecision(6)
                          << roundtrip * 1e6 << ","
                          << latency * 1e6 << ","
                          << bandwidth << std::endl;
            }
        }
    }

    MPI_Finalize();
    return 0;
}
