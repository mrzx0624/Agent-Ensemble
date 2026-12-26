// 仅运行控制台逻辑，使用内存表单与任务数据。node agent_ensemble/test_console.cjs
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const elements = {};
for (const [name, value] of Object.entries({entry:'installed', agent:'', mode:'read', verify:'', calls:'', tokens:'', reserve:'', priority:'normal'}))
  elements[name] = {value};
elements.rigorous = {value:'on', checked:false};
const noop = ()=>{};
const send={};
const form = {elements, querySelector:selector=>selector==='[type=submit]'?send:{focus:noop}};
const nodes = new Map();
function node(id){
  if(id.startsWith('mark-'))return nodes.get(id)||null;
  if(!nodes.has(id))nodes.set(id,{value:'',showModal:noop,setAttribute:noop,querySelectorAll:()=>[],classList:{toggle:noop,remove:noop},
    querySelector:()=>form,insertAdjacentHTML(where,str){this.innerHTML+=str}});
  return nodes.get(id);
}
const listeners={};
const context = vm.createContext({
  document:{getElementById:node,querySelectorAll:()=>[],addEventListener:(name,fn)=>listeners[name]??=fn},
  navigator:{platform:'MacIntel'},location:{hash:''},URL,URLSearchParams,TextEncoder,clearTimeout,matchMedia:()=>({addEventListener:noop}),
  FormData:class {constructor({elements}){
    return Object.entries(elements).filter(([,el])=>!el.disabled&&el.checked!==false).map(([k,v])=>[k,v.value]);
  }}
});
const run=script=>vm.runInContext(script,context,{timeout:2000});
const rehearsal=fs.readFileSync(path.join(__dirname,'../万籁有声.html'),'utf8');
// 离线页的内嵌图标、标签页图标与客户端共用同一份图形。
const brandIcon=fs.readFileSync(path.join(__dirname,'../万籁有声.svg'),'utf8').trim();
const favicon=rehearsal.match(/<link rel="icon"[^>]*;base64,([^"]+)"/)[1];
assert.equal(Buffer.from(favicon,'base64').toString().trim(),brandIcon);
const brandDrawing=svg=>svg.match(/<svg\b[^>]*>([\s\S]*?)<\/svg>/)[1].replace(/<title\b[^>]*>[^<]*<\/title>/,'').trim();
const inlineBrand=rehearsal.match(/<button class="brand"[^>]*>([\s\S]*?)<\/button>/)[1];
assert.ok(brandDrawing(brandIcon));
assert.equal(brandDrawing(inlineBrand),brandDrawing(brandIcon));
// 启动时就要设置配色。切换外观只改根节点，不重新加载控制台或任务。
function appearancePage(saved,systemDark,native=false){
  const dataset={},meta={content:'#fafafc'},sent=[];
  const handlers={},system={matches:systemDark,addEventListener(_,fn){handlers.system=fn}};
  const labels=Object.fromEntries([...rehearsal.split('<!-- appearance-picker -->')[1]
    .matchAll(/<option value="(\w+)">([^<]+)<\/option>/g)].map(([,value,text])=>[value,text]));
  const picker={get selectedOptions(){return [{text:labels[this.value]}]},addEventListener(_,fn){handlers.pick=fn}};
  const page={
    matchMedia:()=>system,window:{addEventListener:(name,fn)=>handlers[name]=fn},
    document:{documentElement:{dataset},querySelector:()=>meta,getElementById:()=>picker,
      addEventListener:(name,fn)=>handlers[name]=fn},
    localStorage:{getItem(){if(saved===null)throw Error();return saved},
      setItem(key,value){if(saved===null)throw Error();sent.push([key,value])}}
  };
  if(native)Object.assign(page,{ensembleAppearance:saved,
    webkit:{messageHandlers:{appearance:{postMessage:mode=>sent.push(mode)}}}});
  vm.runInNewContext(rehearsal.split('<script id="appearance-init">')[1].split('</script>')[0],page);
  assert.ok(dataset.theme);
  handlers.DOMContentLoaded();
  return {dataset,meta,sent,picker,handlers,choose(value){picker.value=value;handlers.pick()},
    system(dark){system.matches=dark;handlers.system()},
    desktop(value){page.ensembleAppearance=value;page.applyEnsembleAppearance()}};
}
{
  const page=appearancePage('invalid',true);
  assert.deepEqual(page.dataset,{appearance:'auto',theme:'dark'});
  page.system(false);assert.equal(page.dataset.theme,'light');
  page.choose('dark');page.system(true);page.system(false);
  assert.equal(page.dataset.theme,'dark');
  assert.equal(page.meta.content,'#161622');
  assert.match(page.picker.title,/深色/);
  assert.deepEqual(page.sent,[['agent-ensemble.appearance','dark']]);
  const next=appearancePage(page.sent[0][1],false);
  assert.equal(next.dataset.theme,'dark');
  next.handlers.storage({key:'agent-ensemble.appearance',newValue:'light'});
  assert.equal(next.dataset.theme,'light');
  const denied=appearancePage(null,false);
  denied.choose('dark');assert.equal(denied.dataset.theme,'dark');
  const mac=appearancePage('light',true,true);
  assert.equal(mac.dataset.theme,'light');
  mac.choose('auto');assert.equal(mac.dataset.theme,'dark');
  mac.desktop('dark');mac.system(false);assert.equal(mac.picker.value,'dark');
  mac.desktop('light');assert.equal(mac.meta.content,'#fafafc');
  assert.deepEqual(mac.sent,['auto']);
}
for(const [,id,roles] of rehearsal.matchAll(/<symbol id="(mark-[^"]+)"[^>]* data-roles="([^"]+)"/g))
  nodes.set(id,{dataset:{roles}});
const routes=rehearsal.split('// automatic-routing')[1];
const source=['topology.js','console.js'].map(file=>fs.readFileSync(path.join(__dirname,file),'utf8')).join('\n');
assert.doesNotMatch(rehearsal+source,/name="level"|levelPicker|默认协作方式/);
run(source.replace('// automatic-routing',routes));
const offline=run(`(()=>{
  ${rehearsal.slice(rehearsal.indexOf('const members='),rehearsal.indexOf('const graphName='))}
  return {cast:cast.map(i=>[badgeName(i),roleIcon(i)]),roleIdentity};
})()`);
for(const [label,svg] of offline.cast){
  const [name,role]=label.split(' · ');
  assert.ok(svg.includes('href="#mark-'+name+'"'));
  assert.equal(node('mark-'+name).dataset.roles.split(' ')[0],role);
}
assert.match(offline.roleIdentity('开发者 B'),/#mark-修远.*修远 · 开发/);
assert.match(offline.roleIdentity('时雨'),/#mark-时雨.*时雨 · 开发/);
assert.match(offline.roleIdentity('观澜 · 互测'),/#mark-观澜.*观澜 · 互测/);
assert.doesNotMatch(offline.roleIdentity('临时 · 开发'),/#mark-/);
const syncState=run('sync');
const request=run('api');
const authStatus=(login=true,key=true)=>({login,key,selected:login?'login':key?'key':null,message:'当前未登录，请重新检测。'});
const chooseAuth=value=>listeners.change({target:{value,matches:selector=>selector==='select[data-auth]'}});
// 同一服务的新链接必须重新判断来源，只有原标签页刷新沿用选择。
const stored=new Map();
const sessionStorage={getItem:k=>stored.get(k)??null,setItem:(k,v)=>stored.set(k,v)};
function fromLink(hash,id='first'){
  let cleared=false;
  const sent=[];
  const webkit={messageHandlers:{selectedAgent:{postMessage:value=>sent.push(value)}}};
  const state=vm.createContext({...context,location:{hash},sessionStorage,webkit,history:{replaceState:()=>cleared=true}});
  vm.runInContext(source.replace(/\nconnect\(\);\s*$/,''),state);
  assert.equal(cleared,!!hash);
  const choice=vm.runInContext(`enterProject('${id}');tabAgent`,state);
  assert.deepEqual(sent,[choice]);
  return choice;
}
assert.equal(fromLink('#token=t&agent=codex'),'codex');
assert.equal(fromLink(''),'codex');
assert.equal(fromLink('','second'),'');
assert.equal(fromLink('#token=t&agent=dsh'),'dsh');
assert.equal(fromLink('#token=t'),'');
for(const link of ['#token=t&agent=external','#token=t&agent=other','#token=t&agent=dsh&agent=codex','#agent=codex'])
  assert.equal(fromLink(link),'');
stored.set('agent:invalid','/path#token=t');
assert.equal(fromLink('','invalid'),'');
const snapshotLine=run(`(()=>{
  ${rehearsal.slice(rehearsal.indexOf('const uuid='),rehearsal.indexOf('if(snapshot)book='))}
  ${rehearsal.slice(rehearsal.indexOf('function sessionModel('),rehearsal.indexOf('function drawEntry('))}
  const [legacy]=validated([{role:'知微',agent:'Codex',ref:'codex://threads/019a1234-1234-4567-b890-123456789abc',title:'调研',note:'结果'}]);
  if(legacy.ref.startsWith('codex:')||originalLink(legacy.ref)||!originalLink('https://example.org/'))throw Error('历史会话链接错误');
  const row=validated([{role:'知微',agent:'DSH',ref:'example',title:'调研',note:'结果',
      inference:{model:'flash',effort:'low',reason:'<input>',actual_model:'<reported>',tokens:0}}])[0];
  return sessionModel(row.inference);
})()`);
assert.match(snapshotLine,/flash · low.*0 Token.*&lt;input&gt;.*&lt;reported&gt;/);
for(const [title,level] of [['调研图表库',0],['修改提示文案',1],['修复重连回归',2],['同步前后端接口',3]])
  assert.equal(run(`inferRoute('${title}','').level`),level);
assert.equal(run("inferRoute('修改展示','',false,2).level"),3);
run(`project="/workspace/演示";entryPath="/cli app/agent-ensemble.pyz";storeDir="/data/Team's";
     preferences.calls="5";current={id:1,rev:3,state:"ready",level:2,resumable:false,resume_mode:"read"};runDialog();`);
const preview=()=>node('runPreview').value;
const input=(key,change)=>{Object.assign(elements[key],change);form.oninput({target:elements[key]})};
assert.equal(preview(),'');
assert.equal(node('modelHint').hidden,true);
assert.throws(()=>run("runCommand(current,project,{agent:'unknown'})"),/选择.*Agent/);
assert.throws(()=>run("runCommand(current,project,{agent:'dsh',reviewer:'unknown'})"),/复核 Agent/);
input('agent',{value:'codex'});
assert.match(node('modelHint').textContent,/角色.*复杂度.*返工.*预算.*模型与推理强度/);
run("rootKey='a'.repeat(24)");
assert.doesNotMatch(run("commandBase('installed')"),/--project/);
assert.match(run("runCommand(current,project,{agent:'codex'})"),/--root-key a{24}/);
assert.throws(()=>run("runCommand(current,'/different',{agent:'codex'})"),/目录已变化/);
run("rootKey=''");
assert.equal(preview(),String.raw`AGENT_ENSEMBLE_HOME='/data/Team'\''s' python3 '/cli app/agent-ensemble.pyz' --project '/workspace/演示' run 1 --agent codex --max-calls 5`);
assert.match(node('modal').innerHTML,/name="rigorous".*严格验收/);
assert.match(node('modal').innerHTML,/name="priority".*紧急/);
assert.match(node('modal').innerHTML,/name="reserve"/);
assert.throws(()=>run("runCommand(current,project,{agent:'codex',rigorous:true,calls:'3'})"),/4 次调用/);
assert.throws(()=>run("runCommand({...current,level:3},project,{agent:'codex',rigorous:true,calls:'4'})"),/5 次调用/);
input('rigorous',{checked:true});
input('priority',{value:'urgent'});
input('reserve',{value:'900'});
assert.equal(preview(),'');
assert.match(node('error').textContent,/先设置 Token 阈值/);
input('tokens',{value:'4000'});
assert.match(preview(),/ --rigorous --priority urgent --max-calls 5 --max-tokens 4000 --reserve-tokens 900$/);
input('reserve',{value:'4001'});
assert.equal(preview(),'');
assert.match(node('error').textContent,/不能超过/);
for(const reserve of ['-1','1.2','0','00','1 & echo','1e3'])
  assert.throws(()=>run(`runCommand(current,project,{agent:'codex',tokens:'4000',reserve:${JSON.stringify(reserve)}})`),/正整数/);
assert.throws(()=>run("runCommand(current,project,{agent:'codex',priority:'low && true'})"),/优先级/);
input('reserve',{value:''});
input('tokens',{value:''});
input('priority',{value:'low'});
assert.match(preview(),/ --priority low /);
input('priority',{value:'normal'});
run("current.resumable=true;runDialog()");
assert.doesNotMatch(node('modal').innerHTML,/name="resume"/);
assert.match(run("runCommand(current,project,{agent:'codex',resume:false})"),/ --resume$/);
assert.equal(preview(),'');
assert.equal(node('modelHint').hidden,true);
input('agent',{value:'codex'});
assert.match(preview(),/ --resume$/);
assert.equal(elements.rigorous.disabled,true);
assert.equal(elements.rigorous.checked,false);
run("current.resumable=false;runDialog()");
assert.equal(preview(),'');
input('agent',{value:'codex'});
input('rigorous',{checked:true});
assert.match(preview(),/ --rigorous /);
input('rigorous',{checked:false});
run('Object.assign(current,{resumable:true,resume_rigorous:true,resume_tokens:3600,resume_reserve:600});runDialog()');
assert.equal(preview(),'');
input('agent',{value:'codex'});
assert.equal(elements.rigorous.checked,true);
assert.match(preview(),/ --resume$/);
assert.match(elements.reserve.placeholder,/600/);
input('tokens',{value:'500'});
assert.equal(preview(),'');
input('tokens',{value:'5000'});
input('reserve',{value:'3601'});
assert.equal(preview(),'');
input('tokens',{value:''});
input('reserve',{value:'3600'});
assert.match(preview(),/ --resume --reserve-tokens 3600$/);
input('reserve',{value:''});
run('Object.assign(current,{resumable:false,resume_rigorous:false,resume_tokens:null,resume_reserve:null});runDialog()');
input('rigorous',{checked:false});
input('calls',{value:'2'});
assert.equal(preview(),'');
input('agent',{value:'codex'});
assert.match(preview(),/ --max-calls 2$/);
run("current.resumable=true;runDialog()");
input('calls',{value:'3'});
assert.equal(preview(),'');
input('agent',{value:'codex'});
assert.match(preview(),/ --resume --max-calls 3$/);
input('tokens',{value:'4000'});
input('agent',{value:'dsh'});
assert.equal(preview(),'');
assert.match(node('error').textContent,/DSH/);
input('tokens',{value:''});
assert.equal(elements.reserve.disabled,true);
assert.match(preview(),/ --agent dsh --resume /);
assert.throws(()=>run("runCommand(current,project,{agent:'dsh',reserve:'30',tokens:'5000'})"),/DSH/);
run("current.resume_mode='write'; runDialog()");
assert.equal(elements.agent.value,'');
assert.equal(send.disabled,true);
assert.equal(preview(),'');
input('agent',{value:'dsh'});
assert.equal(preview(),'');
input('agent',{value:'codex'});
input('verify',{value:'make test'});
assert.match(preview(),/--agent codex --resume --write/);
run("current.resume_verify='git diff --check --no-ext-diff --no-textconv HEAD --';runDialog('codex')");
assert.equal(elements.verify.readOnly,true);
assert.match(preview(),/--verify 'git diff --check --no-ext-diff --no-textconv HEAD --'/);
run('delete current.resume_verify');
run("current.resumable=false;runDialog()");
assert.equal(send.disabled,true);
assert.equal(preview(),'');
run("runDialog('external')");
assert.match(node('modelHint').textContent,/自定义程序自行决定/);
run("runDialog('dsh')");
assert.equal(send.disabled,false);
assert.match(preview(),/--agent dsh/);
assert.equal(node('modelHint').hidden,false);
assert.throws(()=>run("shellQuote('坏路径\\n')"),/控制字符/);
run(`tasks=Array.from({length:1000},(_,i)=>({id:i+1,level:2,title:"日志 "+i,role:"行简",updated:"2026-01-02",state:"review"}));index()`);
assert.equal(node('taskList').innerHTML.match(/data-task=/g).length,40);
assert.doesNotMatch(node('taskList').innerHTML,/#\d+/);
node('search').value='#1000';
run('index()');
assert.match(node('taskList').innerHTML,/data-task="1000"/);
node('search').value='#1';
run("index()");
assert.equal((node('taskList').innerHTML.match(/data-task=/g)||[]).length,1);
assert.match(node('taskList').innerHTML,/data-task="1".*title="独立复核 · 日志 0 · 任务编号 1">日志 0<\/strong>/s);
node('search').value='知微';
run("tasks[550].roles=['知微 · 分析','行简 · 开发'];index()");
assert.match(node('taskList').innerHTML,/data-task="551"/);
node('search').value='';
run(`current.events=Array.from({length:200},(_,i)=>({seq:i+1,agent:"Local",ref:"test",role:"行简",note:"<work>",action:"note",at:"2026-01-02"}))`);
const entries=run("timeline(current)");
assert.equal(entries.match(/id="record-/g).length,30);
assert.match(entries,/record-200/);
assert.doesNotMatch(entries,/<work>/);
assert.match(run("orderNewest=false;timeline(current)"),/id="record-1"/);
// 同一次恢复只显示一行，保留补充内容和之前提问。展开时仍可跳转到每条原始记录。
const resumed=run(`['运行停止 · 0 次调用，已知 0 tokens，0.0 秒 · 待补充 · 要预测哪个城市明天的天气？',
  '补充资料 · 杭州\\n普通目录只读副本 · plain:'+'e'.repeat(64),'恢复 0/1 步，已用 0 次调用，接续客户端 codex。',
  '启动会话 · 1 目标 · codex'].map((note,i)=>({seq:i+3,agent:'Local',action:i===0?'release':i===1?'claim':'note',
  role:'系统 · 调度',ref:'run-'+(i?'b':'a').repeat(16),note,at:'2026-01-02'}))`);
context.resumed=resumed;
for(const newest of [true,false]){
  const html=run(`orderNewest=${newest};timeline({events:resumed})`);
  const summaries=Array.from(html.matchAll(/<summary>(.*?)<\/summary>/gs),m=>m[1]);
  assert.equal(summaries.length,2);
  assert.match(summaries[+newest],/待补充.*哪个城市/s);
  assert.match(summaries[+!newest],/继续执行.*3 条调度.*杭州/s);
  assert.doesNotMatch(summaries.join(''),/调度 ID|plain:|tokens|run-b/);
  assert.match(html,/plain:e{64}/);
  for(let seq=3;seq<=6;seq++)assert.ok(html.includes('id="record-'+seq+'"'));
}
assert.equal((run("timeline({events:[resumed[1],{...resumed[2],ref:'run-'+'c'.repeat(16)}]})").match(/class="recordGroup"/g)||[]).length,2);
assert.throws(()=>run("runCommand(current,project,{agent:'external',executor:'relative'})"),/绝对路径/);
assert.throws(()=>run("runCommand(current,project,{agent:'external',executor:'/test',fallback:true})"),/备选/);
assert.throws(()=>run("runCommand(current,project,{agent:'external',mode:'write',verify:'test'})"),/只读/);
assert.match(run("runCommand(current,project,{agent:'external',executor:'/test path',tokens:'456'})"),/--executor '\/test path' --max-tokens 456$/);
run(`tasks=[{id:1,attention:"claim"},{id:2,attention:"stop"},{id:3}];refreshInbox()`);
assert.equal(run("pendingItems.map(t=>t.id).join(',')"),'2,1');
assert.equal(node('inboxCount').textContent,'2');
assert.match(context.document.title,/1 项需关注/);
run(`modal.open=true;traceId=current.id;traceTab='graph';traceSeq=3;traceLimit=30;
  current.events[2].sources=[1,2];current.events[3].parent=3;fillTrace(current)`);
const graph=node('traceBody').innerHTML;
assert.equal(graph.match(/明确引用/g).length,2);
assert.match(graph,/记录顺序/);
assert.doesNotMatch(graph,/<work>/);
assert.equal(run('relation({parent:1,seq:2,linked:true})'),'明确引用');
assert.equal(run('relation({delivery:2,seq:4})'),'核对交付');
run(`traceTab='evidence';current.delivery=2;current.artifact='v';
  for(const i of [1,2])Object.assign(current.events[i-1],{action:'submit',delivery:i,artifact:'v'});
  fillTrace(current)`);
assert.match(node('traceBody').innerHTML,/本版 · #2 · v/);
assert.match(node('traceBody').innerHTML,/历史 · #1 · v/);
assert.match(run("benchmarkBody({groups:[{kind:'read-0',recent:{tasks:1,first_pass:1},status:'unmetered'}]})"),/暂不比较/);
assert.match(run("benchmarkBody({groups:[{kind:'write-3-strict',status:'insufficient'}]})"),/跨模块协作 · 补丁 · 严格验收/);
const empty=run("insightBody({queue:{limit:3,running:2,waiting:4,by_priority:{urgent:1,normal:1,low:2}}})");
assert.match(empty,/运行 2 \/ 3.*等待 4/);
assert.match(empty,/紧急 1.*普通 1.*低 2/);
assert.match(empty,/运行任务后/);
assert.doesNotMatch(empty,/id="bench"|首次通过率<\/small>|<details open/);
const idle=run("insightBody({samples:0,queue:{limit:3,running:0,waiting:0}})");
assert.doesNotMatch(idle,/本机|等待|基准|对比|<details|刷新|metrics/);
const unscored=run("insightBody({samples:3,quality:{assessed:0,first_pass:0},known_tokens:null,unknown_tokens:3})");
assert.match(unscored,/暂无评分[\s\S]*用量未回报/);
assert.doesNotMatch(unscored,/0%|同类任务对比|<strong>0<\/strong>/);
assert.match(run("insightBody({samples:2,quality:{assessed:1,first_pass:0,first_pass_rate:0},known_tokens:0,unknown_tokens:1})"),/0%[\s\S]*<strong>0<\/strong>.*1 条记录未计入/);
assert.match(run("insightBody({samples:0,experiments:[{}]})"),/匿名策略统计/);
const summary=run(`insightBody({samples:6,quality:{assessed:6,first_pass:5,first_pass_rate:5/6},
  experiments:[{role:'开发',agent:'<client>',kind:'read-3-strict',status:'rollback',active:'<method>',
    next_method:'abc',promotions:1,rollbacks:1,disabled:['<disabled>'],
    baseline:{method:'abc',tasks:3,passed:2,tokens:null,ids:[1,3,5]},
    candidate:{method:'<x>',tasks:3,passed:3,tokens:1800,ids:[2,4,6]}}]})`);
assert.match(summary,/方法对照 · 1 组/);
assert.match(summary,/83\.3%[\s\S]*6 项中 5 项首次通过[\s\S]*同类任务对比/);
assert.doesNotMatch(summary,/<details open/);
assert.match(summary,/跨模块协作 · 只读 · 严格验收/);
assert.match(summary,/基准[\s\S]*首次通过 2 \/ 3 · 计量不全/);
assert.match(summary,/候选[\s\S]*首次通过 3 \/ 3 · 1,800 Token/);
assert.match(summary,/连续失败，已回退/);
assert.match(summary,/#2 #4 #6/);
assert.doesNotMatch(summary,/<client>|<method>|<disabled>|<x>/);
assert.equal(run('scopeLabel("<bad>")'),'&lt;bad&gt;');
run(`modal.open=false;current={id:7,level:2,title:"客户端",rev:1,parent:3,state:"ready",next:["claim"],
  lead:["local","lead"],depends_on:[4],waiting_for:[4],inputs:[],attention:"dependency",
  events:[{seq:1,role:"经纬 · 架构",action:"create",agent:"Local",ref:"lead",at:"2026-01-02"}]};
  tasks=[{id:3,state:"active",title:"主任务<API>"},{id:4,parent:3,state:"ready",title:"接口<API>"},
    {id:5,parent:3,state:"done",title:"旧任务"},{id:6,parent:2,state:"active",title:"其他组"},current];
  refreshInbox();draw(current)`);
assert.equal(run('pendingItems[0].id'),7);
run('fillInbox()');
assert.match(node('inboxBody').innerHTML,/data-task-id="7".*任务编号 7">客户端<\/strong>/s);
assert.doesNotMatch(node('inboxBody').innerHTML,/#7\b/);
assert.equal(run('canRun(current)'),false);
assert.doesNotMatch(node('actions').innerHTML,/data-step="claim"|data-do="run"/);
assert.match(node('content').innerHTML,/等待前置/);
assert.match(node('content').innerHTML,/data-do="parent"[^>]*title="主任务&lt;API&gt;"[^>]*>.*返回父任务/s);
assert.match(node('content').innerHTML,/接口&lt;API&gt;/);
assert.match(node('content').innerHTML,/data-task-id="4"/);
assert.equal(run('canRun({id:3,state:"ready"})'),false);
assert.equal(run('canRun({id:88,state:"ready",children:{89:"done"}})'),false);
const picker=run('dependencyPicker(tasks[0])');
assert.match(picker,/value="4"/);
assert.match(picker,/value="5" disabled/);
assert.doesNotMatch(picker,/其他组|接口<API>/);
assert.equal(run('dependencyPicker(null)'),'');
run(`current.waiting_for=[];current.inputs=[{id:4,delivery:8,title:"接口<API>",artifact:"v<3>"}];draw(current)`);
assert.match(node('content').innerHTML,/v&lt;3&gt;/);
assert.doesNotMatch(node('actions').innerHTML,/data-step="claim"|data-do="terminal"/);
assert.match(node('content').innerHTML,/<details class="advanced"><summary>高级操作<\/summary>[\s\S]*手动领取[\s\S]*生成终端命令/);
assert.match(node('actions').innerHTML,/data-do="run"/);
assert.throws(()=>run('runCommand(current,project,{})'),/选择.*Agent/);
assert.match(run("runCommand(current,project,{agent:'codex'})"),/run 7 --agent codex/);
assert.equal(run('canRun({...current,high:true})'),false);
run(`step("note")`);
assert.match(node('modal').innerHTML,/经纬 · 架构/);
assert.match(node('modal').innerHTML,/合川 · 集成/);
for(const name of ['明澈 · 验收设计','观澜 · 互测','闻溪 · 协商'])
  assert.ok(node('modal').innerHTML.includes(name));
assert.match(node('modal').innerHTML,/12 条/);
run(`modal.open=true;traceId=7;traceTab='evidence';
     current.events.push({...current.events[0],seq:2,role:"合川 · 集成",action:"note",note:"集成用例通过"});fillTrace(current)`);
assert.match(node('traceBody').innerHTML,/集成用例通过/);
run(`current.state='active';current.team=[{step:1,module:'ui<script>',role:'开发',role_label:'行简 · 开发',agent:'codex'}];
     current.events[1].team=[{step:2,module:'服务端',role:'分析',role_label:'知微 · 分析',agent:'<agent>'}];
     current.events.push({...current.events[0],seq:3,role:'观澜 · 互测',action:'note',review_detail:'互测记录<proof>'});
     draw(current);fillTrace(current)`);
assert.match(node('content').innerHTML,/当前分工.*ui&lt;script&gt;.*#mark-行简.*行简 · 开发 · codex/s);
assert.match(node('content').innerHTML,/当时分工.*服务端.*#mark-知微.*知微 · 分析 · &lt;agent&gt;/s);
assert.doesNotMatch(node('content').innerHTML,/<script>|<agent>|<proof>/);
assert.match(node('traceBody').innerHTML,/互测记录&lt;proof&gt;/);
assert.doesNotMatch(node('content').innerHTML,/class="inference"|用量未知/);
run(`current.team[0].inference={model:'mini',effort:'low'};
     Object.assign(current.events[2],{ref:'cross',agent:'Codex',inference:{model:'main',effort:'high',
       reason:'核对接口<reason>',previous:'mini · medium',tokens:8420,actual_model:'main',actual_effort:'medium'}});
     draw(current);traceTab='graph';traceSeq=3;fillTrace(current)`);
assert.match(node('content').innerHTML,/预估.*mini · Low/);
assert.match(node('content').innerHTML,/请求.*mini · Medium → .*main · High/);
assert.match(node('traceBody').innerHTML,/客户端回报.*main · Medium/);
node('sessionCards').dataset={id:'7'};
run('showSessions(current)');
assert.match(node('sessionCards').innerHTML,/回报有差异.*8,420 Token.*核对接口&lt;reason&gt;/);
run(`current.events.push({...current.events[2],seq:4,ref:'again',inference:{model:'',effort:'',tokens:null}});fillSessions(current)`);
assert.match(node('sessionCards').innerHTML,/由客户端决定[\s\S]*用量未知[\s\S]*未回报实际模型/);
assert.match(run("inference({model:'main',effort:'xhigh',tokens:0})"),/XHigh[\s\S]*>0 Token/);
assert.match(run("inference({model:'deepseek-v4-pro',effort:'max',tokens:4192})"),/Max[\s\S]*4,192 Token/);
assert.match(run("inference({model:'a'.repeat(96),effort:'high',actual_model:'a'.repeat(96)})"),/a{96} · 强度未回报/);
const unsafe=run(`inference({model:'<m>',effort:'<e>',reason:'<r>',previous:'<prev>',
  actual_model:'<a>',actual_effort:'<f>',tokens:'<t>'})`);
assert.doesNotMatch(unsafe,/<m>|<e>|<r>|<prev>|<a>|<f>|<t>/);
assert.match(unsafe,/&lt;prev&gt;.*&lt;m&gt; · &lt;e&gt;/);
assert.match(unsafe,/&lt;r&gt;.*&lt;a&gt; · &lt;f&gt;/);
run("current.state='ready';delete current.team;draw(current)");
assert.doesNotMatch(node('content').innerHTML,/当前分工/);
run("current.prompt='需求<raw>';current.deliverable='结论<goal>';draw(current)");
assert.match(node('content').innerHTML,/原始需求[\s\S]*需求&lt;raw&gt;[\s\S]*预期交付[\s\S]*结论&lt;goal&gt;[\s\S]*验收条件/);
assert.doesNotMatch(node('content').innerHTML,/<raw>|<goal>/);
run(`launchNotice={id:current.id,state:"ready",reason:"临时回执"};
     draw({...current,rev:1,launch_issue:"请核对 <环境>"})`);
assert.match(node('content').innerHTML,/请核对 &lt;环境&gt;/);
assert.doesNotMatch(node('content').innerHTML,/临时回执|<环境>/);
run('draw({...current,rev:2,launch_issue:"已过期"})');
assert.doesNotMatch(node('content').innerHTML,/临时回执|已过期/);
run('launchNotice=null;draw({...current,rev:1,launch_issue:"请核对环境"})');
assert.match(node('content').innerHTML,/请核对环境/);
run("tabAgent='codex';runDialog()");
assert.equal(elements.agent.value,'codex');
assert.match(preview(),/--agent codex/);
run("tabAgent=''");

// 在浏览器里只形成命令。路径必须手填，不借用当前项目，也不请求新目录的权限。
async function newProject(){
  const native=[];
  context.webkit={messageHandlers:{selectedAgent:{postMessage:value=>native.push(value)}}};
  run('loaded=true;setup()');
  assert.match(node('modal').innerHTML,/data-do="newProject".*新建项目/);
  node('setupAgent').value='dsh';
  node('setupAgent').onchange();
  run("runDialog('codex')");
  input('agent',{value:'dsh'});
  assert.deepEqual(native,[]);
  Object.assign(elements,{folderName:{value:''},saveParent:{value:''},initGit:{value:'on',checked:true}});
  run('newProjectDialog()');
  const command=()=>node('newProjectPreview').value;
  assert.match(node('modal').innerHTML,/name="initGit"[^>]*checked/);
  assert.equal(command(),'');
  input('folderName',{value:"-Team's $(example)"});
  assert.equal(command(),'');
  assert.equal(send.disabled,true);
  input('saveParent',{value:"/工作区/Ann's files/"});
  assert.equal(send.disabled,false);
  assert.equal(command(),String.raw`AGENT_ENSEMBLE_HOME='/data/Team'\''s' python3 '/cli app/agent-ensemble.pyz' --project '/工作区/Ann'\''s files' new --open -- '-Team'\''s $(example)'`);
  input('initGit',{checked:false});
  assert.match(node('initHint').textContent,/只读分析.*补丁.*Git/);
  assert.match(command(),/ new --open --directory-only -- /);
  let copied;
  context.navigator.clipboard={writeText:text=>{copied=text}};
  node('modal').contains=()=>true;
  node('modal').close=noop;
  run('toast=()=>{}');
  await form.onsubmit({preventDefault:noop});
  assert.equal(copied,command());
  context.webkit={messageHandlers:{newProject:{postMessage:value=>native.push(value)}}};
  run('newProjectDialog()');
  assert.deepEqual(native,['choose']);
  delete context.webkit;
  for(const value of ['', 'relative', '/', '/project/../outside', '/dir/./project', '/bad\npath']){
    input('saveParent',{value});
    assert.equal(command(),'');
    assert.equal(send.disabled,true);
  }
  input('saveParent',{value:'/工作区'});
  for(const value of ['', '..', '.git', 'a/b', 'a:b', 'a\\b', 'x.', 'x ', 'a\nb', 'a\u202eb', '文'.repeat(86)]){
    input('folderName',{value});
    assert.equal(command(),'');
    assert.equal(send.disabled,true);
  }
  assert.equal(run('project'),'/workspace/演示');
  delete elements.folderName;
  delete elements.saveParent;
  delete elements.initGit;
  send.disabled=false;
  run('loaded=false');
}

// 多选使用重复的字段名，提交时要保留所有编号。用内存表单截获请求，无需启动服务。
async function submitFields(){
  let payload,fields;
  context.FormData=class {constructor(){return new URLSearchParams(fields)}};
  node('modal').contains=()=>true;
  node('modal').close=noop;
  elements.title={};
  context.capture=data=>{payload=data};
  const submit=async values=>{
    fields=values;payload=null;node('error').textContent='';
    await form.onsubmit({preventDefault:noop});
  };
  run(`modal.open=false;api=async (_,data)=>{capture(data);return {id:8}};sync=async()=>{};toast=()=>{};create(tasks[0])`);
  assert.doesNotMatch(node('modal').innerHTML,/name="level"|name="chosen"|配置执行命令/);
  const createFields='title=客户端&check=兼容旧版&level=1&chosen=dsh';
  await submit(createFields+'&depends_on=4&depends_on=7');
  assert.equal(payload.parent,3);
  assert.equal(payload.agent,'Local');
  assert.equal('chosen' in payload||'level' in payload,false);
  assert.deepEqual(Array.from(payload.depends_on),[4,7]);
  await submit(createFields);
  assert.equal('depends_on' in payload,false);
  await submit(createFields+Array.from({length:13},(_,i)=>'&depends_on='+(i+10)).join(''));
  assert.equal(payload,null);
  assert.match(node('error').textContent,/12/);
  run('current.rev=13;step("note")');
  await submit('role=集成&sources=1,2,3,4,5,6,7,8,9,10,11,12');
  assert.equal(payload.role,'集成');
  assert.equal(payload.sources.length,12);
  await submit('role=&sources=1,2,3,4,5,6,7,8,9,10,11,12,13');
  assert.equal(payload,null);
  assert.match(node('error').textContent,/12/);
}
function pressEnter(input,flags={}){
  let handled=false;
  input.onkeydown({key:'Enter',preventDefault:()=>{handled=true},...flags});
  return handled;
}
async function quickTasks(){
  const prompt={},agent={},error={},notice={};
  const sent=[];
  context.sessionStorage=sessionStorage;
  context.webkit={messageHandlers:{selectedAgent:{postMessage:value=>sent.push(value)}}};
  const controls={'[type=submit]':{setAttribute:noop},'.promptHint':{},'.promptError':error};
  const send=controls['[type=submit]'],requests=[];
  let respond,selected,hotkeys=0;
  const quick={elements:{prompt,agent},isConnected:true,requestSubmit:()=>hotkeys++,
    querySelector:q=>controls[q]||{focus:noop}};
  node('modal').querySelector=()=>quick;
  const home=node('content');
  home.querySelector=q=>q==='.quickTask'&&home.innerHTML.includes('class="quickTask"')?quick:null;
  context.crypto=require('node:crypto').webcrypto;
  context.apiCall=async(name,payload)=>{
    if(name==='codex-auth')return authStatus();
    assert.equal(name,'prompt');requests.push(payload);
    if(respond)return respond();
    return {id:23,state:'ready',started:true,mode:'read',deliverable:'原因和建议'};
  };
  context.select=id=>selected=id;
  context.notify=message=>notice.last=message;
  run(`api=apiCall;sync=select;toast=notify;loaded=true;rootKey='a'.repeat(24);
       enterProject('workspace');rememberAgent('codex');preferences.calls='6';welcome()`);
  function checkPrompt(markup){
    assert.match(markup,/name="prompt"/);
    assert.match(markup,/aria-keyshortcuts="Enter" data-hotkey="↵" title="回车提交，Shift \+ 回车换行"/);
    assert.doesNotMatch(markup,/<textarea name="prompt"[^>]*maxlength/);
    assert.match(markup,/name="agent"/);
    assert.doesNotMatch(markup,/name="(?:title|check|verify|mode|high)"|高级登记|交接示例|用作模板|walkthrough/);
  }
  checkPrompt(home.innerHTML);
  assert.equal(agent.value,'codex');
  pressEnter(prompt);
  assert.equal(hotkeys,0);
  assert.match(controls['.promptHint'].textContent,/隔离副本.*费用/);
  prompt.value='查询杭州市明天的天气';quick.oninput();
  assert.match(controls['.promptHint'].textContent,/仅用地名查询 Open-Meteo/);
  prompt.value='查询杭州市明天的天气，仅根据我的数据';quick.oninput();
  assert.doesNotMatch(controls['.promptHint'].textContent,/Open-Meteo/);
  prompt.value='修复重复日志';quick.oninput();
  assert.deepEqual(sent,['','codex']);
  assert.equal(send.disabled,false);
  assert.equal(pressEnter(prompt),true);
  assert.equal(hotkeys,1);
  // 拉取同一目录的新状态也更新范围说明，不影响已有草稿。
  const hint=controls['.promptHint'];
  hint.closest=()=>quick;
  context.document.querySelectorAll=q=>q==='.promptHint'?[hint]:[];
  run("api=async()=>({project,instance,rootKey,tasks:[],plainDirectory:true})");
  await syncState();
  assert.match(hint.textContent,/只读.*筛选.*源码.*说明.*补丁.*Git/);
  run("api=async()=>({project,instance,rootKey,tasks:[],plainDirectory:false})");
  await syncState();
  assert.doesNotMatch(hint.textContent,/普通目录/);
  run("api=apiCall");
  run('welcome()');
  assert.equal(prompt.value,'修复重复日志');
  run("help()");
  const guide=node('modal').innerHTML;
  assert.equal(guide.match(/<li>/g)?.length,3);
  assert.match(guide,/回车提交，Shift \+ 回车换行[\s\S]*双击返回架构[\s\S]*<details><summary>常见问题/);
  assert.match(guide,/data-do="setup"[\s\S]*data-do="create"/);
  assert.doesNotMatch(guide,/<details open|Ctrl \+ Enter|⌘|本机共享队列/);
  assert.match(node('modal').innerHTML,/仅登记[\s\S]*data-do="manual"/);
  assert.match(node('modal').innerHTML,/普通目录.*筛选.*源码.*说明/);
  run("enterProject('manual');promptDialog()");
  checkPrompt(node('modal').innerHTML);
  const submit=()=>quick.onsubmit({preventDefault:noop});
  prompt.value='  排查重连\n保留原始记录  ';quick.oninput();
  assert.equal(send.disabled,true);
  await submit();
  assert.equal(requests.length,0);
  agent.value='codex';quick.oninput({target:agent});
  assert.deepEqual(sent,['','codex','','codex']);
  assert.equal(stored.get('agent:manual'),'codex');
  chooseAuth('key');
  assert.equal(send.disabled,false);
  for(const keys of [{isComposing:true},{keyCode:229},{shiftKey:true},{altKey:true},{defaultPrevented:true}])
    assert.equal(pressEnter(prompt,keys),false);
  assert.equal(pressEnter(prompt,{repeat:true}),true);
  assert.equal(hotkeys,1);
  assert.equal(pressEnter(prompt),true);
  assert.equal(hotkeys,2);
  for(const keys of [{metaKey:true},{ctrlKey:true}])pressEnter(prompt,keys);
  assert.equal(hotkeys,4);
  respond=()=>{throw Object.assign(Error('后台缺少密钥'),{status:400})};
  await submit();
  assert.equal(error.textContent,'后台缺少密钥');
  assert.equal(requests[0].prompt,prompt.value.trim());
  assert.match(requests[0].requestId,/^[a-f0-9]{32}$/);
  assert.equal(requests[0].mode,'auto');
  assert.equal(requests[0].codexAuth,'key');
  assert.equal(requests[0].calls,6);
  assert.equal(requests[0].rootKey,'a'.repeat(24));
  assert.equal('check' in requests[0]||'title' in requests[0]||'verify' in requests[0]||'high' in requests[0],false);
  respond=null;
  await Promise.all([submit(),submit()]);
  assert.equal(requests.length,2);
  assert.equal(requests[0].requestId,requests[1].requestId);
  assert.equal(selected,23);
  run('promptDialog()');
  assert.equal(agent.value,'codex');
  assert.equal(prompt.value,'');
  prompt.value='查询日志';agent.value='dsh';quick.oninput({target:agent});
  assert.deepEqual(sent,['','codex','','codex','dsh']);
  assert.equal(stored.get('agent:manual'),'dsh');
  assert.match(controls['.promptHint'].textContent,/只读/);
  await submit();
  assert.equal(requests[2].agent,'dsh');
  assert.equal('codexAuth' in requests[2],false);
  assert.equal(requests[2].mode,'auto');
  assert.notEqual(requests[1].requestId,requests[2].requestId);
  run('promptDialog()');
  prompt.value='发布到生产环境';quick.oninput();
  respond=()=>({id:27,state:'hold',mode:'hold',started:false,reason:'等待独立监督'});
  await submit();
  assert.equal(requests[3].agent,'dsh');
  assert.equal(requests[3].mode,'auto');
  assert.equal('high' in requests[3],false);
  assert.equal(notice.last,'等待独立监督');
  run('promptDialog()');
  prompt.value='仅登记，整理登录流程';quick.oninput();
  assert.equal(send.textContent,'保存任务');
  assert.match(hint.textContent,/不调用模型/);
  assert.doesNotMatch(hint.textContent,/费用|上限|选择.*Agent/);
  run("rootKey='b'.repeat(24)");
  await submit();
  assert.match(error.textContent,/目录/);
  assert.equal(requests.length,4);
  run("rootKey='a'.repeat(24)");
  respond=()=>({id:28,state:'ready',mode:'save',started:false});
  await submit();
  assert.equal(requests[4].mode,'auto');
  assert.equal(requests[4].agent,'');
  assert.equal(run('tabAgent'),'dsh');
  assert.equal(notice.last,'已登记任务');
  run('promptDialog()');
  prompt.value='修改配置';quick.oninput();
  notice.last='';
  run("sync=async id=>{select(id);current={id,rev:1,launch_issue:'缺少运行环境，已保留任务'}}");
  respond=()=>({id:29,state:'ready',started:false,reason:'缺少运行环境，已保留任务'});
  await submit();
  assert.equal(selected,29);
  assert.equal(notice.last,'');
  assert.equal(run('launchNotice.reason'),'缺少运行环境，已保留任务');
  assert.equal(error.textContent,'');
  assert.deepEqual(sent,['','codex','','codex','dsh']);
  assert.equal(fromLink('','manual'),'dsh');
  run("promptDialog({id:29,budget_blocked:true,prompt:'预测天气'})");
  assert.match(node('modal').innerHTML,/本次调用上限.*name="runLimit".*value="6"/);
  assert.equal(prompt.value,'预测天气');
  quick.elements.runLimit={value:'3'};
  run("promptDialog({id:29,budget_blocked:true,prompt:'预测天气'})");
  await submit();
  assert.equal(requests.at(-1).calls,3);
  assert.equal(run("preferences.calls"),'6');
  delete quick.elements.runLimit;
  run("preferences.calls='1';promptDialog()");
  prompt.value='修复重连';quick.oninput();
  error.insertAdjacentHTML=(_,html)=>{
    assert.match(html,/本次调用上限.*value="1"/);
    quick.elements.runLimit={value:'1',focus:noop};
  };
  respond=()=>{throw Object.assign(Error('至少需要 3 次调用'),{status:400,minimumCalls:3})};
  await submit();
  assert.equal(prompt.value,'修复重连');
  assert.match(error.textContent,/至少需要 3 次调用/);
  quick.elements.runLimit.value='4';quick.oninput();
  respond=()=>({id:30,started:true});
  await submit();
  assert.equal(requests.at(-1).calls,4);
  assert.equal(run('preferences.calls'),'1');
  delete quick.elements.runLimit;
  run("promptDialog()");
  prompt.value='重复问题';quick.oninput();
  respond=()=>{throw Object.assign(Error('原任务已永久删除'),{status:410})};
  const before=requests.length;
  await submit();
  assert.equal(requests.length,before+1);
  assert.equal(error.textContent,'原任务已永久删除');
  respond=null;await submit();
  assert.notEqual(requests.at(-1).requestId,requests.at(-2).requestId);
  run("promptDialog()");
  prompt.value='超时后重试';quick.oninput();
  respond=()=>({id:45,started:false,state:'trash',reason:'任务 #45 已移入回收站，未重复执行。'});
  await submit();
  assert.notEqual(selected,45);
  assert.match(node('modal').innerHTML,/已移入回收站.*打开回收站/s);
  // 首页的首次提交可能已收到回执，但列表读取失败，或原任务已被移走。
  const contains=node('modal').contains;
  node('modal').contains=()=>false;
  home.innerHTML='';
  let offline=true;
  context.homeSync=syncState;
  context.homeApi=async(name,data)=>{
    if(name!=='state')return context.apiCall(name,data);
    if(offline)throw TypeError('offline');
    return run('({project,instance,rootKey,tasks:[]})');
  };
  run('current=selected=null;tasks=[];api=homeApi;sync=homeSync;welcome()');
  prompt.value='首页断线';quick.oninput();
  respond=()=>{throw TypeError('未收到回执')};
  await submit();
  assert.equal(prompt.readOnly,false);
  assert.equal(send.disabled,false);
  assert.equal(run('draft.prompt'),'首页断线');
  assert.equal(run('pendingPrompt.id'),requests.at(-1).requestId);
  respond=null;
  await submit();
  assert.equal(requests.at(-1).requestId,requests.at(-2).requestId);
  assert.equal(run('syncFailed'),true);
  assert.equal(prompt.readOnly,false);
  assert.equal(prompt.value,'');
  assert.equal(agent.disabled,false);
  assert.equal(send.textContent,'开始执行');
  offline=false;
  await syncState();
  prompt.value='已移走的需求';quick.oninput();
  respond=()=>({id:46,state:'archive',started:false,reason:'任务 #46 已归档。'});
  await submit();
  assert.equal(run('pendingPrompt'),null);
  assert.equal(prompt.readOnly,false);
  assert.equal(prompt.value,'');
  // 保留粘贴内容的尾部限制。超长提示和禁用状态必须在重新打开后依旧有效。
  const lengthy='需'.repeat(3999)+'🔒不要执行';
  prompt.value=lengthy;quick.oninput();
  assert.equal(send.disabled,true);
  assert.match(error.textContent,/4000.*5/);
  run('promptDialog()');
  assert.equal(prompt.value,lengthy);
  assert.equal(send.disabled,true);
  const count=requests.length;
  await submit();
  assert.equal(requests.length,count);
  prompt.value='需'.repeat(3998)+'🔒';quick.oninput();
  assert.equal(error.textContent,'');
  assert.equal(send.disabled,false);
  // 首次使用时只想登记，无需先选 Agent，也不发送模型、认证或调用额度。
  run("enterProject('register-only');promptDialog()");
  prompt.value='仅登记，检查安装包';quick.oninput();
  assert.equal(send.disabled,false);
  assert.equal(send.textContent,'保存任务');
  respond=()=>({id:47,state:'ready',started:false,mode:'save'});
  await submit();
  assert.equal(requests.length,count+1);
  assert.equal(requests.at(-1).agent,'');
  assert.ok(!('calls' in requests.at(-1)||'codexAuth' in requests.at(-1)));
  assert.equal(run("tabAgent"),'');
  run("promptDialog()");
  prompt.value='修复安装包';quick.oninput();
  assert.equal(send.textContent,'开始执行');
  assert.equal(send.disabled,true);
  let focused=false;
  agent.focus=()=>focused=true;
  pressEnter(prompt);
  assert.equal(focused,true);
  agent.value='codex';quick.oninput({target:agent});
  // 直接沿用原需求时没有 input 事件。若回执丢失，重新打开后仍能原样重试。
  prompt.value='';quick.oninput();
  run("promptDialog({id:17,prompt:'沿用原需求'})");
  respond=()=>{throw TypeError('未收到回执')};
  await submit();
  run('promptDialog()');
  assert.equal(prompt.value,'沿用原需求');
  respond=null;await submit();
  assert.equal(requests.at(-1).requestId,requests.at(-2).requestId);
  prompt.value='下一条需求';quick.oninput();
  assert.equal(send.disabled,false);
  node('modal').contains=contains;
}
async function streamHealth(){
  const timers=new Map(),packets=[];
  let reads=0,signal;
  const state=vm.createContext({...context,AbortController,TextDecoder,location:{hash:''},
    setTimeout(fn,ms){timers.set(ms,fn);return ms},clearTimeout:id=>timers.delete(id),
    refreshOnly:()=>{reads++},fetch:async(url,opts)=>{
      assert.equal(url,'/api/events');signal=opts.signal;
      const reader={read:()=>new Promise((resolve,reject)=>{
        packets.push(text=>resolve({value:new TextEncoder().encode(text)}));
        opts.signal.addEventListener('abort',()=>reject(Error('timeout')),{once:true});
      })};
      return {ok:true,body:{getReader:()=>reader}};
    }});
  const evaluate=script=>vm.runInContext(script,state);
  evaluate(source.replace(/\nconnect\(\);\s*$/,''));
  evaluate("token='test';loaded=true;sync=refreshOnly");
  const tick=()=>new Promise(setImmediate);
  let connection=evaluate('connect()');await tick();
  assert.equal(evaluate('connected'),false);
  assert.equal(node('status').textContent,'连接中');
  timers.get(15000)();await connection;
  assert.equal(signal.aborted,true);
  assert.equal(node('status').textContent,'重连中');
  assert.equal(reads,1);
  connection=timers.get(2500)();await tick();
  packets.at(-1)('data: initial\n');await tick();
  assert.equal(evaluate('connected'),false);
  packets.at(-1)('\n');await tick();
  assert.equal(node('status').textContent,'实时同步');
  assert.equal(reads,2);
  const originalStream=signal;
  evaluate("draft={prompt:'未发送'};pendingPrompt={id:'same-request'}");
  assert.equal(evaluate('refreshEnsemble()'),true);
  assert.strictEqual(signal,originalStream);
  assert.equal(evaluate('draft.prompt+pendingPrompt.id'),'未发送same-request');
  assert.equal(reads,3);
  const watch=timers.get(25000);
  packets.at(-1)(': alive\n\n');await tick();
  assert.notEqual(watch,timers.get(25000));
  assert.equal(reads,3);
  timers.get(25000)();await connection;
  assert.equal(reads,4);
  assert.equal(evaluate('connected'),false);
  assert.equal(timers.size,1);
  assert.ok(timers.has(2500));
}
async function directoryRecovery(){
  const timers=new Map(),requests=[],handlers={},signals=[];
  const input={readOnly:false,dataset:{}},send={disabled:false,dataset:{},setAttribute:noop};
  const agent={disabled:false,dataset:{}};
  const home={elements:{prompt:input,agent},isConnected:true,querySelector:q=>q==='[type=submit]'?send:{}};
  const retry={disabled:false,dataset:{do:'reconnect'}};
  const original={project:'/demo',rootKey:'a'.repeat(24),instance:'old',tasks:[]};
  let status=409,snapshot=original,failPost;
  const state=vm.createContext({...context,AbortController,TextDecoder,location:{hash:''},
    webkit:{messageHandlers:{projectUnavailable:{postMessage:msg=>signals.push(msg)}}},home,
    document:{...context.document,addEventListener:(name,fn)=>handlers[name]=fn,
      querySelectorAll:q=>q.includes('button:enabled')?[input,agent,send,retry].filter(field=>!field.disabled):[]},
    setTimeout(fn,ms){timers.set(ms,fn);return ms},clearTimeout:id=>timers.delete(id),
    fetch:async(url,opts)=>{
      requests.push(url);
      if(url==='/api/prompt')return new Promise((_,reject)=>failPost=reject);
      if(url==='/api/events'&&status===200){
        let first=true;
        return {ok:true,body:{getReader:()=>({read(){
          if(first){first=false;return Promise.resolve({value:new TextEncoder().encode('data: initial\n\n')})}
          return new Promise((_,reject)=>opts.signal.addEventListener('abort',()=>reject(Error('closed'))));
        }})}};
      }
      return {ok:status===200,status,json:async()=>status===200?snapshot:{error:'冲突'}};
    }});
  const evaluate=script=>vm.runInContext(script,state);
  evaluate(source.replace(/\nconnect\(\);\s*$/,''));
  node('modal').open=false;
  node('content').querySelector=q=>q==='.quickTask'?home:null;
  evaluate("token='test';loaded=true;project='/demo';rootKey='a'.repeat(24);instance='old';tabAgent='dsh';bindPrompt(home)");
  input.value='待确认的输入';home.oninput();
  await assert.rejects(evaluate("api('step',{id:1})"),e=>e.status===409);
  assert.equal(send.disabled,false);
  const submit=home.onsubmit({preventDefault:noop});
  const requestId=evaluate('pendingPrompt.id');
  await evaluate('connect()');
  assert.deepEqual(requests,['/api/step','/api/prompt','/api/events']);
  failPost(TypeError('未收到回执'));await submit;
  assert.equal(timers.has(2500),false);
  assert.equal(input.value,'待确认的输入');
  assert.equal(input.readOnly,true);
  assert.equal(send.disabled,true);
  assert.equal(retry.disabled,false);
  handlers.visibilitychange();
  await evaluate('sync()');
  await assert.rejects(evaluate("api('prompt',{requestId:'original'})"),/目录/);
  assert.equal(requests.length,3);
  status=200;
  for(const change of [{project:'/other'},{rootKey:'b'.repeat(24)},{instance:'new'}]){
    snapshot={...original,...change};
    await evaluate('connect()');
    assert.equal(send.disabled,true);
    assert.equal(evaluate('instance'),'old');
    assert.equal(evaluate('pendingPrompt.id'),requestId);
  }
  assert.deepEqual(signals,['moved']);
  snapshot=original;
  const reconnect=evaluate('connect()');
  await new Promise(setImmediate);
  assert.equal(send.disabled,false);
  assert.equal(input.readOnly,false);
  assert.deepEqual(signals,['moved','available']);
  assert.equal(evaluate('draft.prompt+pendingPrompt.id'),'待确认的输入'+requestId);
  status=409;
  await evaluate('sync()');await reconnect;
  assert.equal(send.disabled,true);
  assert.equal(timers.has(2500),false);
  status=401;
  await evaluate('connect()');
  assert.equal(evaluate('token===null&&draft===null&&pendingPrompt===null'),true);
  assert.equal(evaluate('refreshEnsemble()'),false);
  assert.equal(requests.filter(url=>url==='/api/prompt').length,1);
}
async function existingRuns(){
  // 仅取消等待中的请求。断线重试仍沿用同一编号，不让「正在发起」永久占用按钮。
  let abort;
  context.AbortController=AbortController;
  context.setTimeout=fn=>{abort=fn};
  context.fetch=(_,opts)=>new Promise((resolve,reject)=>opts.signal.addEventListener('abort',()=>reject(Error('timeout'))));
  const pending=request('run',{id:41});
  abort();
  await assert.rejects(pending,/回执超时/);
  delete context.setTimeout;
  delete context.fetch;
  const actions=node('actions'),content=node('content'),modal=node('modal'),picker=node('taskAgent');
  const sent=[],requests=[],notices=[];
  let respond,refreshes=0;
  context.webkit={messageHandlers:{selectedAgent:{postMessage:value=>sent.push(value)}}};
  context.postRun=async(name,data)=>{
    if(name==='codex-auth')return authStatus();
    requests.push({name,...data});
    return respond(name,data);
  };
  context.notice=message=>notices.push(message);
  context.refresh=async()=>{refreshes++};
  modal.querySelector=()=>form;
  picker.focus=noop;
  run(`api=postRun;sync=refresh;toast=notice;modal.open=false;enterProject('runs');
    const weather={id:41,rev:1,state:'ready',level:0,title:'预测一下明天的天气怎么样，请使用多种算法',
      check:'对比不同算法的预测结果',next:['claim'],lead:['local','local'],run_modes:{codex:'read',dsh:'read'},
      events:[{seq:1,action:'create',agent:'Local',ref:'local',role:'统筹',at:'2026-01-02'}]};
    function openTask(extra={}){
      current={...weather,...extra};tasks=[current];selected=current.id;draw(current);
    }
    preferences.calls='7';rootKey='c'.repeat(24);openTask()`);
  const click=(action,rev)=>listeners.click({target:{closest:()=>({dataset:{do:action,id:'41',rev:String(rev)}})}});
  const start=()=>click('run',1);
  assert.match(content.innerHTML,/预测一下明天的天气怎么样，请使用多种算法/);
  const taskHeading=content.innerHTML.match(/<div class="taskHeading">([\s\S]*?)<\/div>/)[1];
  assert.match(taskHeading,/只读调研.*待执行/s);
  assert.doesNotMatch(taskHeading,/#41\b/);
  assert.match(content.innerHTML,/<details class="historyPanel"><summary>交接记录[^<]*<\/summary>\s*<div class="between"><div class="group">\s*<small>任务编号 #41<\/small>/);
  assert.match(actions.innerHTML,/请选择 Agent[\s\S]*data-do="run"[^>]+disabled/);
  await start();
  assert.equal(requests.length,0);
  picker.onchange({target:{value:'external'}});
  picker.onchange({target:{value:'codex'}});
  assert.deepEqual(sent,['','codex']);
  assert.equal(stored.get('agent:runs'),'codex');
  assert.match(actions.innerHTML,/只读.*费用[\s\S]*value="codex" selected[\s\S]*开始执行/);
  assert.doesNotMatch(actions.innerHTML,/领取|命令|<form|data-step|自主执行/);
  const success=(_,data)=>({id:data.id,started:true,mode:'read',resumed:false});
  respond=success;
  await Promise.all([start(),start()]);
  assert.equal(requests.length,1);
  const {requestId,...payload}=requests[0];
  assert.match(requestId,/^[0-9a-f]{32}$/);
  assert.deepEqual(payload,{name:'run',id:41,rev:1,agent:'codex',ref:'local',rootKey:'c'.repeat(24),calls:7});
  assert.equal(refreshes,1);
  assert.doesNotMatch(actions.innerHTML,/data-do="run"/);
  assert.match(actions.innerHTML,/正在同步运行状态.*刷新状态/s);
  assert.doesNotMatch(content.innerHTML,/手动领取|生成终端命令/);
  await start();
  assert.equal(requests.length,1);
  // 即使任务版本未变，调度开始和结束也必须刷新。
  run("api=async()=>{throw Error('请求中断')}");
  await syncState();
  assert.equal(run("syncFailed"),true);
  run(`api=async name=>name==='state'?{project,instance,rootKey,tasks} : {...weather}`);
  await syncState();
  assert.equal(run("syncFailed"),false);
  assert.match(actions.innerHTML,/开始执行/);
  run(`api=async name=>name==='state'?{project,instance,rootKey,tasks} : {...weather,running:true}`);
  await syncState();
  assert.doesNotMatch(actions.innerHTML,/开始执行/);
  run(`api=postRun;openTask({level:2,check:'条件</textarea>核对'}) ;step('claim')`);
  assert.match(modal.innerHTML,/name="scope"[^>]*value="task\/41"/);
  assert.match(modal.innerHTML,/name="note"[^>]*>接手任务「预测.*条件&lt;\/textarea&gt;核对/);
  // 断点沿用预算，不能因上次选择了 DSH 而自动换到 Codex。
  run(`rememberAgent('dsh');openTask({resumable:true,resume_mode:'write',resume_verify:'builtin',run_modes:{codex:'patch'}})`);
  assert.match(actions.innerHTML,/需选择 Codex[\s\S]*value="dsh" disabled[\s\S]*继续执行/);
  await start();
  assert.equal(requests.length,1);
  picker.onchange({target:{value:'codex'}});
  assert.match(actions.innerHTML,/生成补丁.*不会自动合入/);
  chooseAuth('login');
  respond=(_,data)=>({...success(_,data),jobId:'run-active'});
  await start();
  assert.equal(requests.length,2);
  assert.equal(requests[1].codexAuth,'login');
  assert.match(actions.innerHTML,/正在核对断点.*暂停.*取消任务/s);
  assert.deepEqual(Object.keys(requests[1]).sort(),['agent','codexAuth','id','name','ref','requestId','rev','rootKey']);
  assert.equal(requests[1].ref,'local');
  run(`openTask({state:'review',resumable:true,next:['approve','reject']})`);
  assert.match(actions.innerHTML,/继续复核/);
  run(`openTask({resumable:true,resume_mode:'write',run_blocked:'请核对原命令'})`);
  assert.doesNotMatch(actions.innerHTML,/data-do="run"/);
  assert.match(content.innerHTML,/生成终端命令/);
  run(`openTask({run_blocked:'不要执行<test>'})`);
  assert.match(actions.innerHTML,/不要执行&lt;test&gt;/);
  assert.doesNotMatch(content.innerHTML,/生成终端命令/);
  await start();
  for(const extra of ['high:true','waiting_for:[8]','children:{2:"done"}','running:true','state:"accept",next:["finish"]']){
    run(`openTask({${extra}})`);
    assert.doesNotMatch(actions.innerHTML,/data-do="run"/);
    await start();
  }
  assert.match(actions.innerHTML,/完成验收/);
  assert.equal(requests.length,2);
  run("openTask()");
  picker.onchange({target:{value:'dsh'}});
  respond=()=>{throw Error('连接中断')};
  await start();
  respond=()=>{throw Object.assign(Error('服务返回的原始提示'),{status:409})};
  await start();
  assert.equal(requests[2].agent,'dsh');
  assert.equal('codexAuth' in requests[2],false);
  assert.deepEqual(requests[2],requests[3]);
  assert.equal(notices.at(-1),'服务返回的原始提示');
  respond=()=>{throw Object.assign(Error('缺少凭据'),{status:400})};
  await start();
  assert.equal(notices.at(-1),'缺少凭据');
  assert.notEqual(requests[3].requestId,requests[4].requestId);
  assert.match(actions.innerHTML,/缺少凭据/);
  // 失败后切换 Agent，上一种接入方式的错误应当消失。
  picker.onchange({target:{value:'codex'}});
  assert.doesNotMatch(actions.innerHTML,/缺少凭据/);
  picker.onchange({target:{value:'dsh'}});
  let finish;
  respond=()=>new Promise(resolve=>{finish=resolve});
  const later=start();
  run('openTask({id:42})');
  finish({id:41,started:true});
  await later;
  assert.equal(run('selected'),42);
  assert.match(actions.innerHTML,/data-id="42"/);
  // 仅允许本人手动领取且已明确确认停写的普通任务。
  run(`const held={state:'active',owner:['local','local'],next:['submit','release'],rev:3}`);
  for(const extra of ['owner:["local","other"]','owner:["codex","local"]','high:true','running:true',
                      'children:{8:"done"}','run_blocked:"禁止执行"','run_modes:undefined']){
    run(`openTask({...held,${extra}})`);
    assert.doesNotMatch(actions.innerHTML,/交给 Agent/);
  }
  run(`signer='run-abc';openTask({...held,owner:['local','run-abc']})`);
  assert.doesNotMatch(actions.innerHTML,/交给 Agent/);
  run(`signer='local';openTask(held)`);
  await click('transfer',3);
  assert.match(actions.innerHTML,/交给 Agent/);
  assert.match(modal.innerHTML,/已停止手动操作，交给 Agent/);
  assert.equal(requests.length,6);
  respond=(name,data)=>name==='step'?{id:41,state:'ready',rev:4}:success(name,data);
  await form.onsubmit({preventDefault:noop});
  assert.deepEqual(requests[6],{name:'step',id:41,rev:3,action:'release',agent:'Local',ref:'local',note:'已停止手动操作，交给 Agent 继续处理。'});
  assert.equal(requests[7].name,'run');
  assert.equal(requests[7].rev,4);
  run(`openTask(held);confirmTransfer(41,3)`);
  respond=()=>({id:41,state:'hold',rev:4});
  await form.onsubmit({preventDefault:noop});
  assert.equal(requests.length,9);
  // 成功停写后若模型未能启动，刷新为原任务的待执行状态，重试不重复停写。
  run(`openTask(held);sync=async()=>openTask({rev:4})`);
  await click('transfer',3);
  respond=name=>{
    if(name==='step')return {id:41,state:'ready',rev:4};
    throw Object.assign(Error('请先配置模型'),{status:400});
  };
  await form.onsubmit({preventDefault:noop});
  assert.equal(notices.at(-1),'请先配置模型');
  assert.match(actions.innerHTML,/开始执行/);
  respond=success;
  await click('run',4);
  assert.deepEqual(requests.slice(-3).map(x=>[x.name,x.rev]),[['step',3],['run',4],['run',4]]);
  run("sync=refresh;preferences.calls='1';openTask()");
  respond=()=>{throw Object.assign(Error('至少需要 3 次调用'),{status:400,minimumCalls:3})};
  await start();
  assert.match(actions.innerHTML,/本次调用上限.*value="1"/);
  node('onceCalls').oninput({target:{value:'5'}});
  respond=success;await start();
  assert.equal(requests.at(-1).calls,5);
  assert.equal(run("preferences.calls"),'1');
  run("openTask({resumable:true,resume_planning:true,calls_used:1,calls_limit:4})");
  assert.match(actions.innerHTML,/已用 1 次.*剩余 3 次.*继续规划/s);
  await streamHealth();
}
async function codexAccess(){
  const picker={options:[{}]},button={},note={},calls=[];
  const box={querySelector:q=>q==='select'?picker:button};
  const hint={closest:()=>({elements:{agent:{value:run('tabAgent')}}})};
  context.document.querySelectorAll=q=>({'.promptHint':[hint],'.codexAuth':[box],'.authNote':[note]})[q]||[];
  let auth=()=>authStatus();
  context.probe=async(name,body)=>{
    calls.push([name,body]);
    return auth();
  };
  const detect=()=>listeners.click({target:{closest:()=>({dataset:{do:'detectAuth'}})}});
  const enter=async script=>{run(script);await new Promise(setImmediate)};
  run("api=probe;enterProject('access');rememberAgent('dsh');setup()");
  node('setupAgent').value='codex';
  node('setupAgent').onchange();
  assert.match(node('accessSteps').innerHTML,/在任务中选择 Codex 后自动检测/);
  assert.equal(calls.length,0);
  assert.equal(box.hidden,true);
  await enter("rememberAgent('codex')");
  assert.deepEqual(calls,[['codex-auth',undefined]]);
  assert.equal(box.hidden,false);
  assert.equal(picker.value,'auto');
  assert.equal(picker.options[0].textContent,'自动 · Codex 登录');
  assert.match(run('authControls()'),/自动 · Codex 登录[\s\S]*重新检测 Codex/);
  run("setup()");
  assert.match(node('accessSteps').innerHTML,/ChatGPT 登录[\s\S]*自动 · Codex 登录/);
  assert.equal(calls.length,1);
  chooseAuth('key');
  assert.equal(picker.value,'key');
  assert.match(note.textContent,/API Key.*单独计费/);
  assert.match(hint.textContent,/API Key.*单独计费/);
  assert.equal(stored.get('codexAuth:access'),'key');
  auth=()=>authStatus(true,false);
  await detect();
  assert.equal(picker.value,'key');
  assert.match(note.textContent,/API Key.*不可用.*不会自动切换/);
  assert.equal(run("authFor('codex').codexAuth"),'key');
  assert.equal(run("authFor('dsh').codexAuth"),undefined);
  await enter("enterProject('access')");
  assert.equal(picker.value,'key');
  auth=()=>authStatus(false,true);
  chooseAuth('auto');
  await detect();
  assert.equal(picker.options[0].textContent,'自动 · API Key');
  assert.match(note.textContent,/API Key.*单独计费/);
  assert.equal(run("authFor('codex').codexAuth"),undefined);
  chooseAuth('login');
  assert.match(note.textContent,/Codex 登录.*不可用.*不会自动切换/);
  assert.equal(run("authFor('codex').codexAuth"),'login');
  chooseAuth('auto');
  auth=()=>authStatus(false,false);
  await detect();
  assert.equal(picker.options[0].textContent,'自动 · 未就绪');
  assert.match(note.textContent,/当前未登录，请重新检测/);
  assert.equal(button.disabled,false);
  auth=()=>{throw Error('后端暂不可用')};
  await detect();
  assert.match(note.textContent,/暂时无法检测/);
  assert.equal(button.disabled,false);
  // 切换项目或 Agent 后，旧检查不得覆盖当前选择。
  let resolve;
  auth=()=>new Promise(done=>{resolve=done});
  const pending=detect();
  assert.equal(button.disabled,true);
  chooseAuth('key');
  run("enterProject('another');rememberAgent('dsh')");
  resolve(authStatus());
  await pending;
  assert.equal(box.hidden,true);
  assert.equal(run('authChoice'),'auto');
  assert.equal(run('authState'),null);
  const count=calls.length;
  await detect();
  assert.equal(calls.length,count);
  auth=()=>authStatus();
  await enter("rememberAgent('codex')");
  run("openTask({launch_issue:'Codex 隔离执行需要在启动环境中配置 CODEX_API_KEY 或 OPENAI_API_KEY，不读取桌面登录'})");
  assert.doesNotMatch(node('content').innerHTML,/不读取桌面登录/);
  assert.match(node('actions').innerHTML,/自动 · Codex 登录/);
  run("openTask({launch_issue:'请检查 Git 仓库根目录'})");
  assert.match(node('content').innerHTML,/请检查 Git 仓库根目录/);
  run('setup()');
  const savedData=context.FormData;
  context.FormData=class {constructor(){return new URLSearchParams({calls:'19'})}};
  await form.onsubmit({preventDefault:noop});
  context.FormData=savedData;
  assert.match(hint.textContent,/最多调用 19 次/);
  assert.ok(calls.every(([name,data])=>name==='codex-auth'&&data===undefined));
}
// 分流再汇合，只用实际交接来源绘图。缺失上游时不能把相邻会话当成依赖。
const flow=run("topologyLayout([{id:'a'},{id:'b',prior:['a']},{id:'c',prior:['a']},{id:'d',prior:['b','c','gone']}])");
assert.equal(flow.columns.map(col=>col.map(x=>x.id).join('')).join('|'),'a|bc|d');
assert.equal(flow.edges.map(e=>e.from+e.to).sort().join(' '),'ab ac bd cd');
assert.equal(flow.height,4*flow.row);
assert.ok(flow.edges.every(edge=>edge.d&&!edge.d.includes('NaN')));
const fan=run("topologyLayout(Array.from({length:32},(_,i)=>({id:i,prior:i?[0,0]:[]})))");
assert.equal(fan.edges.length,31);
assert.ok(fan.width<=36);
assert.equal(fan.height,fan.row*32);
assert.equal(run("topologyLayout([{id:'1'},{id:'2',prior:['gone']}]).edges.length"),0);
const parallel=run("topologyLayout([{id:1},{id:2,prior:[1]},{id:3,prior:[1]},{id:4,prior:[2]},{id:5,prior:[3]}])");
const tracks=parallel.edges.filter(e=>e.to-e.from===2).map(e=>e.d.match(/H(\d+)/)[1]);
assert.equal(new Set(tracks).size,3);
const side=run("roleTopology({conversations:[{id:'a',role:'上游',redirected:true},{id:'b',role:'<script>',prior:['a']}]},'b')");
assert.match(side,/因调整停止.*&lt;script&gt;.*调整后接续 上游/s);
const org=run(`organizationChart({id:41,title:'原题',conversations:[
  {id:'a',role:'上游',goal:'原题',redirected:true},
  {id:'b',role:'分析',prior:['a']},{id:'c',role:'<script>',prior:['a']},
  {id:'d',role:'评审',prior:['b','c','gone']}]})`);
assert.equal((org.match(/class="orgLevel"/g)||[]).length,3);
assert.equal((org.match(/class="orgNode"/g)||[]).length,4);
assert.match(org,/因调整停止.*调整后接续 上游.*&lt;script&gt;.*承接 分析.*上游未在当前记录中/s);
assert.doesNotMatch(org,/NaN|<script>|原题/);
// 两个视图均只用正交实线。检查交接图，不限制角色图标内部的绘制方式。
for(const graph of [side,org]){
  const wires=graph.match(/<svg aria-hidden="true"[^>]*>.*?<\/svg>/s)[0];
  assert.doesNotMatch(wires,/stroke-dasharray/);
  assert.match(wires,/d="M[0-9]/);
  for(const [,path] of wires.matchAll(/ d="([^"]*)"/g))assert.match(path,/^[MHV0-9. ]*$/);
}
const retryFlow=`[{id:'p',role:'规划',status:'completed'},
  {id:'a',role:'开发',role_label:'行简 · 开发',step:1,prior:['p'],status:'cancelled',redirected:true},
  {id:'b',role:'开发',role_label:'修远 · 开发',step:2,prior:['p'],status:'completed'},
  {id:'c',role:'开发',role_label:'行简 · 开发',step:1,prior:['a'],status:'completed'},
  {id:'d',role:'互测',prior:['c','b'],status:'completed'}]`;
const retryMap=run(`organizationLayout(${retryFlow})`);
assert.equal(retryMap.points.get('a').x,retryMap.points.get('c').x);
assert.equal(retryMap.points.get('p').x,retryMap.points.get('d').x);
assert.ok(retryMap.paths.every(d=>/^M[\d.]+ [\d.]+(V[\d.]+H[\d.]+)*V[\d.]+$/.test(d)));
const bypass=run("organizationLayout([{id:0},{id:1,prior:[0]},{id:2,prior:[0,1]}])");
assert.match(bypass.paths[1],/^M100 \d+V\d+H(?!100V)\d+V\d+H100V\d+$/);
const reversed=run("organizationLayout([{id:0},{id:1},{id:2,prior:[1]},{id:3,prior:[0]}])");
assert.equal(reversed.points.get(2).x,reversed.points.get(1).x);
assert.equal(reversed.points.get(3).x,reversed.points.get(0).x);
assert.ok(reversed.paths.every(d=>!d.includes('H')));
const cross=run("organizationLayout([{id:0},{id:1},{id:2,prior:[0]},{id:3,prior:[0]},{id:4,prior:[1,2]}])");
assert.ok(cross.edges[2].bends[0].track<cross.edges[1].bends[0].track);
const dense=run("topologyLayout(Array.from({length:32},(_,id)=>({id,prior:id<16?[]:[id-16]})),3)");
assert.ok(dense.focused&&dense.width<=36);
assert.equal(dense.columns.flat().length,32);
assert.equal(dense.edges.filter(e=>e.d).map(e=>e.to).join(','),'19');
for(const graph of [run(`organizationChart({conversations:${retryFlow}})`),run(`roleTopology({conversations:${retryFlow}},'c')`)]){
  assert.match(graph,/步骤 1 · 实现与自测，因调整停止.*步骤 2 · 实现与自测，回复完成.*重做步骤 1 · 实现与自测，回复完成/s);
  assert.doesNotMatch(graph,/第 \d+ [轮次]|已调整|已恢复|已回复|重做步骤 2/);
}
assert.doesNotMatch(run("organizationChart({conversations:[{id:1,redirected:true},{id:2,prior:['unknown']}]})"),/重做/);
assert.equal(run("chatState({status:'redirected'}).label"),'因调整停止');
assert.equal(run("chatState({status:'running',reconnecting:true}).label"),'正在重连');
assert.equal(run("chatState({status:'completed'},true).label"),'待你回复');
assert.equal(run("chatState({status:'cancelled'}).label"),'已取消');
assert.equal(run("chatState({status:'interrupted'}).label"),'已中断');
assert.equal(run("stepLabel({step:2},'开发 · 步骤 2')"),'');
const olderMenu=run(`roundMenu({hasEarlier:true},${retryFlow}.slice(1,3),null)`);
assert.match(olderMenu,/最近一轮.*倒数第 2 轮/s);
assert.doesNotMatch(olderMenu,/步骤|第 1 轮/);
// 专业随分工变化，身份不靠专业名；旧任务的冲突记录不能把角色改成错误的专业。
const roleTest=run(`(()=>{
  const dev={agent:'codex',step:1,id:'x',role:'开发',role_label:'行简 · 开发',goal:'修复日志重复'};
  const read=(module,history=[])=>roleProfiles({conversations:[{...dev,module}],
    events:history.map(text=>({team:[{...dev,module:text}]}))}).get('x');
  const cases=['前端','后端','数据库','性能优化','步骤 1','目标','日志推送'].map(m=>read(m));
  const chats=${retryFlow};
  const profiles=roleProfiles({conversations:chats});
  const members=organizationMembers(chats,profiles);
  const visual=organizationChart({conversations:chats},profiles,members);
  const separate=[{...dev,role:'分析',role_label:'知微 · 分析'},{...dev,role:'分析',role_label:'知微 · 分析',step:2,id:'y'}];
  const sameName=roleGroups(separate,roleProfiles({},separate)).size;
  const reassigned=[{...dev,module:'前端'},{...dev,module:'后端',id:'z'}];
  const byModule=roleGroups(reassigned,roleProfiles({},reassigned)).size;
  const pair=[reassigned[0],{...dev,id:'r',step:2,module:'前端',role_label:'修远 · 开发'}];
  const task={id:42,conversations:pair},people=roleProfiles(task);
  const views=[organizationChart(task),roleTopology(task,'x'),roleButtons(task,roleGroups(pair,people),pair[0],people),
    pair.map(c=>chatHeading(c,people.get(c.id).name,false,people.get(c.id))).join('')];
  const branch=[...chats,{...dev,prior:['a'],step:3}];
  const unmerged=organizationMembers(branch,roleProfiles({},branch));
  const old=roleButtons({conversations:chats},roleGroups(chats,profiles),chats[1],profiles);
  const unsafe=organizationChart({conversations:[{...dev,module:'<b>password=hidden'}]});
  return {cases,views,visual,sameName,byModule,mixed:read('前端与后端'),old,unsafe,unmerged:unmerged.length,original:chats[3].prior.join(),
    history:read(undefined,['前端','前端']),conflict:read(undefined,['前端','数据库']),direct:read('后端',['前端'])};
})()`);
assert.ok(roleTest.cases.every(c=>c.name==='行简 · 开发'));
for(const view of roleTest.views){
  for(const name of ['行简','修远']){
    assert.equal(view.split('href="#mark-'+name+'"').length,2);
    assert.ok(view.includes(name+' · 开发'));
  }
  assert.match(view,/前端/);
}
assert.match(run("roleIcon('怀瑾 · 开发')"),/href="#mark-怀瑾"/);
assert.match(run("roleIcon('客座 · 评审')"),/fallback.*客/);
assert.doesNotMatch(run("roleIcon('<img> · 开发')"),/<img>|href=/);
assert.equal(roleTest.cases[0].summary,'前端 · 修复日志重复');
assert.equal(roleTest.cases[4].summary,'修复日志重复');
assert.equal(roleTest.cases[6].summary,'日志推送');
assert.equal(roleTest.history.field,'前端');
assert.equal(roleTest.conflict.field,'');
assert.equal(roleTest.direct.field,'后端');
assert.equal(roleTest.sameName,2);
assert.equal(roleTest.byModule,2);
assert.equal(roleTest.mixed.name,'行简 · 开发');
assert.equal(roleTest.mixed.summary,'前端与后端');
assert.equal(roleTest.original,'a');
assert.equal(roleTest.unmerged,6);
assert.match(roleTest.visual,/data-from="p" data-to="c".*data-id="c".*重做步骤 1.*data-id="b"/s);
assert.doesNotMatch(roleTest.visual,/data-id="a"|因调整停止/);
assert.match(roleTest.old,/data-id="a" aria-pressed="true".*因调整停止/s);
assert.doesNotMatch(roleTest.unsafe,/<b>|hidden["< ]*，|password=hidden/);
assert.match(roleTest.unsafe,/&lt;b&gt;\[已遮盖\]/);
assert.match(run("organizationChart({id:41,conversations:[{id:'a',role:'分析'}]})"),/orgChart single.*orgCanvas independent/s);
assert.doesNotMatch(org,/orgChart single/);
assert.match(run("publicReply(JSON.stringify({steps:[{module:'视图',goal:'复现',after:[]}]}),'规划')"),/1. 视图 · 复现/);
const review="{decision:'pass',checks:[{id:1,method:'运行测试',expected:'通过',observed:'通过'}]}";
const reviewText='建议通过\n检查 1 · 运行测试\n预期 通过　实际 通过';
assert.equal(run(`publicReply(JSON.stringify(${review}),'评审')`),reviewText);
assert.equal(run(`publicReply(JSON.stringify({...${review},step_checks:[
  {id:2,method:'检查交付',expected:'两份',observed:'两份'}]}),'评审')`),reviewText+'\n步骤 2 · 检查交付\n预期 两份　实际 两份');
assert.equal(run("publicReply('{invalid','规划')"),'{invalid');
const invalidChat={status:'completed',role:'评审',role_label:'明澈 · 评审',events:[
  {kind:'message',text:'{"decision":"pass","checks":[]}',review_issue:'复核记录无效 · 未核实<边界>'}]};
context.invalidChat=invalidChat;
assert.equal(run('chatState(invalidChat).label'),'复核未通过');
const invalidLine=run('chatEvent(invalidChat.events[0],invalidChat)');
assert.match(invalidLine,/未核实&lt;边界&gt;/);
assert.doesNotMatch(invalidLine,/建议通过/);
assert.match(run("chatEvent({kind:'user',text:'改为<点击>'})"),/你.*改为&lt;点击&gt;/);
assert.match(run("chatEvent({kind:'handoff',text:'用户补充 · 杭州'})"),/class="chatEvent user".*你.*杭州/);
assert.doesNotMatch(run("chatEvent({kind:'reasoning',text:'私有内容'})"),/私有内容/);
assert.match(run("chatEvent({kind:'message',text:'我会核对',commentary:true},{role_label:'知微 · 分析'})"),/知微 · 进展.*我会核对/);
// 启动、重连、静默、恢复和工具进度统一放在对话外，保留用户方向、进展与最终回复。
const focusedChat=run(`(()=>{
  const c={agent:'codex',events:[
    {kind:'handoff',text:'接续用户方向 · 使用上海时区'},
    {kind:'status',text:'已开始处理'},
    {kind:'error',text:'连接中断，Codex 正在重连（4/5）'},
    {kind:'status',text:'会话已静默 90 秒，仍在等待客户端返回。'},
    {kind:'error',text:'连接中断，Codex 正在重连（5/5）'},
    {kind:'status',text:'连接已恢复'},
    {kind:'message',text:'正在查日历',commentary:true},
    {kind:'tool',text:'运行命令 · 进行中'},
    {kind:'tool',text:'运行命令 · 退出码 0'},
    {kind:'message',text:'今天是星期五'}]};
  const {rows,details}=chatRows(c);
  return [userRequest({events:[],prompt:'今天周几'})+rows.map(e=>chatEvent(e,c)).join(''),chatDetails(c,details)];
})()`);
assert.match(focusedChat[0],/今天周几.*你.*使用上海时区.*进展.*正在查日历.*今天是星期五/s);
assert.doesNotMatch(focusedChat[0],/已开始处理|重连|静默|连接已恢复|运行命令/);
assert.match(focusedChat[1],/class="chatRun"><summary>运行详情.*静默.*连接已恢复.*退出码 0/s);
assert.equal(run("chatGoal({prompt:'今天周几'},{goal:'今天周几'})"),'');
assert.equal(run("chatRows({events:[{kind:'tool',text:'运行命令 · 退出码 1'},{kind:'error',text:'认证失败'},{kind:'status',text:'连续 4 次重复操作，请核对进展'}]}).rows.length"),3);
assert.equal(run("publicReply(JSON.stringify({status:'needs_input',question:'哪个城市？'}),'分析')"),'哪个城市？');

// 同名分工分开计量。只将有同分工调整前序的会话列为重做，连续调整也不重复计入。
const usageReport=run(`(()=>{
  const dev={agent:'codex',role:'开发',step:1,module:'界面<组件>',status:'completed'};
  return chatUsage({},[
    {...dev,id:'a',status:'cancelled',redirected:true,tokens:null},
    {...dev,id:'b',status:'redirected',prior:['a'],tokens:12},
    {...dev,id:'c',prior:['b'],tokens:3000},
    {...dev,id:'d',prior:['c'],tokens:100},
    {...dev,id:'e',step:2,prior:['b'],tokens:0},
    {id:'f',role:'<评审>',tokens:'24'}
  ]);
})()`);
assert.match(usageReport,/共 6 个会话.*已知 3,112 Token · 2 次未知/);
assert.match(usageReport,/开发 · 步骤 1 · 界面&lt;组件&gt; · Codex · 4 次.*已知 3,112 Token · 1 次未知/);
assert.match(usageReport,/因调整停止 2 次.*已知 12 Token · 1 次未知/);
assert.match(usageReport,/调整后重做 1 次.*3,000 Token/);
assert.match(usageReport,/开发 · 步骤 2 .*1 次.*>0 Token/);
assert.match(usageReport,/&lt;评审&gt;.*用量未知/);
assert.doesNotMatch(usageReport,/<组件>|<评审>|24 Token/);
const plannedUsage=run(`chatUsage({},[
  {id:'a',role:'规划',agent:'codex',role_label:'云舟 · 规划',redirected:true,tokens:7},
  {id:'b',role:'规划',agent:'codex',role_label:'经纬 · 架构',prior:['a'],tokens:36},
  {id:'c',role:'规划',agent:'dsh',role_label:'经纬 · 架构',prior:['a'],tokens:5}])`);
assert.match(plannedUsage,/调整后重做 1 次.*36 Token/);
assert.doesNotMatch(plannedUsage,/调整后重做 2 次/);
// 旧会话未保存模块。跨版本续作时，只有唯一匹配的历史分工可以补齐它。
const resumedUsage=run(`(()=>{
  const dev={agent:'codex',role:'开发',step:1};
  const chats=[{...dev,id:'a',redirected:true},{...dev,id:'b',module:'接口',prior:['a'],tokens:36}];
  const report=modules=>chatUsage({events:modules.map(module=>({team:[{...dev,module}]}))},chats);
  return [report(['接口']),report(['接口','页面']),report(['页面'])];
})()`);
assert.match(resumedUsage[0],/调整后重做 1 次.*36 Token/);
assert.doesNotMatch(resumedUsage[1]+resumedUsage[2],/调整后重做/);
const missingUsage=run("chatUsage({},[undefined,null,-1,NaN,1.25,true,2**53].map((tokens,id)=>({id,tokens})),true)");
assert.match(missingUsage,/仅统计已加载的 7 个会话.*用量未知/);
assert.doesNotMatch(missingUsage,/\d Token/);

async function conversationsAndControl(){
  assert.match(run("maskChat('消耗 token: 5000，如何优化？')"),/5000/);
  assert.equal(run("maskChat('消耗 token: 5000，password=“demo secret”')"),'消耗 token: 5000，[已遮盖]');
  assert.doesNotMatch(run(`maskChat('API_KEY：DEMO_KEY password = "demo secret" token: 123')`),/DEMO_KEY|demo|secret|123/);
  const panel=node('conversations'), content=node('content'), actions=node('actions'), modal=node('modal');
  const click=(action,extra={})=>listeners.click({target:{closest:()=>({dataset:{do:action,...extra}})}});
  const requests=[];
  const ref='019a1234-1234-4567-b890-123456789abc',at='2026-01-02T10:20:30Z';
  const chat={id:'one',agent:'codex',ref,role:'分析',role_label:'知微 · 分析',step:1,model:'mini',effort:'high',
    started:at,updated:at,status:'running',native:false,goal:'对比方法<unsafe>',events:[],prior:[]};
  const pages=[];
  let task=run("({...weather,running:true,jobId:'job-a',conversations:[]})");
  const otherTasks=[];
  let trashed=[{id:42,title:'任务<unsafe>',rev:2,at},{id:43,title:'另一项',rev:3,at}];
  context.liveApi=async(name,data)=>{
    if(name.startsWith('tasks/41/conversations/')){
      pages.push(name);
      return {id:41,hasEarlier:false,conversations:[{...chat,status:'completed',id:'early',role_label:'明澈 · 评审',tokens:33,
        events:[{kind:'message',at,text:'更早的结果<old>'},{kind:'reasoning',at,text:'私有内容'}]}]};
    }
    if(name==='state')return {project:run('project'),instance:run('instance'),rootKey:run('rootKey'),tasks:[{...task},...otherTasks]};
    if(name==='tasks/41')return {...task};
    if(name==='trash')return trashed.slice();
    requests.push({name,...data});
    if(name==='purge'){
      const removed=Array.from(data.items,x=>x.id);
      trashed=trashed.filter(x=>!removed.includes(x.id));
      return {removed};
    }
    if(name==='run')return {id:41,started:true};
    return {};
  };
  modal.open=false;
  modal.showModal=()=>modal.open=true;
  modal.close=()=>modal.open=false;
  modal.contains=()=>true;
  modal.querySelector=()=>form;
  run("loaded=true;api=liveApi;sync=refresh;tabAgent='codex';authChoice='auto';rootKey='e'.repeat(24);openTask()");
  await syncState();
  assert.match(actions.innerHTML,/暂停.*取消任务/s);
  assert.equal(node('showUsage').hidden,true);
  assert.match(panel.innerHTML,/等待.*客户端/s);
  assert.doesNotMatch(panel.innerHTML,/预测一下明天的天气|chatLog/);
  assert.match(run(`activity({...current,events:[{agent:'Local',note:'正在查询两组公开预报 · Open-Meteo'}]})`),/两组公开预报/);
  // 模型事件和任务版本独立到达。不能重绘整页、关闭手头的弹窗或改变原任务对象。
  modal.open=true;
  const before=run('current');
  content.innerHTML='原页面';
  task.conversations=[chat];
  await syncState();
  assert.equal(node('showUsage').hidden,false);
  assert.match(run("activity(current,Date.parse(current.conversations[0].updated)+120000)"),/Codex 执行中.*2 分钟前/);
  assert.strictEqual(run('current'),before);
  assert.equal(content.innerHTML,'原页面');
  assert.equal(modal.open,true);
  const expectOverview=()=>{
    assert.match(panel.innerHTML,/组织架构.*orgChart.*orgNode/s);
    assert.doesNotMatch(panel.innerHTML+node('roleList').innerHTML,/chatLog|steerBox|预测一下明天的天气|仅对话可见|说明&lt;unsafe&gt;|aria-pressed="true"/);
    assert.equal(run("chatSelection.has(current.id)"),false);
  };
  expectOverview();
  modal.close();
  task.conversations=[{...chat,events:[{at,kind:'message',text:'仅对话可见',partial:true}]}];
  await syncState();
  expectOverview();
  const role={dataset:{do:'selectChat',taskId:'41',id:'one'},closest:s=>s==='button'?role:null};
  const clickAt=(target,timeStamp)=>listeners.click({target,timeStamp,detail:1,clientX:60,clientY:81,preventDefault:noop});
  await clickAt(role,1000);
  assert.match(panel.innerHTML,/返回架构.*仅对话可见/s);
  // 替换节点后第二击落点下方已经是对话，浏览器会重新从 detail=1 计数。
  await clickAt({closest:()=>null},1170);
  expectOverview();
  // 窄屏由单角色扩展为多列时先居中，用户滚动后再次返回保留位置。
  const query=panel.querySelector;
  const chart={clientWidth:300,scrollWidth:300,scrollLeft:0,scrollTop:0};
  panel.dataset={taskId:'41'};
  panel.querySelector=s=>s==='.orgChart'?(panel.innerHTML.includes('orgChart')?chart:null):query(s);
  await click('selectChat',{id:'one',taskId:'41'});
  chart.scrollWidth=680;
  await click('showOverview');
  assert.equal(chart.scrollLeft,190);
  chart.scrollLeft=24;chart.scrollTop=65;
  await click('selectChat',{id:'one',taskId:'41'});
  chart.scrollLeft=chart.scrollTop=0;
  await clickAt({closest:s=>s==='.conversation>summary'},2000);
  await clickAt({closest:()=>null},2170);
  expectOverview();
  assert.equal(chart.scrollLeft,24);
  assert.equal(chart.scrollTop,65);
  panel.querySelector=query;
  task.conversations=[chat,{...chat,id:'peer',role_label:'明澈 · 评审'}];
  await syncState();
  assert.match(panel.innerHTML,/定位.*2 个进行中/);
  const located=[];
  const nodes=['old','one','peer'].map(id=>({dataset:{id},scrollIntoView:noop,focus:()=>located.push(id)}));
  chart.dataset={};chart.querySelectorAll=()=>nodes;
  panel.querySelector=s=>s==='.orgChart'?chart:query(s);
  for(let i=0;i<3;i++)await click('locateWork');
  assert.deepEqual(located,['one','peer','one']);
  expectOverview();
  panel.querySelector=query;
  node('search').value='明澈';run("index()");
  assert.match(node('taskList').innerHTML,/data-task="41".*知微.*明澈/s);
  node('search').value='';
  task.conversations=[chat];
  await syncState();
  await click('selectChat',{id:'one',taskId:'41'});
  const doubleClick=s=>listeners.dblclick({target:{closest:q=>q.includes(s)},preventDefault:noop});
  modal.open=true;
  doubleClick('.conversation>summary');
  modal.close();
  doubleClick('.chatRun summary');
  assert.equal(run('chatSelection.get(current.id)'),'one');
  doubleClick('.conversation>summary');
  expectOverview();
  await click('selectChat',{id:'one',taskId:'41'});
  doubleClick('[data-do="selectChat"]');
  expectOverview();
  const escape=s=>listeners.keydown({key:'Escape',target:{closest:q=>q.includes(s)},preventDefault:noop});
  await click('selectChat',{id:'one',taskId:'41'});
  escape('textarea');
  assert.equal(run('chatSelection.get(current.id)'),'one');
  escape('summary');
  expectOverview();
  await click('selectChat',{id:'one',taskId:'41'});
  assert.match(panel.innerHTML,/details[^>]+open.*知微 · 分析.*mini.*对比方法&lt;unsafe&gt;/s);
  assert.match(panel.innerHTML,/等待回复.*你.*预测一下明天的天气/s);
  assert.match(panel.innerHTML,/不同步到 Agent 客户端历史.*项目内会话/);
  assert.match(run("chatLinks({...current.conversations[0],agent:'dsh'})"),/项目内会话/);
  const reading=run('current');
  otherTasks.push({...task,id:42,conversations:[],title:'其他独立任务'});
  await syncState();
  assert.strictEqual(run('current'),reading);
  assert.match(node('taskList').innerHTML,/其他独立任务/);
  otherTasks.length=0;
  await syncState();
  assert.strictEqual(run('current'),reading);
  assert.equal(node('roleShelf').hidden,false);
  assert.match(node('roleList').innerHTML,/roleChoice.*data-id="one" aria-pressed="true".*知微 · 分析/s);
  assert.doesNotMatch(panel.innerHTML,/id="roleGraph"|切换角色|topoNode/);
  assert.match(panel.innerHTML,/返回架构/);
  assert.doesNotMatch(node('roleList').innerHTML,/<unsafe>|private-analysis/);
  assert.doesNotMatch(panel.innerHTML,/codex:\/\/|<unsafe>/);
  let copied;
  context.navigator.clipboard={writeText:text=>{copied=text}};
  await click('copySession',{id:'one'});
  assert.equal(copied,ref);
  // 既有会话增量追加，阅读旧消息时不抢滚动，保持在末尾时才跟随。
  const latest={hidden:true};
  const log={innerHTML:'',clientHeight:80,scrollHeight:240,scrollTop:25,focus:noop,
    insertAdjacentHTML(pos,html){this.innerHTML+=html;this.scrollHeight+=50}};
  const links={},runLog={scrollTop:0},runPanel={open:false};
  const parts={'.chatLog':log,'.chatLatest':latest,'.chatLinks':links,'.chatRun':runPanel,'.runLog':runLog};
  const card={dataset:{call:'one'},open:true,querySelector:name=>parts[name]||{},querySelectorAll:()=>[]};
  Object.assign(panel,{dataset:{taskId:'41'},firstElementChild:{},querySelectorAll:()=>[card]});
  let events=[{at,kind:'tool',text:'准备材料'}];
  task.conversations=[{...chat,events}];
  await syncState();
  assert.equal(log.scrollTop,25);
  assert.doesNotMatch(log.innerHTML,/准备材料/);
  assert.match(links.innerHTML,/<details class="chatRun"><summary>运行详情.*准备材料/s);
  assert.equal(latest.hidden,false);
  task.conversations=[{...chat,events:events.concat({at,kind:'message',text:'更新',partial:true})}];
  await syncState();
  assert.equal(log.scrollTop,25);
  assert.match(latest.textContent,/有新消息/);
  latest.onclick();
  assert.equal(latest.hidden,true);
  assert.equal(log.scrollTop,log.scrollHeight);
  events=events.concat({at,kind:'message',text:'更新内容'},{at,kind:'reasoning',text:'私有内容'});
  task.conversations=[{...chat,events}];
  await syncState();
  assert.equal(log.scrollTop,log.scrollHeight);
  assert.doesNotMatch(log.innerHTML,/准备材料/);
  assert.equal(latest.hidden,true);
  log.scrollTop=0;log.onscroll();
  assert.match(latest.textContent,/回到最新/);
  latest.onclick();
  assert.match(log.innerHTML,/更新内容/);
  assert.doesNotMatch(log.innerHTML,/私有内容/);
  // 同一条消息会多次更新文本和状态，中途断线的片段不能误报成完整回复。
  task.conversations=[{...chat,native:true,events:[{at,kind:'message',text:'预报',partial:true}]}];
  await syncState();
  assert.match(log.innerHTML,/你.*预测一下明天.*正在回复.*预报/s);
  task.conversations=[{...chat,native:true,events:[{at,kind:'message',text:'预报结果',partial:true}]}];
  await syncState();
  assert.equal((log.innerHTML.match(/预报/g)||[]).length,1);
  assert.match(log.innerHTML,/预报结果/);
  task.conversations=[{...chat,native:true,events:[{at,kind:'message',text:'预报结果'}]}];
  await syncState();
  assert.doesNotMatch(log.innerHTML,/正在回复/);
  task.conversations=[{...chat,native:true,reconnecting:true,events:[
    {at,kind:'message',text:'预报结果',partial:true,interrupted:true},
    {at,kind:'error',text:'连接中断，Codex 正在重连（2/5）'}]}];
  await syncState();
  assert.match(log.innerHTML,/未完成/);
  assert.doesNotMatch(log.innerHTML,/正在重连/);
  assert.match(links.innerHTML,/运行详情.*正在重连（2\/5）/s);
  assert.match(run('activity(current)'),/正在重连/);
  assert.doesNotMatch(run('chatLinks(current.conversations[0])'),/codex:\/\/|在 Codex/);
  // 增量到达的重连进度覆盖上一条，阅读位置与原始错误记录保持不变。
  const retryEvents=[...task.conversations[0].events,{at,kind:'error',text:'连接中断，Codex 正在重连（3/5）'}];
  log.scrollTop=25;log.onscroll();
  runPanel.open=true;runLog.scrollTop=12;
  task.conversations=[{...chat,native:true,reconnecting:true,events:retryEvents}];
  await syncState();
  assert.equal(log.scrollTop,25);
  assert.match(latest.textContent,/回到最新/);
  assert.equal(runLog.scrollTop,12);
  assert.doesNotMatch(log.innerHTML,/重连|chatEvent error/);
  assert.doesNotMatch(runLog.innerHTML,/重连（2\/5）/);
  assert.match(runLog.innerHTML,/chatEvent status.*正在重连（3\/5）/s);
  assert.equal(retryEvents[2].kind,'error');
  const recovered=[...retryEvents,{at,kind:'status',text:'连接已恢复'}];
  task.conversations=[{...chat,native:true,events:[...recovered,retryEvents[1],{at,kind:'error',text:'连接中断，重连未完成'}]}];
  await syncState();
  assert.match(runLog.innerHTML,/重连（3\/5）.*连接已恢复.*重连（2\/5）/s);
  assert.doesNotMatch(log.innerHTML,/正在重连|连接已恢复/);
  assert.match(log.innerHTML,/chatEvent error.*重连未完成/s);
  assert.match(latest.textContent,/有新消息/);
  latest.onclick();
  panel.querySelectorAll=()=>[];
  const finished={...chat,status:'completed',native:true,actual_model:'main',tokens:1200,
    events:[...recovered,{at,kind:'tool',text:'运行测试'},{at,kind:'message',text:'说明<unsafe>'}]};
  await click('showOverview');
  task.conversations=[finished,{...chat,id:'two',prior:['one'],native:true,ref:ref+'?q=<unsafe>'}];
  await syncState();
  expectOverview();
  assert.equal((panel.innerHTML.match(/class="orgNode"/g)||[]).length,2);
  assert.match(panel.innerHTML,/svg.*path.*承接 知微/s);
  await click('selectChat',{id:'two',taskId:'41'});
  assert.match(panel.innerHTML,/aria-label="会话承接关系"/);
  assert.match(panel.innerHTML,/分工架构.*topoNode.*data-do="selectChat"/s);
  assert.match(panel.innerHTML,/data-id="two" aria-pressed="true"/);
  assert.match(panel.innerHTML,/承接/);
  assert.doesNotMatch(panel.innerHTML,/codex:\/\/|<unsafe>/);
  assert.equal((node('roleList').innerHTML.match(/class="roleChoice"/g)||[]).length,1);
  assert.match(node('roleList').innerHTML,/data-id="two"/);
  assert.doesNotMatch(node('roleList').innerHTML,/\d+ [轮次]/);
  assert.equal((panel.innerHTML.match(/class="topoNode"/g)||[]).length,2);
  assert.match(panel.innerHTML,/<select class="roundMenu".*第 2 轮.*第 1 轮 · 回复完成.*<\/select>/s);
  assert.doesNotMatch(panel.innerHTML.split('</select>').at(-1),/第 \d+ [次轮]/);
  const queryPanel=panel.querySelector;
  panel.querySelector=selector=>selector==='details.conversation'?{querySelector:()=>({focus:noop})}:null;
  await click('selectChat',{id:'one',taskId:'40'});
  assert.equal(run('chatSelection.get(current.id)'),'two');
  await click('selectChat',{id:'one',taskId:'41'});
  assert.equal(run('chatSelection.get(current.id)'),'one');
  assert.match(panel.innerHTML,/data-call="one" open/);
  await click('selectChat',{id:'two',taskId:'41'});
  assert.match(panel.innerHTML,/data-call="two" open/);
  listeners.change({target:{matches:s=>s==='select[data-round]',value:'one',dataset:{taskId:'41'}}});
  assert.match(panel.innerHTML,/data-call="one" open/);
  panel.querySelector=queryPanel;
  assert.match(panel.innerHTML,/说明&lt;unsafe&gt;.*运行详情.*运行测试/s);
  assert.match(panel.innerHTML,/跟随进度/);
  assert.match(panel.innerHTML,/data-id="one" aria-pressed="true"/);
  assert.match(panel.innerHTML,/main/);
  assert.match(panel.innerHTML,/1,200 Token/);
  assert.doesNotMatch(panel.innerHTML,/在 Codex 回看|codex:\/\//);
  assert.match(panel.innerHTML,/回看对话/);
  await click('readChat',{id:'one'});
  assert.match(modal.innerHTML,/只读 · 1,200 Token/);
  assert.match(modal.innerHTML,/预测一下明天的天气.*#mark-知微.*知微 · 分析.*说明&lt;unsafe&gt;/s);
  assert.doesNotMatch(modal.innerHTML,/重连（2\/5）/);
  assert.match(modal.innerHTML,/重连（3\/5）.*连接已恢复/s);
  assert.match(node('chatTranscript').copyText(),/重连（2\/5）.*重连（3\/5）.*连接已恢复/s);
  assert.doesNotMatch(modal.innerHTML,/codex:|private-analysis|<unsafe>/);
  assert.equal(requests.length,0);
  modal.close();
  assert.doesNotMatch(panel.innerHTML,/<unsafe>/);
  task={...task,conversationCount:3,hasEarlier:true};
  await syncState();
  assert.match(panel.innerHTML,/共 3 个会话/);
  assert.match(panel.innerHTML,/查找对话/);
  await click('chatIndex');
  const usage=node('chatUsage'),usageRows=node('usageRows');
  assert.equal(usage.open,false);
  assert.equal(usageRows.innerHTML,undefined);
  usage.open=true;usage.ontoggle();
  assert.match(usageRows.innerHTML,/仅统计已加载的 2 \/ 3 个会话.*已知 1,200 Token · 1 次未知/);
  modal.close();
  await click('showUsage');
  assert.equal(usage.open,true);
  assert.deepEqual(pages,[]);
  const search=node('chatQuery'),found=node('chatMatches'),older=node('earlierChats');
  assert.match(found.innerHTML,/#mark-知微.*知微 · 分析/s);
  assert.equal(older.hidden,false);
  search.value='更早的结果';search.oninput();
  assert.doesNotMatch(found.innerHTML,/知微/);
  await Promise.all([older.onclick(),older.onclick()]);
  assert.deepEqual(pages,['tasks/41/conversations/one']);
  assert.match(usageRows.innerHTML,/共 3 个会话.*已知 1,233 Token · 1 次未知/);
  assert.match(usageRows.innerHTML,/明澈 · 评审.*33 Token/);
  usageRows.scrollTop=24;
  // 调度先登记分工，下一次调用还没开始。保持已加载的会话、查询和阅读位置。
  context.document.getElementById=id=>['traceBody','sessionCards'].includes(id)?null:node(id);
  task={...task,rev:task.rev+1,team:[{agent:'codex',step:1,role:'分析',module:'接口'}]};
  await syncState();
  context.document.getElementById=node;
  assert.equal(modal.open,true);
  assert.match(usageRows.innerHTML,/知微 · 分析 · 步骤 1 · 接口 · Codex · 2 次/);
  assert.match(usageRows.innerHTML,/共 3 个会话.*已知 1,233 Token/);
  assert.equal(usageRows.scrollTop,24);
  assert.equal(search.value,'更早的结果');
  assert.equal(older.hidden,true);
  assert.match(found.innerHTML,/#mark-明澈.*明澈 · 评审.*更早的结果.*&lt;old&gt;/s);
  assert.doesNotMatch(found.innerHTML,/私有内容|<old>|<unsafe>/);
  const previous=task.conversations;
  search.value='最新结果';search.oninput();
  task.conversations=[finished,{...finished,id:'two',events:[{kind:'message',at,text:'最新结果'}]}];
  await syncState();
  assert.match(usageRows.innerHTML,/共 3 个会话.*2,433 Token/);
  assert.doesNotMatch(usageRows.innerHTML,/未知|重做/);
  assert.equal(usageRows.scrollTop,24);
  assert.match(found.innerHTML,/最新结果/);
  assert.equal(run("chatSelection.get(current.id)"),'one');
  assert.doesNotMatch(found.innerHTML,/查看实时会话/);
  search.value='更早的结果';search.oninput();
  assert.match(found.innerHTML,/明澈/);
  // 旧页已加载，后台新开一条会话后第一页前移一格，交叠的记录只保留一次。
  task.conversations=[task.conversations[1],{...finished,id:'three',events:[{kind:'message',at,text:'新开会话'}]}];
  task.conversationCount=4;
  await syncState();
  assert.match(node('chatCount').textContent,/已加载 4 \/ 4/);
  assert.match(usageRows.innerHTML,/共 4 个会话.*3,633 Token/);
  assert.match(found.innerHTML,/明澈/);
  search.value='';search.oninput();
  assert.equal((found.innerHTML.match(/data-chat="two"/g)||[]).length,1);
  assert.match(found.innerHTML,/新开会话/);
  search.value='更早的结果';search.oninput();
  found.onclick({target:{closest:()=>({dataset:{chat:'early'}})}});
  assert.match(modal.innerHTML,/只读 · 33 Token/);
  assert.match(modal.innerHTML,/回看对话.*更早的结果&lt;old&gt;/s);
  assert.doesNotMatch(modal.innerHTML,/私有内容/);
  node('backToChats').onclick();
  assert.equal(usage.open,true);
  assert.equal(usageRows.scrollTop,24);
  assert.equal(search.value,'更早的结果');
  search.value='私有内容';search.oninput();
  assert.doesNotMatch(found.innerHTML,/明澈/);
  assert.equal(requests.length,0);
  // 请求旧页时断线，重连后最新一页已不再和原先重叠。
  task.conversations=previous;
  await syncState();
  await click('showUsage');
  const wait=older.onclick();
  run("current={...current,conversationCount:65,conversations:[{...current.conversations[1],id:'newest'}]};$('chatIndex').refreshChats(current)");
  await wait;
  assert.equal(older.hidden,false);
  assert.doesNotMatch(found.innerHTML,/更早的结果/);
  assert.match(usageRows.innerHTML,/仅统计已加载的 1 \/ 65 个会话.*用量未知/);
  assert.doesNotMatch(usageRows.innerHTML,/33 Token|明澈/);
  assert.match(node('chatCount').textContent,/1 \x2f 65/);
  run("current={...current,conversationCount:66,conversations:[{...current.conversations[0],id:'last'}]};$('chatIndex').refreshChats(current)");
  assert.equal((found.innerHTML.match(/查看实时会话/g)||[]).length,1);
  modal.close();
  delete task.conversationCount;delete task.hasEarlier;
  task.conversations=[previous[1]];
  await syncState();
  assert.equal(run("chatSelection.has(current.id)"),false);
  task.conversations=[{...finished,role_label:'明澈 · 评审',role:'评审'},previous[1]];
  await syncState();
  assert.equal((node('roleList').innerHTML.match(/class="roleChoice"/g)||[]).length,2);
  expectOverview();
  assert.match(node('roleList').innerHTML,/aria-pressed="false".*明澈.*aria-pressed="false".*知微/s);
  await click('selectChat',{id:'one',taskId:'41'});
  assert.match(node('roleList').innerHTML,/aria-pressed="true".*明澈.*aria-pressed="false".*知微/s);
  assert.match(panel.innerHTML,/data-call="one" open.*说明&lt;unsafe&gt;/s);
  await click('followChat');
  assert.match(panel.innerHTML,/data-call="two" open/);
  assert.equal(requests.length,0);
  await click('back');
  assert.equal(node('roleShelf').hidden,true);
  assert.equal(run('current'),null);
  await syncState(41);
  assert.equal(node('roleShelf').hidden,false);
  expectOverview();
  assert.match(node('roleList').innerHTML,/明澈.*知微/s);
  task.conversations=[];
  await syncState();
  assert.equal(node('roleShelf').hidden,true);
  assert.equal(node('roleList').innerHTML,'');
  const adjust={model:'mini',effort:'high',models:{mini:['low','high'],main:['medium','high']}};
  task.conversations=[finished,{...chat,id:'two',prior:['one'],adjust}];
  run("chatSelection.clear()");
  await syncState();
  expectOverview();
  await click('selectChat',{id:'two',taskId:'41'});
  assert.match(panel.innerHTML,/调整知微 · 分析的方向.*推理模型.*推理强度.*应用调整/s);
  assert.doesNotMatch(run("steeringBox(current,current.conversations[0],'知微')"),/textarea/);
  assert.match(run("steeringBox(current,{status:'running',adjust:{blocked:'预留用量'}},'知微')"),/预留用量/);
  assert.match(run("steeringBox(current,{status:'running',adjust:{models:{}}},'知微')"),/未读取到模型列表/);
  const button={},banner={},message={value:''},model={value:'mini'},effort={value:'high'};
  const fields=Object.assign([message,model,effort,button],{message,model,effort});
  const composer={dataset:{call:'two'},isConnected:true,elements:fields,querySelector:s=>s==='button'?button:banner};
  const lookup=panel.querySelector;
  panel.querySelector=s=>s==='.steerBox'?composer:null;
  run("bindSteering(current,current.conversations[1])");
  assert.ok(button.disabled);
  model.value='main';
  composer.onchange({target:model});
  assert.match(effort.innerHTML,/medium.*high/s);
  assert.ok(!button.disabled);
  let steeringSends=0;
  composer.requestSubmit=()=>steeringSends++;
  pressEnter(message);
  assert.equal(steeringSends,0);
  effort.value='medium';
  message.value='核对重连</textarea>';
  composer.oninput({target:message});
  assert.equal(button.textContent,'发送');
  for(const keys of [{shiftKey:true},{isComposing:true},{keyCode:229},{repeat:true}])pressEnter(message,keys);
  assert.equal(steeringSends,0);
  assert.equal(pressEnter(message),true);
  assert.equal(steeringSends,1);
  assert.match(run("steeringBox(current,current.conversations[1],'知微')"),/核对重连&lt;\/textarea&gt;/);
  panel.querySelector=lookup;
  await click('showOverview');
  expectOverview();
  assert.doesNotMatch(panel.innerHTML,/核对重连/);
  await click('selectChat',{id:'two',taskId:'41'});
  assert.match(panel.innerHTML,/核对重连&lt;\/textarea&gt;/);
  panel.querySelector=s=>s==='.steerBox'?composer:null;
  run("current.jobId='stale'");
  await composer.onsubmit({preventDefault:noop});
  assert.equal(requests.length,0);
  run("current.jobId='job-a'");
  await Promise.all([composer.onsubmit({preventDefault:noop}),composer.onsubmit({preventDefault:noop})]);
  assert.equal(requests.length,1);
  assert.deepEqual(requests.pop(),{name:'steer',id:41,jobId:'job-a',rootKey:'e'.repeat(24),conversationId:'two',
    model:'main',effort:'medium',message:message.value});
  assert.equal(run("directions.has('two')"),false);
  panel.querySelector=lookup;
  assert.match(run("record({...weather.events[0],ref:'run-0123456789abcdef'})"),/调度 ID/);
  modal.close();
  await click('terminate');
  task={...task,jobId:'job-b'};
  await syncState();
  await form.onsubmit({preventDefault:noop});
  assert.equal(requests.length,0);
  assert.match(node('error').textContent,/状态已变化/);
  modal.close();
  // 新进度不等于换了一个任务。同一运行的取消请求应使用确认时的记录版本。
  await click('terminate');
  task={...task,rev:2};
  await syncState();
  await form.onsubmit({preventDefault:noop});
  assert.deepEqual(requests.pop(),{name:'control',id:41,rev:2,rootKey:'e'.repeat(24),jobId:'job-b',action:'terminate'});
  task={...task,rev:1};await syncState();
  await click('pause');
  assert.deepEqual(requests.pop(),{name:'control',id:41,rev:1,rootKey:'e'.repeat(24),jobId:'job-b',action:'pause'});
  const beforeLoss=task;
  task={...task,rev:3,running:false,jobId:undefined,state:'active',owner:['local','run-0123456789abcdef'],lead:['local','local'],automatic_claim:true};
  await syncState();
  assert.match(actions.innerHTML,/其他进程.*收回任务/s);
  for(const altered of ["running:true","automatic_claim:false","lead:['local','other']","parent:1","high:true","owner:['local','human']"])
    assert.equal(run(`canReclaim({...current,${altered}})`),false);
  await click('reclaim');
  assert.match(modal.innerHTML,/原执行进程.*停止.*写入权限.*不会自动执行/s);
  assert.equal(requests.length,0);
  await click('cancel');
  await click('reclaim');
  task={...task,rev:4};await syncState();
  await form.onsubmit({preventDefault:noop});
  assert.equal(requests.length,0);
  modal.close();
  await click('reclaim');
  await form.onsubmit({preventDefault:noop});
  assert.deepEqual(requests.pop(),{name:'control',id:41,rev:4,rootKey:'e'.repeat(24),action:'reclaim',confirmedStopped:true,
    ref:'local',owner:'run-0123456789abcdef'});
  task=beforeLoss;
  for(const control of ['pausing','terminating']){
    task={...task,control};
    await syncState();
    assert.match(actions.innerHTML,control==='pausing'?/暂停中/:/取消中/);
    assert.doesNotMatch(actions.innerHTML,/data-do="(?:run|pause|terminate|delete)"/);
  }
  task={...task,running:false,jobId:undefined,control:'paused',next:[]};
  await syncState();
  assert.match(actions.innerHTML,/重新执行.*恢复任务.*取消任务/s);
  assert.match(node('taskList').innerHTML,/已暂停/);
  assert.doesNotMatch(content.innerHTML,/data-do="reply"/);
  await click('terminate');
  assert.match(modal.innerHTML,/取消此任务.*返回.*取消任务/s);
  await form.onsubmit({preventDefault:noop});
  assert.deepEqual(requests.pop(),{name:'control',id:41,rev:1,rootKey:'e'.repeat(24),action:'terminate'});
  task={...task,control:'terminated'};
  await syncState();
  assert.match(node('taskList').innerHTML,/state stopped.*已取消/s);
  assert.match(content.innerHTML,/state stopped.*已取消/s);
  assert.doesNotMatch(content.innerHTML,/state done|执行中断/);
  assert.match(actions.innerHTML,/删除任务.*恢复任务/s);
  assert.doesNotMatch(actions.innerHTML+content.innerHTML,/data-do="(?:handoff|reply|step|terminal|pause|terminate)"/);
  await click('run',{id:41,rev:1});
  const resumedStop=requests.pop();
  assert.equal(resumedStop.name,'run');
  assert.equal(resumedStop.reopen,true);
  task={...task,state:'review',rev:2,resume_mode:'read',resumable:true,resume_issue:'confirm_review',
    artifact:'v',delivery:1,deliveryResult:{kind:'report',text:'报告待检查'}};
  await syncState();
  assert.match(content.innerHTML,/待复核 · 报告预览/);
  assert.match(actions.innerHTML,/确认原目录.*删除任务.*恢复任务/s);
  await click('run',{id:41,rev:2});
  assert.match(modal.innerHTML,/确认并复核/);
  assert.equal(requests.length,0);
  await form.onsubmit({preventDefault:noop});
  const recheck=requests.pop();
  assert.equal(recheck.name,'run');
  assert.equal(recheck.reopen,true);
  assert.equal(recheck.confirmReview,true);
  task={...task,resume_issue:'identity'};
  await syncState();
  assert.match(actions.innerHTML,/删除任务.*恢复记录/s);
  assert.doesNotMatch(actions.innerHTML,/data-do="run"/);
  await click('reopen');
  assert.equal(requests.pop().action,'reopen');
  task={...beforeLoss,running:false,jobId:undefined,rev:1,control:'terminated',next:[]};
  await syncState();
  await click('delete');
  assert.match(modal.innerHTML,/回收站.*项目.*Codex/s);
  await form.onsubmit({preventDefault:noop});
  assert.deepEqual(requests.pop(),{name:'control',id:41,rev:1,rootKey:'e'.repeat(24),action:'delete'});
  await click('inbox');
  assert.match(modal.innerHTML,/已归档.*回收站/s);
  await click('trash');
  assert.match(node('trashBody').innerHTML,/任务&lt;unsafe&gt;.*恢复/s);
  assert.match(node('trashBody').innerHTML,/清空回收站.*永久删除/s);
  await click('purgeOne',{id:'42'});
  assert.equal(requests.length,0);
  assert.match(modal.innerHTML,/#42.*任务&lt;unsafe&gt;.*不能恢复/s);
  await click('cancel');
  assert.equal(requests.length,0);
  await click('trash');
  await click('purgeOne',{id:'42'});
  await Promise.all([form.onsubmit({preventDefault:noop}),form.onsubmit({preventDefault:noop})]);
  assert.equal(requests.length,1);
  assert.deepEqual(JSON.parse(JSON.stringify(requests.pop())),{name:'purge',items:[{id:42,rev:2}],rootKey:'e'.repeat(24)});
  assert.doesNotMatch(node('trashBody').innerHTML,/#42/);
  await click('trash');
  await click('purgeAll');
  assert.match(modal.innerHTML,/清空.*1 项/s);
  trashed.push({id:42,title:'后来删除',rev:4,at});
  await form.onsubmit({preventDefault:noop});
  assert.deepEqual(JSON.parse(JSON.stringify(requests.pop())),{name:'purge',items:[{id:43,rev:3}],rootKey:'e'.repeat(24)});
  assert.match(node('trashBody').innerHTML,/后来删除/);
  await click('trash');
  await click('purgeAll');
  run("rootKey='f'.repeat(24)");
  await form.onsubmit({preventDefault:noop});
  assert.equal(requests.length,0);
  run("rootKey='e'.repeat(24)");
  await click('trash');
  await click('recover',{id:'42',rev:'2',instance:'other'});
  assert.equal(requests.length,0);
  await click('recover',{id:'42',rev:'4',instance:run('instance')});
  assert.deepEqual(requests.pop(),{name:'control',id:42,rev:4,rootKey:'e'.repeat(24),action:'restore'});
  run("openTask({state:'active',owner:['local','other']})");
  assert.doesNotMatch(content.innerHTML+actions.innerHTML,/删除任务|data-do="pause"|data-do="terminate"/);
  run("openTask({parent:2})");
  assert.doesNotMatch(content.innerHTML,/删除任务/);
  run("openTask({parent:2,running:true,jobId:'child'})");
  assert.match(actions.innerHTML,/暂停/);
  assert.doesNotMatch(actions.innerHTML,/取消任务/);
  run("openTask({parent:2,control:'paused',next:[],resumable:true})");
  assert.match(actions.innerHTML,/恢复任务/);
  assert.doesNotMatch(actions.innerHTML,/取消任务|重新执行/);
  run(`const stoppedTask={rev:2,events:[weather.events[0],{...weather.events[0],action:'release',seq:2,
       ref:'run-1234567890abcdef',note:'运行停止 · 2 次调用，已知 0 tokens，90 秒 · 步骤受阻，未放行下游。1 会话执行超时'}]};
       openTask(stoppedTask)`);
  assert.match(content.innerHTML,/执行中断.*会话执行超时/);
  assert.doesNotMatch(content.innerHTML,/交付报告|补丁预览|复制正文/);
  run(`openTask({...stoppedTask,rev:3,interruption:'interrupted',interruption_seq:2,calls_used:3,calls_limit:9,resumable:true,
       events:[...stoppedTask.events,{...weather.events[0],seq:3,action:'note',note:'仅补充记录'}]});index()`);
  assert.match(node('taskList').innerHTML,/已中断/);
  assert.match(content.innerHTML,/执行中断.*会话执行超时/);
  assert.doesNotMatch(content.innerHTML,/aria-current="step".*准备/);
  assert.match(actions.innerHTML,/剩余 6 次/);
  const answer=node('chatAnswer'),reply={};
  const footerQuery=actions.querySelector;
  actions.querySelector=s=>s==='[data-do="answer"]'?reply:footerQuery(s);
  run(`const missingTask={...stoppedTask,interruption:'needs_input',question:'哪个城市？<unsafe>',calls_used:1,calls_limit:2,resumable:true};
    openTask(missingTask);index();refreshInbox()`);
  assert.match(node('taskList').innerHTML,/待补充/);
  assert.equal(run("pendingItems[0].attention"),'needs_input');
  assert.match(actions.innerHTML,/哪个城市？&lt;unsafe&gt;.*回车发送.*发送并继续/s);
  assert.equal(reply.disabled,true);
  run(`openTask({...missingTask,weather_city_needed:true,calls_used:0,conversations:[],prompt:"明天天气如何？<unsafe>"})`);
  assert.equal(panel.innerHTML,'');
  assert.match(actions.innerHTML,/输入城市.*仅用地名查询 Open-Meteo.*已用 0 次/s);
  assert.doesNotMatch(run("userRequest({...current,prompt:'api_key=private-credential'})"),/private-credential/);
  assert.doesNotMatch(actions.innerHTML+panel.innerHTML,/<unsafe>/);
  run(`openTask({...missingTask,conversations:[{id:'Q',role:'分析',role_label:'知微 · 分析',status:'completed',
    agent:'codex',goal:weather.title,events:[{kind:'message',text:'待补充 · 哪个城市？<unsafe>'}]}]})`);
  expectOverview();
  await click('selectChat',{id:'Q',taskId:'41'});
  assert.match(panel.innerHTML,/details[^>]+open.*待你回复.*你.*预测一下明天/s);
  assert.equal(((panel.innerHTML+actions.innerHTML).match(/哪个城市？/g)||[]).length,1);
  run(`const outdated={...missingTask,interruption:'interrupted',interruption_seq:2,prompt:'原始需求',
    events:[weather.events[0],{...stoppedTask.events[1],note:'运行停止 · codex · 任务 #41 · 基线或验证命令已变化，不能复用断点 · 0 次调用，已知 0 tokens，0.1 秒'}]};
    openTask(outdated)`);
  assert.match(content.innerHTML+actions.innerHTML,/项目内容或验证方式已变化.*哪个城市？&lt;unsafe&gt;/s);
  assert.match(actions.innerHTML,/恢复原内容后发送.*用原需求新建/s);
  assert.doesNotMatch(actions.innerHTML,/继续执行/);
  run("openTask({...outdated,question:null,resume_issue:'baseline'})");
  assert.match(actions.innerHTML,/恢复原内容后重试.*用原需求新建/s);
  await click('run',{id:41,rev:2});
  assert.equal(requests.length,0);
  await click('retryRestored',{id:41,rev:2});
  assert.equal(requests.pop().name,'run');
  assert.equal(run("sameRun(current,{...current,resume_refreshable:true})"),false);
  assert.equal(run("sameRun(current,{...current,resume_issue:'identity'})"),false);
  for(const issue of ['verify','identity','invalid','repair']){
    run(`openTask({...outdated,question:null,control:'paused',next:[],resume_issue:'${issue}'})`);
    assert.match(actions.innerHTML,/刷新状态.*用原需求新建.*取消任务/s);
    assert.doesNotMatch(actions.innerHTML,/data-do="run"|重试|恢复任务/);
    await click('run',{id:41,rev:2});
    assert.equal(requests.length,0);
  }
  run("openTask({...outdated,question:null,resume_mode:'write',resume_issue:'repair',run_blocked:'无法定位返工范围'})");
  assert.match(actions.innerHTML,/无法定位返工范围.*用原需求新建/s);
  assert.equal(run("canUseTerminal(current)"),false);
  assert.match(run("interrupted(current)"),/返工的步骤/);
  run("openTask({...outdated,question:null,resume_issue:'recheck'})");
  assert.match(actions.innerHTML,/继续执行/);
  assert.doesNotMatch(actions.innerHTML,/用原需求新建/);
  run("openTask({...outdated,question:null,resume_issue:'baseline',resume_refreshable:true})");
  assert.match(content.innerHTML,/目录内容已变化.*沿用剩余预算/);
  assert.match(actions.innerHTML,/剩余 1 次.*按当前内容继续/s);
  assert.doesNotMatch(actions.innerHTML,/用原需求新建/);
  await click('run',{id:41,rev:2});
  assert.equal(requests.length,1);
  const {requestId:runId,...readAgain}=requests.pop();
  assert.deepEqual(readAgain,{name:'run',agent:'codex',ref:'local',id:41,rev:2,rootKey:'e'.repeat(24)});
  run("openTask(missingTask)");
  assert.match(actions.innerHTML,/哪个城市？&lt;unsafe&gt;.*name="answer"/s);
  assert.doesNotMatch(content.innerHTML,/交付报告|执行中断/);
  await click('run',{id:41,rev:2});
  assert.equal(requests.length,0);
  await click('answer',{id:41,rev:2});
  assert.equal(requests.length,0);
  answer.value=' 杭州 ';
  answer.oninput();
  assert.equal(reply.disabled,false);
  let posted;
  reply.click=()=>{posted=click('answer',{id:41,rev:2})};
  const enter={key:'Enter',preventDefault:noop};
  for(const state of [{isComposing:true},{keyCode:229},{shiftKey:true},{repeat:true}])answer.onkeydown({...enter,...state});
  assert.equal(requests.length,0);
  const staleReply=answer.onkeydown;
  run('openTask({...missingTask,rev:3})');
  staleReply(enter);
  await click('answer',{id:41,rev:2});
  assert.equal(requests.length,0);
  assert.equal(answer.value,' 杭州 ');
  run("openTask({...outdated,resume_issue:'baseline',resume_refreshable:true})");
  assert.match(actions.innerHTML,/发送并继续/);
  answer.onkeydown(enter);
  await click('answer',{id:41,rev:2});
  await posted;
  assert.equal(requests.length,1);
  const {requestId,...sent}=requests.pop();
  assert.deepEqual(sent,{name:'run',agent:'codex',ref:'local',id:41,rev:2,rootKey:'e'.repeat(24),answer:'杭州'});
  assert.equal(run('answers.size'),0);
  run("openTask({...missingTask,run_blocked:'调用不足',budget_blocked:true,prompt:'原始需求'})");
  assert.match(actions.innerHTML,/调用不足.*用原需求新建/s);
  assert.doesNotMatch(actions.innerHTML,/data-do="run"|发送并继续|chatAnswer/);
  run("openTask({...missingTask,interruption:'interrupted',interruption_seq:2,prompt:'原始需求'})");
  assert.match(content.innerHTML,/执行中断.*会话执行超时/);
  assert.match(actions.innerHTML,/发送并继续/);
  actions.querySelector=footerQuery;
  for(const extra of ["control:'paused'","control:'terminated'","running:true","state:'accept'"]){
    run(`openTask({...stoppedTask,${extra}})`);
    assert.doesNotMatch(content.innerHTML,/执行中断/);
  }
  run(`openTask({state:'done',next:[],delivery:2,artifact:'f1',deliveryResult:{kind:'report',text:'## 最终报告'},
      events:[...weather.events,{...weather.events[0],action:'finish',automatic:true,delivery:2,artifact:'f1',seq:2}]})`);
  assert.match(content.innerHTML,/resultPreview[^>]* open><summary>最终结果 · 独立复核通过.*<h4>最终报告/s);
  assert.match(content.innerHTML,/已完成/);
  assert.doesNotMatch(actions.innerHTML+content.innerHTML,/已取消|恢复任务|恢复记录/);
  assert.match(content.innerHTML,/class="reviewWorkspace">\s*<details class="resultPreview".*?<\/details>\s*<section id="conversations"[^>]*><\/section>\s*<\/div>/s);
  assert.doesNotMatch(actions.innerHTML,/完成验收|退回|补充记录/);
  run(`openTask({state:'accept',next:['finish','reject'],deliveryResult:{kind:'report',text:'结论<unsafe>',truncated:false}})`);
  assert.doesNotMatch(actions.innerHTML,/完成验收|退回|补充记录/);
  assert.match(content.innerHTML,/高级操作.*完成验收.*退回.*补充记录/s);
  assert.match(run("chatHeading({status:'completed',agent:'codex'},'知微')"),/回复完成/);
  assert.match(content.innerHTML,/交付报告.*结论&lt;unsafe&gt;/s);
  assert.doesNotMatch(content.innerHTML,/<unsafe>/);
  await click('copyResult');
  assert.equal(copied,'结论<unsafe>');
  assert.match(actions.innerHTML,/查看结果/);
  // 窄窗口隐藏辅助说明时，查看结果仍须是独立操作。长标题下直接定位预览。
  assert.doesNotMatch(actions.innerHTML,/class="mainHint"/);
  const contentQuery=content.querySelector;
  const report={open:false,querySelector:()=>({focus:noop}),scrollIntoView(){this.visible=true}};
  content.querySelector=s=>s==='.resultPreview'?report:contentQuery(s);
  await click('viewResult');
  assert.ok(report.open&&report.visible);
  // 同一交付刷新时保留补丁的横向阅读位置，换版不沿用。
  const oldBody={scrollTop:64,scrollLeft:108},nextBody={scrollTop:0,scrollLeft:0};
  const old={dataset:{taskId:'41',delivery:'2'},open:true,querySelector:()=>oldBody};
  const next={open:false,querySelector:()=>nextBody};
  const table={scrollLeft:91},newTable={scrollLeft:0};
  old.querySelectorAll=()=>[table];next.querySelectorAll=()=>[newTable];
  let previewReads=0;
  content.querySelector=s=>s==='.resultPreview'?(previewReads++?next:old):contentQuery(s);
  // 模拟真实 DOM，替换 innerHTML 后已移除的节点不再拥有滚动区域。
  let html=content.innerHTML;
  Object.defineProperty(content,'innerHTML',{configurable:true,get(){return html},set(value){
    html=value;oldBody.scrollTop=oldBody.scrollLeft=table.scrollLeft=0;
  }});
  run("openTask({...current,delivery:2})");
  Object.defineProperty(content,'innerHTML',{configurable:true,writable:true,value:html});
  assert.deepEqual(nextBody,{scrollTop:64,scrollLeft:108});
  assert.equal(newTable.scrollLeft,91);
  assert.equal(next.open,true);
  previewReads=0;
  run("openTask({...current,delivery:3})");
  assert.equal(previewReads,1);
  content.querySelector=contentQuery;
  run(`openTask({state:'accept',next:['finish'],artifact:'sha256:'+'a'.repeat(64),delivery:2,events:[weather.events[0],
      {...weather.events[0],action:'submit',seq:2,ref:'run-1234567890abcdef',note:'提交'}]})`);
  assert.match(content.innerHTML,/交付文件/);
  assert.match(actions.innerHTML,/重新检查交付文件/);
  assert.doesNotMatch(actions.innerHTML,/完成验收/);
  run(`openTask({...current,deliveryResult:{kind:'patch',text:'修改<unsafe>',truncated:true}});step('finish')`);
  assert.match(modal.innerHTML,/候选补丁.*修改&lt;unsafe&gt;.*预览已截断.*不会自动合入/s);
  assert.doesNotMatch(modal.innerHTML,/<unsafe>/);
  run("current={...current,artifact:'sha256:'+'b'.repeat(64)}");
  await form.onsubmit({preventDefault:noop});
  assert.match(node('error').textContent,/交付已变化/);
  assert.equal(requests.length,0);
  run("current.artifact='sha256:'+'a'.repeat(64)");
  run(`openTask({...current,deliveryResult:{kind:'report',text:'真实交付'}});step('finish')`);
  assert.match(modal.innerHTML,/交付 #2 · 报告.*真实交付.*已核对，完成验收/s);
  assert.doesNotMatch(modal.innerHTML,/textarea/);
  await form.onsubmit({preventDefault:noop});
  const accepted=requests.pop();
  assert.equal(accepted.action,'finish');
  assert.equal(accepted.artifact,'sha256:'+'a'.repeat(64));
  assert.equal(accepted.delivery,2);
  run("openTask({...current,high:true});step('finish')");
  assert.match(modal.innerHTML,/textarea/);
  run(`openTask({state:'review',deliveryResult:{kind:'patch',text:'diff --git <unsafe>',truncated:true}})`);
  assert.match(content.innerHTML,/补丁预览.*部分.*diff --git &lt;unsafe&gt;/s);
  assert.doesNotMatch(content.innerHTML,/复制正文|复制原文件路径/);
  run(`openTask({...current,artifact:'sha256:'+'a'.repeat(64),deliveryResult:{...current.deliveryResult,path:'/data/result.patch'}})`);
  task=run('({...current})');
  assert.match(content.innerHTML,/复制原文件路径.*复制预览/);
  copied=null;await click('copyArtifactPath');
  assert.equal(copied,'/data/result.patch');
  task.deliveryResult=null;
  copied=null;await click('copyArtifactPath');
  assert.equal(copied,null);
  run("readChat({...current,conversations:[{id:'ended',status:'completed',role:'分析',events:[]}]},'ended')");
  node('chatTranscript').dataset={taskId:'41'};
  context.liveApi=async()=>({project:run('project'),instance:run('instance'),rootKey:run('rootKey'),tasks:[]});
  run("api=liveApi");
  await syncState();
  assert.equal(modal.open,false);
  assert.equal(modal.innerHTML,'');
}
newProject().then(submitFields).then(quickTasks).then(existingRuns).then(codexAccess).then(conversationsAndControl).then(directoryRecovery).then(()=>console.log('PASS console · live sessions, task controls, new project, workspace agent, Codex auth, prompt, existing task, handover, retry, directory recovery, state directory, budgets, search, timeline, escaping, external, inbox, trace, benchmark, dependencies, integration, queue, strict, team, inference, experiments'));

// 已完成的回复和报告共用安全排版，流式片段、用户输入与补丁保留原文。
{
  const markdown=['## 分析结论','','**9 项测试通过**，状态为 `done`。','',
    '| 源码位置 | 核查结果 |','|:---|---:|','| `app.py:10` | <img src=x> |',
    '表格后的正文','```html','<script>**示例代码**</script>','```'].join('\n');
  const text=JSON.stringify(markdown);
  const report=run(`deliveryPreview({deliveryResult:{kind:"report",text:${text}}})`);
  const message=run(`chatEvent({kind:"message",text:${text}})`);
  for(const html of [report,message]){
    assert.match(html,/<h4>分析结论<\/h4>.*<strong>9 项测试通过<\/strong>.*<code>done<\/code>/s);
    assert.match(html,/<table>.*<th>源码位置<\/th>.*<td><code>app.py:10<\/code><\/td>.*&lt;img src=x&gt;.*<\/table>.*表格后的正文/s);
    assert.match(html,/<pre><code>&lt;script&gt;\*\*示例代码\*\*&lt;\/script&gt;<\/code><\/pre>/);
    assert.doesNotMatch(html,/<img|<script|## 分析结论/);
  }
  for(const html of [run(`deliveryPreview({deliveryResult:{kind:"patch",text:${text}}})`),
    run(`chatEvent({kind:"message",partial:true,text:${text}})`),run(`chatEvent({kind:"user",text:${text}})`)]){
    assert.match(html,/## 分析结论.*\*\*9 项测试通过\*\*.*&lt;img src=x&gt;/s);
    assert.doesNotMatch(html,/<table>|<img|<script/);
  }
  assert.doesNotMatch(run("formattedReply('A | B\\n---|---|---\\nX | Y')"),/<table>/);
}
