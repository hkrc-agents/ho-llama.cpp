#include <asm/hwcap.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <sys/auxv.h>

#include <dlfcn.h>
#include <stdio.h>
#include "abi.h"

typedef void (*cpu_entry)(void);
typedef cpu_entry const * (*cpu_factory)(unsigned long long);
_Atomic(cpu_entry const *) ggml_ohos_cpu_table;
static pthread_once_t select_once = PTHREAD_ONCE_INIT;

static cpu_entry const * open_backend(const char * name) {
    void * handle = dlopen(name, RTLD_NOW | RTLD_LOCAL);
    if (!handle) return NULL;
    cpu_factory factory = (cpu_factory)dlsym(handle, "ggml_ohos_cpu_entries");
    cpu_entry const * table = factory ? factory(GGML_OHOS_CPU_ABI) : NULL;
    if (!table) dlclose(handle);
    return table;
}

static void select_variant(void) {
    const unsigned long required = HWCAP_CRC32 | HWCAP_ATOMICS | HWCAP_ASIMDDP |
        HWCAP_FPHP | HWCAP_ASIMDHP | HWCAP_ASIMDFHM | HWCAP_ASIMDRDM | HWCAP_JSCVT |
        HWCAP_FCMA | HWCAP_LRCPC | HWCAP_ILRCPC | HWCAP_FLAGM;
    const unsigned long required2 = HWCAP2_I8MM | HWCAP2_BF16 | HWCAP2_FRINT | HWCAP2_FLAGM2;
    const char * force = getenv("GGML_OHOS_FORCE_PORTABLE");
    const int supported = !(force && strcmp(force, "1") == 0) &&
        (getauxval(AT_HWCAP) & required) == required &&
        (getauxval(AT_HWCAP2) & required2) == required2;
    cpu_entry const * table = supported ? open_backend("libggml-ohos-tuned.so") : NULL;
    if (!table) table = open_backend("libggml-ohos-portable.so");
    if (!table) {
        fputs("Unable to load a compatible HarmonyOS GGML CPU backend\n", stderr);
        abort();
    }
    atomic_store_explicit(&ggml_ohos_cpu_table, table, memory_order_release);
}

void ggml_ohos_cpu_select(void) {
    pthread_once(&select_once, select_variant);
}
