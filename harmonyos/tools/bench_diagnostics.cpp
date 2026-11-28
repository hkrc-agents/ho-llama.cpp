// SPDX-License-Identifier: MIT
#include <cstdlib>
#include <fstream>
#include <mutex>
#include <sstream>
#include <string>
#include <sys/resource.h>
#include <time.h>

namespace {
std::mutex output_mutex;
long long microseconds(const timeval &value) {
    return static_cast<long long>(value.tv_sec) * 1000000 + value.tv_usec;
}
std::string contents(const char *path) {
    std::ifstream input(path);
    std::ostringstream result;
    result << input.rdbuf();
    return result.str();
}
std::string quoted(const std::string &input) {
    std::string result = "\"";
    for (char c : input) {
        if (c == '\\' || c == '"') result += '\\';
        if (c == '\n') result += "\\n";
        else if (c == '\r') result += "\\r";
        else if (c == '\t') result += "\\t";
        else result += c;
    }
    return result + '"';
}
}

extern "C" void harmony_bench_event(const char *, int, int, int);

extern "C" void harmony_bench_event(const char *phase, int prompt, int generation, int repetition) {
    const char *path = std::getenv("HARMONY_BENCH_EVENTS");
    if (!path) return;
    std::lock_guard<std::mutex> lock(output_mutex);
    rusage usage{};
    timespec now{};
    clock_gettime(CLOCK_MONOTONIC, &now);
    timespec realtime{};
    clock_gettime(CLOCK_REALTIME, &realtime);
    getrusage(RUSAGE_SELF, &usage);
    std::ofstream output(path, std::ios::app);
    output << "{\"phase\":" << quoted(phase)
           << ",\"monotonic_ns\":" << static_cast<long long>(now.tv_sec) * 1000000000 + now.tv_nsec
           << ",\"realtime_ns\":" << static_cast<long long>(realtime.tv_sec) * 1000000000 + realtime.tv_nsec
           << ",\"prompt\":" << prompt << ",\"generation\":" << generation
           << ",\"repetition\":" << repetition << ",\"user_us\":" << microseconds(usage.ru_utime)
           << ",\"system_us\":" << microseconds(usage.ru_stime)
           << ",\"minor_faults\":" << usage.ru_minflt << ",\"major_faults\":" << usage.ru_majflt
           << ",\"voluntary_switches\":" << usage.ru_nvcsw << ",\"involuntary_switches\":" << usage.ru_nivcsw
           << ",\"max_rss\":" << usage.ru_maxrss
           << ",\"proc_io\":" << quoted(contents("/proc/self/io"))
           << ",\"proc_stat\":" << quoted(contents("/proc/self/stat"))
           << ",\"proc_status\":" << quoted(contents("/proc/self/status"))
           << ",\"proc_cgroup\":" << quoted(contents("/proc/self/cgroup")) << "}" << std::endl;
}
