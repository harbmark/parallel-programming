
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

#include <cerrno>
#include <cstdlib>
#include <climits>
#include <cstring>
#include <unistd.h>

static bool allow_unstable = false;  // Task 6.7 only: allows r > 0.25

// One program for all three decompositions: with --decomp strips (or 1d) this
// process replaces itself with heat_mpi_1d, with --decomp blocks (or 2d) with
// heat_mpi_2d, passing the same arguments. Both are looked up in the directory
// of this executable. Under mpirun every rank does this before MPI_Init, so
//   mpirun -np 4 ./heat --decomp blocks ...
// runs exactly like  mpirun -np 4 ./heat_mpi_2d --decomp blocks ...
// Serial runs (--decomp serial, the default) continue below unchanged.
static void run_parallel_program_if_asked(int argc, char** argv) {
    std::string decomp;
    for (int k = 1; k + 1 < argc; ++k)
        if (std::string(argv[k]) == "--decomp") decomp = argv[k + 1];

    std::string program;
    if (decomp == "strips" || decomp == "1d") program = "heat_mpi_1d";
    else if (decomp == "blocks" || decomp == "2d") program = "heat_mpi_2d";
    else return;

    std::string dir = ".";
    char self[PATH_MAX];
    const ssize_t n = readlink("/proc/self/exe", self, sizeof(self) - 1);
    if (n > 0) {
        self[n] = '\0';
        std::string path(self);
        const auto slash = path.rfind('/');
        if (slash != std::string::npos) dir = path.substr(0, slash);
    }
    const std::string target = dir + "/" + program;

    std::vector<char*> args(argv, argv + argc);
    args[0] = const_cast<char*>(target.c_str());
    args.push_back(nullptr);
    execv(target.c_str(), args.data());  // returns only on failure

    std::cerr << "Error: --decomp " << decomp << " runs " << target
              << ", which could not be started (" << std::strerror(errno)
              << "). Build it with: make\n";
    std::exit(1);
}

int main(int argc, char** argv) {
    run_parallel_program_if_asked(argc, argv);
    try {
        int N = 64, steps = -1;
        double r = 0.2, T = -1.0;
        std::string test = "1", out, decomp = "serial";

        for (int k = 1; k < argc; ++k) {
            std::string arg = argv[k];
            if (arg == "--allow-unstable") { allow_unstable = true; continue; }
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

        if (N < 2 || !std::isfinite(r) || r <= 0 || (r > 0.25 && !allow_unstable))
            throw std::runtime_error(
                "Invalid N or r: explicit 2D scheme requires 0 < r <= 0.25");
        if (test != "1" && test != "2" && test != "V")
            throw std::runtime_error("Case must be 1, 2, or V");
        if (decomp != "serial")
            throw std::runtime_error("--decomp must be serial, strips or blocks");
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
        const std::size_t side = static_cast<std::size_t>(N) + 1;
        const std::size_t count = side * side;
        auto idx = [side](int i, int j) {
            return static_cast<std::size_t>(j) * side + i;
        };

        std::vector<double> u(count, 0.0);
        std::vector<double> next(count, 0.0);

        for (int j = 0; j <= N; ++j) {
            for (int i = 0; i <= N; ++i) {
                double value = 0.0;
                if (test == "1") {
                    if (i == 0 || i == N || j == 0 || j == N)
                        value = 1.0;
                } else if (test == "2") {
                    if (j == 0 || j == N)
                        value = 1.0;
                } else {
                    value = std::sin(pi * i * h) *
                            std::sin(pi * j * h);
                    if (i == 0 || i == N || j == 0 || j == N)
                        value = 0.0;
                }
                u[idx(i,j)] = value;
                next[idx(i,j)] = value;
            }
        }

        auto start = std::chrono::steady_clock::now();

        for (int n = 0; n < steps; ++n) {
            for (int j = 1; j < N; ++j) {
                for (int i = 1; i < N; ++i) {
                    const auto p = idx(i,j);
                    next[p] = u[p] + r * (
                        u[idx(i-1,j)] + u[idx(i+1,j)] +
                        u[idx(i,j-1)] + u[idx(i,j+1)] -
                        4.0 * u[p]);
                }
            }
            u.swap(next);
        }

        auto finish = std::chrono::steady_clock::now();
        double elapsed = std::chrono::duration<double>(
            finish - start).count();

        double err_inf = 0.0, err_sum = 0.0;
        if (test == "V") {
            for (int j = 0; j <= N; ++j) {
                for (int i = 0; i <= N; ++i) {
                    double exact = std::sin(pi*i*h) *
                        std::sin(pi*j*h) *
                        std::exp(-2.0*pi*pi*final_time);
                    double error = std::abs(u[idx(i,j)] - exact);
                    err_inf = std::max(err_inf, error);
                    err_sum += error * error;
                }
            }
        }

        if (!out.empty()) {
            std::ofstream file(out, std::ios::binary);
            if (!file)
                throw std::runtime_error("Cannot open output file");
            file.write(reinterpret_cast<const char*>(u.data()),
                       static_cast<std::streamsize>(
                           count * sizeof(double)));
            if (!file)
                throw std::runtime_error("Failed writing output");
        }

        std::cout << std::setprecision(12)
                  << "decomp=serial P=1"
                  << " case=" << test
                  << " N=" << N
                  << " steps=" << steps
                  << " r=" << r
                  << " T=" << final_time
                  << " t_total=" << elapsed
                  << " t_comp=" << elapsed
                  << " t_comm=0";
        if (test == "V")
            std::cout << " err_inf=" << err_inf
                      << " err_l2h=" << h * std::sqrt(err_sum);
        std::cout << '\n';
    } catch (const std::exception& e) {
        std::cerr << "Error: " << e.what() << '\n';
        return 1;
    }
}
