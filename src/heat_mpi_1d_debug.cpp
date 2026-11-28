#define OMPI_SKIP_MPICXX 1

#include <mpi.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

int main(int argc, char** argv) {
    MPI_Init(&argc, &argv);

    int rank = 0, P = 1;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &P);

    try {
        int N = 64, steps = -1;
        double r = 0.2, T = -1.0;
        std::string test = "1", out, decomp = "1d";

        for (int k = 1; k < argc; ++k) {
            std::string arg = argv[k];
            if (k + 1 >= argc)
                throw std::runtime_error("Missing value for " + arg);
            std::string val = argv[++k];

            if (arg == "--case") test = val;
            else if (arg == "--N") N = std::stoi(val);
            else if (arg == "--r") r = std::stod(val);
            else if (arg == "--steps") steps = std::stoi(val);
            else if (arg == "--T") T = std::stod(val);
            else if (arg == "--out") out = val;
            else if (arg == "--decomp") decomp = val;
            else throw std::runtime_error("Unknown option: " + arg);
        }

        if (N < 2 || !std::isfinite(r) || r <= 0 || r > 0.25)
            throw std::runtime_error("Invalid N or r");
        if (test != "1" && test != "2" && test != "V")
            throw std::runtime_error("Case must be 1, 2, or V");
        if (decomp != "1d" && decomp != "strips")
            throw std::runtime_error("Use --decomp 1d");
        if (steps < -1 || T == 0 || (T < 0 && T != -1))
            throw std::runtime_error("Invalid steps or T");
        if (steps >= 0 && T >= 0)
            throw std::runtime_error("Use either --steps or --T");
        if (P > N - 1)
            throw std::runtime_error("Too many ranks for grid rows");

        const double pi = std::acos(-1.0);
        const double h = 1.0 / N;
        double dt = r * h * h;

        if (T >= 0) {
            steps = std::max(1, static_cast<int>(std::ceil(T / dt)));
            dt = T / steps;
            r = dt / (h * h);
        } else if (steps < 0) {
            steps = 500;
        }

        const double final_time = steps * dt;
        const int side = N + 1;

        // Distribute global rows across ranks.
        const int base = (N - 1) / P;
        const int extra = (N - 1) % P;
        const int local_rows = base + (rank < extra ? 1 : 0);
        const int first_row = 1 + rank * base + std::min(rank, extra);

        // Rows 0 and local_rows+1 are ghost rows.
        const int stride = side;
        std::vector<double> u((local_rows + 2) * stride, 0.0);
        std::vector<double> next((local_rows + 2) * stride, 0.0);

        auto idx = [stride](int i, int j) {
            return j * stride + i;
        };

        for (int j = 1; j <= local_rows; ++j) {
            const int global_j = first_row + j - 1;

            for (int i = 0; i <= N; ++i) {
                double value = 0.0;

                if (test == "1") {
                    if (i == 0 || i == N ||
                        global_j == 0 || global_j == N)
                        value = 1.0;
                } else if (test == "2") {
                    if (global_j == 0 || global_j == N)
                        value = 1.0;
                } else {
                    value = std::sin(pi * i * h) *
                            std::sin(pi * global_j * h);
                    if (i == 0 || i == N ||
                        global_j == 0 || global_j == N)
                        value = 0.0;
                }

                u[idx(i, j)] = value;
                next[idx(i, j)] = value;
            }
        }

        // Physical boundary rows are stored as ghost rows.
    if (rank == 0) {
        for (int i = 0; i <= N; ++i) {
            const double value = (test == "V") ? 0.0 : 1.0;
            u[idx(i, 0)] = value;
            next[idx(i, 0)] = value;
        }
    }

    if (rank == P - 1) {
        for (int i = 0; i <= N; ++i) {
            const double value = (test == "V") ? 0.0 : 1.0;
            u[idx(i, local_rows + 1)] = value;
            next[idx(i, local_rows + 1)] = value;
        }
    }

    const int lower = rank == 0 ? MPI_PROC_NULL : rank - 1;
        const int upper = rank == P - 1 ? MPI_PROC_NULL : rank + 1;

        MPI_Barrier(MPI_COMM_WORLD);
        const double start = MPI_Wtime();
        double t_comm = 0.0, t_comp = 0.0;

        for (int n = 0; n < steps; ++n) {
            double t0 = MPI_Wtime();

            // Exchange the top and bottom owned rows.
            MPI_Sendrecv(
                u.data() + idx(0, 1), side, MPI_DOUBLE,
                lower, 0,
                u.data() + idx(0, local_rows + 1),
                side, MPI_DOUBLE, upper, 0,
                MPI_COMM_WORLD, MPI_STATUS_IGNORE
            );

            MPI_Sendrecv(
                u.data() + idx(0, local_rows), side, MPI_DOUBLE,
                upper, 1,
                u.data() + idx(0, 0),
                side, MPI_DOUBLE, lower, 1,
                MPI_COMM_WORLD, MPI_STATUS_IGNORE
            );


            if (test == "2" && N == 8 && steps == 1) {
                for (int p = 0; p < P; ++p) {
                    MPI_Barrier(MPI_COMM_WORLD);
                    if (rank == p) {
                        std::cout << "GHOST_DEBUG rank=" << rank
                                  << " first_row=" << first_row
                                  << " local_rows=" << local_rows << "\n";

                        for (int j : {0, local_rows + 1}) {
                            std::cout << "  "
                                      << (j == 0 ? "lower" : "upper")
                                      << " ghost:";

                            for (int i = 0; i <= N; ++i)
                                std::cout << " " << u[idx(i, j)];

                            std::cout << "\n";
                        }
                        std::cout << std::flush;
                    }
                }
                MPI_Barrier(MPI_COMM_WORLD);
            }

            t_comm += MPI_Wtime() - t0;
            t0 = MPI_Wtime();

            for (int j = 1; j <= local_rows; ++j) {
                const int global_j = first_row + j - 1;
                if (global_j == 0 || global_j == N)
                    continue;

                for (int i = 1; i < N; ++i) {
                    const int p = idx(i, j);
                    next[p] = u[p] + r * (
                        u[idx(i - 1, j)] + u[idx(i + 1, j)] +
                        u[idx(i, j - 1)] + u[idx(i, j + 1)] -
                        4.0 * u[p]
                    );
                }
            }

            u.swap(next);
            t_comp += MPI_Wtime() - t0;
        }

        const double local_total = MPI_Wtime() - start;
        double total = 0.0, comp = 0.0, comm = 0.0;

        MPI_Reduce(&local_total, &total, 1, MPI_DOUBLE,
                   MPI_MAX, 0, MPI_COMM_WORLD);
        MPI_Reduce(&t_comp, &comp, 1, MPI_DOUBLE,
                   MPI_MAX, 0, MPI_COMM_WORLD);
        MPI_Reduce(&t_comm, &comm, 1, MPI_DOUBLE,
                   MPI_MAX, 0, MPI_COMM_WORLD);

        // Compute distributed Case V errors.
        double local_inf = 0.0, local_sum = 0.0;

        if (test == "V") {
            for (int j = 1; j <= local_rows; ++j) {
                const int global_j = first_row + j - 1;

                for (int i = 0; i <= N; ++i) {
                    const double exact =
                        std::sin(pi * i * h) *
                        std::sin(pi * global_j * h) *
                        std::exp(-2.0 * pi * pi * final_time);

                    const double error =
                        std::abs(u[idx(i, j)] - exact);

                    local_inf = std::max(local_inf, error);
                    local_sum += error * error;
                }
            }
        }

        double err_inf = 0.0, err_sum = 0.0;
        MPI_Reduce(&local_inf, &err_inf, 1, MPI_DOUBLE,
                   MPI_MAX, 0, MPI_COMM_WORLD);
        MPI_Reduce(&local_sum, &err_sum, 1, MPI_DOUBLE,
                   MPI_SUM, 0, MPI_COMM_WORLD);

        // Gather interior rows and reconstruct physical boundaries.
        if (!out.empty()) {
            std::vector<int> counts, displacements;
            std::vector<double> global;

            if (rank == 0) {
                counts.resize(P);
                displacements.resize(P);
                global.resize(side * side, 0.0);

                for (int p = 0; p < P; ++p) {
                    counts[p] =
                        (base + (p < extra ? 1 : 0)) * side;
                    displacements[p] =
                        (1 + p * base + std::min(p, extra)) * side;
                }

                // Reconstruct bottom and top physical boundary rows.
                for (int i = 0; i <= N; ++i) {
                    const double value = (test == "V") ? 0.0 : 1.0;
                    global[i] = value;
                    global[N * side + i] = value;
                }
            }

            MPI_Gatherv(
                u.data() + idx(0, 1), local_rows * side,
                MPI_DOUBLE,
                rank == 0 ? global.data() : nullptr,
                rank == 0 ? counts.data() : nullptr,
                rank == 0 ? displacements.data() : nullptr,
                MPI_DOUBLE, 0, MPI_COMM_WORLD
            );

            if (rank == 0) {
                std::ofstream file(out, std::ios::binary);
                if (!file)
                    throw std::runtime_error("Cannot open output file");

                file.write(
                    reinterpret_cast<const char*>(global.data()),
                    static_cast<std::streamsize>(
                        global.size() * sizeof(double))
                );

                if (!file)
                    throw std::runtime_error("Failed writing output");
            }
        }

        if (rank == 0) {
            std::cout << std::setprecision(12)
                      << "decomp=1d P=" << P
                      << " case=" << test
                      << " N=" << N
                      << " steps=" << steps
                      << " r=" << r
                      << " T=" << final_time
                      << " t_total=" << total
                      << " t_comp=" << comp
                      << " t_comm=" << comm;

            if (test == "V")
                std::cout << " err_inf=" << err_inf
                          << " err_l2h=" << h * std::sqrt(err_sum);

            std::cout << '\n';
        }

    } catch (const std::exception& e) {
        std::cerr << "Rank " << rank << ": " << e.what() << '\n';
        MPI_Abort(MPI_COMM_WORLD, 1);
    }

    MPI_Finalize();
    return 0;
}
