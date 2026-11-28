// SPDX-License-Identifier: MIT
#include <cerrno>
#include <cstdlib>
#include <dlfcn.h>
#include <fstream>
#include <mutex>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

namespace {
using SetQoS = int (*)(int);
using GetQoS = int (*)(int *);
struct Api {
    void *handle = dlopen("libqos.so", RTLD_NOW | RTLD_LOCAL);
    SetQoS set = handle ? reinterpret_cast<SetQoS>(dlsym(handle, "OH_QoS_SetThreadQoS")) : nullptr;
    GetQoS get = handle ? reinterpret_cast<GetQoS>(dlsym(handle, "OH_QoS_GetThreadQoS")) : nullptr;
};
Api api;
std::mutex mutex;
thread_local int original = -1;
thread_local bool changed = false;
}

extern "C" void harmony_bench_worker_start(int index);
extern "C" void harmony_bench_worker_restore();

extern "C" void harmony_bench_worker_start(int index) {
    const char *path = std::getenv("HARMONY_BENCH_QOS_LOG");
    if (!path) return;
    int before = -1, after = -1;
    int get_before = api.get ? api.get(&before) : -ENOSYS;
    const char *requested = std::getenv("HARMONY_BENCH_QOS");
    int set_result = 0;
    int target = requested ? std::atoi(requested) : -1;
    if (requested && target >= 0 && target <= 5) {
        if (!changed) original = before;
        set_result = api.set ? api.set(target) : -ENOSYS;
        changed = changed || set_result == 0;
    }
    int get_after = api.get ? api.get(&after) : -ENOSYS;
    std::lock_guard<std::mutex> lock(mutex);
    const char q = 34;
    std::ofstream out(path, std::ios::app);
    out << "{" << q << "worker" << q << ":" << index
        << "," << q << "tid" << q << ":" << syscall(SYS_gettid)
        << "," << q << "before" << q << ":" << before
        << "," << q << "after" << q << ":" << after
        << "," << q << "requested" << q << ":" << target
        << "," << q << "get_before_rc" << q << ":" << get_before
        << "," << q << "set_rc" << q << ":" << set_result
        << "," << q << "get_after_rc" << q << ":" << get_after
        << "," << q << "nice" << q << ":" << getpriority(PRIO_PROCESS, 0)
        << "}" << std::endl;
}

extern "C" void harmony_bench_worker_restore() {
    if (changed && original >= 0 && api.set) api.set(original);
    changed = false;
}
