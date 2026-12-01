"""Apply the maintained optional CPU scheduling policy to a pinned runner."""
from pathlib import Path
import shutil
import subprocess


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
