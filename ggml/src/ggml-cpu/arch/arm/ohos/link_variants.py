"""Generate the baseline ABI trampolines and the private backend entry table."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('output', 'cpu-header', 'template'):
        parser.add_argument('--' + name, required=True, type=Path)
    args = parser.parse_args()
    header = re.sub(r'//[^\n]*', '', args.cpu_header.read_text())
    names = sorted(set(re.findall(r'\b(ggml_\w+)\s*\(', header)) - {'ggml_threadpool_get_n_threads'})
    generation = hashlib.sha256(('\n'.join(names) + header).encode()).hexdigest()[:16]
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output/'abi.h').write_text(
        f'#define GGML_OHOS_CPU_ABI 0x{generation}ULL\n#define GGML_OHOS_CPU_COUNT {len(names)}\n')
    entries = ''.join(f'GGML_OHOS_ENTRY {name}, {i * 8}\n' for i,name in enumerate(names))
    (args.output/'dispatch.c').write_text('__asm__(' + json.dumps(args.template.read_text() + '\n' + entries) + ');\n')
    pointers = ''.join(f'    (void (*)(void)) {name},\n' for name in names)
    (args.output/'backend.c').write_text(
        '#include "ggml-cpu.h"\n#include "abi.h"\n\n'
        'static void (*const entries[])(void) = {\n' + pointers + '};\n\n'
        '__attribute__((visibility("default")))\n'
        'void (*const * ggml_ohos_cpu_entries(unsigned long long abi))(void) {\n'
        '    return abi == GGML_OHOS_CPU_ABI ? entries : 0;\n}\n')


if __name__ == '__main__':
    main()
