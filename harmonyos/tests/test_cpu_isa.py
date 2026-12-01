#!/usr/bin/env python3
"""Test the production selector on a host with synthetic ARM HWCAP values."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SELECT = ROOT / 'ggml/src/ggml-cpu/arch/arm/ohos/select.c'

HARNESS = r'''
#include <asm/hwcap.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <sys/auxv.h>

typedef void (*entry)(void);
extern _Atomic(entry const *) ggml_ohos_cpu_table;
void ggml_ohos_cpu_select(void);
static int opened_portable, opened_tuned, closed_tuned;
static void portable(void) {}
static void tuned(void) {}
static entry const portable_table[] = { portable };
static entry const tuned_table[] = { tuned };
static entry const * portable_factory(unsigned long long abi) { return abi == 1 ? portable_table : 0; }
static entry const * tuned_factory(unsigned long long abi) {
    return abi == 1 && !getenv("TUNED_ABI_MISMATCH") ? tuned_table : 0;
}

unsigned long mock_auxv(unsigned long type) {
    return type == AT_HWCAP ? strtoul(getenv("CAPS"), 0, 16) : strtoul(getenv("CAPS2"), 0, 16);
}

void * mock_open(const char * name, int flags) {
    (void)flags;
    if (strcmp(name, "libggml-ohos-tuned.so") == 0) {
        ++opened_tuned;
        return getenv("TUNED_UNAVAILABLE") ? 0 : &opened_tuned;
    }
    if (strcmp(name, "libggml-ohos-portable.so") != 0) abort();
    ++opened_portable;
    return &opened_portable;
}
void * mock_sym(void * handle, const char * name) {
    if (strcmp(name, "ggml_ohos_cpu_entries") != 0) abort();
    return handle == &opened_tuned ? (void *)tuned_factory : (void *)portable_factory;
}
int mock_close(void * handle) {
    if (handle != &opened_tuned) abort();
    ++closed_tuned;
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 3 || ggml_ohos_cpu_table) return 2;
    ggml_ohos_cpu_select();
    ggml_ohos_cpu_select();
    const int tuned_expected = atoi(argv[1]);
    return ggml_ohos_cpu_table != (tuned_expected ? tuned_table : portable_table) ||
        opened_portable != !tuned_expected || opened_tuned != atoi(argv[2]) ||
        closed_tuned != !!getenv("TUNED_ABI_MISMATCH");
}
'''


@unittest.skipUnless(os.environ.get("HARMONY_NATIVE_SDK"), "ARM64 native SDK headers are required")
class SelectorTests(unittest.TestCase):
    def test_dispatch(self):
        sdk = Path(os.environ['HARMONY_NATIVE_SDK'])
        hwcap = sdk / 'sysroot/usr/include/aarch64-linux-ohos/asm/hwcap.h'
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / 'asm').mkdir()
            shutil.copyfile(hwcap, work / 'asm/hwcap.h')
            (work / 'abi.h').write_text('#define GGML_OHOS_CPU_ABI 1ULL\n')
            harness = work / 'harness.c'
            harness.write_text(HARNESS)
            binary = work / 'selector'
            subprocess.run(['cc', '-std=c11', '-pthread', '-I', str(work),
                            '-Dgetauxval=mock_auxv', '-Ddlopen=mock_open', '-Ddlsym=mock_sym',
                            '-Ddlclose=mock_close', str(harness), str(SELECT), '-o', str(binary)], check=True)
            for caps, caps2, forced, failure, expected, attempts in [
                ('ffffffff', 'af381', '0', None, '1', '1'),
                ('ffffffff', 'ad381', '0', None, '0', '0'),
                ('ffefffff', 'af381', '0', None, '0', '0'),
                ('ffffffff', 'af381', '1', None, '0', '0'),
                ('ffffffff', 'af381', '0', 'TUNED_UNAVAILABLE', '0', '1'),
                ('ffffffff', 'af381', '0', 'TUNED_ABI_MISMATCH', '0', '1'),
            ]:
                with self.subTest(caps=caps, caps2=caps2, forced=forced, failure=failure):
                    env = dict(os.environ, CAPS=caps, CAPS2=caps2, GGML_OHOS_FORCE_PORTABLE=forced)
                    env.pop('TUNED_UNAVAILABLE', None)
                    env.pop('TUNED_ABI_MISMATCH', None)
                    if failure:
                        env[failure] = '1'
                    subprocess.run([str(binary), expected, attempts], check=True, env=env)


if __name__ == '__main__':
    unittest.main()
