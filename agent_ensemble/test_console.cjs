// 仅运行控制台逻辑，使用内存表单与任务数据。node agent_ensemble/test_console.cjs
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const elements = {};
for (const [name, value] of Object.entries({entry:'installed', agent:'codex', mode:'read', verify:'', calls:'', tokens:''}))
  elements[name] = {value};
elements.resume = {value:'on', checked:false};
const noop = ()=>{};
const form = {elements, querySelector:()=>({})};
const nodes = new Map();
function node(id){
  if(!nodes.has(id))nodes.set(id,{value:'',showModal:noop,setAttribute:noop,querySelectorAll:()=>[],classList:{toggle:noop,remove:noop},
    querySelector:()=>form,insertAdjacentHTML(where,str){this.innerHTML+=str}});
  return nodes.get(id);
}
const context = vm.createContext({
  document:{getElementById:node,querySelectorAll:()=>[],addEventListener:noop},
  navigator:{platform:'MacIntel'},location:{hash:''},URLSearchParams,clearTimeout,matchMedia:()=>({addEventListener:noop}),
  FormData:class {constructor({elements}){
    return Object.entries(elements).filter(([,el])=>!el.disabled&&el.checked!==false).map(([k,v])=>[k,v.value]);
  }}
});
const run=script=>vm.runInContext(script,context,{timeout:2000});
run(fs.readFileSync(path.join(__dirname,'console.js'),'utf8'));
run(`project="/workspace/演示";entryPath="/cli app/agent-ensemble.pyz";storeDir="/data/Team's";
     preferences.calls="5";current={id:1,rev:3,state:"ready",level:2,resumable:true,resume_mode:"read"};runDialog();`);
const preview=()=>node('runPreview').value;
const input=(key,change)=>{Object.assign(elements[key],change);form.oninput({target:elements[key]})};
assert.equal(preview(),String.raw`AGENT_ENSEMBLE_HOME='/data/Team'\''s' python3 '/cli app/agent-ensemble.pyz' --project '/workspace/演示' run 1 --agent codex --max-calls 5`);
input('resume',{checked:true});
assert.match(preview(),/ --resume$/);
input('calls',{value:'2'});
input('resume',{checked:false});
assert.match(preview(),/ --max-calls 2$/);
input('calls',{value:'3'});
input('resume',{checked:true});
assert.match(preview(),/ --resume --max-calls 3$/);
input('tokens',{value:'4000'});
input('agent',{value:'dsh'});
assert.equal(preview(),'');
assert.match(node('error').textContent,/DSH/);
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
assert.match(node('actions').innerHTML,/data-step="claim"/);
assert.match(node('actions').innerHTML,/data-do="run"/);
assert.match(run('runCommand(current,project,{})'),/run 7 --agent codex/);
assert.equal(run('canRun({...current,high:true})'),false);
run(`step("note")`);
assert.match(node('modal').innerHTML,/经纬 · 架构/);
assert.match(node('modal').innerHTML,/合川 · 集成/);
assert.match(node('modal').innerHTML,/12 条/);
run(`modal.open=true;traceId=7;traceTab='evidence';
     current.events.push({...current.events[0],seq:2,role:"合川 · 集成",action:"note",note:"集成用例通过"});fillTrace(current)`);
assert.match(node('traceBody').innerHTML,/集成用例通过/);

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
  const createFields='title=客户端&check=兼容旧版&level=2';
  await submit(createFields+'&depends_on=4&depends_on=7');
  assert.equal(payload.parent,3);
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
submitFields().then(()=>console.log('PASS console · state directory, budgets, search, timeline, escaping, external, inbox, trace, benchmark, dependencies, integration'));
