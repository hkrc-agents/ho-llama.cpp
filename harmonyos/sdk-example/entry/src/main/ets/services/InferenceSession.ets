import { window } from '@kit.ArkUI';
import { ProcessPowerPolicy } from './ProcessPowerPolicy';

// Host integration, not a libllama API. One lease covers a complete generation.
export class InferenceSession {
  private static stage: window.WindowStage | undefined = undefined;
  private static closed: boolean = false;
  private static epoch: number = 0;
  private static waiting: Array<(error?: Error) => void> = [];
  private static active: number = 0;
  private static minimized: boolean = false;
  private static savedFocusable: boolean | undefined = undefined;
  private static restoring: Promise<void> | undefined = undefined;
  static install(stage: window.WindowStage): void {
    InferenceSession.closed = false;
    InferenceSession.savedFocusable = undefined;
    InferenceSession.minimized = false;
    InferenceSession.stage = stage;
    stage.getMainWindowSync().on('windowStatusChange', (status: window.WindowStatusType) => {
      if (InferenceSession.stage !== stage) return;
      InferenceSession.minimized = status === window.WindowStatusType.MINIMIZE;
      if (InferenceSession.minimized && InferenceSession.active > 0) {
        InferenceSession.ensureVisible().catch((error: Error) => AppStorage.setOrCreate('sdkReport', String(error)));
      }
    });
    for (const ready of InferenceSession.waiting) ready();
    InferenceSession.waiting = [];
  }
  private static async ensureVisible(): Promise<void> {
    if (InferenceSession.closed) throw new Error('SDK host closed');
    if (!InferenceSession.stage) await new Promise<void>((resolve, reject) => {
      InferenceSession.waiting.push((error?: Error) => { if (error) reject(error); else resolve(); });
    });
    await ProcessPowerPolicy.require();
    if (!InferenceSession.minimized || !InferenceSession.stage) return;
    if (InferenceSession.restoring) return InferenceSession.restoring;
    const stage = InferenceSession.stage;
    const epoch = InferenceSession.epoch;
    const main = stage.getMainWindowSync();
    const original = main.getWindowProperties().focusable;
    const operation = (async (): Promise<void> => {
      await main.setWindowFocusable(false);
      try {
        await main.restore();
        if (InferenceSession.stage !== stage || InferenceSession.epoch !== epoch) throw new Error('SDK host closed');
        if (InferenceSession.savedFocusable === undefined) InferenceSession.savedFocusable = original;
        InferenceSession.minimized = false;
      } catch (error) {
        await main.setWindowFocusable(original);
        throw new Error(String(error));
      }
    })();
    InferenceSession.restoring = operation;
    try { await operation; } finally { InferenceSession.restoring = undefined; }
  }
  static async userOpen(): Promise<void> {
    if (!InferenceSession.stage || InferenceSession.savedFocusable === undefined) return;
    await InferenceSession.stage.getMainWindowSync().setWindowFocusable(InferenceSession.savedFocusable);
    InferenceSession.savedFocusable = undefined;
  }
  static dispose(): void {
    InferenceSession.closed = true;
    InferenceSession.epoch++;
    InferenceSession.stage = undefined;
    InferenceSession.savedFocusable = undefined;
    InferenceSession.minimized = false;
    for (const waiting of InferenceSession.waiting) waiting(new Error('SDK host closed'));
    InferenceSession.waiting = [];
  }
  static async run(work: () => Promise<string>): Promise<string> {
    const epoch = InferenceSession.epoch;
    InferenceSession.active++;
    try {
      await InferenceSession.ensureVisible();
      if (epoch !== InferenceSession.epoch) throw new Error('SDK host closed');
      return await work();
    }
    finally { InferenceSession.active--; }
  }
}
