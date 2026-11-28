# Self-contained HarmonyOS CPU SDK example

This downstream HAP embeds libllama in its own process, with no HNP or network
permissions. It does not use Ollama's HAP or a private experiment as a template.
The icon is an original geometric example asset, not the Ollama trademark.

## Build

Copy this directory and its sibling `sdk/` together. Supply an already qualified
x86_64 OHOS static-library build and matching source checkout explicitly:

```bash
python3 build.py --source /path/to/llama-source \
  --expected-commit <full-commit> --libraries /path/to/ohos-static-build \
  --tools /path/to/command-line-tools/bin --java /path/to/jdk17 \
  --out /path/to/new-output
```

The builder serializes runtime/HAP work, records source/archive hashes, rejects
input changes during compilation, retains tool logs, and emits `identity.json`
and `sdk-example.hap`. Outputs must be outside the supplied source/library trees.
`--sdk-root` selects the SDK root containing `default/` when it is not the tools'
sibling `sdk/`. `--resume` requires the exact build ownership marker; arbitrary
old experimental staging directories are rejected. It does not qualify
arbitrary archives or reproduce their upstream build; matching commit alone is
not proof of their provenance. No SDK, compiler, weight, or certificate is bundled.

The default remains x86_64/API23. An explicit `--arch arm64` selects an isolated
arm64-v8a build; supply matching ARM64 archives, never the default x86 libraries.
The builder checks actual HAP native ELF architecture and binds ARM64 retry
ownership separately. Build success is not ARM64 runtime, retail signing,
model accuracy, or long-running lifecycle qualification.
The native example's ownership and cancellation contract is in [SDK notes](../sdk/README.md).

The application requests power mode1 from `EntryAbility.onCreate`. Native work
waits for that startup request, and the process keeps the request until exit.
Destroying an Ability cancels SDK work but does not reset the process policy.
This request is separate from continuous-task protection and does not promise
unlimited background lifetime. A shell-launched CLI does not receive an ArkTS
application policy merely by linking libllama.

Each native SDK suite retains `native.log` in its exclusive run directory and
restores the previous llama logger on exit, including failures. This is diagnostic
logging in the example harness; it does not change libllama's public ABI or math.


## Inference admission

`InferenceSession` is the host-side integration point used by both EntryAbility's
programmatic run and the UI button. It waits for window creation, verifies power
mode1 with a fresh readback, restores minimization while work is active, and keeps
automatically restored windows nonfocusable until user interaction. Exceptions,
cancellation and overlapping jobs release their own active counts. Ability
teardown cancels native work and rejects pending admission. It never resets the
process power request during cached Ability destruction.

See [host scheduling and window integration](../sdk/README.md#host-scheduling-and-window-integration)
for the required permission, visibility/focus distinction, tray versus regular
window mechanisms and the limits of Task Keeping/QoS. The example does not open
notification permission dialogs or silently change the global power mode.

Regression tests (external TypeScript compiler required):

```sh
TYPESCRIPT_JS=/path/to/typescript.js node harmonyos/tests/test_process_power_policy.cjs
TYPESCRIPT_JS=/path/to/typescript.js node harmonyos/tests/test_inference_session.cjs
```
