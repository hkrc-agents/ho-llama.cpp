# ho-llama.cpp: HarmonyOS PC CPU port

Official llama.cpp fork with the maintained HarmonyOS affinity/portability fix applied,
SDK examples, native-child entry, HTTP CA-directory support and portable CPU build tools.
The upstream API and model mathematics are retained. No fused NPU model integration is included.
[Supported build paths](harmonyos/STATUS.md)

## Standalone CPU tools and SDK

Requires Linux/WSL, Git, Python 3.10+, CMake, Ninja or Make, a host C/C++ compiler for tests,
and the external official HarmonyOS native SDK. No Ollama checkout is needed for this build.
Run the examples from the repository root. Put outputs in fresh subdirectories
of the Git-ignored `build/` or `target/`.

```bash
python3 harmonyos/tools/build_cpu.py \
  --sdk /path/to/sdk/default/openharmony/native \
  --arch x86_64 --out "$PWD/build/harmonyos-x86_64" --jobs 4
# Use --arch arm64 for ARM64 cross compilation.
# Optional --native-child builds the standalone official native-child entry too.
python3 -m unittest discover -s harmonyos/native-server/tests -v
```

Outputs: `build/bin/` CPU CLI/server/bench/quantize and bounded tests, `sdk/include/`,
`sdk/lib/`, and `identity.json` with binary hashes. This minimal standalone recipe has
HTTPS and subprocess routing disabled. Build success is not device numerical qualification.
The standalone native-child entry is optional; it has no application-specific service manager dependency. Do not infer a new public libllama ABI from the SDK wrapper examples.

## ARM64 CPU instruction selection

The default ARM64 HarmonyOS recipe builds a baseline-ISA CPU dispatcher,
`libggml-base.so` and two alternative CPU modules,
`libggml-ohos-portable.so` and `libggml-ohos-tuned.so`.
The first CPU call checks HWCAP/HWCAP2, validates the module ABI and retains the
selected module for the life of the process. The tuned module uses X90-qualified
Arm instructions while keeping GGML Q8_0 block scales. The portable module is
selected when capabilities are missing or the tuned module cannot be loaded.

The standalone tools, libllama SDK and Ollama build use the same CPU release
flags from `harmonyos/tools/prepare_cpu_policy.py`. Ollama starts its packaged
`lib/ollama/llama-server` as its GGUF runner; the app can also launch that
executable as an independent service. On ARM64 the GGML thread pool selects
managed scheduling by default in all three paths. The host can cap its thread
count and set `GGML_HARMONY_SCHED=off` to disable the resource-aware policy.

Standalone ARM64 builds and the Ollama runner enable KleidiAI for eligible BF16
matrix multiplications by default. The first build fetches KleidiAI v1.24.0.
At model load the backend checks the CPU's BF16 capability before packing
weights. Other weight formats use GGML, including Q8_0 with its K32 scales.
Set `GGML_KLEIDIAI_BF16=0` before starting the process for a GGML comparison,
or pass `--no-kleidiai` to the standalone builder to omit the library.

The tuned module reads compact Q5 weights directly during batched matrix
multiplication. For Q5_0 and Q5_1 it expands K32 blocks into registers and
uses I8MM on chunks divisible by four output rows and eight activation rows.
Q5_1 includes its block minimum times the scaled activation sum. Single-token
decode and other chunk shapes use the existing GGML dot kernels. Q5_K uses
the existing compact Q5_K/Q8_K interleaved kernels, including the per-group
scale and minimum. Dispatch uses the individual tensor type in mixed GGUFs.

To verify mixed-file dispatch on a device, use
`harmonyos/tests/check_q5_mixed.py instrument` on disposable copies of
`ggml-cpu.c` and `repack.cpp` for the tuned test backend. Run pp512 with a Q4_K_M file
containing Q5 projections and pass its GGUF and captured stderr to `check`
with `--require` for the expected weight names. Run the same backend on a
Q4_K_M without Q5 tensors using `check --negative`. Use the release backend
for timings.

Package all three shared libraries with the executable or SDK application.
Set `GGML_OHOS_FORCE_PORTABLE=1` before starting a process to exercise fallback.
An explicit `--cpu-arch` still builds a single target-specific backend.
Use `GGML_OHOS_PORTABLE_ONLY=ON` for a portable-only CMake build.

With `HARMONY_NATIVE_SDK` pointing to the native SDK,
`python3 harmonyos/tests/test_cpu_isa.py` checks capability selection, forced
fallback, load failure and one-time initialization.

Use the managed thread heuristic for routine throughput benchmarks
(`GGML_HARMONY_SCHED=managed`). The thread argument is a ceiling. The heuristic
uses the current physical-core count minus two in the foreground and the
available physical-core count in the background, with a minimum of one.
Use fixed thread counts for targeted regression comparisons.

## ArkTS/NAPI SDK example

```bash
python3 harmonyos/sdk-example/build.py \
  --source "$PWD" --expected-commit "$(git rev-parse HEAD)" \
  --libraries "$PWD/build/harmonyos-x86_64/build" \
  --tools /path/to/command-line-tools/bin --java /path/to/jdk17 \
  --sdk-root /path/to/sdk --arch x86_64 --out "$PWD/build/harmonyos-sdk-example"
```

The SDK example is self-contained and requires no Ollama HAP, old experiment template,
NPU SDK or weights in Git. Personal signing is external. See [SDK ownership notes](harmonyos/sdk/README.md) for the threading and cancellation contract.

## Matched Ollama runner

Ollama adds its own compatibility/model/clef sources to the pinned llama.cpp base. That
composition belongs to [ho-ollama](https://github.com/hkrc-agents/ho-ollama), whose
`harmonyos/tools/build_runtime.py` accepts this checkout explicitly as `--llama-port`
and `--runner-objects`. These sources are not disguised as generic llama.cpp portability.
Keep the tested base pin until a newer source has been independently qualified.

Upstream LICENSE, contributor instructions and history remain intact. Future upstream
submissions require human review; this fork publication does not submit a PR.

## External tools and device startup check

Install the SDK using the [official command-line tools instructions](https://developer.huawei.com/consumer/en/doc/harmonyos-guides/ide-commandline-get). Keep SDK distributions and generated binaries outside tracked source. The build script accepts the installed native SDK explicitly.

```bash
python3 harmonyos/tools/device_smoke.py --hdc /path/to/hdc --target DEVICE_SERIAL \
  --binary "$PWD/build/harmonyos-x86_64/build/bin/llama-cli" \
  --out "$PWD/build/harmonyos-device-smoke"
```

This opt-in check stages only that binary in a unique temporary directory, invokes --help and cleans its own files. It does not load a model or establish application permissions, numerical accuracy or performance.

## CPU benchmark measurement

Use the [CPU benchmark diagnostics](harmonyos/tools/README_bench_diagnostics.md) to record application energy mode, thread QoS, power state and actual CPU placement when investigating performance variance. These controls are separate from NNRT performance modes.


## Application-process power policy

The SDK example declares `ohos.permission.BACKGROUND_MANAGER_POWER_SAVE_MODE`.
Its `ProcessPowerPolicy` requests `EFFICIENCY_MODE` (value 1, request staying out
of power-save mode) in onCreate for its own PID. Native dispatch waits for
that startup request before starting native work; it also reapplies on returning
to the foreground. `DEFAULT_MODE` (2) is available for explicit release; the
example keeps its request until the OS destroys the process, including cached
UIAbility recreation. Ability destruction still cancels SDK work. Call early, before
focus loss or minimization; requesting after Nap has started is not a reliable
immediate recovery mechanism. This is separate from worker QoS and continuous
tasks, and does not provide background-lifetime protection on its own.

The helper queries `isPowerSaveMode`, exposes its own-process diagnostic in the
example UI. Startup records failures; `InferenceSession` checks the effective
state and blocks a new inference job when it cannot verify non-Nap operation.
A successful request is
not a performance guarantee. User policy or system scheduling may reject or
limit it. No HDC command or global power-mode change is used by the application.
The request is process-scoped: standalone CLI/server processes do not obtain it
merely by linking libllama. Native child coverage requires separate qualification.

The helper has host-side behavior tests, run with an external TypeScript compiler:

```sh
TYPESCRIPT_JS=/path/to/typescript/lib/typescript.js \
  node harmonyos/tests/test_process_power_policy.cjs
```

These tests check own-PID scope, request/release ordering, effective-state warnings
and recovery after a rejected request. They do not qualify a newly built HAP or
a different device's scheduler. SDK source staging allows only this power
permission; network permissions and HNP packages remain rejected.

For host-managed window restoration, concurrent job ownership and cancellation,
see [SDK host scheduling integration](harmonyos/sdk/README.md#host-scheduling-and-window-integration).

See [experimental CPU scheduling](harmonyos/CPU_SCHEDULING.md) for model-independent active thread limits, dynamic matrix tasks, affinity verification and background/Nap behavior.
