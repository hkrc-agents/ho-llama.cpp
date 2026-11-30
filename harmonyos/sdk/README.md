# HarmonyOS CPU libllama example

This is an application-integration example and qualification harness, not a
replacement for the upstream `llama.h` ABI. It links the same pinned runner
source and CPU static archives as the HarmonyOS deployment. No server, HTTP,
HNP launcher or OMC engine is involved.

## Ownership and threading

`session_example.cpp` demonstrates these rules:

- Initialize the backend before loading models; free it after all models and
  contexts have been released.
- Keep the model alive for every context that uses it. Independent contexts
  may share that model, but each context has one execution owner. Do not call
  decode concurrently on the same context.
- Run tokenization, prefill, decode, sampling and token-to-piece conversion on
  a native worker, not the ArkUI thread.
- Use the backend abort callback for cooperative cancellation. Discard the
  interrupted context rather than assuming its state was rolled back. A new
  context can reuse the still-live model.
- Let the calling application manage its own background lifecycle. This SDK
  does not borrow the Ollama application's identity or background task.

`harmonyos/sdk-example/` supplies an independent ArkTS/NAPI example. Its system
picker imports a model into that application's private directory; its NAPI
entry dispatches asynchronous native work and rejects a second active job.
It requests no network permission and contains no HNP package.

## Build and test

Use ../../HARMONYOS.md and ../sdk-example/README.md with explicit source, library and SDK inputs. The example handles initialization, context ownership, asynchronous work and cooperative cancellation. Select a local GGUF model through the example app; no weights or generated traces are committed.
Host tests and target compilation do not qualify every model or device. Keep any model-specific numerical reference and experimental mathematical controls outside the platform port.


## Host scheduling and window integration

libllama does not own a HarmonyOS Ability, window, tray, or power permission.
Linking the library cannot grant foreground CPU resources to an arbitrary host.
Use the maintained [SDK example](../sdk-example/README.md) as the host integration:

1. Declare `ohos.permission.BACKGROUND_MANAGER_POWER_SAVE_MODE` in the HAP and
   request `EFFICIENCY_MODE` (1) in `UIAbility.onCreate`, before native work.
   Keep this process request until exit; do not release it on a cached Ability's
   destruction. The API is a request, not an override of user/system policy.
2. Install `InferenceSession` from `onWindowStageCreate`. Route both programmatic
   and UI inference through `await InferenceSession.run(() => generate())`.
   One session covers the complete generation, not each `llama_decode` call.
   Admission waits for a window and verifies the effective non-Nap state before
   starting native computation. Failure is surfaced instead of silently running
   an unverified performance policy.
3. While work is active, restore a minimized window without requesting focus:
   set its focusable property false before restore and keep it false until an
   explicit user interaction. The example restores the original property on a
   real touch. Window visibility and keyboard focus are independent concerns.
4. Cancel native work and dispose the session on destruction. A closing host
   must not leave pending jobs waiting for a nonexistent window. Concurrent
   jobs retain separate lifetimes. This is not background survival protection;
   applications deliberately running hidden must separately arrange the
   appropriate supported continuous task, and still cannot assume foreground
   resources merely from Task Keeping or thread QoS.
5. Never open notification authorization as part of hiding/restoring or request
   admission. An unanswered attached system dialog can regain focus with the
   host. Offer optional notifications through an explicit user settings action.

A tray-attached application uses `UIAbilityContext.showAbility()` for a hidden
Ability; the single-window SDK example restores a minimized window. Choose the
mechanism matching the application's lifecycle instead of copying a tray API
into a regular Ability. No per-token file polling, HDC command, global power-mode
change, or libllama ABI modification is required by this example.

Verify actual native worker placement on each target, not just API return codes.
In particular, avoiding Nap does not itself remove the ordinary background CPU
restriction. Preserve request cancellation and record permission failures, actual
resource groups and global focused-window ownership in device acceptance tests.

See [experimental CPU scheduling](../CPU_SCHEDULING.md) for model-independent active thread limits, dynamic matrix tasks, affinity verification and background/Nap behavior.
