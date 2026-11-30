"""Apply the maintained optional CPU scheduling policy to a pinned runner."""
from pathlib import Path
import shutil
import subprocess


def prepare(source, adapter):
    source, adapter = Path(source).resolve(), Path(adapter).resolve()
    patch = adapter / 'cpu-policy.patch'
    reverse = subprocess.run(['git', 'apply', '--reverse', '--check', str(patch)], cwd=source, capture_output=True)
    if reverse.returncode:
        subprocess.run(['git', 'apply', '--check', str(patch)], cwd=source, check=True, capture_output=True)
        subprocess.run(['git', 'apply', str(patch)], cwd=source, check=True)
    header = adapter.parent / 'ggml/src/ggml-cpu/harmony-policy.h'
    destination = source / 'ggml/src/ggml-cpu/harmony-policy.h'
    if header != destination:
        shutil.copyfile(header, destination)
