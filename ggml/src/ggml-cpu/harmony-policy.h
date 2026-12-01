// SPDX-License-Identifier: MIT
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define HARMONY_CPU_LIMIT 512
struct harmony_topology {
    bool initialized;
    uint64_t resource_key;
    int allowed_count;
    int capacity[HARMONY_CPU_LIMIT];
    int sibling[HARMONY_CPU_LIMIT];
};

static inline uint64_t harmony_poll_rounds(uint32_t poll, int worker, int active) {
    return worker < active ? UINT64_C(1024) * 128 * poll : 0;
}

static inline int harmony_policy_mode(const char * value) {
#if defined(__OHOS__) && defined(__aarch64__)
    if (!value) return 5;
#endif
    return value && strcmp(value, "managed") == 0 ? 5 :
           value && strcmp(value, "physical") == 0 ? 4 :
           value && strcmp(value, "auto") == 0 ? 3 :
           value && strcmp(value, "adaptive") == 0 ? 2 :
           value && strcmp(value, "balanced") == 0 ? 1 : 0;
}

enum harmony_limit_kind { HARMONY_CAPACITY, HARMONY_LOGICAL, HARMONY_PHYSICAL };

static inline int harmony_thread_limit(const struct harmony_topology * topology, const bool * allowed, int requested, int limit_kind) {
    int logical = 0, physical = 0, maximum = 0;
    int64_t capacity = 0;
    for (int cpu = 0; cpu < HARMONY_CPU_LIMIT; ++cpu) {
        if (allowed[cpu] && topology->capacity[cpu] > maximum) maximum = topology->capacity[cpu];
    }
    if (maximum < 1) maximum = 1;
    bool seen[HARMONY_CPU_LIMIT] = { false };
    for (int cpu = 0; cpu < HARMONY_CPU_LIMIT; ++cpu) {
        if (!allowed[cpu]) continue;
        ++logical;
        int group = topology->sibling[cpu];
        if (group < 0 || group >= HARMONY_CPU_LIMIT) group = cpu;
        if (!seen[group]) {
            seen[group] = true;
            ++physical;
            const int weight = topology->capacity[cpu] > 0 ? topology->capacity[cpu] : maximum;
            capacity += weight;
            if (weight > maximum) maximum = weight;
        }
    }
    if (logical == 0 || requested < 1) return requested;
    int limit = limit_kind == HARMONY_PHYSICAL ? physical : logical;
    if (limit_kind == HARMONY_CAPACITY && physical > 0 && maximum > 0) limit = (int) ((capacity + maximum - 1) / maximum);
    if (limit < 1) limit = 1;
    return requested < limit ? requested : limit;
}

static inline int harmony_foreground_thread_limit(int physical) {
    return physical > 2 ? physical - 2 : 1;
}

static inline int harmony_request_share(int budget, uint32_t local, uint32_t total) {
    if (budget < 1 || local == 0 || local > total) return budget;
    const int share = (int)((uint64_t) budget * local / total);
    return share > 0 ? share : 1;
}

static inline int harmony_read_budget(FILE * snapshot, unsigned int key, int budget) {
    char line[128];
    unsigned int child, local, total;
    while (fgets(line, sizeof(line), snapshot)) {
        if (sscanf(line, "%u %u %u", &child, &local, &total) == 3 && child == key) {
            budget = harmony_request_share(budget, local, total);
            break;
        }
    }
    return budget;
}

static inline int harmony_chunk_size(int original, int64_t rows, int64_t columns, int threads) {
    if (threads < 2 || rows < 1 || columns < 1) return original;
    const int64_t extent = rows > columns ? rows : columns;
    int64_t chunk = extent / ((int64_t) threads * 8);
    chunk = chunk / 2 * 2;
    if (chunk < 2) chunk = 2;
    return chunk < original ? (int) chunk : original;
}

static inline bool harmony_parse_cpu_list(const char * text, bool * mask) {
    bool parsed[HARMONY_CPU_LIMIT] = { false };
    bool any = false;
    while (*text == ' ' || *text == '\t') ++text;
    while (*text && *text != '\n') {
        char * end;
        long first = strtol(text, &end, 10);
        if (end == text || first < 0 || first >= HARMONY_CPU_LIMIT) return false;
        text = end;
        long last = first;
        if (*text == '-') {
            last = strtol(text + 1, &end, 10);
            if (end == text + 1 || last < first || last >= HARMONY_CPU_LIMIT) return false;
            text = end;
        }
        for (long cpu = first; cpu <= last; ++cpu) parsed[cpu] = true;
        any = true;
        if (*text == ',') { ++text; if (!*text || *text == '\n') return false; }
        else if (*text && *text != '\n') return false;
    }
    if (any) memcpy(mask, parsed, sizeof(parsed));
    return any;
}

struct harmony_search {
    uint64_t key;
    int candidate[3];
    int count[3];
    int write[3];
    int64_t cost[3][3];
    int size, cursor, best, last, warmup, steady;
};

static inline int64_t harmony_median(const int64_t * values) {
    int64_t a = values[0], b = values[1], c = values[2];
    return a < b ? (b < c ? b : (a < c ? c : a)) : (a < c ? a : (b < c ? c : b));
}

static inline void harmony_search_add(struct harmony_search * search, int threads) {
    if (threads < 1 || search->size == 3) return;
    for (int i = 0; i < search->size; ++i) if (search->candidate[i] == threads) return;
    search->candidate[search->size++] = threads;
}

static inline int harmony_search_choose(struct harmony_search * search, uint64_t key, int maximum, int physical) {
    if (search->key != key || search->size == 0 || search->candidate[0] != maximum || search->steady >= 256) {
        memset(search, 0, sizeof(*search));
        search->key = key;
        search->warmup = 1;
        harmony_search_add(search, maximum);
        harmony_search_add(search, physical < maximum ? physical : maximum);
        int power = 1;
        while (power <= physical / 2) power *= 2;
        if (power == physical) power /= 2;
        harmony_search_add(search, power);
    }
    bool complete = true;
    for (int i = 0; i < search->size; ++i) if (search->count[i] < 3) complete = false;
    search->last = complete ? search->best : (search->cursor % search->size);
    if (search->warmup) search->last = 0;
    return search->candidate[search->last];
}

static inline void harmony_search_record(struct harmony_search * search, int64_t elapsed) {
    if (search->warmup) { search->warmup = 0; return; }
    if (elapsed < 1) elapsed = 1;
    int i = search->last;
    search->cost[i][search->write[i]] = elapsed;
    search->write[i] = (search->write[i] + 1) % 3;
    if (search->count[i] < 3) ++search->count[i];
    ++search->cursor;
    for (int j = 0; j < search->size; ++j) if (search->count[j] < 3) return;
    if (search->steady > 0) { ++search->steady; return; }
    int best = search->best;
    int64_t best_cost = harmony_median(search->cost[best]);
    for (int j = 0; j < search->size; ++j) {
        int64_t cost = harmony_median(search->cost[j]);
        if ((double) cost < (double) best_cost * 0.97) { best = j; best_cost = cost; }
    }
    search->best = best;
    ++search->steady;
}

#ifdef __OHOS__
#include <sched.h>
#include <stdio.h>
#include <sys/syscall.h>
#include <unistd.h>

static inline void harmony_topology_init(struct harmony_topology * topology) {
    if (topology->initialized) return;
    for (int cpu = 0; cpu < HARMONY_CPU_LIMIT; ++cpu) {
        char path[160];
        topology->sibling[cpu] = cpu;
        topology->capacity[cpu] = 0;
        snprintf(path, sizeof(path), "/sys/devices/system/cpu/cpu%d/cpu_capacity", cpu);
        FILE * file = fopen(path, "r");
        int value = 0;
        if (file) {
            if (fscanf(file, "%d", &value) == 1 && value > 0 && value <= 1048576) topology->capacity[cpu] = value;
            fclose(file);
        }
        snprintf(path, sizeof(path), "/sys/devices/system/cpu/cpu%d/topology/thread_siblings_list", cpu);
        file = fopen(path, "r");
        if (file) {
            if (fscanf(file, "%d", &value) == 1 && value >= 0 && value < HARMONY_CPU_LIMIT) topology->sibling[cpu] = value;
            fclose(file);
        }
    }
    topology->initialized = true;
}

static inline int harmony_active_threads(struct harmony_topology * topology, int requested, int limit_kind) {
    topology->allowed_count = 0;
    topology->resource_key = 0;
    cpu_set_t mask;
    CPU_ZERO(&mask);
    if (syscall(SYS_sched_getaffinity, 0, sizeof(mask), &mask) < 0) return requested;
    harmony_topology_init(topology);
    bool allowed[HARMONY_CPU_LIMIT] = { false };
    for (int cpu = 0; cpu < HARMONY_CPU_LIMIT && cpu < CPU_SETSIZE; ++cpu) allowed[cpu] = CPU_ISSET(cpu, &mask);
    char path[128], line[4096];
    snprintf(path, sizeof(path), "/proc/self/task/%ld/status", syscall(SYS_gettid));
    FILE * status = fopen(path, "r");
    if (status) {
        while (fgets(line, sizeof(line), status)) {
            if (strncmp(line, "Cpus_allowed_list:", 18) == 0) {
                bool current[HARMONY_CPU_LIMIT] = { false };
                if (harmony_parse_cpu_list(line + 18, current)) {
                    for (int cpu = 0; cpu < HARMONY_CPU_LIMIT; ++cpu) allowed[cpu] = allowed[cpu] && current[cpu];
                }
                break;
            }
        }
        fclose(status);
    }
    uint64_t key = UINT64_C(1469598103934665603);
    for (int cpu = 0; cpu < HARMONY_CPU_LIMIT; ++cpu) {
        key = (key ^ (uint64_t) allowed[cpu]) * UINT64_C(1099511628211);
        if (allowed[cpu]) ++topology->allowed_count;
    }
    topology->resource_key = key;
    return harmony_thread_limit(topology, allowed, requested, limit_kind);
}

static inline int harmony_service_share(int budget) {
    const char * path = getenv("GGML_HARMONY_BUDGET_FILE");
    const char * id = getenv("GGML_HARMONY_BUDGET_ID");
    if (!path || !id) return budget;
    char * end;
    const unsigned long key = strtoul(id, &end, 10);
    if (end == id || *end || key == 0 || key > 65535) return budget;
    FILE * snapshot = fopen(path, "r");
    if (!snapshot) return budget;
    budget = harmony_read_budget(snapshot, (unsigned int) key, budget);
    fclose(snapshot);
    return budget;
}

static inline int harmony_managed_threads(struct harmony_topology * topology, int requested) {
    const int physical = harmony_active_threads(topology, HARMONY_CPU_LIMIT, HARMONY_PHYSICAL);
    if (topology->allowed_count == 0) return requested;

    FILE * group = fopen("/proc/self/cgroup", "r");
    bool foreground = false;
    if (group) {
        char line[4096];
        while (fgets(line, sizeof(line), group)) {
            if (strcmp(line + strcspn(line, ":"), ":cpuset:/top-app\n") == 0 ||
                strcmp(line + strcspn(line, ":"), ":cpuset:/foreground-app\n") == 0) {
                foreground = true;
                break;
            }
        }
        fclose(group);
    }
    const int limit = harmony_service_share(foreground ? harmony_foreground_thread_limit(physical) : physical);
    return requested < limit ? requested : limit;
}

static inline uint64_t harmony_group_key(uint64_t key, bool * constrained) {
    FILE * group = fopen("/proc/self/cgroup", "r");
    *constrained = false;
    if (group) {
        char line[4096];
        while (fgets(line, sizeof(line), group)) {
            if (strstr(line, ":cpuset:/background") || strstr(line, ":cpuset:/nap-")) *constrained = true;
            for (const char * ch = line; *ch; ++ch) key = (key ^ (uint64_t) (unsigned char) *ch) * UINT64_C(1099511628211);
        }
        fclose(group);
    }
    return key;
}
#endif
