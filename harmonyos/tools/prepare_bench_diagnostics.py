"""Build a benchmark observer without changing its timed computation."""
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import subprocess


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError("Benchmark timing boundaries have changed")
    return text.replace(before, after)


def prepare(source, build, output):
    output.mkdir(parents=True, exist_ok=False)
    original = source / "tools/llama-bench/llama-bench.cpp"
    text = original.read_text()
    declaration = 'extern "C" void harmony_bench_event(const char *, int, int, int);'
    text = declaration + "\n" + text
    text = replace_once(text, "        // warmup run",
                        '        harmony_bench_event("warmup_begin", t.n_prompt, t.n_gen, -1);\n        // warmup run')
    text = replace_once(text, "        for (int i = 0; i < params.reps; i++) {",
                        '        harmony_bench_event("warmup_end", t.n_prompt, t.n_gen, -1);\n'
                        "        for (int i = 0; i < params.reps; i++) {")
    text = replace_once(text, "            uint64_t t_start = get_time_ns();",
                        '            harmony_bench_event("sample_begin", t.n_prompt, t.n_gen, i);\n'
                        "            uint64_t t_start = get_time_ns();")
    text = replace_once(text, "            t.samples_ns.push_back(t_ns);",
                        '            t.samples_ns.push_back(t_ns);\n'
                        '            harmony_bench_event("sample_end", t.n_prompt, t.n_gen, i);')
    modified = output / "llama-bench.cpp"
    restored = "".join(line for line in text.splitlines(keepends=True)
                       if line.strip() != declaration and not line.lstrip().startswith("harmony_bench_event("))
    if restored != original.read_text():
        raise ValueError("Observer changed original benchmark computation")
    modified.write_text(text)
    flags_path = build / "tools/llama-bench/CMakeFiles/llama-bench-impl.dir/flags.make"
    flags = {}
    for line in flags_path.read_text().splitlines():
        if " = " in line:
            key, value = line.split(" = ", 1)
            flags[key] = shlex.split(value)
    compiler = next(line.split(" with ", 1)[1] for line in flags_path.read_text().splitlines()
                    if line.startswith("# compile CXX with "))
    toolchain = Path(compiler).parent
    sysroot = toolchain.parent.parent / "sysroot"
    options = (["--target=aarch64-linux-ohos", "--sysroot=" + str(sysroot)] +
               flags["CXX_DEFINES"] + flags["CXX_INCLUDES"] + flags["CXX_FLAGS"])
    observer = source / "harmonyos/tools/bench_diagnostics.cpp"
    commands = []
    for path in (modified, observer):
        target = output / (path.stem + ".o")
        cmd = [compiler, *options, "-c", str(path), "-o", str(target)]
        commands.append(cmd)
        subprocess.run(cmd, check=True, timeout=180)
    archive = output / "libllama-bench-observed.a"
    cmd = [str(toolchain / "llvm-ar"), "rcs", str(archive),
           str(output / "llama-bench.o"), str(output / "bench_diagnostics.o")]
    commands.append(cmd)
    subprocess.run(cmd, check=True, timeout=30)
    files = (original, modified, observer, flags_path, archive)
    receipt = dict(commands=commands, files={
        str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in files})
    (output / "Receipt.json").write_text(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "build", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.build.resolve(), args.output.resolve())
