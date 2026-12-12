'use strict';
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const source=fs.readFileSync('analytics.js','utf8');
function boot(choice){
 const events={},elements={},writes=[],scripts=[],storage=new Map(choice?[['fdr-analytics-consent-v1',choice]]:[]);
 for(const id of ['fdr-privacy-panel','fdr-privacy-open','fdr-privacy-accept','fdr-privacy-decline','opening','collections','index']){
  elements[id]={hidden:true,addEventListener:(type,fn)=>events[id+':'+type]=fn,setAttribute(){},focus(){},getBoundingClientRect:()=>id==='opening'?{top:0,bottom:1000}:{top:1000,bottom:2000}};
 }
 const document={title:'Fever Dreams Retro',referrer:'',hidden:false,getElementById:id=>elements[id],querySelector:()=>null,querySelectorAll:()=>[],head:{append:s=>scripts.push(s)},createElement:()=>({}),addEventListener(){},get cookie(){return '_ga=x; _ga_2DYJ32NGP3=y';},set cookie(v){writes.push(v);}};
 const env={document,location:{href:'https://feverdreamsretro.github.io/',hostname:'feverdreamsretro.github.io'},URL,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},innerHeight:800,requestAnimationFrame:()=>1,addEventListener(){},scrollY:0};env.window=env;
 vm.runInNewContext(source,env);
 const click=id=>events[id+':click']();
 const count=name=>(env.dataLayer||[]).filter(x=>x[0]==='event'&&x[1]===name).length;
 return {env,click,count,scripts,writes,storage};
}
let t=boot();assert.equal(t.scripts.length,0);t.env.FDRAnalytics.track('photo_view');assert.equal(t.count('photo_view'),0);
t.click('fdr-privacy-accept');assert.equal(t.scripts.length,1);assert.equal(t.count('page_view'),1);
t.env.FDRAnalytics.track('photo_view',{photo_code:'FDR 001'});assert.equal(t.count('photo_view'),1);
t.click('fdr-privacy-decline');assert.equal(t.env['ga-disable-G-2DYJ32NGP3'],true);t.env.FDRAnalytics.track('photo_view');assert.equal(t.count('photo_view'),1);assert.ok(t.writes.some(s=>s.startsWith('_ga=')));
t.click('fdr-privacy-accept');assert.equal(t.scripts.length,1);assert.equal(t.count('page_view'),1);
t=boot('denied');assert.equal(t.scripts.length,0);t=boot('granted');assert.equal(t.scripts.length,1);assert.equal(t.count('page_view'),1);
console.log('Analytics consent tests passed: no pre-consent load, grant, decline, withdrawal and saved preference.');
