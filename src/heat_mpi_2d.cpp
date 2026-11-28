// Part 3: 2D block decomposition of the 2D heat equation.
//
// The P processes form a Py x Px Cartesian grid (MPI_Dims_create /
// MPI_Cart_create, non-periodic). Each rank owns a rectangular block of the
// (N-1) x (N-1) interior nodes, stored with one ghost layer on every side:
//
//        local array (nx+2) x (ny+2), index (i, j), i = column, j = row
//        i = 0 and i = nx+1 : ghost columns
//        j = 0 and j = ny+1 : ghost rows
//
// Rows of a block are contiguous in memory, columns are not: columns are sent
// with a derived datatype built by MPI_Type_vector. Corner ghost values are
// never exchanged because the 5-point stencil does not read them.
//
// The arithmetic per node is identical to the serial and strip versions, so
// the output file is bit-for-bit identical (build with -ffp-contract=off).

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

// Split `total` interior indices (numbered 1..total) over `parts` blocks as
// evenly as possible: the first (total % parts) blocks get one extra index.
static void split_range(int total, int parts, int c, int& first, int& len) {
    const int base = total / parts;
    const int extra = total % parts;
    len = base + (c < extra ? 1 : 0);
    first = 1 + c * base + std::min(c, extra);
}

int main(int argc, char** argv) {
    MPI_Init(&argc, &argv);

    int rank = 0, P = 1;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &P);

    try {
        int N = 64, steps = -1;
        double r = 0.2, T = -1.0;
        std::string test = "1", out, decomp = "blocks";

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
            throw std::runtime_error("Invalid N or r: need N >= 2 and 0 < r <= 0.25 (r > 0.25 makes the explicit scheme unstable)");
        if (test != "1" && test != "2" && test != "V")
            throw std::runtime_error("Case must be 1, 2, or V");
        if (decomp != "blocks" && decomp != "2d")
            throw std::runtime_error("Use --decomp blocks");
        if (steps < -1 || T == 0 || (T < 0 && T != -1))
            throw std::runtime_error("Invalid steps or T");
        if (steps >= 0 && T >= 0)
            throw std::runtime_error("Use either --steps or --T");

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

        // ---- Cartesian process grid: dims[0] = Py (rows), dims[1] = Px ----
        int dims[2] = {0, 0};
        MPI_Dims_create(P, 2, dims);
        const int Py = dims[0], Px = dims[1];

        if (Py > N - 1 || Px > N - 1)
            throw std::runtime_error("Too many ranks for the interior grid");

        int periods[2] = {0, 0};
        MPI_Comm cart;
        // reorder = 0: the rank in `cart` equals the rank in MPI_COMM_WORLD,
        // so --map-by node placement keeps its meaning.
        MPI_Cart_create(MPI_COMM_WORLD, 2, dims, periods, 0, &cart);

        int coords[2];
        MPI_Cart_coords(cart, rank, 2, coords);
        const int cy = coords[0], cx = coords[1];

        // Neighbours. Dimension 0 is y (rows), dimension 1 is x (columns).
        // MPI_Cart_shift returns (source, dest) = (coord-1, coord+1); at the
        // plate edge it returns MPI_PROC_NULL.
        int lower, upper, left, right;
        MPI_Cart_shift(cart, 0, 1, &lower, &upper);
        MPI_Cart_shift(cart, 1, 1, &left, &right);

        // ---- Local block ----
        int ny, first_j, nx, first_i;
        split_range(N - 1, Py, cy, first_j, ny);
        split_range(N - 1, Px, cx, first_i, nx);

        const int W = nx + 2;  // row length including ghost columns
        std::vector<double> u((ny + 2) * W, 0.0);
        std::vector<double> next((ny + 2) * W, 0.0);

        auto idx = [W](int i, int j) { return j * W + i; };

        // Initial / boundary value of the global node (gi, gj).
        auto init_value = [&](int gi, int gj) {
            const bool boundary =
                (gi == 0 || gi == N || gj == 0 || gj == N);
            if (test == "1")
                return boundary ? 1.0 : 0.0;
            if (test == "2")
                return (gj == 0 || gj == N) ? 1.0 : 0.0;
            if (boundary)
                return 0.0;
            return std::sin(pi * gi * h) * std::sin(pi * gj * h);
        };

        // Fill owned nodes AND ghost layers. Ghosts on the plate edge keep
        // their boundary value forever (MPI_PROC_NULL never overwrites them);
        // ghosts between blocks are overwritten by the first exchange.
        for (int j = 0; j <= ny + 1; ++j) {
            for (int i = 0; i <= nx + 1; ++i) {
                const double value =
                    init_value(first_i + i - 1, first_j + j - 1);
                u[idx(i, j)] = value;
                next[idx(i, j)] = value;
            }
        }

        // One column of the block: ny doubles, each W apart in memory.
        MPI_Datatype column;
        MPI_Type_vector(ny, 1, W, MPI_DOUBLE, &column);
        MPI_Type_commit(&column);

        MPI_Barrier(MPI_COMM_WORLD);
        const double start = MPI_Wtime();
        double t_comm = 0.0, t_comp = 0.0;

        for (int n = 0; n < steps; ++n) {
            double t0 = MPI_Wtime();

            // Rows (contiguous, nx doubles): bottom/top neighbours.
            MPI_Sendrecv(
                u.data() + idx(1, 1), nx, MPI_DOUBLE, lower, 0,
                u.data() + idx(1, ny + 1), nx, MPI_DOUBLE, upper, 0,
                cart, MPI_STATUS_IGNORE);
            MPI_Sendrecv(
                u.data() + idx(1, ny), nx, MPI_DOUBLE, upper, 1,
                u.data() + idx(1, 0), nx, MPI_DOUBLE, lower, 1,
                cart, MPI_STATUS_IGNORE);

            // Columns (strided, MPI_Type_vector): left/right neighbours.
            MPI_Sendrecv(
                u.data() + idx(1, 1), 1, column, left, 2,
                u.data() + idx(nx + 1, 1), 1, column, right, 2,
                cart, MPI_STATUS_IGNORE);
            MPI_Sendrecv(
                u.data() + idx(nx, 1), 1, column, right, 3,
                u.data() + idx(0, 1), 1, column, left, 3,
                cart, MPI_STATUS_IGNORE);

            t_comm += MPI_Wtime() - t0;
            t0 = MPI_Wtime();

            for (int j = 1; j <= ny; ++j) {
                for (int i = 1; i <= nx; ++i) {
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

        MPI_Reduce(&local_total, &total, 1, MPI_DOUBLE, MPI_MAX, 0,
                   MPI_COMM_WORLD);
        MPI_Reduce(&t_comp, &comp, 1, MPI_DOUBLE, MPI_MAX, 0,
                   MPI_COMM_WORLD);
        MPI_Reduce(&t_comm, &comm, 1, MPI_DOUBLE, MPI_MAX, 0,
                   MPI_COMM_WORLD);

        // ---- Case V errors over the owned interior nodes ----
        double local_inf = 0.0, local_sum = 0.0;

        if (test == "V") {
            for (int j = 1; j <= ny; ++j) {
                const int gj = first_j + j - 1;
                for (int i = 1; i <= nx; ++i) {
                    const int gi = first_i + i - 1;
                    const double exact =
                        std::sin(pi * gi * h) *
                        std::sin(pi * gj * h) *
                        std::exp(-2.0 * pi * pi * final_time);
                    const double error = std::abs(u[idx(i, j)] - exact);
                    local_inf = std::max(local_inf, error);
                    local_sum += error * error;
                }
            }
        }

        double err_inf = 0.0, err_sum = 0.0;
        MPI_Reduce(&local_inf, &err_inf, 1, MPI_DOUBLE, MPI_MAX, 0,
                   MPI_COMM_WORLD);
        MPI_Reduce(&local_sum, &err_sum, 1, MPI_DOUBLE, MPI_SUM, 0,
                   MPI_COMM_WORLD);

        // ---- Gather blocks on rank 0 and write one file ----
        if (!out.empty()) {
            // Pack the owned block into a contiguous buffer.
            std::vector<double> block(static_cast<size_t>(nx) * ny);
            for (int j = 1; j <= ny; ++j)
                for (int i = 1; i <= nx; ++i)
                    block[static_cast<size_t>(j - 1) * nx + (i - 1)] =
                        u[idx(i, j)];

            std::vector<int> counts, displacements;
            std::vector<double> gathered, global;

            if (rank == 0) {
                counts.resize(P);
                displacements.resize(P);
                int offset = 0;
                for (int p = 0; p < P; ++p) {
                    int pc[2], f, len_y, len_x;
                    MPI_Cart_coords(cart, p, 2, pc);
                    split_range(N - 1, Py, pc[0], f, len_y);
                    split_range(N - 1, Px, pc[1], f, len_x);
                    counts[p] = len_y * len_x;
                    displacements[p] = offset;
                    offset += counts[p];
                }
                gathered.resize(offset);
            }

            MPI_Gatherv(block.data(), nx * ny, MPI_DOUBLE,
                        rank == 0 ? gathered.data() : nullptr,
                        rank == 0 ? counts.data() : nullptr,
                        rank == 0 ? displacements.data() : nullptr,
                        MPI_DOUBLE, 0, cart);

            if (rank == 0) {
                global.assign(static_cast<size_t>(side) * side, 0.0);

                // Physical boundary nodes never change: rebuild them.
                for (int gj = 0; gj <= N; ++gj)
                    for (int gi = 0; gi <= N; ++gi)
                        if (gi == 0 || gi == N || gj == 0 || gj == N)
                            global[static_cast<size_t>(gj) * side + gi] =
                                init_value(gi, gj);

                // Place every gathered block at its position.
                for (int p = 0; p < P; ++p) {
                    int pc[2], fj, ly, fi, lx;
                    MPI_Cart_coords(cart, p, 2, pc);
                    split_range(N - 1, Py, pc[0], fj, ly);
                    split_range(N - 1, Px, pc[1], fi, lx);
                    const double* src = gathered.data() + displacements[p];
                    for (int j = 0; j < ly; ++j)
                        for (int i = 0; i < lx; ++i)
                            global[static_cast<size_t>(fj + j) * side +
                                   (fi + i)] =
                                src[static_cast<size_t>(j) * lx + i];
                }

                std::ofstream file(out, std::ios::binary);
                if (!file)
                    throw std::runtime_error("Cannot open output file");
                file.write(
                    reinterpret_cast<const char*>(global.data()),
                    static_cast<std::streamsize>(
                        global.size() * sizeof(double)));
                if (!file)
                    throw std::runtime_error("Failed writing output");
            }
        }

        if (rank == 0) {
            std::cout << std::setprecision(12)
                      << "decomp=blocks P=" << P
                      << " Px=" << Px << " Py=" << Py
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

        MPI_Type_free(&column);
        MPI_Comm_free(&cart);

    } catch (const std::exception& e) {
        std::cerr << "Rank " << rank << ": " << e.what() << '\n';
        MPI_Abort(MPI_COMM_WORLD, 1);
    }

    MPI_Finalize();
    return 0;
}
