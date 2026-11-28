// Run with TYPESCRIPT_JS=/path/to/typescript.js node <this-file>.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ts = require(process.env.TYPESCRIPT_JS || 'typescript');
const source = path.resolve(__dirname, '../sdk-example/entry/src/main/ets/services/ProcessPowerPolicy.ets');
function load(api) {
    const states = [];
    const warnings = [];
    const code = fs.readFileSync(source, 'utf8').replace(/^import .*;$/gm, '');
    const output = ts.transpileModule(code, {
        compilerOptions: { target: ts.ScriptTarget.ES2018, module: ts.ModuleKind.CommonJS }
    }).outputText;
    const context = { exports: {}, process: { pid: 123 }, backgroundProcessManager: api,
        AppStorage: { setOrCreate: (_, value) => states.push(value), get: () => states.at(-1) },
        hilog: { info: () => {}, warn: (...args) => warnings.push(args) } };
    vm.runInNewContext(output, context);
    return { policy: context.exports.ProcessPowerPolicy, states, warnings };
}
async function main() {
    const calls = [];
    const api = { PowerSaveMode: { EFFICIENCY_MODE: 1, DEFAULT_MODE: 2 },
        setPowerSaveMode: async (pid, mode) => { calls.push([pid, mode]); },
        isPowerSaveMode: async () => false };
    const ready = load(api);
    await Promise.all([ready.policy.request(), ready.policy.release()]);
    assert.deepStrictEqual(calls, [[123, 1], [123, 2]]);
    assert.strictEqual(JSON.parse(ready.states[0]).scope, 'host-process');
    assert.strictEqual(JSON.parse(ready.states[1]).requested, 2);
    await ready.policy.require();
    const nap = load(Object.assign({}, api, { isPowerSaveMode: async () => true }));
    await nap.policy.request();
    assert.strictEqual(nap.warnings.length, 1);
    await assert.rejects(nap.policy.require(), /non-Nap/);
    assert.strictEqual(JSON.parse(nap.states[0]).effectivePowerSave, true);
    let fail = true;
    const rejected = load(Object.assign({}, api, { setPowerSaveMode: async () => {
        if (fail) { fail = false; throw new Error('31800003 user override'); }
    } }));
    await rejected.policy.request();
    assert(rejected.states[0].includes('31800003'));
    await rejected.policy.request();
    assert.strictEqual(JSON.parse(rejected.states[1]).effectivePowerSave, false);
    let releases = 0, cancellations = 0;
    const abilitySource = path.resolve(__dirname, '../sdk-example/entry/src/main/ets/entryability/EntryAbility.ets');
    const abilityCode = ts.transpileModule(fs.readFileSync(abilitySource, 'utf8').replace(/^import .*;$/gm, ''), {
        compilerOptions: { target: ts.ScriptTarget.ES2018, module: ts.ModuleKind.CommonJS }
    }).outputText;
    const abilityContext = { exports: {}, UIAbility: class {},
        InferenceSession: {dispose: () => {}, run: work => work()},
        sdk: { cancel: () => { cancellations++; } },
        ProcessPowerPolicy: { release: () => { releases++; } } };
    vm.runInNewContext(abilityCode, abilityContext);
    new abilityContext.exports.default().onDestroy();
    assert.strictEqual(cancellations, 1);
    assert.strictEqual(releases, 0);
    let resolveStartup, runs = 0, requests = 0;
    const startup = new Promise(resolve => { resolveStartup = resolve; });
    abilityContext.ProcessPowerPolicy.request = () => ++requests === 1 ? startup : Promise.resolve();
    abilityContext.sdk.run = async () => { runs++; return 'done'; };
    abilityContext.AppStorage = { setOrCreate: () => {} };
    const gated = new abilityContext.exports.default(); gated.context = { filesDir: '/owned' };
    gated.onCreate({ parameters: { runId: 'a'.repeat(32) } });
    await new Promise(setImmediate); assert.strictEqual(runs, 0);
    resolveStartup(); await new Promise(setImmediate); assert.strictEqual(runs, 1);
    gated.onDestroy(); assert.strictEqual(releases, 0);
    console.log('PASS: startup barrier before native work; own PID; cached ability does not release policy');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
