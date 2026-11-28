# HarmonyOS CPU benchmark diagnostics

Use the same model hashes, CPU libraries, arguments and timing boundaries for all comparisons. CPU tests do not inherit NNRT EXTREME settings.

Before measuring:

- Record device identity, external power, system power mode and thermal state.
- On HarmonyOS PC, check the test application's energy-efficiency setting in Task Manager. For sustained tests, select Energy efficiency > Always off for the test process. This is separate from system performance mode and thread QoS. Restore unrelated system settings after testing.
- Apply the energy policy to the actual benchmark PID and verify it again after process restarts. A setting on an earlier setup process is insufficient evidence for the measured process.
- A TASK_KEEPING continuous task can prevent suspension but is not proof of an App Nap exemption or unrestricted CPU resources.
- Keep the test window active. Record its actual cgroup and allowed CPU list; an Ability foreground callback alone does not prove unrestricted scheduling.
- Stage and hash the model before warmup. Keep installation, model loading and warmup outside the standard llama-bench samples.
- Record every repetition. Do not use an isolated fastest result as steady performance.

The standard supported build is documented in `HARMONYOS.md`. For an existing ARM64 Makefile build containing `llama-bench-impl`, build a separate observer archive:

```sh
python3 harmonyos/tools/prepare_bench_diagnostics.py \
  --source /path/to/ho-llama.cpp \
  --build /path/to/configured-build \
  --output /path/to/new-observer-output
```

The script inserts process snapshots outside the original warmup/sample timing boundaries. It verifies that removing its callbacks reproduces the original benchmark source. It fails if those source boundaries have changed. Link the resulting archive in place of `libllama-bench-impl.a`, retaining the original computation libraries. Set `HARMONY_BENCH_EVENTS` to an owned JSONL output path. Continuous sampling is optional; benchmark-boundary snapshots do not require it.

For an opt-in thread-QoS experiment, `bench_thread_qos.cpp` exports `harmony_bench_worker_start(index)` and `harmony_bench_worker_restore()`. Call the former in the benchmark caller and each newly created compute worker before timed computation. Call restore in the caller before returning it to its host thread pool. Worker threads must end normally after the run. Set `HARMONY_BENCH_QOS_LOG` to an owned JSONL path; optionally set `HARMONY_BENCH_QOS=3` for USER_INITIATED. With no requested level, the helper only observes. Verify successful set/get results for every worker; a successful caller-only change is insufficient. The helper does not change CPU affinity or model arithmetic.

For each benchmark case, preserve:

- `Result.json`: standard llama-bench JSON array with raw sample times;
- `events.jsonl`: native boundary snapshots;
- `ui.jsonl`: application lifecycle observations;
- optional `system.jsonl`: sampled frequency/load records with host observation intervals;
- optional `qos.jsonl`: per-worker QoS results.

```sh
python3 harmonyos/tools/analyze_bench_diagnostics.py \
  --case /path/to/case --out /path/to/Analysis.json --require-no-nap
python3 -m unittest discover -s harmonyos/tests -p test_bench_diagnostics.py -v
```

The analyzer checks the observer clock against the standard samples, reports variability and CPU placement, and rejects observed Nap placement when requested. Boundary observations cannot rule out an unobserved transition between boundaries. Missing live frequency sampling is allowed; missing placement observations do not pass the placement gate. Decreasing process counters are marked invalid rather than interpreted as negative activity.

A streaming read loop measures that loop's payload throughput, not physical DDR traffic. Model tensor bytes multiplied by decode token/s is weight-normalized throughput, also not a DDR hardware counter. Do not claim a fixed DDR frequency or a bandwidth bottleneck from either metric alone.

Official references:

- [Application energy efficiency on HarmonyOS PC](https://consumer.huawei.com/cn/support/content/zh-cn16073742/)
- [Thread QoS API](https://developer.huawei.com/consumer/cn/doc/doccenter-references/api/capi-qos-h/)
- [System power modes](https://developer.huawei.com/consumer/cn/doc/harmonyos-Guides/power-shell/)
