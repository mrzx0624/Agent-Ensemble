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
elements.resume = {value:'on', checked:false};
const noop = ()=>{};
const send={};
const form = {elements, querySelector:selector=>selector==='[type=submit]'?send:{focus:noop}};
const nodes = new Map();
function node(id){
  if(!nodes.has(id))nodes.set(id,{value:'',showModal:noop,setAttribute:noop,querySelectorAll:()=>[],classList:{toggle:noop,remove:noop},
    querySelector:()=>form,insertAdjacentHTML(where,str){this.innerHTML+=str}});
  return nodes.get(id);
}
const listeners={};
const context = vm.createContext({
  document:{getElementById:node,querySelectorAll:()=>[],addEventListener:(name,fn)=>listeners[name]??=fn},
  navigator:{platform:'MacIntel'},location:{hash:''},URLSearchParams,TextEncoder,clearTimeout,matchMedia:()=>({addEventListener:noop}),
  FormData:class {constructor({elements}){
    return Object.entries(elements).filter(([,el])=>!el.disabled&&el.checked!==false).map(([k,v])=>[k,v.value]);
  }}
});
const run=script=>vm.runInContext(script,context,{timeout:2000});
const rehearsal=fs.readFileSync(path.join(__dirname,'../万籁有声.html'),'utf8');
const routes=rehearsal.split('// automatic-routing')[1];
const source=fs.readFileSync(path.join(__dirname,'console.js'),'utf8');
assert.doesNotMatch(rehearsal+source,/name="level"|levelPicker|默认协作方式/);
run(source.replace('// automatic-routing',routes));
const syncState=run('sync');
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
  const row=validated([{role:'知微',agent:'DSH',ref:'example',title:'调研',note:'结果',
      inference:{model:'flash',effort:'low',reason:'<input>',actual_model:'<reported>',tokens:0}}])[0];
  return sessionModel(row.inference);
})()`);
assert.match(snapshotLine,/flash · low.*0 Token.*&lt;input&gt;.*&lt;reported&gt;/);
for(const [title,level] of [['调研图表库',0],['修改提示文案',1],['修复重连回归',2],['同步前后端接口',3]])
  assert.equal(run(`inferRoute('${title}','').level`),level);
assert.equal(run("inferRoute('修改展示','',false,2).level"),3);
run(`project="/workspace/演示";entryPath="/cli app/agent-ensemble.pyz";storeDir="/data/Team's";
     preferences.calls="5";current={id:1,rev:3,state:"ready",level:2,resumable:true,resume_mode:"read"};runDialog();`);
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
input('resume',{checked:true});
assert.equal(preview(),'');
assert.equal(node('modelHint').hidden,true);
input('agent',{value:'codex'});
assert.match(preview(),/ --resume$/);
assert.equal(elements.rigorous.disabled,true);
assert.equal(elements.rigorous.checked,false);
input('resume',{checked:false});
assert.equal(preview(),'');
input('agent',{value:'codex'});
assert.match(preview(),/ --rigorous /);
input('rigorous',{checked:false});
run('Object.assign(current,{resume_rigorous:true,resume_tokens:3600,resume_reserve:600})');
input('resume',{checked:true});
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
run('Object.assign(current,{resume_rigorous:false,resume_tokens:null,resume_reserve:null})');
input('calls',{value:'2'});
input('resume',{checked:false});
assert.equal(preview(),'');
input('agent',{value:'codex'});
assert.match(preview(),/ --max-calls 2$/);
input('calls',{value:'3'});
input('resume',{checked:true});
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
const resumeField=elements.resume;
delete elements.resume;
run("current.resumable=false;runDialog()");
assert.equal(send.disabled,true);
assert.equal(preview(),'');
run("runDialog('external')");
assert.match(node('modelHint').textContent,/自定义程序自行决定/);
run("runDialog('dsh')");
assert.equal(send.disabled,false);
assert.match(preview(),/--agent dsh/);
assert.equal(node('modelHint').hidden,false);
elements.resume=resumeField;
assert.throws(()=>run("shellQuote('坏路径\\n')"),/控制字符/);
run(`tasks=Array.from({length:1000},(_,i)=>({id:i+1,level:2,title:"日志 "+i,role:"行简",updated:"2026-01-02",state:"review"}));index()`);
assert.equal(node('taskList').innerHTML.match(/data-task=/g).length,40);
node('search').value='#1000';
run('index()');
assert.match(node('taskList').innerHTML,/data-task="1000"/);
run(`current.events=Array.from({length:200},(_,i)=>({seq:i+1,agent:"Local",ref:"test",role:"行简",note:"<work>",action:"note",at:"2026-01-02"}))`);
const entries=run("timeline(current)");
assert.equal(entries.match(/id="record-/g).length,30);
assert.match(entries,/record-200/);
assert.doesNotMatch(entries,/<work>/);
assert.match(run("orderNewest=false;timeline(current)"),/id="record-1"/);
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
assert.match(empty,/还没有自主执行记录/);
const summary=run(`insightBody({samples:6,quality:{assessed:6,first_pass:5,first_pass_rate:5/6},
  experiments:[{role:'开发',agent:'<client>',kind:'read-3-strict',status:'rollback',active:'<method>',
    next_method:'abc',promotions:1,rollbacks:1,disabled:['<disabled>'],
    baseline:{method:'abc',tasks:3,passed:2,tokens:null,ids:[1,3,5]},
    candidate:{method:'<x>',tasks:3,passed:3,tokens:1800,ids:[2,4,6]}}]})`);
assert.match(summary,/方法对照 · 1 组/);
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
  tasks=[{id:3,state:"active"},{id:4,parent:3,state:"ready",title:"接口<API>"},
    {id:5,parent:3,state:"done",title:"旧任务"},{id:6,parent:2,state:"active",title:"其他组"},current];
  refreshInbox();draw(current)`);
assert.equal(run('pendingItems[0].id'),7);
assert.equal(run('canRun(current)'),false);
assert.doesNotMatch(node('actions').innerHTML,/data-step="claim"|data-do="run"/);
assert.match(node('content').innerHTML,/等待前置/);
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
run(`current.state='active';current.team=[{step:1,module:'ui<script>',role:'开发',agent:'codex'}];
     current.events[1].team=[{step:2,module:'服务端',role:'分析',agent:'<agent>'}];
     current.events.push({...current.events[0],seq:3,role:'观澜 · 互测',action:'note',review_detail:'互测记录<proof>'});
     draw(current);fillTrace(current)`);
assert.match(node('content').innerHTML,/当前分工[\s\S]*ui&lt;script&gt;[\s\S]*开发 · codex/);
assert.match(node('content').innerHTML,/当时分工[\s\S]*服务端[\s\S]*分析 · &lt;agent&gt;/);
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
elements.resume.checked=false;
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
    assert.match(markup,/name="agent"/);
    assert.doesNotMatch(markup,/name="(?:title|check|verify|mode|high)"|高级登记|交接示例|用作模板|walkthrough/);
  }
  checkPrompt(home.innerHTML);
  assert.equal(agent.value,'codex');
  assert.match(controls['.promptHint'].textContent,/隔离副本.*费用/);
  prompt.value='修复重复日志';quick.oninput();
  assert.deepEqual(sent,['','codex']);
  assert.equal(send.disabled,false);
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
  assert.equal(send.disabled,false);
  for(const keys of [{metaKey:true},{ctrlKey:true},{ctrlKey:true,isComposing:true},{}])
    prompt.onkeydown({key:'Enter',preventDefault:noop,...keys});
  assert.equal(hotkeys,2);
  respond=()=>{throw Object.assign(Error('后台缺少密钥'),{status:400})};
  await submit();
  assert.equal(error.textContent,'后台缺少密钥');
  assert.equal(requests[0].prompt,prompt.value.trim());
  assert.match(requests[0].requestId,/^[a-f0-9]{32}$/);
  assert.equal(requests[0].mode,'auto');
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
  run("rootKey='b'.repeat(24)");
  await submit();
  assert.match(error.textContent,/目录/);
  assert.equal(requests.length,4);
  run("rootKey='a'.repeat(24)");
  respond=()=>({id:28,state:'ready',mode:'save',started:false});
  await submit();
  assert.equal(requests[4].mode,'auto');
  assert.equal(notice.last,'已登记任务 #28');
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
}
async function existingRuns(){
  const actions=node('actions'),content=node('content'),modal=node('modal'),picker=node('taskAgent');
  const sent=[],requests=[],notices=[];
  let respond,refreshes=0;
  context.webkit={messageHandlers:{selectedAgent:{postMessage:value=>sent.push(value)}}};
  context.postRun=async(name,data)=>{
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
  assert.deepEqual(payload,{name:'run',id:41,rev:1,agent:'codex',rootKey:'c'.repeat(24),calls:7});
  assert.equal(refreshes,1);
  assert.doesNotMatch(actions.innerHTML,/data-do="run"/);
  assert.doesNotMatch(content.innerHTML,/手动领取|生成终端命令/);
  await start();
  assert.equal(requests.length,1);
  // 即使任务版本未变，调度开始和结束也必须刷新。
  run(`api=async name=>name==='state'?{project,instance,rootKey,tasks} : {...weather}`);
  await syncState();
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
  await start();
  assert.equal(requests.length,2);
  assert.deepEqual(Object.keys(requests[1]).sort(),['agent','id','name','requestId','rev','rootKey']);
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
  assert.deepEqual(requests[2],requests[3]);
  assert.equal(notices.at(-1),'服务返回的原始提示');
  respond=()=>{throw Object.assign(Error('缺少凭据'),{status:400})};
  await start();
  assert.equal(notices.at(-1),'缺少凭据');
  assert.notEqual(requests[3].requestId,requests[4].requestId);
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
}
newProject().then(submitFields).then(quickTasks).then(existingRuns).then(()=>console.log('PASS console · new project, workspace agent, prompt, existing task, handover, retry, state directory, budgets, search, timeline, escaping, external, inbox, trace, benchmark, dependencies, integration, queue, strict, team, inference, experiments'));
