import { UIAbility, Want } from '@kit.AbilityKit';
import { window } from '@kit.ArkUI';
import sdk from 'libpicosdk.so';
import { InferenceSession } from '../services/InferenceSession';
import { ProcessPowerPolicy } from '../services/ProcessPowerPolicy';
export default class EntryAbility extends UIAbility {
  private generation: number = 0;
  private startupPower: Promise<void> = Promise.resolve();
  private async dispatch(want: Want): Promise<void> {
    if (want.parameters?.['action'] === 'cancel') { this.generation++; sdk.cancel(); return; }
    const id = want.parameters?.['runId'];
    if (typeof id !== 'string' || !/^[0-9a-f]{32}$/.test(id)) return;
    const generation = ++this.generation;
    await this.startupPower;
    await ProcessPowerPolicy.request();
    if (generation !== this.generation) return;
    AppStorage.setOrCreate('sdkReport', 'Running: ' + id);
    try {
      InferenceSession.run(() => sdk.run(this.context.filesDir, id)).then((report: string) => {
        AppStorage.setOrCreate('sdkReport', report);
      }).catch((error: Error) => { AppStorage.setOrCreate('sdkReport', String(error)); });
    } catch (error) { AppStorage.setOrCreate('sdkReport', String(error)); }
  }
  onCreate(want: Want): void {
    this.startupPower = ProcessPowerPolicy.request();
    this.dispatch(want);
  }
  onForeground(): void { ProcessPowerPolicy.request(); }
  onNewWant(want: Want): void { this.dispatch(want); }
  onDestroy(): void { this.generation++; sdk.cancel(); InferenceSession.dispose(); }
  onWindowStageCreate(stage: window.WindowStage): void { InferenceSession.install(stage); stage.loadContent('pages/Index'); }
}
