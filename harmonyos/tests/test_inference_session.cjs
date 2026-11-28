const assert=require('assert'),fs=require('fs'),path=require('path'),vm=require('vm');
const ts=require(process.env.TYPESCRIPT_JS || 'typescript');
const source=fs.readFileSync(path.join(__dirname,'../sdk-example/entry/src/main/ets/services/InferenceSession.ets'),'utf8');
function load(){
 const calls=[],listeners={};let focusable=true;
 const ctx={exports:{},ProcessPowerPolicy:{require:async()=>calls.push('power')},AppStorage:{setOrCreate:()=>{}},
 window:{WindowStatusType:{MINIMIZE:1}}};
 vm.runInNewContext(ts.transpileModule(source.replace(/^import .*;$/gm,''),{compilerOptions:
 {target:ts.ScriptTarget.ES2018,module:ts.ModuleKind.CommonJS}}).outputText,ctx);
 const main={on:(e,cb)=>listeners[e]=cb,getWindowProperties:()=>({focusable}),
 setWindowFocusable:async v=>{focusable=v;calls.push('focus:'+v)},restore:async()=>calls.push('restore')};
 return {service:ctx.exports.InferenceSession,calls,ctx,listeners,main,stage:{getMainWindowSync:()=>main}};
}
(async()=>{
 const x=load();let run=0;
 const pending=x.service.run(async()=>{run++;return 'done'});await new Promise(setImmediate);assert.strictEqual(run,0,'ran before stage installed');
 x.service.install(x.stage);assert.strictEqual(await pending,'done');assert.strictEqual(run,1);
 x.service.minimized=true;x.calls.length=0;
 await x.service.run(async()=>{x.calls.push('work');return 'ok'});
 assert.deepStrictEqual(x.calls,['power','focus:false','restore','work']);
 await x.service.userOpen();assert.strictEqual(x.calls.at(-1),'focus:true');
 x.ctx.ProcessPowerPolicy.require=async()=>{throw Error('policy denied')};
 await assert.rejects(x.service.run(async()=>{throw Error('must not run')}),/policy denied/);assert.strictEqual(x.service.active,0);
 const y=load();const beforeStage=y.service.run(async()=>{throw Error('must not run')});y.service.dispose();
 await assert.rejects(beforeStage,/host closed/);assert.strictEqual(y.service.active,0);
 const z=load();z.service.install(z.stage);let a,b;
 const one=z.service.run(()=>new Promise(r=>a=r));const two=z.service.run(()=>new Promise(r=>b=r));
 await new Promise(setImmediate);assert.strictEqual(z.service.active,2);a('one');await one;assert.strictEqual(z.service.active,1);b('two');await two;assert.strictEqual(z.service.active,0);
 const race=load();race.service.install(race.stage);race.service.minimized=true;let restored;
 race.main.restore=()=>new Promise(r=>restored=r);
 const racing=race.service.run(async()=>{throw Error('ran after host disposal')});
 await new Promise(setImmediate);race.service.dispose();restored();
 await assert.rejects(racing,/host closed/);assert.strictEqual(race.service.active,0);
 assert.strictEqual(race.service.savedFocusable,undefined);
 console.log('PASS: SDK stage/power admission, passive restore, explicit user open, failure, cancellation and concurrent lifetimes');
})().catch(e=>{console.error(e);process.exitCode=1});
