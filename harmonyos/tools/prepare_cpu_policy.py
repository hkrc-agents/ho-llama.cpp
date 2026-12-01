"""Apply the maintained optional CPU scheduling policy to a pinned runner."""
from pathlib import Path
import shutil
import subprocess


def cpu_release_flags(arch, disable_kleidiai=False):
    """Shared CPU build contract for standalone libllama and the Ollama runner."""
    if arch not in ('arm64', 'x86_64'):
        raise ValueError(f'Unsupported HarmonyOS CPU architecture: {arch}')
    bf16 = 'ON' if arch == 'arm64' and not disable_kleidiai else 'OFF'
    flags = ['-DBUILD_SHARED_LIBS=OFF', '-DGGML_NATIVE=OFF', '-DGGML_OPENMP=OFF',
             '-DGGML_BLAS=OFF', '-DGGML_LTO=OFF', '-DGGML_BACKEND_DL=OFF',
             '-DGGML_CPU_REPACK=ON', f'-DGGML_CPU_KLEIDIAI={bf16}',
             f'-DGGML_OHOS_KLEIDIAI_BF16_ONLY={bf16}']
    if arch == 'x86_64':
        flags.extend(f'-DGGML_{feature}=OFF' for feature in ('AVX', 'AVX2', 'FMA', 'F16C', 'SSE42'))
    return flags


def prepare(source, adapter):
    source, adapter = Path(source).resolve(), Path(adapter).resolve()
    for name in ('cpu-policy.patch', 'q5-i8mm.patch'):
        patch = adapter / name
        reverse = subprocess.run(['git', 'apply', '--reverse', '--check', str(patch)], cwd=source, capture_output=True)
        if reverse.returncode:
            subprocess.run(['git', 'apply', '--check', str(patch)], cwd=source, check=True, capture_output=True)
            subprocess.run(['git', 'apply', str(patch)], cwd=source, check=True)
    for name in ('harmony-policy.h', 'harmony-q5.h'):
        header = adapter.parent / 'ggml/src/ggml-cpu' / name
        destination = source / 'ggml/src/ggml-cpu' / name
        if header != destination:
            shutil.copyfile(header, destination)
