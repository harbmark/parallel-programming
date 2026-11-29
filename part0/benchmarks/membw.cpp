// Memory bandwidth benchmark (STREAM-style copy and triad), for slide 1.
//
// Build:  g++ -std=c++17 -O3 -fopenmp part0/benchmarks/membw.cpp -o part0/benchmarks/membw
// Run:    ./part0/benchmarks/membw            (uses every vCPU of the VM, plus 1 thread)
//
// Arrays: 3 x 32 Mi doubles = 768 MiB in total, far larger than any CPU cache,
// so the result is main-memory bandwidth. Each kernel runs 10 times; the best
// time is reported (as STREAM does). Bytes counted per element:
//   copy  a[i] = b[i]              16 B (8 read + 8 written)
//   triad a[i] = b[i] + s * c[i]   24 B (16 read + 8 written)
// The heat stencil streams like copy (one value read, one written per node),
// so the copy figure gives the best possible time per step:
//   t_step >= (N+1)^2 * 16 B / bandwidth.
#include <omp.h>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <vector>

static double best_seconds(int reps, void (*kernel)(double*, const double*, const double*, long),
                           double* a, const double* b, const double* c, long n) {
    double best = 1e30;
    for (int r = 0; r < reps; ++r) {
        auto t0 = std::chrono::steady_clock::now();
        kernel(a, b, c, n);
        auto t1 = std::chrono::steady_clock::now();
        best = std::min(best, std::chrono::duration<double>(t1 - t0).count());
    }
    return best;
}

static void copy_k(double* a, const double* b, const double*, long n) {
#pragma omp parallel for schedule(static)
    for (long i = 0; i < n; ++i) a[i] = b[i];
}

static void triad_k(double* a, const double* b, const double* c, long n) {
    const double s = 3.0;
#pragma omp parallel for schedule(static)
    for (long i = 0; i < n; ++i) a[i] = b[i] + s * c[i];
}

int main() {
    const long n = 32L * 1024 * 1024;
    const int reps = 10;
    std::vector<double> a(n), b(n), c(n);

    const int all = omp_get_max_threads();
    int counts[2] = {1, all};
    for (int k = 0; k < (all > 1 ? 2 : 1); ++k) {
        const int t = counts[k];
        omp_set_num_threads(t);
        // First touch with the same threads, so pages are placed as they are used.
#pragma omp parallel for schedule(static)
        for (long i = 0; i < n; ++i) { a[i] = 0.0; b[i] = 1.0; c[i] = 2.0; }

        const double tc = best_seconds(reps, copy_k, a.data(), b.data(), c.data(), n);
        const double tt = best_seconds(reps, triad_k, a.data(), b.data(), c.data(), n);
        const double bw_copy = 16.0 * n / tc / 1e9;
        const double bw_triad = 24.0 * n / tt / 1e9;
        const double nodes = 8193.0 * 8193.0;
        std::printf("threads=%d copy_GBs=%.2f triad_GBs=%.2f best_step_N8192_ms=%.1f\n",
                    t, bw_copy, bw_triad, nodes * 16.0 / (bw_copy * 1e9) * 1e3);
    }
    return 0;
}
