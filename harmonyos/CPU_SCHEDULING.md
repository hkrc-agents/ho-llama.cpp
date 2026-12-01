# HarmonyOS CPU scheduling

The policy is independent of model names. It applies to CPU computation in libllama and, through the maintained runner adapter, Ollama. Other platforms retain their existing behavior. HarmonyOS ARM64 selects the managed policy when the host leaves the setting unset.

Set `GGML_HARMONY_SCHED` before starting inference:

| Value | Behavior |
| --- | --- |
| unset on ARM64 or `managed` | Foreground physical-core limit minus two, background physical-core limit, adjusted at graph boundaries |
| `off` | Existing thread counts and task granularity |
| `balanced` | More independently claimed matrix row tasks, including CPU repack |
| `adaptive` | Balanced tasks plus resource-aware active thread limits |
| `auto` | Balanced tasks plus bounded timing-based selection inside current resource limits |

Configured decode and batch thread counts remain upper bounds. The context distinguishes batched graphs from single-token graphs. Prefill uses up to the permitted logical CPU count. Decode starts from the sum of permitted physical-core capacities divided by the largest permitted capacity, rounded up and capped by the configured count. This is a topology heuristic, not a claim of optimal memory-bandwidth utilization. Compare it with explicit thread settings for the intended workloads.

`auto` uses capacities to seed candidates, then measures actual synchronous CPU graph time. It compares at most three thread counts per stable graph shape: the allowed ceiling, the capacity estimate and a smaller power-of-two candidate. The first graph is excluded as a cold sample; each candidate gets three samples. A switch requires at least a 3% reduction in median time. Four bounded cache entries preserve repeated Prefill/Decode shapes. Resource masks and cgroup identity are part of the key. Observed background/Nap groups restrict the candidate ceiling to the capacity estimate before exploration, including batched graphs; they do not first probe a potentially oversubscribed logical-CPU count. A changed resource key starts new calibration; stable shapes are reconsidered after 256 uses. The search is bounded and does not claim a global optimum. Initial calibration and periodic probes have a real cost, included in ordinary execution. Set `GGML_HARMONY_TRACE=1` only for diagnostics to log completed choices. This path uses the maintained pthread backend with OpenMP disabled.

Set `GGML_HARMONY_SCHED=physical` to cap active threads at the number of distinct physical cores in the current allowed CPU mask, for both Prefill and Decode. Each SMT sibling group represented in the mask counts once, even if only one sibling is available. The configured thread count remains an upper bound.

Set `GGML_HARMONY_SCHED=managed` to apply the foreground rule at each CPU graph boundary. For the `top-app` and `foreground-app` CPU groups, the ceiling is `max(1, physical cores - 2)`. Other groups use the physical core count. Both limits also respect the configured thread count. This mode controls a single CPU graph and is independent of model and request count.

Ollama and the llama-server Router publish separate snapshots of dispatched requests. Each row contains the child port, its assigned request count, and the service-wide assigned request count. The CPU backend reads the current snapshot at a graph boundary and uses `max(1, floor(local_budget * child_requests / service_requests))`, bounded by the configured thread count and pool capacity. Requests waiting for a slot after assignment to a child count toward its share. Requests waiting for assignment remain outside the count. A missing snapshot or an absent child entry leaves the local resource ceiling in effect.

A graph boundary is the adjustment point. The runtime intersects the caller's actual affinity with its current `Cpus_allowed_list`; background and Nap resource restrictions are not inferred from window labels. CPU counts, SMT sibling groups and capacities come from the running device. Missing capacities receive conservative equal weighting. Failure to obtain a usable resource mask preserves the configured count. No Nap state is deliberately enabled by the runtime.

The thread pool remains resident. Fewer active workers do not cause pool destruction or change model tensors. Smaller matrix tasks reuse the existing atomic task queue. All workers use the same kernels and dynamically claim additional tasks; faster workers can complete more tasks. Existing layout alignment and NUMA exclusions remain in effect. This does not replace every statically partitioned operation in ggml.

Explicit CPU masks use the HarmonyOS syscall interface and verify the returned mask. A failed or changed mask is reported, with restoration of the previous mask after an unsuccessful readback. A successful readback is not a guarantee that the system will preserve affinity later. No automatic preference for particular CPU IDs or forced core binding is enabled. Read the actual allowed masks when validating a binding strategy. On HPR-W72, `getcpu` and `/proc` processor indices differ; do not use their numeric equality as a binding test.

The launcher policy, Task Keeping, thread QoS, CPU affinity and resource-aware scheduling are separate mechanisms. A libllama host can remain background or Nap despite correct computation. The CPU policy must tolerate those states; it cannot grant resources withheld by the OS. API calls that keep a managed application out of Nap do not replace resource checks.

Build with an explicitly qualified ISA when needed:

```sh
python3 harmonyos/tools/build_cpu.py --sdk "$HARMONY_NATIVE_SDK" --arch arm64 --cpu-arch "$QUALIFIED_ARM_ISA" --out "$PWD/build/cpu-policy" --jobs 4
python3 -m unittest discover -s harmonyos/tests -v
```

Do not assume that every device or every permitted core supports the build machine's ISA. `--cpu-arch` does not perform runtime feature dispatch. The existing default remains portable to the configured target baseline. BF16 kernel implementation is a separate optimization from this scheduling policy.

On HarmonyOS ARM64, standalone builds and the Ollama runner enable packed KleidiAI BF16 weights by default on devices reporting `HWCAP2_BF16`. Eligible contiguous BF16 weights with FP32 activations use Neon DOT for single-row projections and Neon MMLA for batches. Both share a packed weight layout, use the GGML worker queue for output columns and accumulate into FP32 outputs. Set `GGML_KLEIDIAI_BF16=0` before process startup to use GGML for BF16. Devices without BF16 support and other weight types use GGML.

On HPR-W72, retain GGML's Arm Neon path for FP16, including decode. The existing KleidiAI FP16 dispatch requires SME2, which was unavailable in the device test. Consider a separate FP16 Neon GEMM candidate only after same-model prefill, decode and numerical comparisons. The device experiment uses BLAS disabled.
