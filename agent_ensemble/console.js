'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={
  bell:'M6 10a6 6 0 1 1 12 0c0 4 1 5 2 7H4c1-2 2-3 2-7 M10 20h4',
  archive:'M3 4h18v4H3z M5 8v12h14V8 M10 12h4',
  folder:'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z M3 10h18',
  search:'M17 10a7 7 0 1 0-14 0 7 7 0 0 0 14 0 M15 15l6 6',
  user:'M16 7a4 4 0 1 0-8 0 4 4 0 0 0 8 0 M4 21v-2a7 5 0 0 1 7-5h2a7 5 0 0 1 7 5v2',
  chart:'M3 4v14q0 2 2 2h16 M8 15v-5 M13 15V4 M18 15V8',
  help:'M22 12a10 10 0 1 0-20 0 10 10 0 0 0 20 0 M9 9a3 3 0 1 1 5 2c-1 1-2 1-2 3 M12 17h.01',
  copy:'M8 10a2 2 0 0 1 2-2h9q2 0 2 2v9q0 2-2 2h-9q-2 0-2-2Z M5 16q-2 0-2-2V5q0-2 2-2h9q2 0 2 2',
  download:'M12 3v12m-5-5 5 5 5-5 M4 15v4q0 2 2 2h12q2 0 2-2v-4',
  branch:'M4 3v12a4 4 0 0 0 4 4h8 M4 9h12 M20 7h-4v4h4Z M20 17h-4v4h4Z',
  plug:'M9 2v5m6-5v5 M6 7h12v4a6 6 0 0 1-12 0Z M12 17v5',
  check:'m5 12 4 4L19 6', close:'M6 6l12 12M6 18 18 6', plus:'M5 12h14M12 5v14',
  refresh:'M20 9a8.5 8.5 0 1 0 0 6 M20 4v5h-5', back:'M20 12H4m7-7-7 7 7 7',
  flag:'M5 21V4q4-2 8 0t7 0v10q-4 2-7 0t-8 0',
  play:'M6 4l13 8-13 8Z',
  pause:'M7 5v14m10-14v14',stop:'M5 5h14v14H5Z',
  trash:'M4 6h16M9 6V3h6v3m3 0-1 15H7L6 6m4 4v7m4-7v7',
  reply:'M9 5l-6 6 6 6 M3 11h10c6 0 8 3 8 8',
  note:'M4 5q0-2 2-2h12q2 0 2 2v10q0 2-2 2H9l-5 4Z M8 8h8M8 12h5'
};
function icon(name){return `<svg class="ico" aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>`}
document.querySelectorAll('[data-icon]').forEach(x=>x.innerHTML=icon(x.dataset.icon));
const stages={hold:'待监督',ready:'待执行',active:'执行中',stopping:'待停写',review:'待复核',audit:'待核验',accept:'待验收',done:'已完成'};
const labels={create:'创建任务',claim:'领取任务',submit:'交付',release:'停写交接',approve:'复核通过',reject:'退回',inspect:'开工核验',audit:'终验核验',finish:'完成验收',flag:'升级风险',note:'补充记录'};
const prompts={claim:'由当前会话接手，系统不会自动调用模型。',submit:'记录交付版本、验证结果和未决项。',release:'确认已经停止写入，再交接当前进度与未决项。',approve:'用原例独立复验，记录版本和证据。',reject:'写明失败用例、实际结果与期望。',inspect:'核实范围、授权、停止与恢复条件。',audit:'核实独立复验、回退演练及数据完整性。',finish:'记录集成验收的版本、证据和遗留风险。',flag:'将暂停本任务和未完成的子任务。请写明风险及停止条件。',note:'附上可见证据、结论或下一步。'};
const levels=['只读调研','局部修改','独立复核','跨模块协作'];
const levelHints=['查资料、找原因，不改文件','范围明确，改动后可自测','有回归风险，另开会话复验','按依赖分工，集成后再复核'];
const levelBadge=i=>levels[i];
// automatic-routing
const clients=['codex','dsh','external'];
const agentOptions=`<option value="">请选择 Agent</option><option value="codex">Codex</option><option value="dsh">DSH · 只读</option><option value="external">自定义程序 · 只读</option>`;
const checks=['review','audit','accept','hold','stopping'];
const modal=$('modal');
let tasks=[],current=null,selected=null,project='',filter='all',loaded=false,requestSeq=0,toastTimer;
let entryPath='',storeDir='',instance='',rootKey='',plainDirectory=false,preferences={calls:''},visibleTasks=40,visibleEvents=30;
const link=new URLSearchParams(location.hash.slice(1));
const nativeAgent=value=>['codex','dsh'].includes(value)?value:'';
let token=link.get('token'),signer='local',tabAgent='',draft=null,pendingPrompt=null,launchNotice=null;
const pendingRuns=new Map();
const runErrors=new Map();
const authNames={login:'Codex 登录',key:'API Key'};
const authReceipt=result=>authNames[result.codexAuth]?' · '+authNames[result.codexAuth]:'';
let authChoice='auto',authState=null,authSeq=0;
const authMode=value=>value==='login'||value==='key'?value:'auto';
const authFor=agent=>agent==='codex'&&authChoice!=='auto'?{codexAuth:authChoice}:{};
function autoAuthLabel(){
  return '自动 · '+(!authState?'检测中':authState.failed?'待检测':authNames[authState.selected]||'未就绪');
}
function authHint(){
  if(!authState)return authChoice==='key'?'使用 API Key 可能单独计费。':'调用模型可能产生费用。';
  if(authState.failed)return '暂时无法检测，请重试。使用 API Key 可能单独计费。';
  if(authChoice!=='auto'&&!authState[authChoice])
    return `已指定「${authNames[authChoice]}」，当前不可用，不会自动切换。请重新检测或手动切换。`;
  const active=authChoice==='auto'?authState.selected:authChoice;
  if(!active)return authState.message||'未检测到 Codex 登录或已有 API Key，请登录 Codex 后重新检测。';
  return active==='key'?'使用 API Key 可能单独计费。':'调用模型可能产生费用。可在本项目回看对话。';
}
function authControls(){
  return `<span class="codexAuth"${tabAgent==='codex'?'':' hidden'}>
    <select aria-label="Codex 认证方式" data-auth autocomplete="off">
      <option value="auto"${authChoice==='auto'?' selected':''}>${autoAuthLabel()}</option>
      <option value="login"${authChoice==='login'?' selected':''}>Codex 登录</option>
      <option value="key"${authChoice==='key'?' selected':''}>API Key</option>
    </select>
    ${iconBtn('detectAuth','重新检测 Codex 认证方式','refresh',authState?'':'disabled')}
  </span>`;
}
function updateAuthViews(){
  document.querySelectorAll('.codexAuth').forEach(box=>{
    box.hidden=tabAgent!=='codex';
    const picker=box.querySelector('select');
    picker.options[0].textContent=autoAuthLabel();
    picker.value=authChoice;
    picker.disabled=!!pendingPrompt?.busy;
    box.querySelector('button').disabled=!authState||picker.disabled;
  });
  document.querySelectorAll('.authNote').forEach(note=>note.textContent=authHint());
  document.querySelectorAll('.promptHint').forEach(hint=>updatePromptHint(hint,hint.closest('form').elements.agent.value));
  if(directoryHold)freezeDirectoryControls();
}
async function detectAuth(){
  if(tabAgent!=='codex'||!instance)return;
  const seq=++authSeq;
  authState=null;
  updateAuthViews();
  try{
    const {login,key,selected,message}=await api('codex-auth');
    if(seq!==authSeq)return;
    // 页面只保留可用状态及说明。实际派发时由后台重新检查。
    authState={login:login===true,key:key===true,selected:selected==='login'||selected==='key'?selected:null,
      message:typeof message==='string'?message:''};
  }catch(err){
    if(seq!==authSeq)return;
    if(err.status===401)return locked();
    authState={failed:true};
  }
  updateAuthViews();
}
document.addEventListener('change',e=>{
  if(e.target.matches('select[data-round]')&&e.target.dataset?.taskId===String(current?.id)){
    selectChat(e.target.value);return;
  }
  if(!e.target.matches('select[data-auth]')||tabAgent!=='codex'||pendingPrompt?.busy)return;
  authChoice=authMode(e.target.value);
  clearRunError();
  try{sessionStorage.setItem('codexAuth:'+instance,authChoice)}catch{}
  updateAuthViews();
});
let linkedAgent=link.has('token')?(token&&link.getAll('agent').length===1?nativeAgent(link.get('agent')):''):null;
function rememberAgent(agent,persist=true){
  tabAgent=nativeAgent(agent);
  if(persist)try{sessionStorage.setItem('agent:'+instance,tabAgent)}catch{}
  // 原生状态栏只接收当前任务入口的选择，不传项目或连接信息。
  try{globalThis.webkit?.messageHandlers?.selectedAgent?.postMessage(tabAgent)}catch{}
  if(tabAgent==='codex')detectAuth();
  else{authSeq++;authState=null;updateAuthViews()}
}
function enterProject(id){
  clearChatState();
  instance=id;
  authChoice='auto';
  try{authChoice=authMode(sessionStorage.getItem('codexAuth:'+id))}catch{}
  pendingRuns.clear();
  runErrors.clear();
  draft=pendingPrompt=launchNotice=null;
  if(linkedAgent!==null){
    // 每个带令牌的链接都是一次新选择。手选的目录即使复用原后台，也不继承其他来源。
    rememberAgent(linkedAgent);linkedAgent=null;
  }else{
    let saved='';
    try{saved=sessionStorage.getItem('agent:'+id)}catch{}
    rememberAgent(saved,false);
  }
}
try{
  if(token)sessionStorage.setItem('session',token);
  else token=sessionStorage.getItem('session');
  signer=sessionStorage.getItem('signer')||signer;
}catch{}
if(location.hash)history.replaceState(null,'','/');
$('signer').textContent=signer;
$('hotkey').textContent=/Mac|iPhone|iPad/.test(navigator.platform)?'⌘ K':'Ctrl K';
function toast(text){
  $('message').textContent=text;$('message').hidden=false;clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>$('message').hidden=true,3300);
}
function connection(kind,text){$('connection').className='row '+kind;$('status').textContent=text}
function button(cmd,caption,style='btn',symbol='',extra=''){
  return `<button type="button" class="${style}" data-do="${cmd}" ${extra}>${symbol?icon(symbol):''}${caption}</button>`;
}
const iconBtn=(cmd,label,symbol,extra='')=>button(cmd,'','icon',symbol,`aria-label="${label}" title="${label}" ${extra}`);
const time=(iso,short=false)=>{
  const dt=new Date(iso),today=new Date().toDateString()===dt.toDateString();
  const pad=v=>String(v).padStart(2,'0');
  const day=pad(dt.getMonth()+1)+'/'+pad(dt.getDate()),clock=pad(dt.getHours())+':'+pad(dt.getMinutes());
  return `<time title="${esc(dt.toLocaleString())}" datetime="${esc(iso)}">${today?clock:short?day:day+' '+clock}</time>`;
};
const controlLabels={__proto__:null,paused:'已暂停',pausing:'暂停中',terminating:'取消中',terminated:'已取消'};
const stoppedLabel=t=>!t.running&&!t.control&&(t.budget_blocked||t.attention==='budget'?'预算不足':
  t.interruption==='needs_input'?'待补充':t.interruption==='interrupted'?'已中断':'');
const stageName=t=>controlLabels[t.control]||stoppedLabel(t)||(t.running&&t.state==='ready'?'已调度':t.running&&t.state==='review'?'复核中':
  t.state==='ready'&&t.waiting_for?.length?'等待前置':stages[t.state]);
function badge(t){
  const s=t.state;
  const color=t.control==='terminated'?'stopped':t.control||stoppedLabel(t)?'warning':s==='done'?'done':s==='active'?'activeState':['hold','stopping'].includes(s)?'blocked':checks.includes(s)?'warning':'';
  return `<span class="state ${color}"><i class="dot"></i>${stageName(t)}</span>`;
}
function headers(){return {Authorization:'Bearer '+token}}
async function api(name,data){
  if(directoryHold&&name!=='state')throw Error(directoryHint);
  const opts={headers:headers(),cache:'no-store',credentials:'omit'};
  if(data){opts.method='POST';opts.body=JSON.stringify(data);opts.headers['Content-Type']='application/json'}
  // 仅限制本机回执和状态读取的等待时间，不终止后台任务。重试仍沿用原请求编号。
  const controller=new AbortController();
  opts.signal=controller.signal;
  const timer=setTimeout(()=>controller.abort(),15000);
  try{
    const resp=await fetch('/api/'+name,opts);
    const body=await resp.json();
    if(!resp.ok)throw Object.assign(new Error(body.error||'无法读取任务'),{status:resp.status,minimumCalls:body.minimumCalls});
    return body;
  }catch(err){
    if(controller.signal.aborted)throw Error(data?'等待后台回执超时，请刷新状态后再试。':'读取任务超时，请刷新状态。');
    throw err;
  }finally{if(timer)clearTimeout(timer)}
}
function taskRoles(t,detail){
  const active=detail?.conversations?.filter(inProgress)||[];
  if(!active.length)return {label:t.role,title:t.actor};
  const profiles=roleProfiles(detail,active),roles=active.map(c=>profiles.get(c.id).name);
  return {label:roles.length>1?roles.length+' 个会话进行中':roles[0],title:roles.join('、')};
}
const taskHint=t=>esc([levelBadge(t.level),t.title,'任务编号 '+t.id].filter(Boolean).join(' · '));
function index(detail=current){
  const focused=document.activeElement?.dataset||{};
  $('total').textContent=tasks.length;
  const review=t=>!t.control&&checks.includes(t.state)&&!(t.running&&t.state==='review'),pending=tasks.filter(review).length;
  const tabs=[['all','全部',()=>true],['live','未完成',t=>t.state!=='done'&&t.control!=='terminated'],['review','待检查'+(pending?' <span class="countCheck">'+pending+'</span>':''),review],['done','已完成',t=>t.state==='done']];
  const choices=tabs.map(([id,title])=>button('filter',title,filter===id?'current':'','','data-key="'+id+'" aria-pressed="'+(filter===id)+'"')).join('');
  if($('tabs').innerHTML!==choices)$('tabs').innerHTML=choices;
  const needle=$('search').value.trim().toLowerCase();
  const accept=tabs.find(x=>x[0]===filter)[2];
  const exact=/^#\s*(\d+)$/.exec(needle);
  const roles=t=>taskRoles(t,t.id===detail?.id?detail:null);
  const shown=tasks.filter(t=>{
    if(!accept(t))return false;
    if(!needle)return true;
    if(exact)return t.id===Number(exact[1]);
    const {label,title}=roles(t);
    return [t.id,t.title,t.scope,levels[t.level],'L'+t.level,stageName(t),t.actor,t.role,label,title,
      ...(t.roles||[]),t.high?'高影响':''].join(' ').toLowerCase().includes(needle);
  });
  const limit=visibleTasks;
  const list=$('taskList');
  list.innerHTML=shown.slice(0,limit).map(t=>{
    const {label,title}=roles(t);
    return `<button class="task ${t.id===selected?'active':''} ${t.parent?'child':''}" data-task="${t.id}" aria-current="${t.id===selected}">
    <span class="between"><strong title="${taskHint(t)}">${esc(t.title)}</strong>${time(t.updated,true)}</span>
    <span class="between taskMeta"><span class="row small">${badge(t)}${t.high?'<span class="blocked">高影响</span>':''}</span>
      <small class="clip" data-task-role="${t.id}" title="${esc(title)}">${esc(label)}</small></span>
  </button>`}).join('')||`<div class="none"><p>没有符合条件的任务</p>${button('clear','查看全部','link')}</div>`;
  if(shown.length>limit)list.insertAdjacentHTML('beforeend','<div class="more">'+button('moreTasks','显示更多 · 还有 '+(shown.length-limit)+' 项','link','','data-limit="'+limit+'"')+'</div>');
  $('resultCount').textContent='符合条件的任务共 '+shown.length+' 项';
  if(focused.task)list.querySelector('[data-task="'+focused.task+'"]')?.focus({preventScroll:true});
  if(focused.key)$('tabs').querySelector('[data-key="'+focused.key+'"]')?.focus({preventScroll:true});
}
function welcome(){
  clearRoleShelf();
  $('actions').hidden=true;
  if($('content').querySelector('.quickTask'))return;
  $('content').innerHTML=`<div class="intro">
    <div class="small">${icon('folder')}<span class="clip">${esc($('projectName').textContent)}</span></div>
    <h1>想完成什么？</h1><p>写下需求，系统会自动规划任务、确定交付内容和验收条件。</p>
    <form class="quickTask">${promptFields()}</form>
  </div>`;
  bindPrompt($('content').querySelector('.quickTask'));
}
function progress(t){
  if(t.control||stoppedLabel(t))return '';
  const route=[['ready',t.waiting_for?.length?'等前置':'准备'],['active','执行']];
  if(t.high)route.unshift(['hold','开工核验']);
  if(t.high||t.level>=2||t.returns||t.independent)route.push(['review','复核']);
  if(t.high)route.push(['audit','终验核验']);
  route.push(['accept',automaticallyDone(t)?'交付':'验收']);
  const active=t.state==='done'?route.length:route.findIndex(x=>x[0]===(t.state==='stopping'?'active':t.state));
  return '<ol class="steps">'+route.map(([s,title],i)=>`<li class="${i===active?'now':i<active?'past':''}" ${i===active?'aria-current="step"':''}><b>${i<active?icon('check'):i+1}</b>${title}</li>`).join('')+'</ol>';
}
function deliveryInfo(t){
  if(!t.delivery||!t.artifact)return '';
  return `<div class="delivery">
    ${button('jump','交付 #'+t.delivery,'link','','data-seq="'+t.delivery+'"')}
    <code class="grow">${esc(t.artifact)}</code>${iconBtn('copyArtifact','复制产物版本','copy')}</div>`;
}
function missingDelivery(t){
  const submission=t.events?.[t.delivery-1];
  return !t.deliveryResult&&['accept','done'].includes(t.state)&&submission?.action==='submit'&&
    refLabel(submission)==='调度 ID'&&/^sha256:[a-f0-9]{64}$/.test(t.artifact);
}
// 只生成固定的排版标签。所有正文先转义，链接、图片和 HTML 均作文本处理。
function formattedReply(text){
  const inline=s=>esc(s).replace(/`([^`\n]+)`|\*\*([^*\n]+)\*\*/g,(_,code,bold)=>
    code?`<code>${code}</code>`:`<strong>${bold}</strong>`);
  const cells=s=>s.trim().replace(/^\||\|$/g,'').split('|').map(v=>v.trim());
  const row=(values,tag)=>'<tr>'+values.map(v=>`<${tag}>${inline(v)}</${tag}>`).join('')+'</tr>';
  const lines=text.split(/\r?\n/),blocks=[],paragraph=[];
  function flush(){
    if(paragraph.length)blocks.push('<p>'+inline(paragraph.join('\n'))+'</p>');
    paragraph.length=0;
  }
  for(let i=0;i<lines.length;i++){
    const line=lines[i],heading=line.match(/^ {0,3}#{1,6}\s+(.+)$/);
    if(!line.trim()){flush();continue}
    if(/^ {0,3}```[^`]*$/.test(line)){
      flush();
      const start=++i;
      while(i<lines.length&&!/^ {0,3}```\s*$/.test(lines[i]))i++;
      blocks.push('<pre><code>'+esc(lines.slice(start,i).join('\n'))+'</code></pre>');
      continue;
    }
    if(heading){flush();blocks.push('<h4>'+inline(heading[1])+'</h4>');continue}
    if(line.includes('|')&&lines[i+1]?.includes('|')){
      const header=cells(line),divider=cells(lines[i+1]);
      if(header.length===divider.length&&divider.every(v=>/^:?-{3,}:?$/.test(v))){
        flush();
        i++;
        const rows=[];
        while(lines[i+1]?.includes('|')){
          const values=cells(lines[i+1]);
          if(values.length!==header.length)break;
          rows.push(row(values,'td'));i++;
        }
        blocks.push('<div class="reportTable"><table><thead>'+row(header,'th')+'</thead><tbody>'+rows.join('')+'</tbody></table></div>');
        continue;
      }
    }
    paragraph.push(line);
  }
  flush();
  return blocks.join('');
}
function reportBody(text,patch=false){
  return `<div class="body ${patch?'diff':'prose'}" tabindex="0">${patch?esc(text):formattedReply(text)}</div>`;
}
function automaticallyDone(t){
  const last=t.events?.at(-1);
  return t.state==='done'&&last?.action==='finish'&&last.automatic===true&&
    last.delivery===t.delivery&&last.artifact===t.artifact;
}
function deliveryPreview(t){
  if(missingDelivery(t))return '<p class="interrupted body" role="alert">交付文件无法读取或内容已变化。请核对交付记录中的文件，恢复原文件后刷新。</p>';
  const result=t.deliveryResult;
  if(!['report','patch'].includes(result?.kind)||!result.text)return '';
  const patch=result.kind==='patch',verified=automaticallyDone(t);
  const show=verified?!chatSelection.has(t.id):!patch&&!t.conversations?.length;
  const title=t.state==='review'?'待复核 · '+(patch?'补丁预览':'报告预览'):
    verified?(patch?'候选补丁 · 复核通过，未合入':'最终结果 · 独立复核通过'):(patch?'补丁预览':'交付报告');
  const path=result.path?button('copyArtifactPath','复制原文件路径','link','folder'):'';
  return `<details class="resultPreview" data-task-id="${esc(t.id)}" data-delivery="${esc(t.delivery)}"${show?' open':''}><summary>${title}${result.truncated?' · 仅显示部分内容':''}</summary>
    <div class="between group"><small>${patch?'预览仅供阅读。应用补丁请使用原文件。':'预览可能遮盖敏感信息。'}</small>
      <div class="group">${path}${button('copyResult','复制预览','link','copy')}</div></div>
    ${reportBody(result.text,patch)}</details>`;
}
async function copyArtifactPath(t){
  if(!t?.deliveryResult?.path||!t.artifact)return;
  const key=rootKey,origin=instance;
  // 只接受服务按交付事件及摘要重新核对过的文件，不解析角色回复中的路径。
  const fresh=await api('tasks/'+t.id);
  if(origin!==instance||key!==rootKey||current?.id!==t.id||current.rev!==t.rev)return;
  if(fresh.id!==t.id||fresh.rev!==t.rev||fresh.artifact!==t.artifact||fresh.deliveryResult?.path!==t.deliveryResult.path){
    toast('交付已变化或文件无法校验，请核对最新结果。');return sync();
  }
  await copy(fresh.deliveryResult.path);
}
function interruptionReason(t){
  const last=t.events?.[t.interruption_seq-1]||t.events?.at(-1),note=last?.note||'';
  if(!/^(运行停止|步骤\s*\d*\s*受阻)/.test(note)||last.agent.toLowerCase()==='local'&&refLabel(last)!=='调度 ID')return '';
  return note.replace(/^运行停止\s*·\s*(?:(?:\d+ 次调用[^·]*|codex|dsh)\s*·\s*)?(?:任务 #\d+\s*·\s*)?/i,'')
    .replace(/\s*·\s*0 次调用，已知 0 tokens，.*$/,'').trim();
}
const resumeReasons={__proto__:null,
  confirm_review:'目录标识有变化，请确认原目录后继续复核。',
  baseline:'项目内容与上次执行时不同，旧断点无法直接使用。',
  verify:'验证方式已变化，不能沿用原来的检查结果。',
  repair:'检查未通过，无法确定需要返工的步骤。请先查看失败原因，再核对新任务的范围。',
  identity:'项目目录与原断点不匹配，请核对打开的项目。',
  recheck:'项目目录与原断点重新匹配。继续时会再次核对内容和剩余预算。',
  invalid:'断点不完整或无法通过校验。',
  legacy:'项目内容或验证方式已变化，旧断点无法直接使用。'};
function resumeIssue(t){
  if(!t.resumable)return '';
  if(t.resume_issue!==undefined)return resumeReasons[t.resume_issue]?t.resume_issue:'';
  // 旧任务只记录了一条合并报错，不能根据文字猜测是否可安全地重做。
  return /基线或验证命令已变化|不能复用断点/.test(interruptionReason(t))?'legacy':'';
}
function interrupted(t){
  if(runBusy(t)||t.control&&t.control!=='paused'||!['ready','review'].includes(t.state))return '';
  const issue=resumeIssue(t);
  if(issue){
    const message=t.resume_refreshable?'目录内容已变化。继续时会读取当前内容，重做未完成的步骤，沿用剩余预算。':resumeReasons[issue];
    const question=t.question&&!canReply(t)?`<br><strong>待补充</strong>　${esc(t.question)}`:'';
    return `<p class="interrupted body" role="status">${message}${question}</p>`;
  }
  if(t.control)return '';
  if(t.question&&t.interruption!=='interrupted')return canReply(t)?'':`<p class="interrupted body" role="status"><strong>待补充</strong>　${esc(t.question)}</p>`;
  const reason=interruptionReason(t);
  if(!reason)return '';
  const summary=Array.from(reason.replace(/^步骤受阻，未放行下游。1\s+(?!.* · \d+\s)/,'')).slice(0,160).join('');
  const title=t.state==='review'?'复核中断':'执行中断';
  return `<p class="interrupted body" role="status"><strong>${title}${t.state==='ready'&&!t.deliveryResult?' · 尚未交付':''}</strong>　${esc(summary)}</p>`;
}
function roleIcon(role){
  return roleMark(role,'avatar')||`<span class="avatar fallback" aria-hidden="true">${esc(Array.from(role)[0])}</span>`;
}
const hasTokens=c=>Number.isSafeInteger(c.tokens)&&c.tokens>=0;
const tokenLabel=c=>hasTokens(c)?count(c.tokens)+' Token':'用量未知';
function inference(p,view='record'){
  if(!p)return '';
  const effort=s=>s==='xhigh'?'XHigh':String(s).replace(/^[a-z]/,c=>c.toUpperCase());
  const pair=(model,strength)=>`${esc(model)} · ${esc(effort(strength))}`;
  const selected=p.model||p.effort;
  const request=selected?pair(p.model||'默认模型',p.effort||'默认强度'):'由客户端决定';
  if(view==='plan')return `<div class="small forecast">预估　${request}</div>`;
  const usage=tokenLabel(p);
  const prior=String(p.previous||'').replace(/ · ([a-z]+)$/,(_,s)=>' · '+effort(s));
  const changed=prior?`<span class="muted">${esc(prior)} → </span>`:'';
  const differs=(p.model&&p.actual_model&&p.model!==p.actual_model)||
    (p.effort&&p.actual_effort&&effort(p.effort)!==effort(p.actual_effort));
  const row=`<span class="choice"><span>${selected?'请求':'模型'}　${changed}<b>${request}</b></span>
    ${differs?'<span class="warning">回报有差异</span>':''}<span>${usage}</span></span>`;
  const result=p.actual_model||p.actual_effort?
    '客户端回报　'+pair(p.actual_model||'模型未回报',p.actual_effort||'强度未回报'):'客户端未回报实际模型与推理强度';
  const detail=`<div class="choiceDetail">${p.reason?esc(p.reason)+'<br>':''}${result}</div>`;
  if(view==='record')return `<details class="inference"><summary>${row}</summary>${detail}</details>`;
  return `<div class="inference">${row}${view==='full'?detail:''}</div>`;
}
function teamList(team,active=false){
  if(!Array.isArray(team)||!team.length)return '';
  const rows=team.map(m=>{
    const label=m.role_label||m.role;
    return `<div class="group small"><span class="tag">步骤 ${esc(m.step)}</span>
      <span class="grow body">${esc(m.module)}</span>
      <span class="row teamRole">${roleMark(label,'avatar')}${esc(label)} · ${esc(m.agent)}</span></div>${inference(m.inference,'plan')}`;
  }).join('');
  return active?`<section class="dependencies"><h3>当前分工</h3>${rows}</section>`:
    `<details class="small"><summary>当时分工 · ${team.length} 个步骤</summary>${rows}</details>`;
}
const refLabel=e=>e.agent.toLowerCase()!=='local'?'会话 ID':/^run-[a-f0-9]{16}$/i.test(e.ref)?'调度 ID':'本机署名';
// 只合并同一次自动执行中相邻的常规调度。停写原因、异常和复核独立展示。
function routineDispatch(e){
  return refLabel(e)==='调度 ID'&&!e.control&&!e.review_detail&&!e.inference&&
    (e.action==='claim'||e.action==='note'&&/^(?:启动会话 · |恢复 \d+\/\d+ 步|继续规划，|目录内容有变化，按当前内容重新执行)/.test(e.note));
}
function recordBody(e,grouped){
  const ref=String(e.ref||'');
  return `<div class="record" tabindex="-1" id="record-${e.seq}">
      ${grouped?'<div class="recordHead">'+labels[e.action]+time(e.at)+'</div>':''}
      ${inference(e.inference)}
      <p class="body note">${esc(e.note)}</p>${teamList(e.team)}
      ${e.review_detail?'<details><summary>完整复核证据</summary><p class="body note">'+esc(e.review_detail)+'</p></details>':''}
      ${e.action==='submit'&&e.artifact?'<div class="ref">产物版本 <code>'+esc(e.artifact)+'</code></div>':''}
      <div class="group small"><span>#${e.seq} · ${esc(e.agent)}</span>
       ${(e.sources||[e.parent]).filter(n=>n&&n!==e.delivery).map(n=>button('jump','承接 #'+n,'link','','data-seq="'+n+'" title="'+esc(current.events[n-1]?.role)+'"')).join('')}
       ${e.delivery&&e.delivery!==e.seq?button('jump','交付 #'+e.delivery,'link','','data-seq="'+e.delivery+'"'):''}
       <button class="link" title="复制${refLabel(e)} · ${esc(ref)}" data-ref="${e.seq}"><span class="clip">${refLabel(e)==='调度 ID'?'调度 ID':esc(ref.length>24?ref.slice(0,10)+'…'+ref.slice(-6):ref)}</span>${icon('copy')}</button>
       ${current.state!=='done'&&!current.control?iconBtn('reply','回应这条记录','reply','data-seq="'+e.seq+'"'):''}
      </div>
    </div>`;
}
function record(e,rows=[e]){
  const grouped=rows.length>1;
  let title=e.role,label=e.action==='note'?'':labels[e.action],preview=e.note||'';
  if(routineDispatch(e)){
    const supplement=rows.find(r=>r.action==='claim'&&r.note.startsWith('补充资料 · '));
    const resume=rows.find(r=>/^(?:恢复 |继续规划|目录内容有变化)/.test(r.note));
    title=resume?'继续执行':rows.some(r=>r.action==='claim')?'开始执行':'启动会话';
    label=grouped?rows.length+' 条调度':e.team?.length?e.team.length+' 个步骤':'';
    preview=supplement?supplement.note.split('\n')[0]:'';
  }else if(refLabel(e)==='调度 ID'&&/^运行停止/.test(preview)){
    preview=interruptionReason({events:[e]});
    title=preview.startsWith('待补充')?'待补充':'执行停止';
    label='';preview=preview.replace(/^待补充\s*·\s*/,'');
  }else if(e.action==='submit'&&/^基线 .+\n.+\n/.test(preview)){
    preview=preview.split('\n').slice(2).join(' ');
  }
  preview=preview.replace(/(?:plain:|sha256:)?\b[a-f0-9]{32,}\b/gi,'…');
  return `<details class="recordGroup">
    <summary>${roleIcon(e.role)}<strong>${esc(title)}</strong>${label?'<span class="muted">'+esc(label)+'</span>':''}
      ${time(e.at)}${preview?'<span class="recordPreview">'+esc(preview)+'</span>':''}</summary>
    ${rows.map(row=>recordBody(row,grouped)).join('')}</details>`;
}
function sessions(t){
  const groups=new Map();
  for(const e of t.events){
    const key=[e.agent,e.ref].join('/').toLowerCase();
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(e);
  }
  return [...groups.values()];
}
const chatStatus={__proto__:null,starting:'连接中',running:'进行中',completed:'回复完成',failed:'失败',cancelled:'已取消',interrupted:'已中断'};
const chatKinds={__proto__:null,message:'回复',tool:'工具',status:'动态',error:'异常',handoff:'交接',user:'你'};
const effortNames={__proto__:null,low:'低',medium:'中',high:'高',xhigh:'超高',max:'最高'};
const inProgress=c=>c.status==='running'||c.status==='starting';
const chatClock=iso=>iso?new Date(iso).toLocaleTimeString('zh-CN',{hour12:false}):'';
const chatTime=iso=>iso?`<time datetime="${esc(iso)}" title="${esc(new Date(iso).toLocaleString())}">${esc(chatClock(iso))}</time>`:'';
const wasRedirected=c=>c?.redirected||c?.status==='redirected';
const needsAnswer=(t,c)=>!!t.question&&c.status==='completed'&&c.id===t.conversations.at(-1)?.id;
const stepLabel=(c,name)=>c.step&&name!=='开发 · 步骤 '+c.step?'步骤 '+c.step:'';
function chatState(c,asking=false){
  if(wasRedirected(c))return {tone:'stopped',label:'因调整停止'};
  const events=c.events||[];
  if(events.some(e=>e.review_issue))return {tone:'warning',label:'复核未通过'};
  const reconnecting=inProgress(c)&&c.reconnecting;
  const tone=reconnecting||asking?'warning':inProgress(c)?'activeState':c.status==='completed'?'done':'warning';
  const label=asking?'待你回复':reconnecting?'正在重连':
    inProgress(c)&&events.some(e=>e.kind==='message'&&e.partial&&!e.interrupted)?'正在回复':
    c.status==='running'&&!events.some(e=>e.kind==='message'||e.kind==='tool')?'等待回复':chatStatus[c.status]||'待确认';
  return {tone,label};
}
const chatAgent=c=>({__proto__:null,codex:'Codex',dsh:'DSH',external:'自定义程序'})[c.agent]||c.agent;
function chatHeading(c,name,asking=false,profile){
  const agent=chatAgent(c),{tone,label}=chatState(c,asking);
  const model=(name,level)=>[name,level&&'推理 '+(effortNames[level]||level)].filter(Boolean).join(' · ');
  const request=model(c.model,c.effort),actual=model(c.actual_model,c.actual_effort);
  const info=[agent,profile?.field,stepLabel(c,name)];
  const usage=inProgress(c)&&!hasTokens(c)?'':' · '+tokenLabel(c);
  return `${roleIcon(name)}<span class="grow"><strong>${esc(name)}</strong>
    <small class="chatModel">${esc(info.filter(Boolean).join(' · '))}　${actual?'实际 '+esc(actual):request?'请求 '+esc(request):'由客户端选模'}${usage}</small></span>
    <span class="chatState"><span class="state ${tone}"><i class="dot"></i>${label}</span>${chatTime(c.updated||c.started)}</span>`;
}
function chatLinks(c,details=chatRows(c).details,expanded=false){
  const ref=c.ref?iconBtn('copySession','复制会话 ID','copy',`data-id="${esc(c.id)}"`):'';
  const open=!inProgress(c)?button('readChat','回看对话','link','',`data-id="${esc(c.id)}"`):
    ['codex','dsh'].includes(c.agent)?'<span class="sessionHint" title="角色对话保存在本项目，不同步到 Agent 客户端历史">项目内会话</span>':'';
  return chatDetails(c,details,expanded)+open+ref;
}
function chatDetails(c,details,expanded=false){
  if(!details.length)return '';
  return `<details class="chatRun"${expanded?' open':''}><summary>运行详情</summary>
    <div class="runLog" tabindex="0">${details.map(e=>chatEvent(e,c)).join('')}</div></details>`;
}
function chatGoal(t,c){
  if(!c.goal||c.goal===t.title||t.prompt?.startsWith(c.goal.replace(/…（已截断）$/,'')))return '';
  return `<p class="body chatGoal"><strong>目标</strong>　${esc(maskChat(c.goal))}</p>`;
}
function readChat(t,id,back){
  const c=t?.conversations?.find(item=>item.id===id);
  if(!c||inProgress(c))return;
  const profile=roleProfiles(t,[c]).get(id);
  const title=[profile.name,profile.field,stepLabel(c,profile.name)].filter(Boolean).join(' · ');
  const {rows,details}=chatRows(c);
  const events=rows.map(e=>chatEvent(e,c)).join('');
  popup('回看对话',`<div class="between group">${back?button('backToChats','返回列表','link','back','id="backToChats"'):''}
    <small>本机记录 · 只读 · ${tokenLabel(c)}${c.truncated?' · 仅保留部分内容':''}</small>
    ${button('copyChat','复制对话','link','copy')}</div>
    <div id="chatTranscript" data-task-id="${esc(t.id)}">${userRequest(t)}
    <h3 class="row">${roleIcon(profile.name)}${esc(title)}</h3>
    ${chatGoal(t,c)}${events||'<p>这次会话没有可回看的公开回复。</p>'}${chatDetails(c,details)}</div>`);
  // 从同一组已遮盖的公开消息复制，保留表格、代码等原始标记。
  $('chatTranscript').copyText=()=>{
    const plain=e=>{
      const line=chatLine(e,c);
      return line&&[chatClock(e.at),line.byline,line.text].filter(Boolean).join('　');
    };
    return [plain(requestEvent(t)),title,maskChat(c.goal||''),...c.events.map(plain)].filter(Boolean).join('\n\n');
  };
  if(back)$('backToChats').onclick=back;
}
function chatUsage(t,chats,more){
  const profiles=roleProfiles(t,chats),groups=roleGroups(chats,profiles);
  const stopped=new Map(chats.filter(wasRedirected).map(c=>[c.id,c]));
  const moduleOf=c=>c.module??profiles.get(c.id).module;
  // 规划完成后可能改署「架构」。沿用原始分工和明确的接续关系，不按显示名猜测重做。
  const redone=c=>!wasRedirected(c)&&Array.isArray(c.prior)&&c.prior.some(id=>{
    const prior=stopped.get(id);
    return prior&&prior.role===c.role&&prior.agent===c.agent&&prior.step===c.step&&moduleOf(prior)===moduleOf(c);
  });
  function sum(rows){
    const known=rows.filter(hasTokens),unknown=rows.length-known.length;
    if(!known.length)return '用量未知';
    const total=known.reduce((n,c)=>n+BigInt(c.tokens),0n).toLocaleString('zh-CN')+' Token';
    return unknown?`已知 ${total} · ${unknown} 次未知`:total;
  }
  function row(label,rows,details=true){
    const parts=details?[['因调整停止',rows.filter(wasRedirected)],['调整后重做',rows.filter(redone)]]:[];
    return `<section><div class="between group"><strong>${esc(label)}</strong><span>${sum(rows)}</span></div>
      ${parts.filter(([,items])=>items.length).map(([title,items])=>
        `<small class="between group"><span>${title} ${items.length} 次</span><span>${sum(items)}</span></small>`).join('')}</section>`;
  }
  const total=t.conversationCount;
  const scope=more||total>chats.length?`仅统计已加载的 ${chats.length}${total?' / '+count(total):''} 个会话`:`共 ${chats.length} 个会话`;
  return '<small>按会话记录统计，不含建任务前的调用。</small>'+row(scope,chats,groups.size>1)+[...groups.values()].map(rounds=>{
    const c=rounds[0],{name,module}=profiles.get(c.id);
    return row([name,stepLabel(c,name),module,chatAgent(c),rounds.length+' 次'].filter(Boolean).join(' · '),rounds);
  }).join('');
}
// 只索引已经可见的内容。关键词留在窗口内，翻页只发送当前任务和最早一条会话的编号。
function chatIndex(t,view={}){
  if(!t?.conversations?.length)return;
  const origin=instance,key=rootKey;
  view={chats:t.conversations.slice(),more:t.hasEarlier,query:'',scroll:0,...view};
  popup('查找对话',`<div id="chatIndex" data-task-id="${esc(t.id)}">
    <details id="chatUsage"><summary${view.usage?' autofocus':''}>各角色 Token 用量</summary>
      <div id="usageRows" tabindex="0" role="region" aria-label="按分工统计已加载的会话"></div></details>
    <input id="chatQuery" type="search" aria-label="搜索已加载的会话" placeholder="搜索角色、模块、步骤或回复" autocomplete="off"${view.usage?'':' autofocus'}>
    <p id="chatCount" class="small" role="status"></p><div id="chatMatches"></div>
    ${button('earlierChats','加载更早的会话','link','','id="earlierChats"')}</div>`);
  const host=$('chatIndex'),input=$('chatQuery'),list=$('chatMatches'),older=$('earlierChats');
  const valid=()=>modal.open&&modal.contains(list)&&instance===origin&&rootKey===key&&current?.id===t.id;
  const usage=$('chatUsage'),rows=$('usageRows');
  function refreshUsage(){
    if(!usage.open||!valid())return;
    const html=chatUsage(t,view.chats,view.more);
    if(rows.renderedUsage===html)return;
    const scroll=rows.scrollTop;
    rows.innerHTML=rows.renderedUsage=html;
    rows.scrollTop=scroll;
  }
  usage.open=!!view.usage;
  usage.ontoggle=refreshUsage;
  const index=chats=>{
    const profiles=roleProfiles(t,chats);
    return chats.map(c=>{
      const lines=c.events.map(e=>chatLine(e,c)).filter(Boolean);
      const {name,field,module}=profiles.get(c.id);
      const text=[maskChat(c.goal||''),...lines.map(line=>line.text),module,field].filter(Boolean);
      const label=[name,field,c.agent,stepLabel(c,name),c.actual_model||c.model].filter(Boolean).join(' · ');
      return {c,name,label,text,summary:lines.filter(line=>line.kind==='message').at(-1)?.text||text[0]||''};
    }).reverse();
  };
  let entries=[];
  input.value=view.query;
  function render(){
    const needle=input.value.trim().toLowerCase();
    const hits=[];
    for(const {c,name,label,text,summary} of entries){
      let snippet=summary;
      if(needle&&!label.toLowerCase().includes(needle)){
        const found=text.find(line=>line.toLowerCase().includes(needle));
        if(!found)continue;
        const start=Math.max(0,found.toLowerCase().indexOf(needle)-22);
        snippet=(start?'…':'')+found.slice(start);
      }
      const state=inProgress(c)?'查看实时会话':chatState(c,needsAnswer(t,c)).label;
      hits.push(`<button type="button" class="chatHit" data-chat="${esc(c.id)}">
        <span class="between"><strong class="row">${roleIcon(name)}${esc(label)}</strong><small>${esc(state)}</small></span>
        <span class="clip">${esc(snippet.slice(0,150))}</span></button>`);
    }
    $('chatCount').textContent=`找到 ${hits.length} 个会话 · 已加载 ${entries.length} / ${t.conversationCount||entries.length}`;
    const html=hits.join('')||`<p>${view.more?'当前记录中未找到，可以加载更早的会话。':'没有匹配的会话，请换个关键词。'}</p>`;
    if(list.innerHTML!==html){
      const focused=document.activeElement?.dataset?.chat,scroll=list.scrollTop;
      list.innerHTML=html;
      if(focused)[...list.querySelectorAll('[data-chat]')].find(b=>b.dataset.chat===focused)?.focus({preventScroll:true});
      list.scrollTop=scroll;
    }
    older.hidden=!view.more;
  }
  input.oninput=()=>{render();list.scrollTop=0};
  list.onclick=e=>{
    const id=e.target.closest('[data-chat]')?.dataset.chat;
    if(!id||!valid())return;
    const c=current.conversations.find(x=>x.id===id)||view.chats.find(x=>x.id===id);
    if(!c)return;
    if(inProgress(c)){modal.close();selectChat(id);return}
    view.scroll=list.scrollTop;view.query=input.value;view.usage=usage.open;view.usageScroll=rows.scrollTop;
    readChat({...t,conversations:[c]},id,()=>chatIndex(t,view));
  };
  older.onclick=async()=>{
    if(!valid()||older.disabled||!view.more)return;
    older.disabled=true;older.textContent='正在读取…';$('error').textContent='';
    const cursor=view.chats[0].id;
    try{
      const page=await api(`tasks/${t.id}/conversations/${cursor}`);
      if(!valid()||page.id!==t.id||view.chats[0]?.id!==cursor)return;
      view.chats.unshift(...page.conversations);
      entries.push(...index(page.conversations));
      view.more=page.hasEarlier&&page.conversations.length>0;
      render();refreshUsage();
    }catch(e){
      if(!valid())return;
      if(e.status===401)return locked();
      $('error').textContent=e.status?e.message:'读取失败，请重试。';
    }finally{older.disabled=false;older.textContent='加载更早的会话'}
  };
  host.refreshChats=latest=>{
    if(!valid()||latest?.id!==t.id||!latest.conversations?.length)return;
    t=latest;
    // 后台继续执行时更新在途消息。只保留与新页连续的旧记录，避免跳过断线期间的对话。
    const offset=view.chats.findIndex(c=>c.id===t.conversations[0].id);
    if(offset<0||!t.hasEarlier||view.chats.slice(0,offset).some(inProgress)){
      view.chats=t.conversations.slice();view.more=t.hasEarlier;
    }else{
      view.chats.splice(offset,view.chats.length-offset,...t.conversations);
    }
    entries=index(view.chats);render();refreshUsage();
  };
  host.refreshChats(current);list.scrollTop=view.scroll;rows.scrollTop=view.usageScroll||0;
}
// 只把协作协议中的已知字段译成对话。普通回复和结构不完整的消息保持原文。
function publicReply(text,role,issue){
  if(!text.startsWith('{'))return text;
  try{
    const value=JSON.parse(text);
    if(role==='开发'||role==='分析'){
      if(value.status==='needs_input'&&typeof (value.question||value.result)==='string')return value.question||value.result;
      if(value.status==='consult'&&typeof value.question==='string')return `询问步骤 ${value.peer} · ${value.question}`;
      if(['done','blocked'].includes(value.status)&&typeof value.result==='string')
        return (value.status==='blocked'?'受阻 · ':'')+value.result;
    }
    if(role==='规划'&&Array.isArray(value.steps)&&value.steps.length&&value.steps.every(s=>typeof s.goal==='string'))
      return value.steps.map((s,i)=>`${i+1}. ${s.module?s.module+' · ':''}${s.goal}${s.after?.length?'（接步骤 '+s.after.join('、')+'）':''}`).join('\n');
    if(role==='验收设计'&&Array.isArray(value.cases)&&value.cases.length)
      return value.cases.map(x=>`检查 ${x.id} · ${x.method}\n预期 ${x.expected}`).join('\n');
    if(['互测','评审'].includes(role)&&value.decision==='reject'&&value.evidence)
      return '建议退回 · '+value.evidence;
    if(['互测','评审'].includes(role)&&['pass','reject'].includes(value.decision)&&Array.isArray(value.checks)){
      const steps=role==='评审'&&value.decision==='pass'&&Array.isArray(value.step_checks)?value.step_checks:[];
      const check=x=>`${x.id} · ${x.method}\n预期 ${x.expected}　实际 ${x.observed}`;
      return [issue?'原始核查项':value.decision==='pass'?'建议通过':'建议退回',...value.checks.map(x=>'检查 '+check(x)),
        ...steps.map(x=>'步骤 '+check(x)),...(value.gaps||[])].join('\n');
    }
  }catch{}
  return text;
}
function maskChat(text){
  // 旧记录可能未遮盖全角冒号和包含空格的值。在解包角色消息后再检查一次。
  const usage=/(?:消耗了?|耗费|已用|用量|预算|剩余|累计|\b(?:used|remaining|consumed)\b)\s*token\s*[:：]\s*[0-9]{1,10}(?=$|[\s，。；！？,;!?])/;
  const secret=/sk-[\w-]{8,}|(?:bearer\s+|\b[\w-]*(?:api[ _-]?key|token|password|secret)\s*["']?\s*[:=：]\s*)(?:"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?|“[^”]*”?|‘[^’]*’?|\S+)/;
  return text.replace(new RegExp('('+usage.source+')|'+secret.source,'gi'),(_,count)=>count||'[已遮盖]');
}
// 普通运行记录在对话外按需展开。真正的失败和用户补充留在正文，复制仍使用完整公开记录。
function chatRows(c){
  const rows=[],details=[];
  let retrying=false;
  for(const e of c.events){
    const retry=c.agent==='codex'&&e.kind==='error'&&/^连接中断，Codex 正在重连(?:（\d{1,3}\/\d{1,3}）)?$/.test(e.text);
    if(retry&&retrying)details.pop();
    if(retry)details.push({...e,kind:'status'});
    else if(e.kind==='status'&&/^(?:已开始处理|连接已恢复|会话已静默|本次会话已停止|已收到调整)/.test(e.text)||
            e.kind==='tool'&&!/(?:失败|退出码 -?[1-9]\d*)$/.test(e.text))details.push(e);
    else if(chatKinds[e.kind]&&e.text)rows.push(e);
    retrying=retry;
  }
  return {rows,details};
}
function sameChatEvent(a,b){
  return a?.kind===b?.kind&&a?.at===b?.at&&a?.text===b?.text&&a?.partial===b?.partial&&
    a?.interrupted===b?.interrupted&&a?.commentary===b?.commentary&&a?.review_issue===b?.review_issue;
}
function chatLine(e,c,question){
  if(!chatKinds[e.kind]||!e.text)return '';
  const followup=e.kind==='handoff'&&/^(?:用户补充|接续用户方向) · /.test(e.text);
  const kind=followup?'user':e.kind;
  let text=followup?e.text.slice(e.text.indexOf(' · ')+3):e.text;
  if(kind==='message'){
    text=publicReply(text,c?.role,e.review_issue).replace(/^待补充[\s·:：，,]+/,'');
    if(e.review_issue)text=(e.review_issue+'\n'+text).trim();
    // 正在等待答复时，问题只显示在回复框上方，避免同一问题在三处出现。
    if(question&&text.trim()===question.trim())return '';
  }
  const who=kind==='message'&&c?.role_label?c.role_label.split(' · ')[0]:chatKinds[kind];
  const state=kind!=='message'?'':e.interrupted?' · 未完成':e.partial?' · 正在回复':e.commentary?' · 进展':'';
  return {kind,byline:who+state,text:maskChat(text)};
}
function chatEvent(e,c,question){
  const line=chatLine(e,c,question);
  if(!line)return '';
  const body=line.kind==='message'&&!e.partial&&!e.interrupted?
    `<div class="body prose">${formattedReply(line.text)}</div>`:`<p class="body">${esc(line.text)}</p>`;
  return `<div class="chatEvent ${line.kind}">${chatTime(e.at)}<span>${esc(line.byline)}</span>${body}</div>`;
}
const requestEvent=t=>({kind:'user',text:t.prompt||t.title||'',at:t.events[0]?.at});
function userRequest(t){return chatEvent(requestEvent(t))}
// 草稿只保留在当前窗口，按调用分开。会话切换和任务刷新不能误投给另一位角色。
// 未选角色时看组织架构。选中会话后锁定该轮，只有显式跟随才用 null。
const chatSelection=new Map(),directions=new Map(),answers=new Map(),sending=new Set();
function clearChatState(){clearRoleShelf();directions.clear();answers.clear();sending.clear();trashView=null}
function effortChoices(levels,value){
  return levels.map(level=>`<option value="${esc(level)}"${value===level?' selected':''}>推理 · ${esc(effortNames[level]||level)}</option>`).join('');
}
function steeringBox(t,c,name){
  const a=c.adjust;
  if(!t.running||t.control||!inProgress(c)||!a)return '';
  if(a.blocked||sending.has(c.id))return `<p class="steerHint small" role="status">${sending.has(c.id)?'正在调整这一步…':esc(a.blocked)}</p>`;
  const v=directions.get(c.id)||a,models=Object.keys(a.models);
  const options=models.map(m=>`<option value="${esc(m)}"${v.model===m?' selected':''}>${esc(m)}</option>`).join('');
  return `<form class="steerBox" data-call="${esc(c.id)}">
    <textarea name="message" aria-label="调整${esc(name)}的方向" rows="1" maxlength="600" placeholder="给${esc(name.split(' · ')[0])}补充方向…">${esc(v.message)}</textarea>
    <div class="between"><div class="group">${options?`<select name="model" aria-label="推理模型">${options}</select>
      <select name="effort" aria-label="推理强度">${effortChoices(a.models[v.model]||[],v.effort)}</select>`:
      '<small>未读取到模型列表，沿用客户端设置</small>'}</div>
      <button class="primary" type="submit">应用调整</button></div>
    <small role="status">调整后重做本步，额外调用一次模型。${c.role==='开发'?'本步临时修改将丢弃。':''}</small></form>`;
}
function submitOnEnter(input,send){
  input.onkeydown=e=>{
    // WebKit 在中文选词结束时可能已清除 isComposing，仍会报告 229。
    if(e.key!=='Enter'||e.defaultPrevented||e.shiftKey||e.altKey||e.isComposing||e.keyCode===229)return;
    e.preventDefault();
    if(!e.repeat&&input.value.trim())send();
  };
}
function bindSteering(t,c){
  const form=$('conversations').querySelector('.steerBox');
  if(!form||form.dataset?.call!==c.id)return;
  const {id,jobId}=t;
  const {model,effort,message}=form.elements,a=c.adjust,submit=form.querySelector('button');
  const values=()=>({model:model?.value||'',effort:effort?.value||'',message:message.value});
  const changed=()=>message.value.trim()||model&&(model.value!==a.model||effort.value!==a.effort);
  function refresh(){
    submit.disabled=!changed()||sending.has(c.id);
    submit.textContent=message.value.trim()?'发送':'应用调整';
  }
  refresh();
  form.oninput=form.onchange=e=>{
    if(model&&e.target===model){
      const levels=a.models[model.value];
      effort.innerHTML=effortChoices(levels,levels.includes(effort.value)?effort.value:levels[0]);
    }
    directions.set(c.id,values());
    if(changed())chatSelection.set(t.id,c.id);
    refresh();
  };
  submitOnEnter(message,()=>{if(!submit.disabled)form.requestSubmit()});
  form.onsubmit=async e=>{
    e.preventDefault();
    if(!changed()||sending.has(c.id)||!form.isConnected||current?.id!==id||current.jobId!==jobId||current.control)return;
    const data={id,rootKey,jobId,conversationId:c.id,...values()};
    sending.add(c.id);
    for(const el of form.elements)el.disabled=true;
    try{
      await api('steer',data);
      directions.delete(c.id);
      if(chatSelection.get(t.id)===c.id)chatSelection.set(t.id,null);
      form.querySelector('small[role]').textContent='已收到，正在调整这一步…';
    }catch(err){
      sending.delete(c.id);
      if(err.status===401)return locked();
      const notice=err.status?err.message:'暂时无法确认是否送达，请查看最新会话。';
      if(form.isConnected){
        for(const el of form.elements)el.disabled=false;
        form.querySelector('small[role]').textContent=notice;
        refresh();
      }else toast(notice);
    }
    await sync();
  };
}
const chatFocusable='summary,button,a,[tabindex],textarea,select';
// 只有原本在末尾时才跟随新事件。
const readingOffsets=new Map();
let chartPosition=null,lastRoleClick=null,showAdjusted=false;
function clearRoleShelf(){
  showAdjusted=false;
  chartPosition=lastRoleClick=null;
  chatSelection.clear();
  readingOffsets.clear();
  $('roleShelf').hidden=true;
  $('roleList').innerHTML='';
  $('roleList').renderedRoles=null;
  $('roleCount').textContent='';
}
// 同一分工的调整记录留在轮次菜单，同名角色并行负责不同步骤时单独展示。
function roleGroups(chats,profiles){
  const groups=new Map();
  for(const c of chats){
    const key=profiles.get(c.id).group;
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(c);
  }
  return groups;
}
function roleButtons(t,groups,chosen,profiles){
  return [...groups.values()].map(rounds=>{
    const selected=rounds.includes(chosen);
    const c=selected?chosen:rounds.filter(inProgress).at(-1)||rounds.at(-1);
    const {name,summary}=profiles.get(c.id);
    const {tone,label}=chatState(c,needsAnswer(t,c));
    const detail=[stepLabel(c,name),summary].filter(Boolean).join(' · ');
    const title=[name,detail,label,chatAgent(c)].filter(Boolean).join('，');
    return `<button type="button" data-do="selectChat" class="roleChoice" data-task-id="${esc(t.id)}" data-id="${esc(c.id)}" aria-pressed="${selected}" aria-controls="conversations" title="${esc(title)}">
      ${roleIcon(name)}<span class="roleInfo"><strong class="clip">${esc(name)}</strong>
      <small class="clip">${esc(detail)}</small></span>
      <span class="state ${tone}"><i class="dot"></i>${esc(label)}</span></button>`;
  }).join('');
}
function showRoleShelf(t,groups,html){
  const list=$('roleList'),count=groups.size;
  $('roleShelf').hidden=false;
  $('roleCount').textContent=(t.hasEarlier?'最近 ':'')+count+' 项分工';
  if(list.renderedRoles===html)return;
  const focus=list.contains?.(document.activeElement)?document.activeElement.dataset.id:null;
  const scroll=list.scrollTop;
  list.innerHTML=html;
  list.renderedRoles=html;
  list.scrollTop=scroll;
  if(focus)[...list.querySelectorAll('button')].find(b=>b.dataset.id===focus)?.focus({preventScroll:true});
}
function roundMenu(t,rounds,c){
  if(rounds.length<2)return '';
  return `<select class="roundMenu" data-round data-task-id="${esc(t.id)}" aria-label="切换当前角色的会话">${rounds.map((item,i)=>{
    const turn=!t.hasEarlier?'第 '+(i+1)+' 轮':i===rounds.length-1?'最近一轮':'倒数第 '+(rounds.length-i)+' 轮';
    const detail=[turn,chatState(item,needsAnswer(t,item)).label];
    return `<option value="${esc(item.id)}"${item===c?' selected':''}>${esc(detail.join(' · '))}</option>`;
  }).reverse().join('')}</select>`;
}
const atLatest=log=>log.scrollTop+log.clientHeight>=log.scrollHeight-5;
function syncChatScroll(card,log,rows,saved){
  const latest=card.querySelector('.chatLatest');
  if(!latest)return;
  // 末条消息可能逐段到达，不能只按事件数判断是否有更新。
  const tail=rows.at(-1);
  log.lastActivity=tail;
  log.unread=saved?.unread||!!(saved&&tail&&!sameChatEvent(saved.lastActivity,tail));
  const refresh=()=>{
    if(!card.open)return;
    latest.hidden=atLatest(log);
    if(latest.hidden)log.unread=false;
    const label=log.unread?'有新消息 ↓':'回到最新 ↓';
    if(latest.textContent!==label)latest.textContent=label;
  };
  log.onscroll=refresh;
  latest.onclick=()=>{
    log.scrollTop=log.scrollHeight;
    log.focus({preventScroll:true});
    refresh();
  };
  card.ontoggle=refresh;
  refresh();
}
function chatPositions(t){
  const panel=$('conversations'),positions=new Map();
  if(panel?.dataset?.taskId===String(t.id))for(const card of panel.querySelectorAll('details.conversation')){
    const log=card.querySelector('.chatLog');
    positions.set(card.dataset.call,{open:card.open,scroll:atLatest(log)?null:log.scrollTop,
      expanded:card.querySelector('.chatRun')?.open,runScroll:card.querySelector('.runLog')?.scrollTop,
      lastActivity:log.lastActivity,unread:log.unread,
      focus:[...card.querySelectorAll(chatFocusable)].indexOf(document.activeElement),
      caret:document.activeElement?.selectionStart,end:document.activeElement?.selectionEnd});
  }
  return positions;
}
function activity(t,now=Date.now()){
  if(t.running&&!t.jobId)return '已发起，正在同步运行状态…';
  const live=(t.conversations||[]).filter(inProgress);
  if(!live.length&&collectingForecast(t))return '正在查询两组公开预报…';
  if(!live.length)return t.state==='ready'&&t.resumable?'正在核对断点和项目内容…':t.state==='review'?'正在复核…':t.state==='ready'?'正在准备…':'正在执行…';
  const agent=live.length>1?live.length+' 个会话':live[0].agent==='codex'?'Codex':'DSH';
  const last=Math.max(...live.map(c=>Date.parse(c.updated||c.started)));
  const seconds=Math.floor((now-last)/1000);
  const ago=seconds>=60?Math.floor(seconds/60)+' 分钟':seconds+' 秒';
  const status=live.length===1&&live[0].reconnecting?' 正在重连，恢复后自动继续':
    live.length===1&&!live[0].events.some(e=>e.kind==='message')?' 执行中 · 等待回复':' 执行中';
  return agent+status+(seconds>=10?' · 上次更新在 '+ago+'前':'');
}
function collectingForecast(t){
  const event=t.events?.at(-1);
  return t.running&&event?.agent==='Local'&&event.note==='正在查询两组公开预报 · Open-Meteo';
}
function rememberChart(t){
  const panel=$('conversations');
  if(panel?.dataset?.taskId!==String(t.id))return;
  const chart=panel.querySelector('.orgChart');
  if(chart)chartPosition={left:chart.scrollWidth>chart.clientWidth?chart.scrollLeft:null,top:chart.scrollTop,located:chart.dataset?.located,
    focus:chart.contains?.(document.activeElement)?document.activeElement.dataset.id:null};
}
function renderOrganization(panel,t,profiles,groups){
  const chats=t.conversations;
  const members=organizationMembers(chats,profiles);
  const collapsed=members.length<chats.length;
  const live=chats.filter(inProgress).length;
  rememberChart(t);
  panel.innerHTML=`<section class="orgOverview" aria-label="组织架构">
    <div class="between orgToolbar"><h2>组织架构</h2>
      <div class="group small"><span>${t.hasEarlier?'最近 ':''}${groups.size} 项分工 · 共 ${t.conversationCount||chats.length} 个会话</span>
        ${collapsed?button('toggleAdjusted',showAdjusted?'收起调整记录':'展开调整记录','link','',`aria-expanded="${showAdjusted}" data-task-id="${esc(t.id)}"`):''}
        ${live&&chats.length>1?button('locateWork',live>1?'逐个定位 · '+live+' 个进行中':'定位进行中','link','', 'title="在图中定位正在执行的角色"'):''}
        ${chats.length>1||t.hasEarlier?button('chatIndex','查找对话','link','search'):''}</div></div>
    ${organizationChart(t,profiles,showAdjusted?chats:members)}
    <small>单击角色查看对话，双击返回组织架构。${t.hasEarlier?'当前仅含最近 '+chats.length+' 个会话，可在「查找对话」中加载更早记录。':''}</small>
  </section>`;
  const chart=panel.querySelector('.orgChart');
  if(!chart)return;
  bindOrganization(chart);
  if(chartPosition?.located)chart.dataset.located=chartPosition.located;
  chart.scrollTop=chartPosition?.top??0;
  chart.scrollLeft=chartPosition?.left??Math.max(0,(chart.scrollWidth-chart.clientWidth)/2);
  if(chartPosition?.focus&&!modal.open)
    [...panel.querySelectorAll('.orgNode')].find(b=>b.dataset.id===chartPosition.focus)?.focus({preventScroll:true});
}
function locateWork(){
  const panel=$('conversations'),chart=panel.querySelector('.orgChart');
  if(!chart||!current||panel.dataset.taskId!==String(current.id))return;
  const ids=new Set(current.conversations.filter(inProgress).map(c=>c.id));
  const live=[...chart.querySelectorAll('.orgNode')].filter(el=>ids.has(el.dataset.id));
  if(!live.length)return;
  const last=live.findIndex(el=>el.dataset.id===chart.dataset.located);
  const next=live[(last+1)%live.length];
  chart.dataset.located=next.dataset.id;
  next.scrollIntoView({block:'nearest',inline:'nearest'});
  next.focus({preventScroll:true});
}
function renderConversations(t,previous=[],positions=chatPositions(t)){
  unpinMissingChat(t);
  const hint=$('activity');
  if(hint&&t.running)hint.textContent=activity(t);
  const panel=$('conversations'),chats=t.conversations||[];
  $('showUsage').hidden=!chats.length;
  if(!chats.length){
    clearRoleShelf();
    const wait=collectingForecast(t)?'正在向 Open-Meteo 查询公开预报…':'正在等待客户端返回会话信息…';
    panel.innerHTML=runBusy(t)?`<div class="small" role="status">${wait}</div>`:'';
    return;
  }
  const profiles=roleProfiles(t),groups=roleGroups(chats,profiles);
  const active=chats.filter(inProgress);
  const row=tasks.find(x=>x.id===t.id);
  const listRole=$('taskList').querySelector(`[data-task-role="${t.id}"]`);
  if(row){
    const {label,title}=taskRoles(row,t);
    if(listRole?.textContent!==label||listRole?.title!==title){
      if($('search').value.trim())index(t);
      else if(listRole){listRole.textContent=label;listRole.title=title}
    }
  }
  const pinned=chats.find(c=>c.id===chatSelection.get(t.id));
  const c=chatSelection.has(t.id)?pinned||active.at(-1)||chats.at(-1):null;
  showRoleShelf(t,groups,roleButtons(t,groups,c,profiles));
  for(const chat of chats)if(!inProgress(chat)){
    sending.delete(chat.id);
    directions.delete(chat.id);
  }
  const graphKey=list=>JSON.stringify(list.map(x=>[x.id,x.status,chatState(x).label,x.redirected,x.role_label,x.prior,x.step,x.goal,x.module,x.agent]));
  if(!c){
    if(!previous.length||!panel.querySelector('.orgOverview')||graphKey(previous)!==graphKey(chats))
      renderOrganization(panel,t,profiles,groups);
    return;
  }
  const profile=profiles.get(c.id),name=profile.name;
  const asking=needsAnswer(t,c);
  const renderEvent=e=>chatEvent(e,c,asking?t.question:'');
  const {rows,details}=chatRows(c);
  const body=()=>userRequest(t)+rows.map(renderEvent).join('');
  const old=previous.find(x=>x.id===c.id),saved=positions.get(c.id);
  const card=panel.querySelectorAll('details.conversation')[0];
  const stable=old&&card?.dataset.call===c.id&&old.role_label===c.role_label&&old.goal===c.goal&&old.module===c.module&&old.truncated===c.truncated&&
    JSON.stringify(old.adjust)===JSON.stringify(c.adjust)&&JSON.stringify(old.prior)===JSON.stringify(c.prior);
  function overview(){
    const showGraph=chats.length>1;
    const follow=pinned&&chats.length>1&&(active.length||pinned!==chats.at(-1))?
      button('followChat',active.length?'跟随进度':'查看最新回复','link'):'';
    return `<div class="chatToolbar">
        ${button('showOverview','返回架构','link','back','title="双击角色或按 Esc 返回组织架构"')}
        ${roundMenu(t,groups.get(profile.group),c)}
        <div class="group small">${follow}
          ${chats.length>1||t.hasEarlier?button('chatIndex','查找对话','link','search'):''}
          ${showGraph?button('toggleGraph','切换角色','link graphToggle','branch','aria-controls="roleGraph" aria-expanded="false"'):''}</div>
      </div>
      ${showGraph?`<section id="roleGraph" aria-label="分工架构">
        <div class="between"><h2>分工架构</h2><small>共 ${t.conversationCount||chats.length} 个会话</small></div>
        ${roleTopology(t,c.id,profiles)}
        ${t.hasEarlier?`<small>已显示最近 ${chats.length} 个会话，可在「查找对话」中加载更早记录。</small>`:''}
      </section>`:''}`;
  }
  if(stable){
    if(graphKey(previous)!==graphKey(chats)){
      const scroll=panel.querySelector('.roleTopology')?.scrollTop;
      panel.firstElementChild.innerHTML=overview();
      const next=panel.querySelector('.roleTopology');
      if(next&&scroll!=null)next.scrollTop=scroll;
      reflectGraphState(panel);
    }
    if(JSON.stringify(old)===JSON.stringify(c))return;
    card.querySelector('summary').innerHTML=chatHeading(c,name,asking,profile);
    const {rows:priorRows,details:priorDetails}=chatRows(old);
    if(c.ref!==old.ref||inProgress(c)!==inProgress(old)||!!details.length!==!!priorDetails.length)
      card.querySelector('.chatLinks').innerHTML=chatLinks(c,details,saved?.expanded);
    else if(details.length!==priorDetails.length||details.some((e,i)=>!sameChatEvent(e,priorDetails[i])))
      card.querySelector('.runLog').innerHTML=details.map(e=>chatEvent(e,c)).join('');
    const log=card.querySelector('.chatLog');
    if(priorRows.every((e,j)=>sameChatEvent(e,rows[j]))){
      if(rows.length>priorRows.length)log.insertAdjacentHTML('beforeend',rows.slice(priorRows.length).map(renderEvent).join(''));
    }else log.innerHTML=body();
  }else{
    const earlier=(c.prior||[]).filter(id=>profiles.has(id)).map(id=>{
      const link=wasRedirected(chats.find(item=>item.id===id))?'查看调整前的对话':'承接 '+esc(profiles.get(id).name);
      return button('previousChat',link,'link','branch',`data-id="${esc(id)}"`);
    }).join('');
    const open=saved?.open??true;
    const goal=chatGoal(t,c);
    panel.innerHTML=`<div class="chatOverview">${overview()}</div>
      <details class="conversation" data-call="${esc(c.id)}"${open?' open':''}>
        <summary title="双击返回组织架构">${chatHeading(c,name,asking,profile)}</summary>
        ${earlier?`<div class="group chatPrior">${earlier}</div>`:''}${goal}
        ${c.truncated?'<small>会话较长，仅显示最近的活动。</small>':''}
        <div class="chatViewport"><div class="chatLog" role="log" aria-label="${esc(name)}会话内容" tabindex="0">${body()}</div>
          <button type="button" class="chatLatest" hidden>回到最新 ↓</button></div>
        ${steeringBox(t,c,name)}
        <div class="chatLinks group small">${chatLinks(c,details,saved?.expanded)}</div>
      </details>`;
    bindSteering(t,c);
    reflectGraphState(panel);
    revealSelection(panel.querySelector('.roleTopology'));
    revealSelection($('roleList'));
  }
  for(const next of panel.querySelectorAll('details.conversation')){
    const log=next.querySelector('.chatLog');
    if(next.open){
      log.scrollTop=saved?.scroll??(saved?log.scrollHeight:readingOffsets.get(c.id)??log.scrollHeight);
    }
    if(saved?.runScroll&&details.length)next.querySelector('.runLog').scrollTop=saved.runScroll;
    syncChatScroll(next,log,rows,saved);
    if(!stable&&saved?.focus>=0&&!modal.open){
      const field=next.querySelectorAll(chatFocusable)[saved.focus];
      field?.focus({preventScroll:true});
      if(saved.caret!=null)field?.setSelectionRange?.(saved.caret,saved.end);
    }
  }
}
function revealSelection(list){
  const node=list?.querySelector('button[aria-pressed=true]');
  if(!node||!list.clientHeight)return;
  const y=node.getBoundingClientRect().top-list.getBoundingClientRect().top;
  if(y<0||y+node.offsetHeight>list.clientHeight)list.scrollTop+=y-(list.clientHeight-node.offsetHeight)/2;
}
function reflectGraphState(panel){
  panel.querySelector('.graphToggle')?.setAttribute?.('aria-expanded',String(panel.classList.contains?.('showGraph')===true));
}
function selectChat(id){
  if(!current?.conversations?.length)return;
  if(id!==null&&!current.conversations.some(c=>c.id===id))return;
  rememberChart(current);
  chatSelection.set(current.id,id);
  switchConversation();
}
function showOverview(){
  if(!current||!chatSelection.delete(current.id))return;
  lastRoleClick=null;
  switchConversation();
}
function switchConversation(){
  const panel=$('conversations'),positions=chatPositions(current);
  panel.classList.remove('showGraph');
  for(const [key,saved] of positions){
    if(saved.scroll==null)readingOffsets.delete(key);
    else readingOffsets.set(key,saved.scroll);
  }
  for(const saved of positions.values()){saved.open=true;saved.focus=-1}
  renderConversations(current,[],positions);
  if(!chatSelection.has(current.id)){
    const node=panel.querySelector('.orgNode');
    if(!chartPosition?.focus)node?.focus?.({preventScroll:true});
    const bounds=panel.getBoundingClientRect?.(),viewport=$('content').getBoundingClientRect?.();
    if(bounds&&viewport&&(bounds.top<viewport.top||bounds.top+Math.min(bounds.height,180)>viewport.bottom))
      panel.scrollIntoView({block:'start'});
    return;
  }
  const card=panel.querySelector('details.conversation');
  if(card){
    card.open=true;
    const summary=card.querySelector('summary');
    summary.focus({preventScroll:true});
    const viewport=$('content').getBoundingClientRect?.(),bounds=card.getBoundingClientRect?.();
    if(viewport&&bounds&&(bounds.top<viewport.top||bounds.top+Math.min(bounds.height,230)>viewport.bottom))
      panel.scrollIntoView({block:'start'});
  }
}
function showSessions(t){
  popup('参与会话与本机记录',`<p>#${t.id} · ${esc(t.title)}。按会话或本机署名分组，点记录回到时间线。调度 ID 仅用于本机追踪。</p>
    <div id="sessionCards" data-id="${t.id}"></div>`);
  fillSessions(t);
}
function fillSessions(t){
  const root=$('sessionCards');
  if(!modal.open||!root)return;
  if(!t||Number(root.dataset.id)!==t.id){modal.close();return}
  const active=document.activeElement?.dataset.seq;
  root.innerHTML=sessions(t).map(events=>{
    const first=events[0];
    return `<section class="session"><div class="between"><strong class="row">${roleIcon(first.role)}${esc([...new Set(events.map(e=>e.role))].join(' / '))}</strong>
      <span class="tag">${esc(first.agent)}</span></div>
      <code>${refLabel(first)} · ${esc(first.ref)}</code>
      ${inference(events.find(e=>e.inference)?.inference,'full')}
      ${events.map(e=>button('locate',`<b>#${e.seq}</b><span class="clip">${esc(e.note)}</span>`,'link','','data-task-id="'+t.id+'" data-seq="'+e.seq+'"')).join('')}</section>`;
  }).join('');
  if(active)root.querySelector('[data-seq="'+active+'"]')?.focus({preventScroll:true});
}
const reasons={
  budget:['预算不足','打开任务核对剩余用量。原任务不会继续调用模型。'],
  needs_input:['待补充','在任务底部直接回复，发送后自动继续。'],
  stop:['确认停写','请当前会话停止写入，再交接范围。失联时须先核实进程已停止。'],
  stall:['检查进度','会话出现静默或重复操作。先核实当前进展，避免重复启动。'],
  inspect:['开工核验','由独立监督核对范围、权限和停止条件。'],
  resume:['执行中断','打开任务查看中断原因和剩余预算。'],
  handoff:['等待接手','查看停写原因和最近交付，再决定由谁接手。'],
  redo:['按反例修正','按退回意见修正，换版后重新复核。'],
  paused:['已暂停','打开任务后点「恢复任务」继续。'],
  review:['独立复核','由未参与实现的会话复验同一版本。'],
  audit:['终验核验','由独立监督确认本次复核与回退证据。'],
  finish:['等待验收','由原统筹会话核对交付结果。'],
  claim:['待执行','打开任务，核对目标后开始执行。'],
  dependency:['等待前置','前置任务全部验收并登记版本后才能执行。']
};
const urgent=['stop','stall','inspect','resume','handoff','redo','needs_input','budget'];
let pendingItems=[],knownIssues=null;
function refreshInbox(){
  const rank=Object.keys(reasons);
  pendingItems=tasks.map(t=>t.attention==='budget'?t:t.control==='paused'?{...t,attention:'paused',since:t.updated,attention_seq:t.rev}:
    t.interruption==='needs_input'?{...t,attention:'needs_input',since:t.updated,attention_seq:t.interruption_seq||t.rev}:t)
    .filter(t=>!['terminated','terminating','pausing'].includes(t.control)&&rank.includes(t.attention)&&!(t.running&&['ready','review'].includes(t.state))).sort((a,b)=>
    rank.indexOf(a.attention)-rank.indexOf(b.attention)||a.since.localeCompare(b.since));
  const issues=pendingItems.filter(t=>urgent.includes(t.attention)),seen=new Set();
  let notified=false;
  for(const t of issues){
    const key=t.id+'/'+t.attention+'/'+t.attention_seq;
    if(knownIssues&&!knownIssues.has(key)&&!notified){toast(reasons[t.attention][0]+' · '+t.title);notified=true}
    seen.add(key);
  }
  knownIssues=seen;
  const count=$('inboxCount');
  count.hidden=!pendingItems.length;count.textContent=pendingItems.length>99?'99+':String(pendingItems.length);
  $('inbox').disabled=false;
  $('inbox').setAttribute('aria-label','项目待办 '+pendingItems.length+' 项');
  document.title=(issues.length?'('+issues.length+' 项需关注) ':'')+'万籁有声 · Agent Ensemble';
  if(modal.open&&$('inboxBody'))fillInbox();
}
function fillInbox(){
  const root=$('inboxBody');
  const active=document.activeElement?.dataset.taskId;
  const priority=pendingItems.filter(t=>urgent.includes(t.attention));
  const others=pendingItems.filter(t=>!urgent.includes(t.attention));
  const section=(title,items)=>items.length?'<h3>'+title+' · '+items.length+'</h3>'+items.slice(0,inboxLimit).map(t=>
    button('locate',`<div class="between"><strong class="clip" title="${taskHint(t)}">${esc(t.title)}</strong>${time(t.since,true)}</div>
      <div class="row"><span class="${urgent.includes(t.attention)?'warning':'activeState'}">${reasons[t.attention][0]}</span><small class="clip">${esc(t.role)}</small></div>
      <small>${reasons[t.attention][1]}</small>`,'queueItem','','data-task-id="'+t.id+'" data-seq="'+(['needs_input','resume','finish','paused','budget'].includes(t.attention)?0:t.attention_seq)+'"')
  ).join(''):'';
  root.innerHTML=section('优先处理',priority)+section('等待推进',others)+
    (Math.max(priority.length,others.length)>inboxLimit?button('moreInbox','显示更多','link'):'')||
    '<p class="more">当前项目没有待办</p>';
  if(active)root.querySelector('[data-task-id="'+active+'"]')?.focus({preventScroll:true});
}
let inboxLimit=30;
function inbox(){
  inboxLimit=30;
  popup('项目待办',`<div class="between group"><p>按状态排序，点按查看记录。</p><div class="row">${button('archiveList','已归档','link','archive')}${button('trash','回收站','link','trash')}</div></div>
    <div id="inboxBody"></div>`);
  fillInbox();
}
async function archives(){
  popup('已归档',`<div class="between"><p>整组恢复，保留原编号与证据。</p>${button('inbox','项目待办','link','bell')}</div><div id="archiveBody" role="status">正在读取…</div>`);
  const target=$('archiveBody');
  try{
    const data=await api('archive');
    if(!modal.open||!modal.contains(target))return;
    target.innerHTML=data.map(x=>`<div class="between archived"><div class="grow"><strong>#${x.id}　${esc(x.title)}</strong>
       <p>${x.count} 项 · ${time(x.at)}</p></div>
       ${button('restore','恢复','btn','','data-id="'+x.id+'"')}</div>`).join('')||'<p class="more">暂无已归档任务</p>';
  }catch(e){if(e.status===401)return locked();target.textContent='读取失败，请重新打开归档。'}
}
async function archiveAction(id,restore){
  await api('archive',{id,restore});
  if(modal.open)modal.close();
  if(restore){$('search').value='';filter='all'}
  await sync(restore?id:undefined);
  toast(restore?'已恢复整组任务':'已归档 · 可在项目待办中恢复');
}
function confirmArchive(t){
  popup('归档已验收任务',`<h3>#${t.id}　${esc(t.title)}</h3>
    <p>此任务及其子任务将从日常列表移到「项目待办 → 已归档」。原始交接和统计保留在本机，随时可以恢复。</p>`,
    '确认归档',()=>archiveAction(t.id,false));
}
let trashView=null;
async function trash(notice=''){
  trashView=null;
  popup('回收站',`<div class="between"><p>恢复后保留原编号和会话记录。</p>${button('inbox','项目待办','link','bell')}</div>
    ${notice?`<p class="danger" role="alert">${esc(notice)}</p>`:''}<div id="trashBody" role="status">正在读取…</div>`);
  const target=$('trashBody'),origin=instance,key=rootKey;
  try{
    const rows=await api('trash');
    if(!modal.open||!modal.contains(target)||origin!==instance||key!==rootKey)return;
    trashView={rows,origin,key,target};
    if(!rows.length){target.innerHTML='<p class="more">回收站为空</p>';return}
    target.innerHTML=`<div class="between"><small>共 ${rows.length} 项</small>
      ${button('purgeAll',rows.length>10000?'删除前 10000 项':'清空回收站','link danger','trash')}</div>`+
      rows.map(t=>`<div class="between group archived"><div class="grow"><strong>#${esc(t.id)}　${esc(t.title)}</strong>
      <p>${time(t.at)}</p></div><div class="row">
      ${button('recover','恢复','btn','',`data-id="${esc(t.id)}" data-rev="${esc(t.rev)}" data-instance="${esc(origin)}"`)}
      ${button('purgeOne','永久删除','link danger','',`data-id="${esc(t.id)}" aria-label="永久删除任务 #${esc(t.id)}"`)}</div></div>`).join('');
  }catch(e){if(e.status===401)return locked();target.textContent='读取失败，请重新打开回收站。'}
}
function confirmPurge(id){
  const view=trashView;
  if(!view||!modal.open||!modal.contains(view.target))return;
  const unchanged=()=>view===trashView&&view.origin===instance&&view.key===rootKey;
  if(!unchanged())return trash();
  // 仅提交这一屏确认过的编号和记录版本，确认期间新移入的任务不受影响。
  const rows=id===undefined?view.rows.slice(0,10000):view.rows.filter(t=>t.id===id);
  if(!rows.length)return;
  const all=id===undefined,items=rows.map(({id,rev})=>({id,rev}));
  const title=all&&rows.length===view.rows.length?'清空回收站？':'永久删除？';
  const subject=all?`本次将永久删除 ${rows.length} 项任务`:`#${esc(id)}　${esc(rows[0].title)}`;
  popup(title,`<h3>${subject}</h3><p>任务、对话、断点和未改动的本机交付文件将一并删除，不能恢复。保留项目源文件、个人 Codex 历史和匿名统计。</p>`,
    '永久删除',async()=>{
      if(!unchanged())throw Error('当前项目已变化，请重新打开回收站。');
      const form=modal.querySelector('form');
      let notice='';
      try{
        const result=await api('purge',{rootKey:view.key,items});
        if(!unchanged())return;
        if(result.cleanupIncomplete)notice='任务记录已删除，部分交付文件未能清理。请检查本项目的运行目录。';
        toast(notice||`已永久删除 ${result.removed.length} 项任务`);
      }catch(e){
        if(!unchanged())return;
        if(e.status===401)return locked();
        notice=e.status?e.message:'尚未收到删除结果，请核对最新列表。';
      }
      if(modal.open&&modal.contains(form))await trash(notice);
      await sync();
    },true);
}
function deletable(t){
  return !runBusy(t)&&!t.parent&&!Object.keys(t.children||{}).length&&!tasks.some(x=>x.parent===t.id)&&
    !['pausing','terminating'].includes(t.control)&&(!['active','stopping'].includes(t.state)||t.control==='terminated');
}
function detachedRun(t){
  return t?.state==='active'&&!t.control&&!runBusy(t)&&t.owner?.[0]==='local'&&/^run-[0-9a-f]{16}$/.test(t.owner[1]);
}
function canReclaim(t){
  return detachedRun(t)&&t.automatic_claim===true&&singleTask(t)&&!t.parent&&t.lead?.[0]==='local'&&t.lead[1]===signer.toLowerCase()&&
    (!t.level||t.scope==='run/'+t.id);
}
function confirmReclaim(t){
  if(!canReclaim(t))return;
  const origin=instance,key=rootKey,ref=signer;
  popup('收回已停止的任务？',`<h3>#${t.id}　${esc(t.title)}</h3>
    <p>仅在确认原执行进程已经停止、写入权限已收回后继续。若任务仍在其他窗口或终端执行，请取消。</p>
    <p>系统会检查项目和任务的执行锁。收回后保留已保存的断点，不会自动执行或调用模型。</p>`,
    '确认已停写并收回',()=>{
      if(instance!==origin||key!==rootKey||ref!==signer||!canReclaim(current)||current.owner[1]!==t.owner[1])
        throw Error('任务或项目已变化，请核对后重试。');
      return controlTask('reclaim',t);
    });
}
async function controlTask(action,t){
  const origin=instance;
  if(action!=='restore'&&(current?.id!==t.id||current.rev!==t.rev||current.jobId!==t.jobId||current.control!==t.control))
    throw Error('任务状态已变化，请核对后重试。');
  const data={id:t.id,rev:t.rev,rootKey,action};
  if(action==='reclaim')Object.assign(data,{confirmedStopped:true,ref:signer,owner:t.owner[1]});
  if(t.running)data.jobId=t.jobId;
  await api('control',data);
  if(origin!==instance)return;
  const restore=action==='restore';
  if(restore){$('search').value='';filter='all'}
  await sync(restore?t.id:undefined);
  if(action==='delete')toast('已移至「项目待办 → 回收站」');
  if(restore)toast('已移回任务列表，未启动执行');
  if(action==='reopen')toast('已恢复任务记录，未启动执行');
  if(action==='reclaim')toast('已收回任务，请核对当前进度。');
}
function confirmControl(action,t){
  const origin=instance,key=rootKey,remove=action==='delete';
  if(remove?!deletable(t):!canStop(t))return;
  const hint=remove?'将任务和会话记录移至回收站，可在项目待办中恢复。项目文件和 Codex 历史不会被删除。':
    '取消后保留对话和可用断点，可随时恢复任务或移至回收站。';
  popup(remove?'移至回收站？':'取消此任务？',`<h3>#${t.id}　${esc(t.title)}</h3><p>${hint}</p>`,
    remove?'移至回收站':'取消任务',()=>{
      if(origin!==instance||key!==rootKey)throw Error('当前项目已变化，请重新打开任务。');
      const sameJob=!remove&&t.running&&t.jobId&&current?.id===t.id&&current.running&&current.jobId===t.jobId&&canStop(current);
      return controlTask(action,sameJob?current:t);
    },true,'返回');
}
// 每个节点都对应真实事件，显式引用、交付绑定与相邻记录分别标注。
function sourcesOf(e){
  if(e.sources)return e.sources;
  if(e.delivery&&e.delivery!==e.seq)return [e.delivery];
  return e.parent?[e.parent]:[];
}
function relation(e){
  if(e.delivery&&e.delivery!==e.seq)return '核对交付';
  if(e.linked||e.sources||e.parent!==e.seq-1)return '明确引用';
  return '记录顺序';
}
let traceId,traceSeq,traceTab,traceLimit;
function trace(t){
  traceId=t.id;traceTab='graph';traceLimit=30;
  traceSeq=[...t.events].reverse().find(e=>e.sources?.length>1)?.seq||t.rev;
  popup('追溯交接',`<p>#${t.id} · ${esc(t.title)}</p>
    <div class="tabs traceTabs">${[['graph','关系图'],['history','时间线'],['evidence','复核证据']].map(([id,label])=>button('traceTab',label,'','','data-tab="'+id+'"')).join('')}</div>
    <div id="traceBody"></div>`);
  fillTrace(t);
}
function fillTrace(t){
  const root=$('traceBody');
  if(!modal.open||!root)return;
  if(!t||t.id!==traceId){modal.close();return}
  const events=t.events;
  const center=events[traceSeq-1]||events.at(-1);
  const show=e=>button('locate','定位 #'+e.seq,'link','reply','data-task-id="'+t.id+'" data-seq="'+e.seq+'"');
  const node=(e,side)=>button('focusNode',`${roleIcon(e.role)}<strong>${esc(e.role)}</strong>
    <small>#${e.seq} · ${labels[e.action]}</small><small class="clip">${esc(e.agent)} · ${esc(e.ref)}</small>
    ${side?'<small>'+relation(side==='from'?center:e)+'</small>':''}`,'traceNode'+(side?'':' focusNode'),'','data-seq="'+e.seq+'"');
  const active=document.activeElement?.dataset.seq;
  for(const b of modal.querySelectorAll('[data-do="traceTab"]')){
    const on=b.dataset.tab===traceTab;b.classList.toggle('current',on);b.setAttribute('aria-pressed',String(on));
  }
  if(traceTab==='graph'){
    const incoming=sourcesOf(center).map(n=>events[n-1]).filter(Boolean);
    const outgoing=events.filter(e=>sourcesOf(e).includes(center.seq));
    const lane=(rows,dir)=>rows.length?rows.slice(0,traceLimit).map(e=>node(e,dir)).join(''):'<small>暂无记录</small>';
    root.innerHTML=`<div class="between"><small>${sessions(t).length} 组交接 · ${events.length} 条记录</small>
      ${button('focusNode','最新 #'+t.rev,'link','','data-seq="'+t.rev+'"')}</div>
      <div class="graph"><div>${lane(incoming,'from')}</div><span aria-hidden="true">→</span>
        <div>${node(center,'')}</div><span aria-hidden="true">→</span><div>${lane(outgoing,'to')}</div></div>
      <div class="focusText"><div class="between"><strong>${esc(center.role)} · ${labels[center.action]}</strong>${show(center)}</div>
      ${inference(center.inference,'full')}
      <p class="body">${esc(center.note)}</p>${teamList(center.team)}</div>
      <p>点击节点追溯上下游。「记录顺序」只表示先后，不能证明会话间直接通信。</p>`;
    if(outgoing.length>traceLimit)root.innerHTML+=button('moreTrace','更多下游','link');
  }else{
    const proof=traceTab==='evidence';
    const rows=[...events].reverse().filter(e=>!proof||['submit','approve','audit','reject','finish','inspect','flag'].includes(e.action)||e.review_detail||['系统 · 验证','合川 · 集成'].includes(e.role));
    root.innerHTML=(proof?'<p>逐版保留复验结果。只有与当前交付编号和产物都一致的记录标为本版。</p>':'')+
      rows.slice(0,traceLimit).map(e=>`<div class="receipt">
        <div class="between"><strong>${esc(e.role)} · ${labels[e.action]}</strong>${show(e)}</div>
        <small>${time(e.at)}　${esc(e.agent)} · ${esc(e.ref)}</small>
        ${inference(e.inference,'summary')}
        ${e.artifact?'<p class="version">'+(t.delivery&&e.delivery===t.delivery&&e.artifact===t.artifact?'本版':'历史')+' · #'+e.delivery+' · '+esc(e.artifact)+'</p>':''}
        <p class="body">${esc(e.review_detail||e.note)}</p>${teamList(e.team)}</div>`).join('')+
      (rows.length>traceLimit?button('moreTrace','显示更多','link'):'')+(rows.length?'':'<p class="more">暂无复核证据</p>');
  }
  if(active)root.querySelector('[data-seq="'+active+'"]')?.focus({preventScroll:true});
}
function dependencyLinks(t){
  if(!t.parent)return '';
  const before=t.depends_on||[],after=tasks.filter(x=>x.depends_on?.includes(t.id));
  if(!before.length&&!after.length)return '';
  const source=id=>{
    const input=t.inputs?.find(x=>x.id===id),title=input?.title||tasks.find(x=>x.id===id)?.title;
    const version=input?`<small class="clip done" title="${esc(input.artifact)}">${esc(input.artifact)}</small>`:'<small>等待验收</small>';
    return button('locate',`<span class="clip">#${id}　${esc(title)}</span>${version}`,'dependencyLink','',
      `data-task-id="${id}" data-seq="${input?.delivery||0}"`);
  };
  return `<section class="dependencies">${before.length?`<div class="between"><h3>前置任务</h3>
      <small>已验收 ${t.inputs?.length||0} / ${before.length}</small></div>${before.map(source).join('')}`:''}
    ${after.length?`<div class="group"><small>后续任务</small>${after.map(x=>button('locate','#'+x.id,'link','',`data-task-id="${x.id}" aria-label="后续任务 #${x.id} ${esc(x.title)}" title="${esc(x.title)}"`)).join('')}</div>`:''}</section>`;
}
function nextHint(t,children){
  if(t.state==='ready'&&t.waiting_for?.length)return '前置任务全部验收后才能执行';
  if(t.state==='active'&&children.some(x=>x.state!=='done'))return '等待所有子任务验收后交付';
  if(t.budget_blocked)return '原任务剩余预算不足';
  if(t.resume_refreshable)return '可按当前内容继续，已用额度累计';
  if(resumeIssue(t)&&resumeIssue(t)!=='recheck')return '原断点暂不可用，已用额度保留';
  if(t.resumable)return '可从断点继续，已用额度累计';
  return {ready:'由当前会话接手，或复制交接给同伴',hold:'请独立监督核对范围与授权',active:'交付时附版本和验证结果',stopping:'先确认停写，再交接范围',
    review:'请未参与实现的会话复验',audit:'请独立监督核对本版证据',accept:'由原统筹会话验收'}[t.state]||'';
}
function timeline(t){
  const rows=orderNewest?t.events.slice(-visibleEvents).reverse():t.events.slice(0,visibleEvents);
  const groups=[];
  for(const e of rows){
    const last=groups.at(-1);
    if(last&&e.ref===last[0].ref&&routineDispatch(e)&&routineDispatch(last[0]))last.push(e);
    else groups.push([e]);
  }
  return groups.map(group=>record(orderNewest?group[0]:group.at(-1),group)).join('')+
    (rows.length<t.events.length?'<div class="more">'+button('moreEvents','显示更多 · 还有 '+(t.events.length-rows.length)+' 条','link')+'</div>':'');
}
function timelineState(){
  return [...document.querySelectorAll('.recordGroup[open] .record')].map(row=>
    [row.id,[...row.querySelectorAll('details')].map(x=>x.open)]);
}
function restoreTimeline(saved){
  for(const [id,opened] of saved){
    const row=$(id);
    if(!row)continue;
    row.closest('.recordGroup').open=true;
    row.querySelectorAll('details').forEach((x,i)=>x.open=!!opened[i]);
  }
}
function refreshTimeline(){
  const saved=timelineState();
  $('content').querySelector('.timeline').innerHTML=timeline(current);
  restoreTimeline(saved);
}
function unpinMissingChat(t){
  const selectedId=chatSelection.get(t.id);
  if(selectedId&&!t.conversations?.some(c=>c.id===selectedId))chatSelection.delete(t.id);
}
function draw(t){
  unpinMissingChat(t);
  const children=tasks.filter(x=>x.parent===t.id);
  const parent=tasks.find(x=>x.id===t.parent);
  const stopped=t.control==='terminated',open=t.state!=='done'&&!stopped;
  const participants=sessions(t).length;
  const step=(key,style,symbol='')=>button('step',key==='claim'?'手动领取':labels[key],style,symbol,'data-step="'+key+'"');
  const mine=actor=>actor?.[0]==='local'&&actor[1]===signer.toLowerCase();
  const history=t.events.filter(x=>mine([x.agent.toLowerCase(),x.ref.toLowerCase()])).map(x=>x.contributor?'claim':x.action);
  const author=history.includes('claim'),supervisor=history.includes('inspect')||history.includes('audit');
  const permitted=t.next.filter(k=>{
    if(k==='claim'&&t.waiting_for?.length)return false;
    if(!t.high&&runBusy(t)&&['ready','active','review'].includes(t.state))return false;
    if(supervisor&&['claim','approve','reject'].includes(k))return false;
    if(k==='submit'&&children.some(x=>x.state!=='done'))return false;
    if(['submit','release'].includes(k))return mine(t.owner);
    if(k==='finish')return mine(t.lead)&&!missingDelivery(t);
    if(['inspect','audit'].includes(k))return !mine(t.lead)&&!author&&!history.includes('approve')&&!history.includes('reject');
    if(k==='approve')return !author;
    if(k==='reject')return !author||mine(t.lead);
    return true;
  });
  const footer=$('actions');
  footer.hidden=false;
  const flag=open&&t.state!=='stopping'&&(!t.high||t.state==='active')?iconBtn('flag',t.high?'暂停执行并重新核验':'升级风险','flag'):'';
  let advanced='';
  if(canReclaim(t)){
    footer.innerHTML=`<div class="between"><span class="runScope">当前服务未接管此任务。若其他进程仍在执行，请等待结束。</span>
      <div class="group">${flag}${button('refresh','刷新状态','link','refresh')}${button('reclaim','收回任务')}</div></div>`;
  }else if(t.control||canRun(t)||canTransfer(t)||(!t.high&&runBusy(t)&&['ready','review','active'].includes(t.state))){
    if(!t.control)advanced=`<details class="advanced"><summary>高级操作</summary><div class="group">
      ${permitted.map(k=>step(k,'link')).join('')}
      ${canUseTerminal(t)?button('terminal','生成终端命令','link'):''}
      ${step('note','link')}${flag}
    </div></details>`;
    runBar(t);
  }else{
    // 已有交付只保留阅读入口。旧流程的署名验收和人工纠错仍可在高级操作中使用。
    const legacy=t.state==='accept'&&t.deliveryResult&&!t.high&&!t.parent&&!children.length;
    const visible=permitted.filter(k=>k!=='reject'&&!legacy);
    if(open)advanced=`<details class="advanced"><summary>高级操作</summary><div class="group">
      ${permitted.filter(k=>!visible.includes(k)).map(k=>step(k,'link')).join('')}
      ${step('note','link')}${flag}
    </div></details>`;
    footer.innerHTML=`<div class="between">
    ${t.deliveryResult?button('viewResult','查看结果','btn','note'):missingDelivery(t)?button('refresh','重新检查交付文件','link','refresh'):
      `<div class="mainHint">${open?'<strong>本机 · '+esc(signer)+'</strong>'+nextHint(t,children):'已验收 · 记录只读'}</div>`}
    <div class="group">
     ${!open&&!t.parent?button('archive','归档任务','btn','archive'):''}
     ${visible.reverse().map((k,i)=>step(k,i===visible.length-1?'primary':'btn')).join('')}
     ${open&&!permitted.length&&!legacy?button('handoff','复制交接','primary','copy'):''}
    </div></div>`;
  }
  const detail=$('content');
  const split=t.state==='active'&&!t.control&&!runBusy(t)&&(mine(t.lead)||mine(t.owner));
  const issue=!runBusy(t)&&!runErrors.has(t.id)&&t.rev===1&&(t.launch_issue||(launchNotice?.id===t.id&&launchNotice.state===t.state&&launchNotice.reason));
  const oldLoginIssue=/不(?:读取|沿用)桌面登录|未检测到可用的 Codex 登录|指定的 (?:Codex 登录|API Key) 不可用/.test(issue)&&!/DSH|DEEPSEEK/i.test(issue);
  const positions=chatPositions(t);
  rememberChart(t);
  const graphOpen=$('conversations')?.dataset?.taskId===String(t.id)&&$('conversations').classList.contains?.('showGraph');
  // 先保存位置。替换内容后，旧节点已脱离文档，读取滚动位置会得到零。
  const priorResult=detail.querySelector('.resultPreview');
  let preview;
  if(priorResult?.dataset?.taskId===String(t.id)&&priorResult.dataset.delivery===String(t.delivery)&&t.deliveryResult){
    const {scrollTop,scrollLeft}=priorResult.querySelector('.body');
    preview={open:priorResult.open,scrollTop,scrollLeft,
      tables:Array.from(priorResult.querySelectorAll('.reportTable'),table=>table.scrollLeft)};
  }
  // 跟随执行时，优先显示新交付。回看旧对话或手动翻阅证据时不抢位置。
  const arrival=t.deliveryResult&&!priorResult||t.question&&!detail.querySelector('.interrupted');
  const showResult=arrival&&!chatSelection.has(t.id)&&!detail.querySelector('.historyPanel[open],.originalPrompt[open]')&&
    [...positions.values()].every(saved=>saved.focus<0&&saved.scroll===null);
  if(showResult&&t.question)for(const saved of positions.values())saved.open=true;
  detail.innerHTML=`<div class="details">
   ${button('back','任务列表','link','back','id="mobileBack"')}
   <div class="taskHeading">
    <h1 class="title">${esc(t.title)}</h1>
    <div class="overline">${parent?button('parent','返回父任务','link','branch',`title="${esc(parent.title)}"`):''}
    <span class="tag" title="${esc(t.route_reason||levelHints[t.level])}">${levelBadge(t.level)}</span>${badge(t)}
    ${t.running?esc(authReceipt(t)):''}
    ${t.high?'<span class="tag blocked">高影响</span>':''}${t.returns?'<span class="tag warning">退回 '+t.returns+' 次</span>':''}</div>
    ${!stopped&&deletable(t)?iconBtn('delete','删除任务','trash'):''}
   </div>
   ${issue&&!oldLoginIssue?`<p class="warning body" role="status">${esc(issue)}</p>`:''}
   ${interrupted(t)}
   <div class="reviewWorkspace">
    ${deliveryPreview(t)}
    <section id="conversations" data-task-id="${t.id}" aria-label="执行会话"${graphOpen?' class="showGraph"':''}></section>
   </div>
   ${dependencyLinks(t)}
   <details class="originalPrompt"${!t.conversations?.length&&!t.running&&!t.deliveryResult&&!t.question?' open':''}><summary>需求与验收</summary>
   ${t.prompt?`<h3>原始需求</h3><p class="body">${esc(t.prompt)}</p>`:''}
   ${t.deliverable?`<h3>预期交付</h3><p class="body">${esc(t.deliverable)}</p>`:''}
   ${t.prompt||t.deliverable?'<h3>验收条件</h3>':''}
   <p class="body">${esc(t.check)}</p>
   ${t.route_reason?`<p class="small">自动分工 · ${esc(t.route_reason)}</p>`:''}
   ${deliveryInfo(t)}
   ${teamList(t.team,true)}
   ${stopped?'':progress(t)}
   </details>
   ${children.length||split?`<section class="subtasks"><div class="between"><h3>子任务 · ${children.length}</h3>${split?button('split','拆分任务','link','plus'):''}</div>
   ${children.reverse().map(x=>`<button data-task="${x.id}"><span>#${x.id}　${esc(x.title)}
     ${x.depends_on?.length?'<small>前置 '+x.depends_on.map(id=>'#'+id).join(' · ')+'</small>':''}</span>${badge(x)}</button>`).join('')}</section>`:''}
   <details class="historyPanel"><summary>交接记录　${t.events.length}</summary>
   <div class="between"><div class="group">
   <small>任务编号 #${t.id}</small>
   ${button('sessions','参与记录 · '+participants,'link','user')}
   ${button('showUsage','Token 用量','link','','id="showUsage" hidden')}
   ${button('trace','追溯交接','link','branch')}
   ${t.control?'':iconBtn('handoff','复制交接','copy')}${iconBtn('export','导出会话索引','download')}</div>
   ${button('order',orderNewest?'最新在前':'最早在前','link')}</div>
   <div class="timeline">${timeline(t)}</div></details>${advanced}</div>`;
  const next=preview&&detail.querySelector('.resultPreview');
  if(next)next.open=preview.open;
  renderConversations(t,[],positions);
  if(showResult)detail.scrollTop=0;
  if(next&&preview.open){
    const body=next.querySelector('.body');
    body.scrollTop=preview.scrollTop;
    body.scrollLeft=preview.scrollLeft;
    next.querySelectorAll('.reportTable').forEach((table,i)=>table.scrollLeft=preview.tables[i]||0);
  }
}
let orderNewest=true,stream=null,retry,connected=false,syncFailed=false;
const directoryHint='项目目录已变化。可先复制输入，恢复原目录后点「重新连接」，或重新选择项目。';
let directoryHold=null;
function holdDirectory(){
  requestSeq++;syncFailed=true;connected=false;
  clearTimeout(retry);stream?.abort();stream=null;
  connection('lost','目录已变化 · 重新连接');
  if(!directoryHold){
    directoryHold=new Map();
    try{globalThis.webkit?.messageHandlers?.projectUnavailable?.postMessage('moved')}catch{}
  }
  freezeDirectoryControls();
  if(!loaded)$('content').innerHTML='<div class="blank"><p>'+directoryHint+'</p>'+button('reconnect','重新连接')+'</div>';
  if(modal.open&&$('error'))$('error').textContent=directoryHint;
  toast(directoryHint);
}
function freezeDirectoryControls(){
  // 保留输入和选区。只冻结原本可用的控件，以免恢复时放开原本不允许的操作。
  for(const field of document.querySelectorAll('button:enabled,select:enabled,input:enabled,textarea:enabled')){
    if(field.readOnly||/^(?:copy|cancel$|refresh$|reconnect$)/.test(field.dataset.do))continue;
    const prop='readOnly' in field&&!['checkbox','radio'].includes(field.type)?'readOnly':'disabled';
    directoryHold.set(field,prop);
    field[prop]=true;
  }
}
function releaseDirectory(){
  if(!directoryHold)return;
  for(const [field,prop] of directoryHold)field[prop]=false;
  directoryHold=null;
  if($('error')?.textContent===directoryHint)$('error').textContent='';
  if($('message').textContent===directoryHint)$('message').hidden=true;
  try{globalThis.webkit?.messageHandlers?.projectUnavailable?.postMessage('available')}catch{}
}
const compact=()=>matchMedia('(max-width:720px)').matches;
function leaveTask(){
  current=selected=null;
  requestSeq++;
  clearRoleShelf();
  $('actions').hidden=true;
  updateSelection();
}
function updateSelection(){
  const fresh=loaded&&!tasks.length;
  $('main').classList.toggle('fresh',fresh);
  $('main').classList.toggle('selected',fresh||!!selected);
  $('new').hidden=fresh;
  if(fresh)return;
  index();
}
async function sync(focus,seq,source){
  if(directoryHold&&(!source||source!==stream))return;
  if(focus)selected=focus;
  if(current&&current.id!==selected){
    clearRoleShelf();
    current=null;$('actions').hidden=true;
    $('content').innerHTML='<div class="blank"><p>正在读取任务…</p></div>';
  }
  const req=++requestSeq;
  let readingState=true;
  try{
    const s=await api('state');
    if(req!==requestSeq||source&&source!==stream)return;
    readingState=false;
    const plain=s.plainDirectory===true;
    const sameList=loaded&&project===s.project&&instance===s.instance&&plainDirectory===plain&&tasks.length===s.tasks.length&&
      s.tasks.every((x,i)=>x.id===tasks[i].id&&x.rev===tasks[i].rev&&x.running===tasks[i].running&&x.control===tasks[i].control);
    // 其他独立任务更新时只刷新列表，保留正在阅读、选取或编辑的内容。
    // 父子任务仍须同步重算分工、依赖放行和可用操作。
    const relatedChanged=!sameList&&(plainDirectory!==plain||current?.parent||
      Object.keys(current?.children||{}).length||s.tasks.some(x=>x.parent===selected));
    const changed=loaded&&(project!==s.project||instance!==s.instance||rootKey!==(s.rootKey||''));
    if(directoryHold&&changed)return holdDirectory();
    releaseDirectory();
    const viewed=$('chatTranscript')?.dataset?.taskId||$('chatIndex')?.dataset?.taskId;
    if(changed||viewed&&!s.tasks.some(t=>String(t.id)===viewed)){
      if(modal.open)modal.close();
      modal.innerHTML='';
    }
    if(changed){
      current=selected=null;
      $('content').innerHTML='';$('actions').innerHTML='';
    }
    if(!loaded||changed){
      enterProject(s.instance);
      preferences={calls:''};
      try{
        const pref=JSON.parse(sessionStorage.getItem('preferences:'+s.instance));
        if(pref&&(pref.calls===''||/^(?:[1-9]|[12]\d|3[0-2])$/.test(pref.calls)))preferences={calls:pref.calls};
      }catch{}
    }
    project=s.project;tasks=s.tasks;loaded=true;
    entryPath=s.entry||'';storeDir=s.controlDir||'';rootKey=s.rootKey||'';
    if(plainDirectory!==plain){
      plainDirectory=plain;
      document.querySelectorAll('.promptHint').forEach(hint=>updatePromptHint(hint,hint.closest('form').elements.agent.value));
    }
    if(!sameList||!knownIssues)refreshInbox();
    const base=project.split(/[/\\]/).filter(Boolean).pop()||project;
    $('projectName').textContent=base;$('project').title=project;
    $('mobileProject').textContent=project;$('new').disabled=$('insights').disabled=false;
    if(!tasks.some(t=>t.id===selected))selected=null;
    if(!selected&&!compact()&&tasks.length)selected=tasks[0].id;
    if(!sameList||selected!==current?.id||focus)updateSelection();
    if(!selected){current=null;welcome();fillTrace(null);fillSessions(null);syncFailed=false;return}
    const t=await api('tasks/'+selected);
    if(req!==requestSeq)return;
    if(t.id!==selected)return;
    const different=current?.id!==t.id;
    const stopped=!different&&current.running&&!t.running&&t.interruption==='interrupted'&&
      current.interruption_seq!==t.interruption_seq;
    if(different){visibleEvents=30;clearRoleShelf()}
    // 分工记录可能先于新会话到达，查找对话和用量分组也要同步。
    const revisionChanged=different||current.rev!==t.rev;
    const chatsChanged=revisionChanged||current.conversationCount!==t.conversationCount||current.hasEarlier!==t.hasEarlier||JSON.stringify(current.conversations)!==JSON.stringify(t.conversations);
    if(revisionChanged||relatedChanged||!sameRun(current,t)||JSON.stringify(current.deliveryResult)!==JSON.stringify(t.deliveryResult)){
      const keep=different?[]:timelineState();
      const reading=!different&&$('content').querySelector('.originalPrompt[open]');
      const historyOpen=!different&&$('content').querySelector('.historyPanel[open]');
      // 跟踪中的记录若在当前页边缘，新进度到达也保持可见。
      if(historyOpen&&orderNewest&&keep.length)visibleEvents+=Math.max(0,t.events.length-current.events.length);
      const expanded=!different&&$('content').querySelector('.advanced[open]');
      current=t;draw(t);fillTrace(t);fillSessions(t);
      if(reading)$('content').querySelector('.originalPrompt').open=true;
      if(historyOpen)$('content').querySelector('.historyPanel').open=true;
      const advanced=$('content').querySelector('.advanced');
      if(expanded&&advanced)advanced.open=true;
      restoreTimeline(keep);
    }else if(chatsChanged){
      renderConversations(t,current.conversationCount===t.conversationCount?current.conversations:[]);
      current.conversations=t.conversations;
      current.conversationCount=t.conversationCount;
      current.hasEarlier=t.hasEarlier;
    }
    if(chatsChanged&&modal.open)$('chatIndex')?.refreshChats?.(t);
    if(different){
      $('content').scrollTop=0;
      if(compact())$('mobileBack')?.focus({preventScroll:true});
    }
    if(stopped){
      if(!modal.open&&!$('content').querySelector('.historyPanel[open]'))$('content').scrollTop=0;
      toast(t.resume_refreshable?'目录有变化，可以按当前内容继续。':resumeIssue(t)?'无法沿用旧断点，请查看任务提示。':'本次运行已中断，请查看原因。');
    }
    if(seq)jump(seq);
    syncFailed=false;
  }catch(e){
    if(req!==requestSeq||source&&source!==stream)return;
    if(e.status===401)return locked();
    if(directoryHold||readingState&&e.status===409)return holdDirectory();
    syncFailed=true;
    if(connected){connected=false;connection('lost','同步中断')}
    if(!loaded||(!current&&!$('content').querySelector('.quickTask')))$('content').innerHTML='<div class="blank"><p>读取失败，请确认本机后台仍在运行。</p>'+button('refresh','重新读取')+'</div>';
    toast(e.status?e.message:'暂时无法连接，请检查本机服务');
  }
}
function locked(){
  token=null;
  directoryHold=null;
  clearChatState();
  clearTimeout(retry);stream?.abort();stream=null;
  connected=false;loaded=false;tasks=[];current=null;selected=null;
  requestSeq++;entryPath='';storeDir='';project='';instance='';rootKey='';plainDirectory=false;
  tabAgent='';draft=pendingPrompt=launchNotice=null;pendingRuns.clear();runErrors.clear();
  authSeq++;authState=null;authChoice='auto';
  $('main').classList.remove('selected','fresh');$('search').disabled=true;
  $('new').hidden=false;$('projectName').textContent='实时控制台';$('project').title='项目与接入';$('mobileProject').textContent='';
  connection('lost','需要链接');$('new').disabled=$('insights').disabled=true;
  if(modal.open)modal.close();
  modal.innerHTML='';
  knownIssues=null;pendingItems=[];$('inbox').disabled=true;$('inboxCount').hidden=true;document.title='万籁有声 · Agent Ensemble';
  $('total').textContent='0';$('resultCount').textContent='';$('search').value='';
  $('content').innerHTML='<div class="blank"><h1>请从本机打开控制台</h1><p>使用 Mac 客户端重新连接，或在项目中运行以下命令，用返回的完整私有链接打开。</p><code class="helpCode">python3 agent-ensemble.pyz status</code></div>';
  $('taskList').innerHTML='<p class="none">请用 Mac 客户端重新连接，或在项目中运行 status 后打开完整私有链接。</p>';
  $('actions').hidden=true;$('tabs').innerHTML='';
}
// Mac 工具栏、窗口恢复与键盘刷新共用当前页面，保留输入和待确认的请求编号。
function refreshEnsemble(){
  if(!token)return false;
  if(connected)sync();else connect();
  return true;
}
async function connect(){
  clearTimeout(retry);stream?.abort();
  if(!token)return locked();
  // 以事件流首个快照触发读取，避免首次打开时发起两轮相同请求。
  const controller=new AbortController();
  stream=controller;connected=false;
  connection('','连接中');
  // 服务每 10 秒发一次心跳。只在等网络数据时计时，不能让半断开的连接一直显示在线。
  let timer;
  const watch=delay=>{timer=setTimeout(()=>controller.abort(),delay)};
  try{
    watch(15000);
    const resp=await fetch('/api/events',{signal:controller.signal,headers:headers(),cache:'no-store',credentials:'omit'});
    if(stream!==controller)return;
    if(resp.status===401)return locked();
    if(resp.status===409)return holdDirectory();
    if(!resp.ok||!resp.body)throw Error('实时连接中断');
    const reader=resp.body.getReader(), decoder=new TextDecoder();
    let pending='',first=true;
    while(!controller.signal.aborted){
      const part=await reader.read();
      if(stream!==controller)return;
      if(part.done)break;
      pending+=decoder.decode(part.value,{stream:true});
      const blocks=pending.split('\n\n');pending=blocks.pop();
      const update=blocks.some(x=>x.startsWith('data:'));
      if(!update&&!blocks.includes(': alive'))continue;
      clearTimeout(timer);
      // 最后一次变更可能恰逢请求失败，借下一次心跳重新取状态。
      if(first||!loaded||syncFailed||current?.running||update)await sync(undefined,undefined,controller);
      if(stream!==controller)return;
      first=false;
      connected=loaded&&!syncFailed;
      if(connected)connection('live','实时同步');
      else connection('lost','正在同步');
      watch(25000);
    }
  }catch{/* 超时、网络断开和服务退出统一重连。 */}
  finally{clearTimeout(timer)}
  if(stream!==controller)return;
  if(directoryHold)return holdDirectory();
  controller.abort();
  connected=false;connection('lost','重连中');
  await sync();
  if(stream===controller)retry=setTimeout(connect,2500);
}
function popup(title,fields,ok,submit,destructive=false,back='取消'){
  modal.innerHTML=`<form><div class="between"><h2 id="modalTitle">${title}</h2>${iconBtn('cancel','关闭','close')}</div>
    ${fields}<div id="error" role="alert"></div>${ok?`<div class="foot">${button('cancel',back)}<button class="primary${destructive?' destructive':''}" type="submit">${ok}</button></div>`:''}</form>`;
  const form=modal.querySelector('form');
  form.onsubmit=async ev=>{
    ev.preventDefault();
    if(!submit)return;
    const send=form.querySelector('[type=submit]');
    if(send.disabled)return;
    send.disabled=true;
    try{
      const data=new FormData(form);
      await submit(Object.fromEntries(data),data);
      if(modal.contains(form))modal.close();
    }
    catch(e){
      if(modal.contains(form)){
        $('error').textContent=e.status===409?'其他会话已更新任务。请先保留草稿，关闭后依据新进度重试。':e instanceof TypeError?'服务连接失败，请检查后重试。':e.message;
        if(e.status===409)sync();
      }
    }finally{send.disabled=false}
  };
  modal.scrollTop=0;
  if(!modal.open)modal.showModal();
  else (form.querySelector('[autofocus]')||form.querySelector('button'))?.focus();
}
function identity(){
  popup('本机署名',`<p>你在本页提交的操作记为 Local。使用你自己的固定署名，独立复核请交给实际参与的另一会话。</p>
    <label>署名<input required autofocus name="ref" maxlength="48" pattern="[A-Za-z0-9_.@~+\\-]+" value="${esc(signer)}"></label><p>支持英文字母、数字、连字符与下划线。</p>`,'保存',async a=>{
      signer=a.ref.trim();try{sessionStorage.setItem('signer',signer)}catch{}
      $('signer').textContent=signer;if(current)draw(current);
    });
}
function pythonCommand(){
  return (storeDir?'AGENT_ENSEMBLE_HOME='+shellQuote(storeDir)+' ':'')+'python3 ';
}
function commandBase(mode,path){
  const script=mode==='installed'&&entryPath?shellQuote(entryPath):mode==='source'?'-B agent_ensemble/cli.py':'agent-ensemble.pyz';
  return pythonCommand()+script+(path===undefined?'':' --project '+shellQuote(path));
}
function newProjectCommand({folderName,saveParent,initGit}){
  const parent=saveParent.replace(/\/$/,'');
  if(!parent.startsWith('/')||parent.split('/').slice(1).some(p=>!p||p==='.'||p==='..'||p.toLowerCase()==='.git'))
    throw Error('请填写已有父目录的绝对路径。');
  if(!folderName||folderName.trim()!==folderName||/^\.|\.$|[\\/:]/.test(folderName))
    throw Error('请填写单级名称，首尾不能有空格或点，不能包含路径分隔符或冒号。');
  if(new TextEncoder().encode(folderName).length>255)throw Error('目录名超过 255 字节，请缩短名称。');
  if(/[\p{C}\p{Z}]/u.test((parent+folderName).replaceAll(' ','')))throw Error('请移除路径或名称中的不可见字符。');
  return commandBase('installed',parent)+' new --open '+(initGit?'':'--directory-only ')+'-- '+shellQuote(folderName);
}
function newProjectDialog(){
  if(!loaded)return;
  const picker=globalThis.webkit?.messageHandlers?.newProject;
  if(picker){
    modal.close();
    picker.postMessage('choose');
    return;
  }
  popup('新建项目',`<p>Mac 客户端可直接按 ⌘N，或选「项目 → 新建项目…」。网页只在本地生成命令。</p>
    <label>项目名称<input name="folderName" required autofocus autocomplete="off" placeholder="新目录的名称"></label>
    <label>保存位置<input name="saveParent" required autocomplete="off" spellcheck="false" placeholder="已有父目录的绝对路径，例如 /Users/me/Projects"></label>
    <label class="checkbox"><input type="checkbox" name="initGit" checked>初始化 Git 仓库</label>
    <p id="initHint"></p>
    <label>终端命令<textarea class="helpCode" readonly id="newProjectPreview" rows="4" spellcheck="false" placeholder="填写名称和位置后生成"></textarea></label>
    <p>同名文件或目录不会被覆盖。核对后在${entryPath?'终端':'单文件包所在目录的终端'}运行命令，再打开输出中的私有链接。</p>`,'复制命令',async data=>{
      const cmd=newProjectCommand(data);
      if(cmd!==$('newProjectPreview').value)throw Error('命令已变化，请重新核对。');
      await copy(cmd);
    });
  const form=modal.querySelector('form'),send=form.querySelector('[type=submit]');
  form.oninput=()=>{
    const data=Object.fromEntries(new FormData(form));
    $('initHint').textContent=data.initGit?'创建一条空提交，便于在隔离副本中执行任务。':'仅建空目录。放入源码或说明后可只读分析，生成补丁需初始化 Git 并提交。';
    let cmd='';
    $('error').textContent='';
    if(data.folderName&&data.saveParent){
      try{cmd=newProjectCommand(data)}catch(e){$('error').textContent=e.message}
    }
    $('newProjectPreview').value=cmd;
    send.disabled=!cmd;
  };
  form.oninput();
}
function setup(){
  if(!loaded)return help();
  let base;
  try{base=commandBase('installed',project)}catch{}
  const snippet=(id,cmd)=>base?`<div class="codeRow"><code id="${id}" class="helpCode">${esc(cmd)}</code>${iconBtn('copyCode','复制命令','copy','data-code="'+id+'"')}</div>`:'<p>路径包含控制字符，请在终端手动核对。</p>';
  popup('项目与接入',`<div class="between"><span class="small">当前目录</span>${button('newProject','新建项目','link','plus')}</div>
    <div class="between"><p class="body" id="projectPath">${esc(project)}</p>${iconBtn('copyCode','复制项目路径','copy','data-code="projectPath"')}</div>
    <label>查看接入说明<select id="setupAgent">${agentOptions}</select></label>
    <p>这里只查看配置说明。在任务下方选择执行 Agent。</p>
    <div id="accessSteps"></div>
    <details><summary>本页偏好</summary>
      <div id="settings"><div class="row">
      <label class="grow">调用上限<input name="calls" type="number" min="1" max="32" placeholder="默认 9 次" value="${esc(preferences.calls)}"></label></div>
      <p>只在当前标签页的本次项目连接中保留。新任务沿用工作空间的 Agent，可在开始前切换。续作保留原调用上限。</p>
        <button type="submit" class="btn">保存偏好</button></div>
    </details>`,'',async a=>{
      const pref={calls:a.calls?String(Number(a.calls)):''};
      if(pref.calls&&(!Number.isInteger(+pref.calls)||+pref.calls<1||+pref.calls>32))throw Error('调用上限请填写 1 到 32 的整数。');
      preferences=pref;
      updateAuthViews();
      if(current&&(canRun(current)||canTransfer(current)))runBar(current);
      try{sessionStorage.setItem('preferences:'+instance,JSON.stringify(pref));toast('已保存本页偏好')}catch{toast('已应用，刷新后恢复默认')}
    });
  const picker=$('setupAgent');
  picker.value=tabAgent;
  picker.onchange=()=>{
    const choice=picker.value;
    if(!clients.includes(choice)){$('accessSteps').innerHTML='';return}
    const check=`<h3>打开已有项目</h3><p>在 Mac 客户端点「打开 Agent 项目」，或在终端运行下方命令。先按编号区分同名项目，再选工作目录。当前网页只连接已选目录。</p>
      ${snippet('projectsCmd',base?commandBase('installed')+' projects --agent '+choice+' --open':'')}
      <div class="between"><h3>本机环境</h3>${button('diagnose','检查所选 Agent','link','refresh')}</div>
      <p>检查后台环境和项目基线，不调用模型。${choice==='dsh'?'DSH 密钥请在启动后台时配置，勿填入任务。':''}</p><div id="diagnostics" class="previewList" role="status"></div>`;
    $('accessSteps').innerHTML=choice==='codex'?`<h3>Codex 认证方式</h3>
      <p>自动模式优先使用 Codex 的 ChatGPT 登录，其次使用已有 API Key。手动指定后，本项目窗口只用所选方式。每次执行前会重新检查。</p>
      ${tabAgent==='codex'?authControls()+`<p class="authNote" role="status">${esc(authHint())}</p>`:'<p>在任务中选择 Codex 后自动检测。</p>'}
      <h3>Codex 原生插件</h3><p>解压插件包，进入含 install.py 的目录。核对绑定项目后运行，在新会话中启用插件。</p>
      ${snippet('pluginCmd',base?pythonCommand()+'install.py install --project '+shellQuote(project):'')}${check}`:
      choice==='dsh'?`<h3>DSH</h3><p>生成本项目的 MCP 配置，再按客户端说明启用。生成配置不会修改设置。</p>
      ${snippet('dshCmd',base+' config dsh')}${check}`:
      choice==='external'?'<p>在任务「高级操作」→「生成终端命令」中选择自定义程序并填写可信程序绝对路径。仅支持只读，本页不保存路径。</p>':'';
  };
  if(tabAgent)picker.onchange();
}
async function diagnose(){
  const target=$('diagnostics'),refresh=modal.querySelector('[data-do="diagnose"]');
  if(!target||!refresh||refresh.disabled)return;
  refresh.disabled=true;
  target.innerHTML='<p class="more">正在检查本机环境…</p>';
  try{
    const choice=$('setupAgent').value;
    if(!['codex','dsh'].includes(choice))return;
    const data=await api('doctor/'+choice);
    if(!modal.open||!modal.contains(target))return;
    target.innerHTML=data.checks.map(c=>`<div class="checkLine ${c.ok?'done':'warning'}"><i class="dot"></i><div><strong>${esc(c.label)}</strong><small>${c.ok?'已检查':'需处理'}</small><p>${esc(c.message)}</p></div></div>`).join('');
  }catch(e){
    if(e.status===401)return locked();
    target.textContent='无法完成检查，请确认本机服务版本并重新检查。';
  }finally{refresh.disabled=false}
}
function infoPanel(title,content,tools=''){
  modal.innerHTML=`<div class="between"><h2 id="modalTitle" tabindex="-1" autofocus>${title}</h2>
    <div class="row">${tools}${iconBtn('cancel','关闭','close')}</div></div>${content}`;
  modal.scrollTop=0;
  if(!modal.open)modal.showModal();
  else $('modalTitle').focus();
}
function help(){
  if(!loaded)return infoPanel('使用指南','<p>请从 Mac 客户端打开项目，或使用本机服务提供的完整链接。</p>');
  infoPanel('使用指南',`<div class="guide">
    <ol>
      <li><strong>写下需求</strong><p>回车提交，Shift + 回车换行。</p></li>
      <li><strong>查看对话</strong><p>点角色可调整方向，双击返回架构。</p></li>
      <li><strong>查看结果</strong><p>复核通过后自动交付，补丁不自动合入。</p></li>
    </ol>
    <details><summary>常见问题</summary>
      <p><strong>只想保存？</strong> 在开头写「仅登记」，不调用模型。</p>
      <p><strong>怎样继续？</strong> 任务暂停或取消后，点「恢复任务」。若提示缺少信息，直接在任务底部回复。</p>
      <p><strong>为什么只能分析？</strong> 普通目录只分析筛选后的源码和说明。如需补丁，请用 Codex 打开干净且有提交记录的 Git 仓库根目录。</p>
      <p><strong>记录在哪？</strong> 对话和结果保存在项目的 <code>.agent-ensemble/</code> 目录下。</p>
      <p>需要自定义验收条件？${button('manual','高级登记','link')}</p>
    </details>
    <div class="between">${button('setup','项目与接入','link','plug')}${button('create','新建任务','primary','plus')}</div>
  </div>`);
}
function scopeLabel(kind){
  const parts=/^(read|write)-([0-3])(-strict)?$/.exec(kind);
  if(!parts)return esc(kind);
  return levels[parts[2]]+(parts[2]==='0'?'':parts[1]==='read'?' · 只读':' · 补丁')+(parts[3]?' · 严格验收':'');
}
const count=n=>Number.isSafeInteger(n)?n.toLocaleString('zh-CN'):'—';
function queueBody(q){
  if(!q||(!q.running&&!q.waiting))return '';
  const status=`本机运行 ${count(q.running)} / ${count(q.limit)}${q.waiting?'　等待 '+count(q.waiting):''}`;
  if(!q.waiting)return `<p class="queueStatus">${status}</p>`;
  const waits=q.by_priority||{};
  return `<details><summary>${status}</summary>
    <p>紧急 ${count(waits.urgent)}　普通 ${count(waits.normal)}　低 ${count(waits.low)}</p></details>`;
}
function failureLink(method){
  const id=method.last_failure?.task_id;
  if(!Number.isSafeInteger(id)||id<=0)return '';
  return tasks.some(t=>t.id===id)?button('existing','最近失败 #'+id,'link','','data-id="'+id+'"'):button('archiveList','查找归档 #'+id,'link');
}
function experimentBody(x){
  const states={collecting:'收集样本中',quality:'候选通过率更高，已采用',cheaper:'通过率相同，候选用量更低，已采用',
    retained:'保留原方法',unmetered:'计量不全，保留原方法',rollback:'连续失败，已回退',disabled:'连续失败，已停用'};
  const row=(name,g)=>g?.method?`<p>${name}　${esc(g.method)}<br>
    <small>首次通过 ${count(g.passed)} / ${count(g.tasks)} · ${!g.tasks?'暂无用量':g.tokens==null?'计量不全':count(g.tokens)+' Token'}
    ${g.ids?.length?' · '+g.ids.map(id=>'#'+count(id)).join(' '):''}</small></p>`:'';
  return `<section class="method"><h3 class="group">${esc(x.role)} · ${esc(x.agent)} <small>${scopeLabel(x.kind)}</small></h3>
    <p class="${['disabled','rollback'].includes(x.status)?'warning':'activeState'}">${esc(states[x.status]||'暂无结论')}</p>
    ${row('基准',x.baseline)}${row('候选',x.candidate)}
    <p>当前　${esc(x.active||'暂无可用方法')}${x.next_method&&x.active!==x.next_method?'<br>下次　'+esc(x.next_method):''}</p>
    <small>采用 ${count(x.promotions)} 次 · 回退 ${count(x.rollbacks)} 次${x.disabled?.length?' · 已停用 '+esc(x.disabled.join('、')):''}</small> ${failureLink(x)}
  </section>`;
}
function insightBody(data){
  const queue=queueBody(data.queue),experiments=data.experiments||[];
  if(!data.samples){
    const message=experiments.length?'暂无任务记录，已保留匿名策略统计。':'运行任务后，可查看首次通过率和用量。';
    return `<div class="insightEmpty">${icon('chart')}<p>${message}</p>
      ${!tasks.length&&loaded?button('create','新建任务','link','plus'):''}</div>${queue}`;
  }
  const {assessed,first_pass,first_pass_rate}=data.quality;
  const rate=assessed&&Number.isFinite(first_pass_rate)?first_pass_rate.toLocaleString('zh-CN',{style:'percent',maximumFractionDigits:1}):'—';
  const methods=(data.methods||[]).map(m=>`<section class="method">
      <h3 class="group">${esc(m.role)} <small>${scopeLabel(m.kind)}</small></h3>
      <p>${m.active?'已启用　'+esc(m.active):'暂无已启用的方法'}</p>
      ${m.candidate?`<p>候选　${esc(m.candidate)}（验证 ${count(m.trials)}/2）</p>`:''}
      <div class="group"><small>回退 ${count(m.rollbacks)} 次${m.disabled?.length?' · 停用 '+count(m.disabled.length)+' 项':''}</small>${failureLink(m)}</div>
    </section>`).join('');
  const usage=data.known_tokens==null?'用量未回报':data.unknown_tokens?count(data.unknown_tokens)+' 条记录未计入':'';
  return `<div class="metrics">
    <div><small>首次通过率</small><strong>${rate}</strong><small>${assessed?count(assessed)+' 项中 '+count(first_pass)+' 项首次通过':'暂无评分'}</small></div>
    <div><small>已记录 Token</small><strong>${count(data.known_tokens)}</strong><small>${usage}</small></div>
    </div>${queue}
    ${assessed?'<details><summary>同类任务对比</summary><div id="bench" role="status"></div></details>':''}
    ${experiments.length?`<details><summary>方法对照 · ${experiments.length} 组</summary>
      <p>每种方法各验证 3 项。新方法须全部通过，且通过率更高，或通过率相同并节省至少 10% Token。</p>
      ${experiments.map(experimentBody).join('')}</details>`:''}
    ${methods?`<details><summary>角色方法</summary>${methods}</details>`:''}`;
}
function benchmarkBody(data){
  if(!data.groups.length)return '<p>暂无可对比的已完成任务。</p>';
  const labels={insufficient:'等待更多样本',quality_drop:'首次通过率下降，先复查质量',unmetered:'用量不完整，暂不比较',lower_cost:'平均用量下降',no_saving:'平均用量未下降'};
  const row=(title,x)=>x?`<p>${title} ${count(x.tasks)} 项 · 首次通过 ${count(x.first_pass)}/${count(x.tasks)} · ${x.tokens_per_task==null?'计量不全':esc(x.tokens_per_task)+' Token/项'} · ${esc(x.seconds_per_task)} 秒/项</p>`:'';
  return `<p>对比前后两批已评分的任务，每批 ${count(data.window)} 项。并行用时按角色累计。</p>`+
    data.groups.map(g=>`<section class="method"><strong>${scopeLabel(g.kind)}</strong>
       ${row('最近',g.recent)}${row('此前',g.previous)}<p class="${g.status==='quality_drop'?'warning':'activeState'}">${esc(labels[g.status]||'暂无结论')}</p></section>`).join('');
}
async function insights(){
  infoPanel('协作成效','<div id="insightBody" aria-live="polite"><p>正在读取…</p></div>',iconBtn('insights','刷新协作成效','refresh'));
  const view=$('insightBody');
  try{
    const data=await api('insights');
    if(!modal.open||!modal.contains(view))return;
    view.innerHTML=insightBody(data);
    const panel=view.querySelector('#bench');
    if(!panel)return;
    const detail=panel.parentNode;
    detail.ontoggle=async()=>{
      if(!detail.open||panel.textContent)return;
      panel.textContent='正在比较…';
      try{panel.innerHTML=benchmarkBody(await api('benchmark'))}
      catch(e){
        if(!modal.open||!modal.contains(panel))return;
        if(e.status===401)return locked();
        panel.textContent='无法读取，请刷新后重试。';
      }
    };
  }catch(e){
    if(!modal.open||!modal.contains(view))return;
    if(e.status===401)return locked();
    view.textContent='暂时无法读取，请刷新后重试。';
  }
}
const sameRun=(a,b)=>['resumable','resume_planning','resume_mode','resume_tokens','resume_reserve','resume_rigorous','resume_verify','resume_issue','resume_refreshable','running','run_blocked','launch_issue','jobId','control','question','weather_city_needed','calls_used','calls_limit','interruption','budget_blocked']
  .every(k=>a[k]===b[k])&&JSON.stringify(a.run_modes)===JSON.stringify(b.run_modes);
const runBusy=t=>!!(t.running||pendingRuns.get(t.id)?.busy);
const singleTask=t=>!t.high&&!t.waiting_for?.length&&!Object.keys(t.children||{}).length&&!tasks.some(x=>x.parent===t.id);
function canRun(t){
  return (!t?.control||t.control==='paused'||t.control==='terminated'&&!t.parent)&&
    (t?.state==='ready'||t?.state==='review'&&(t.resumable===true||t.control==='paused'))&&singleTask(t)&&!runBusy(t);
}
function canTransfer(t){
  return t?.state==='active'&&!t.control&&t.next.includes('release')&&t.owner?.[0]==='local'&&t.owner[1]===signer.toLowerCase()&&
    !/^run-/i.test(signer)&&!!t.run_modes&&!t.run_blocked&&singleTask(t)&&!runBusy(t);
}
const customVerify=t=>t.resumable&&t.resume_mode==='write'&&!t.resume_verify;
const resumeLocked=t=>['identity','invalid','verify','repair'].includes(resumeIssue(t));
const needsRestore=t=>!t.resume_refreshable&&['baseline','legacy'].includes(resumeIssue(t));
const canUseTerminal=t=>!t.control&&!t.question&&!t.budget_blocked&&resumeIssue(t)!=='repair'&&canRun(t)&&(!t.run_blocked||customVerify(t));
const canReply=t=>!!t.question&&canRun(t)&&!t.budget_blocked&&!t.run_blocked&&!customVerify(t)&&!resumeLocked(t);
const canPause=t=>t?.running&&!!t.jobId&&!t.control;
const canStop=t=>t&&!t.parent&&(canPause(t)||t.control==='paused'&&!runBusy(t));
function allowsAgent(t,agent){
  if(!nativeAgent(agent)||t.run_blocked||customVerify(t)||resumeLocked(t))return false;
  if(t.run_modes)return ['read','patch'].includes(t.run_modes[agent]);
  return agent==='codex'||!(t.resumable&&(t.resume_mode==='write'||t.resume_tokens));
}
function clearRunError(){
  if(current&&runErrors.delete(current.id)&&(canRun(current)||canTransfer(current)))runBar(current);
}
const reuseButton=t=>t.prompt&&!t.parent&&!t.depends_on?.length&&singleTask(t)?
  button('reusePrompt','用原需求新建','primary','plus',`data-id="${t.id}" data-rev="${t.rev}"`):'';
function runBar(t){
  const footer=$('actions'),busy=runBusy(t),paused=t.control==='paused',stopped=t.control==='terminated';
  const count=Number.isInteger(t.calls_used)&&Number.isInteger(t.calls_limit)?
    `已用 ${t.calls_used} 次，剩余 ${Math.max(0,t.calls_limit-t.calls_used)} 次。`:'';
  const stop=stopped&&deletable(t)?button('delete','删除任务','btn danger','trash'):
    canStop(t)?button('terminate','取消任务','btn danger','stop'):'';
  const restore=needsRestore(t),locked=resumeLocked(t);
  const failedReview=t.resume_issue==='confirm_review'&&runErrors.get(t.id)?.rev===t.rev;
  const restart=!busy&&(t.budget_blocked||restore||locked||failedReview)?reuseButton(t):'';
  if(stopped&&!busy&&(!canRun(t)||locked||t.run_blocked||t.budget_blocked||customVerify(t))){
    const reason=resumeReasons[resumeIssue(t)]||t.run_blocked||'无法自动继续，可恢复原任务记录。';
    footer.innerHTML=`<div class="between"><span class="runScope">${esc(reason)}</span>
      <div class="group">${stop}${button('reopen','恢复记录','btn')}${restart}</div></div>`;
    return;
  }
  const status=t.control&&!paused&&!stopped?stageName(t):busy?(t.running?activity(t):t.resumable?'正在检查断点…':'正在发起…'):t.run_blocked||
    (customVerify(t)?'请在高级操作中核对原验证命令。':locked?'当前断点不可用。'+(restart?'新建会保留原任务并单独计量。':'请核对原任务和项目。'):'');
  if(status){
    const pause=canPause(t)?button('pause','暂停','btn','pause'):'';
    const refresh=(t.running&&!t.jobId||!busy&&locked)?button('refresh','刷新状态','link','refresh'):'';
    footer.innerHTML=`<div class="between"><span class="runScope" ${canPause(t)?'id="activity"':'role="status"'}>${esc(status)}</span><div class="group">${refresh}${pause}${restart}${stop}</div></div>`;
    return;
  }
  const transfer=canTransfer(t),agent=allowsAgent(t,tabAgent)?tabAgent:'';
  const mode=t.run_modes?.[agent]||(agent==='dsh'?'read':t.resume_mode==='write'?'patch':'');
  const scope=!agent?(!allowsAgent(t,'dsh')?'此任务需选择 Codex。':'请选择执行任务的 Agent。'):
    stopped&&t.state==='review'?(t.resume_issue==='confirm_review'?resumeReasons.confirm_review:'已保留上次交付，将从复核继续。'):
    t.weather_lookup?weatherHint:
    mode==='patch'?(plainDirectory?'生成补丁需有提交且干净的 Git 仓库。':'在隔离副本中生成补丁，不会自动合入。'):
    plainDirectory?'只读分析筛选后的源码和说明。':mode==='read'?'只读分析隔离副本。':'在隔离副本中分析或生成补丁。';
  const budget=((paused||stopped)&&!t.resumable?'没有可用断点，未完成的步骤会重新执行。':'')+(t.resumable?count||'沿用原预算。':preferences.calls?'最多调用 '+Number(preferences.calls)+' 次。':'');
  const label=restore?(t.question?'恢复原内容后发送':'恢复原内容后重试'):t.question?'发送并继续':t.resume_refreshable?'按当前内容继续':
    paused||stopped?'恢复任务':t.resume_planning?'继续规划':transfer?'交给 Agent':t.state==='review'?'继续复核':t.resumable?'继续执行':'开始执行';
  const failure=runErrors.get(t.id);
  const matching=failure?.rev===t.rev&&failure.agent===agent;
  const editLimit=matching&&failure.minimumCalls&&!t.resumable;
  const banner=matching?`<p class="runError danger" role="alert">${esc(failure.message)}</p>`+
    (editLimit?limitField(failure.calls,'onceCalls'):''):'';
  const options=['codex','dsh'].map(a=>`<option value="${a}"${a===agent?' selected':''}${allowsAgent(t,a)?'':' disabled'}>${a==='codex'?'Codex':'DSH · 只读'}</option>`).join('');
  const reply=canReply(t);
  const refocus=reply&&document.activeElement?.id==='chatAnswer'&&document.activeElement.dataset.taskId===String(t.id);
  const saved=answers.get(t.id);
  if(saved&&saved.question!==t.question)answers.delete(t.id);
  footer.innerHTML=`${banner}${reply?`<div class="answerBox">
    <label class="body" for="chatAnswer">${esc(t.question)}</label>
    <textarea id="chatAnswer" name="answer" rows="1" maxlength="600" data-task-id="${t.id}" enterkeyhint="send" aria-describedby="answerHint runScope"
      placeholder="${t.weather_city_needed?'输入城市，如杭州':'直接回复'} · 回车发送，Shift + 回车换行"></textarea>
    <small id="answerHint">${restore?'请先确认已恢复原项目内容。':''}${t.weather_city_needed?weatherHint:'回答将记入本任务。'}请勿输入密钥。</small></div>`:''}<div class="between">
    <span class="runScope" id="runScope" aria-live="polite">${scope}${editLimit?'':budget}${agent==='codex'?`<span class="authNote">${esc(authHint())}</span>`:'调用模型可能产生费用。'}</span>
    <div class="group">${stopped?stop:''}<select id="taskAgent" aria-label="执行 Agent" autocomplete="off">
      <option value="" disabled${agent?'':' selected'}>请选择 Agent</option>${options}</select>
      ${agent==='codex'?authControls():''}
      ${button(t.question?'answer':transfer?'transfer':restore?'retryRestored':'run',label,restore?'link':'primary',restore?'':'play',`data-id="${t.id}" data-rev="${t.rev}" aria-describedby="runScope" ${!agent||t.question?'disabled':''}`)}
      ${restart}${stopped?'':stop}
    </div></div>`;
  if(editLimit)$('onceCalls').oninput=e=>{failure.calls=e.target.value};
  if(reply)bindAnswer(t,agent,refocus);
  $('taskAgent').onchange=e=>{
    if(current!==t||!allowsAgent(t,e.target.value))return;
    runErrors.delete(t.id);
    rememberAgent(e.target.value);runBar(t);$('taskAgent').focus();
  };
}
function requestId(){
  return Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
}
function confirmTransfer(id,rev){
  const t=current,agent=tabAgent,session=instance;
  if(t?.id!==id||t.rev!==rev||!canTransfer(t)||!allowsAgent(t,agent))return;
  popup('交给 Agent',`<p>#${id} · ${esc(t.title)}</p>
    <p>请先停止手动操作。确认后会记录停写，再由 ${agent==='codex'?'Codex':'DSH'} 继续处理。若启动失败，可在原任务重试。</p>`,
    '已停止手动操作，交给 Agent',async()=>{
      if(session!==instance||agent!==tabAgent||current!==t||!canTransfer(t))throw Error('任务状态已更新，请重新核对。');
      modal.close();
      await startRun(id,rev,true);
    });
}
const weatherHint='仅用地名查询 Open-Meteo 公开预报，也可直接提供已有数据。';
function bindAnswer(t,agent,refocus){
  const input=$('chatAnswer'),send=$('actions').querySelector('[data-do="answer"]'),saved=answers.get(t.id);
  input.value=saved?.text||'';
  if(refocus){
    input.focus({preventScroll:true});
    if(saved)input.setSelectionRange(saved.start,saved.end);
  }
  send.disabled=!agent||!input.value.trim();
  input.oninput=()=>{
    if(current!==t||input!==$('chatAnswer'))return;
    answers.set(t.id,{text:input.value,question:t.question,start:input.selectionStart,end:input.selectionEnd});
    send.disabled=!agent||!input.value.trim();
  };
  submitOnEnter(input,()=>{
    if(!send.disabled&&current===t&&input===$('chatAnswer'))send.click();
  });
}
async function answerTask(id,rev){
  const t=current,input=$('chatAnswer');
  if(t?.id!==id||t.rev!==rev||selected!==id||!canReply(t)||!allowsAgent(t,tabAgent)||!input)return;
  const answer=input.value.trim();
  if(!answer)return;
  await startRun(id,rev,false,answer,needsRestore(t));
}
async function startRun(id,rev,transfer=false,answer='',restored=false,confirmReview=false){
  const t=current,session=instance,key=rootKey,agent=tabAgent;
  if(t?.id!==id||selected!==id||t.rev!==rev||needsRestore(t)!==restored)return toast('任务状态已更新，请核对后再试。');
  if(!!t.question!==!!answer||!(transfer?canTransfer(t):canRun(t))||!allowsAgent(t,agent))return;
  if(!loaded||!/^[0-9a-f]{24}$/.test(key))return toast('目录或连接已变化，请核对项目后重新打开。');
  if(t.control==='terminated'){
    if(resumeLocked(t)||t.run_blocked||t.budget_blocked||customVerify(t))return;
    if(t.resume_issue==='confirm_review'&&!confirmReview){
      return popup('在原目录继续复核？',`<p class="body">${esc(project)}</p>
        <p>目录标识有变化，请确认这是原项目。源码和报告一致后才继续复核。如需返工，将沿用原只读范围和剩余预算。</p>`,
        '确认并复核',()=>{
          if(instance!==session||rootKey!==key||current?.id!==id||current.rev!==rev||current.control!=='terminated'||
            current.resume_issue!=='confirm_review'||tabAgent!==agent)throw Error('项目或任务已变化，请重新打开。');
          return startRun(id,rev,false,'',false,true);
        });
    }
  }
  const previous=pendingRuns.get(id),attempt={busy:true},auth=authFor(agent),failure=runErrors.get(id);
  const editLimit=!t.resumable&&failure?.rev===rev&&failure.agent===agent&&failure.minimumCalls;
  const calls=editLimit?failure.calls:preferences.calls;
  if(editLimit&&(!Number.isInteger(+calls)||+calls<1||+calls>32))return toast('调用上限请填写 1 到 32 的整数。');
  runErrors.delete(id);
  pendingRuns.set(id,attempt);
  const valid=()=>session===instance&&key===rootKey&&pendingRuns.get(id)===attempt;
  let error='';
  try{
    draw(t);
    if(transfer){
      const released=await api('step',{id,rev,agent:'Local',ref:signer,action:'release',note:'已停止手动操作，交给 Agent 继续处理。'});
      if(!valid())return;
      if(released.id!==id||released.state!=='ready'||!Number.isSafeInteger(released.rev)||released.rev<=rev)
        throw Error('未确认停写后的任务状态，请核对最新记录。');
      rev=released.rev;
    }
    const data={id,rev,rootKey:key,agent,ref:signer,...auth};
    if(t.control==='terminated')data.reopen=true;
    if(confirmReview)data.confirmReview=true;
    if(answer)data.answer=answer;
    if(!t.resumable&&calls)data.calls=Number(calls);
    attempt.body=JSON.stringify(data);
    // 网络中断时，只对相同的任务、版本和执行配置复用请求编号。
    attempt.id=previous?.body===attempt.body?previous.id:requestId();
    const result=await api('run',{...data,requestId:attempt.id});
    if(!valid())return;
    if(result.id!==id||result.started!==true)throw Error(result.reason||'尚未确认是否启动，请查看最新记录。');
    if(answer)answers.delete(id);
    if(current?.id===id&&(current.rev<=rev||result.jobId&&current.jobId===result.jobId)){
      if(chatSelection.has(id))chatSelection.set(id,null);
      if(!current.running){
        current.running=true;
        current.jobId=result.jobId;
        if(current.control==='paused'||current.control==='terminated')delete current.control;
      }
      if(result.codexAuth)toast('已发起任务'+authReceipt(result));
    }
    if(launchNotice?.id===id)launchNotice=null;
  }catch(err){
    if(!valid())return;
    if(err.status===401)return locked();
    error=err instanceof TypeError?'尚未确认是否发起成功，请检查连接后重试。':err.message;
    if(!t.resumable)attempt.minimumCalls=err.minimumCalls||editLimit;
    if(err.status)attempt.id=null;
  }finally{
    if(valid()){
      attempt.busy=false;
      if(error)runErrors.set(id,{rev,agent,message:error,minimumCalls:attempt.minimumCalls,calls});
      if(!error||!attempt.id)pendingRuns.delete(id);
      if(current?.id===id&&selected===id)draw(current);
      await sync();
      if(error&&!answer&&instance===session&&rootKey===key&&selected===id)toast(error);
    }
  }
}
const dshBudgetHint='DSH 仅在用量回报完整时显示 Token。请留空 Token 阈值，改用调用上限。';
const inheritedBudgetHint='断点沿用原 Token 阈值。请改用支持计量的执行器和复核方。';
const usesDSH=opts=>opts.agent==='dsh'||opts.reviewer==='dsh';
function shellQuote(text){
  if(/[\u0000-\u001f\u007f-\u009f\u2028-\u202e\u2066-\u2069]/.test(text))throw Error('目录或命令含控制字符，无法安全复制。');
  return "'"+text.replaceAll("'","'\\''")+"'";
}
function runCommand(t,path,options){
  if(!canUseTerminal(t)||!Number.isSafeInteger(t.id))throw Error('任务状态已更新，请重新选择。');
  const agent=options.agent;
  if(!clients.includes(agent))throw Error('请先选择本次执行的 Agent。');
  if(options.reviewer&&!clients.includes(options.reviewer))throw Error('请重新选择复核 Agent。');
  if(options.fallback)throw Error('不再自动选择备选客户端，请手动指定 Agent。');
  const resume=t.state==='review'||t.resumable||!!options.resume;
  if(resume&&(!t.resumable||!['read','write'].includes(t.resume_mode)))throw Error('没有可用的恢复记录，请刷新任务。');
  if(resume&&t.resume_tokens!=null&&usesDSH(options))throw Error(inheritedBudgetHint);
  if((options.tokens||options.reserve)&&usesDSH(options))throw Error(dshBudgetHint);
  if(options.priority&&!['urgent','normal','low'].includes(options.priority))throw Error('请选择有效的队列优先级。');
  let cmd=commandBase(options.entry,path)+' run '+t.id+' --agent '+agent;
  if(rootKey){
    if(!/^[0-9a-f]{24}$/.test(rootKey)||path!==project)throw Error('项目目录已变化，请重新连接。');
    cmd+=' --root-key '+rootKey;
  }
  if(resume)cmd+=' --resume';
  else if(options.rigorous)cmd+=' --rigorous';
  if(options.priority&&options.priority!=='normal')cmd+=' --priority '+options.priority;
  if((resume?t.resume_mode:options.mode)==='write'){
    if(agent!=='codex'||!t.level)throw Error('此组合只支持只读分析。');
    const verify=options.verify?.trim();
    if(!verify||verify.startsWith('-'))throw Error(resume?'请重新填写原验证命令。':'请填写本机验证命令。');
    cmd+=' --write --verify '+shellQuote(verify);
  }
  if(['codex','dsh','external'].includes(options.reviewer))cmd+=' --reviewer '+options.reviewer;
  if(agent==='external'||options.reviewer==='external'){
    if(!options.executor?.startsWith('/'))throw Error('请填写可信程序的绝对路径。');
    cmd+=' --executor '+shellQuote(options.executor);
  }
  for(const [key,flag,max] of [['calls','max-calls',32],['tokens','max-tokens',Number.MAX_SAFE_INTEGER]]){
    const value=options[key];
    if(!value)continue;
    if(!/^\d+$/.test(value)||Number(value)<1||Number(value)>max)throw Error(key==='calls'?'调用上限应为 1 至 32 的整数。':'Token 阈值应为正整数。');
    cmd+=' --'+flag+' '+Number(value);
  }
  if(!resume&&options.rigorous&&options.calls){
    const minimum=options.mode==='write'||t.level===3?5:4;
    if(Number(options.calls)<minimum)throw Error('严格验收至少需要 '+minimum+' 次调用，请调整调用上限。');
  }
  if(options.reserve||resume&&t.resume_reserve){
    const limit=Math.min(Number(options.tokens||Infinity),resume?t.resume_tokens??Infinity:Infinity);
    if(!Number.isFinite(limit))throw Error('并行预留需要先设置 Token 阈值。');
    if(options.reserve&&(!/^\d+$/.test(options.reserve)||Number(options.reserve)<1))throw Error('每次预留应为正整数。');
    const reserve=Math.max(Number(options.reserve||0),resume?t.resume_reserve||0:0);
    if(reserve>limit)throw Error('每次预留不能超过 Token 阈值。');
    if(options.reserve)cmd+=' --reserve-tokens '+Number(options.reserve);
  }
  return cmd;
}
function runDialog(chosen=tabAgent){
  const t=current,path=project;
  if(!canUseTerminal(t))return;
  popup('生成终端命令',`<p>#${t.id} · ${esc(t.title)}</p>
    <p class="body">${esc(path)}</p>
    ${t.resumable?`<p>自动从断点继续，沿用原模式和验收要求，已用额度继续累计。${t.resume_tokens!=null?'原 Token 阈值为 '+esc(t.resume_tokens)+'，续作需全程使用支持计量的执行器。':''}${t.resume_verify?'已沿用内置差异检查。':t.resume_mode==='write'?'生成补丁需重新填写原验证命令。':''}</p>`:''}
    <div class="row">
      <label class="grow">执行 Agent<select name="agent" required autocomplete="off" aria-describedby="modelHint">${agentOptions}</select></label>
      <label class="grow">运行方式<select name="mode"><option value="read">只读分析</option>
      ${t.level?'<option value="write">生成候选补丁</option>':''}</select></label>
    </div>
    <p id="modelHint" class="autoRoute" role="status" hidden></p>
    <label id="verifyLabel" hidden>本机验证命令<input name="verify" autocomplete="off" maxlength="512" placeholder="例如 python3 -m unittest"></label>
    <p id="verifyHint" hidden>验证在断网的隔离副本中执行，补丁须经独立复核。失败日志末尾可能发给模型。只用可信命令，不含凭据、管道或重定向。</p>
    <label>运行入口<select name="entry">${entryPath?'<option value="installed">当前后台 · 任意目录</option>':''}<option value="bundle">单文件包所在目录</option><option value="source">万籁有声源码根目录</option></select></label>
    <label class="checkbox"><input name="rigorous" type="checkbox" aria-describedby="rigorHint">严格验收</label>
    <p id="rigorHint">动工前独立设计用例，交付前互测，最后独立复核。</p>
    <details><summary>优先级、复核与调用预算</summary>
      <div class="row"><label class="grow">队列优先级<select name="priority"><option value="normal">普通</option><option value="urgent">紧急</option><option value="low">低</option></select></label>
      <label class="grow">复核方式<select name="reviewer"><option value="">所选 Agent 另开独立会话</option><option value="codex">指定 Codex 复核</option><option value="dsh">指定 DSH 复核</option><option value="external">指定自定义程序复核</option></select></label></div>
      <p>仅在明确指定其他复核 Agent 时，才会向它提供项目内容。</p>
      <label>调用上限<input name="calls" inputmode="numeric" placeholder="默认 9 次"></label>
      <p>单次计划最多 12 步。调用上限包含规划、执行、重试、互测与复核。</p>
      <div class="row"><label class="grow">Token 阈值<input name="tokens" inputmode="numeric" placeholder="可选" aria-describedby="budgetHint"></label>
      <label class="grow">每次预留 Token<input name="reserve" inputmode="numeric" placeholder="可选" aria-describedby="budgetHint"></label></div>
      <p id="budgetHint"></p>
    </details>
    <div id="executorPanel" hidden><label>可信程序的绝对路径<input name="executor" autocomplete="off" placeholder="/绝对路径/可执行文件"></label>
      <p>仅使用已核实且支持 agent-ensemble/1 协议的本机程序。程序只读访问当前目录副本，禁止联网。本页不保存路径。</p></div>
    <label>终端命令<textarea class="helpCode" readonly id="runPreview" rows="4" spellcheck="false"></textarea></label>
    <p>在 macOS 或 Linux 终端中运行。请核对项目路径，确保它是 Git 仓库根目录，且没有未提交的改动。</p>
    <p>会话、隔离副本和交付结果仅存放在当前项目的 .agent-ensemble 目录内。隔离不可用时停止。</p>
    <p>终端命令使用独立的执行环境，不沿用本页的认证选择。请在终端配置所需的 API 密钥，勿在此粘贴。调用模型可能产生费用。</p>`,'复制命令',async data=>{
      if(current?.id!==t.id||current.rev!==t.rev||project!==path||!canUseTerminal(current)||!sameRun(current,t))throw Error('任务已更新，请关闭窗口并核对最新记录。');
      await copy(runCommand(t,path,data));
    });
  const form=modal.querySelector('form');
  const {agent,mode,verify,tokens,reserve,rigorous}=form.elements;
  agent.value=clients.includes(chosen)?chosen:'';
  const continuing=!!t.resumable;
  form.elements.calls.value=continuing?'':preferences.calls;
  form.elements.calls.placeholder=continuing?'沿用原上限':'默认 9 次';
  function preview(event){
    if(event?.target===agent){
      if(form.elements.reviewer)form.elements.reviewer.value='';
      verify.value='';
      if(form.elements.executor)form.elements.executor.value='';
    }
    rigorous.disabled=continuing;
    if(continuing&&t.resume_mode==='write'&&agent.value!=='codex')agent.value='';
    if(continuing)rigorous.checked=!!t.resume_rigorous;
    for(const choice of agent.options||[])choice.disabled=!!choice.value&&choice.value!=='codex'&&continuing&&t.resume_mode==='write';
    mode.disabled=continuing||agent.value!=='codex'||!t.level;
    if(mode.disabled)mode.value=continuing?t.resume_mode:'read';
    const write=mode.value==='write';
    $('verifyLabel').hidden=$('verifyHint').hidden=verify.disabled=!write;
    verify.required=write;
    verify.readOnly=!!(continuing&&write&&t.resume_verify);
    if(verify.readOnly)verify.value=t.resume_verify;
    const external=agent.value==='external'||form.elements.reviewer?.value==='external';
    $('executorPanel').hidden=!external;
    if(form.elements.executor)form.elements.executor.disabled=!external;
    if(form.elements.reviewer)form.elements.reviewer.disabled=!agent.value;
    const opts=Object.fromEntries(new FormData(form));
    const hint=!agent.value?'':agent.value==='external'?'自定义程序自行决定模型和推理强度。':
      '在所选 Agent 支持的范围内，按角色、任务复杂度、返工情况和预算自动调整模型与推理强度。';
    $('modelHint').hidden=!hint;
    if($('modelHint').textContent!==hint)$('modelHint').textContent=hint;
    const unmetered=usesDSH(opts),inherited=continuing&&t.resume_tokens!=null;
    const inheritedReserve=continuing&&t.resume_reserve;
    $('budgetHint').textContent=unmetered?(inherited?inheritedBudgetHint:dshBudgetHint):
      (inherited?'续作取较小阈值。':'')+(inheritedReserve?'每次预留取较大值。':'设置阈值后默认串行，填写每次预留可并行。')+
      '复核也占用预留额度，实际用量可能超出阈值。';
    reserve.disabled=unmetered&&!reserve.value;
    reserve.placeholder=inheritedReserve?'原值 '+t.resume_reserve:unmetered?'DSH 暂不支持':'可选';
    tokens.disabled=unmetered&&!tokens.value;
    tokens.placeholder=inherited?'原值 '+t.resume_tokens:unmetered?'DSH 暂不支持':'可选';
    if(unmetered&&(tokens.value||reserve.value||inherited))form.querySelector('details').open=true;
    const send=form.querySelector('[type=submit]');
    try{
      $('runPreview').value=runCommand(t,path,opts);
      send.disabled=false;$('error').textContent='';
    }catch(e){
      if(e.message.includes('调用上限'))form.querySelector('details').open=true;
      $('runPreview').value='';send.disabled=true;$('error').textContent=agent.value?e.message:'';
      $('runPreview').placeholder=continuing&&t.resume_mode==='write'?'补丁续作请手动选择 Codex':'选择 Agent 后生成命令';
    }
  }
  form.oninput=preview;preview();
}
function promptFields(){
  return `<div class="composer">
    <textarea name="prompt" aria-label="任务需求" rows="4" required autofocus
      placeholder="描述你想完成的事，例如排查重连后日志重复的原因，并给出复现步骤。"></textarea>
    <div class="group">
      <div class="group" data-run-options>
        <select aria-label="执行 Agent" name="agent" autocomplete="off">
          <option value="" disabled>选择 Agent</option><option value="codex">Codex</option><option value="dsh">DSH</option>
        </select>
        ${authControls()}
      </div>
      <button class="primary" type="submit" aria-keyshortcuts="Enter" data-hotkey="↵" title="回车提交，Shift + 回车换行" disabled>开始执行</button>
    </div>
  </div>
  <p class="promptHint" aria-live="polite"></p>
  <p class="promptError danger" role="alert"></p>`;
}
function limitField(value,id=''){
  return `<label class="onceLimit">本次调用上限<input name="runLimit" ${id?'id="'+id+'" ':''}type="number" min="1" max="32" required value="${esc(value)}">次</label>`;
}
function promptDialog(source){
  if(pendingPrompt?.busy)return toast('正在发起任务…');
  if(source&&draft?.prompt?.trim()&&draft.prompt!==source.prompt)
    return toast('新建任务中还有草稿，请先处理草稿，再使用原需求。');
  const limit=draft?.limit??(source?.budget_blocked?preferences.calls||'9':null);
  popup('新建任务',`<p class="clip" title="${esc(project)}">${esc(project)}</p>`+
    (source?`<p>仅复制 #${source.id} 的原始需求，原任务保持不变。开始执行后按新任务计算用量。</p>`:'')+
    (limit!==null?`${limitField(limit)}
      <p>建议把已知资料写进需求。追问和复核也占用次数，此处调整仅对新任务生效。</p>`:'')+promptFields());
  bindPrompt(modal.querySelector('form'),source?.prompt);
}
// 仅提前识别明确的登记指令，空 Agent 让后台保证不派发。其余请求仍由后台完整判定。
const savePromptOnly=value=>/^(?:(?:请|帮我|麻烦)\s*)*(?:仅|只|先)(?:需|要)?(?:登记|记录|记下|保存任务)|^save only\b/i.test(value.trim());
function updatePromptHint(hint,selected,value=hint.closest?.('form')?.elements.prompt?.value||''){
  if(savePromptOnly(value)){
    const text='仅保存需求和验收条件，不调用模型。请勿输入密钥。';
    if(hint.textContent!==text)hint.textContent=text;
    return;
  }
  const scope=plainDirectory?'普通目录仅在隔离副本中只读分析筛选后的源码和说明。生成补丁需有提交且干净的 Git 仓库。':
    selected==='dsh'?'DSH 只读分析隔离副本。':selected?'在隔离副本中分析或生成补丁，不会自动合入。':'';
  const budget=preferences.calls&&!hint.closest?.('form')?.elements.runLimit?'最多调用 '+Number(preferences.calls)+' 次。':'';
  const forecast=value.length<=4000&&/明[天日].*天气/.test(value.replace(/\s/g,''))&&!/离线|联网|数据|示例|代码/.test(value)?weatherHint:'';
  const text=(selected?'独立复核通过后直接交付。':'请选择执行任务的 Agent。')+forecast+scope+budget+(selected==='codex'?authHint():'调用模型可能产生费用。')+'请勿输入密钥。';
  if(hint.textContent!==text)hint.textContent=text;
}
function bindPrompt(form,initial){
  const {prompt,agent}=form.elements, key=rootKey, session=instance;
  let runLimit=form.elements.runLimit;
  const send=form.querySelector('[type=submit]'),error=form.querySelector('.promptError');
  const hint=form.querySelector('.promptHint');
  const options=form.querySelector('[data-run-options]');
  prompt.value=initial??draft?.prompt??'';
  agent.value=tabAgent;
  // 回执与任务列表可能先后到达。仅重建仍被这次提交锁住的首页，保留其他草稿。
  function unlockHome(){
    const home=$('content').querySelector('.quickTask');
    if(!home?.elements.prompt.readOnly)return;
    home.innerHTML=(draft?.limit!=null?limitField(draft.limit):'')+promptFields();
    bindPrompt(home);
  }
  function preview(){
    const selected=nativeAgent(agent.value),busy=!!pendingPrompt?.busy;
    // maxlength 会静默截断粘贴内容，可能丢掉末尾的执行限制。保留完整草稿并明确阻止提交。
    const value=prompt.value.trim(),save=savePromptOnly(value),excess=value.length-4000;
    options.hidden=save;
    agent.disabled=busy||save;
    prompt.readOnly=busy;
    if(runLimit){
      runLimit.disabled=busy||save;
      const label=runLimit.closest?.('label');
      if(label)label.hidden=save;
    }
    if(excess>0)error.textContent='需求最多 4000 个字符，已超出 '+excess+' 个。已保留全文，请精简后再提交。';
    send.disabled=busy||!value||excess>0||(!save&&!selected);
    send.textContent=busy?'正在提交…':save?'保存任务':'开始执行';
    updatePromptHint(hint,selected,prompt.value);
  }
  form.oninput=e=>{
    if(!loaded||key!==rootKey||session!==instance)return;
    if(e?.target===agent&&nativeAgent(agent.value)!==tabAgent){
      rememberAgent(agent.value);
      if(current&&(canRun(current)||canTransfer(current)))runBar(current);
    }
    error.textContent='';
    preview();
    draft={prompt:prompt.value,limit:runLimit?.value};
  };
  submitOnEnter(prompt,()=>{
    if(!send.disabled)form.requestSubmit();
    else if(!agent.disabled&&!agent.value&&!error.textContent)agent.focus();
  });
  form.onsubmit=async e=>{
    e.preventDefault();
    if(send.disabled||pendingPrompt?.busy||directoryHold)return;
    if(!loaded||key!==rootKey||session!==instance||!/^[0-9a-f]{24}$/.test(key)){
      error.textContent='目录或连接已变化，请核对项目后重新打开。';return;
    }
    const value=prompt.value.trim(),save=savePromptOnly(value),selected=save?'':nativeAgent(agent.value);
    if(!value||value.length>4000||(!save&&!selected)){preview();return}
    const data={prompt:value,agent:selected,rootKey:key,ref:signer,mode:'auto',...authFor(selected)};
    if(!save&&runLimit){
      const limit=Number(runLimit.value);
      if(!Number.isInteger(limit)||limit<1||limit>32){error.textContent='调用上限请填写 1 到 32 的整数。';return}
      data.calls=limit;
    }else if(!save&&preferences.calls)data.calls=Number(preferences.calls);
    // 沿用原需求直接提交时没有 input 事件，也要保留草稿，直到收到回执。
    draft={prompt:prompt.value,limit:runLimit?.value};
    // 网络中断时无法确认服务是否已收到请求。相同内容沿用原编号，避免重复执行。
    const body=JSON.stringify(data);
    if(pendingPrompt?.body!==body)pendingPrompt={body,id:requestId()};
    pendingPrompt.busy=true;
    preview();updateAuthViews();error.textContent='';
    let result;
    try{
      result=await api('prompt',{...data,requestId:pendingPrompt.id});
    }catch(err){
      if(session!==instance||key!==rootKey)return;
      if(err.status===401)return locked();
      pendingPrompt.busy=false;
      if(err.status===410)pendingPrompt=null;
      if(err.minimumCalls&&!runLimit){
        error.insertAdjacentHTML('beforebegin',limitField(data.calls??9));
        runLimit=form.elements.runLimit;
        draft={prompt:prompt.value,limit:runLimit.value};
        runLimit.focus();
      }
      preview();unlockHome();updateAuthViews();
      const msg=err.status?err.message:'尚未确认是否发起成功。请检查连接，保留原内容重试。';
      error.textContent=msg;
      if(!form.isConnected)toast(msg);
      return;
    }
    if(session!==instance||key!==rootKey)return;
    if(directoryHold){
      pendingPrompt.busy=false;
      preview();updateAuthViews();
      error.textContent='原项目已收到请求，请先核对任务列表。';
      return;
    }
    pendingPrompt=draft=null;
    unlockHome();
    updateAuthViews();
    if(data.agent&&data.agent!==tabAgent)rememberAgent(data.agent);
    if(modal.contains(form))modal.close();
    if(result.state==='trash'||result.state==='archive'){
      const trash=result.state==='trash',where=trash?'回收站':'已归档';
      launchNotice=null;
      if(!modal.open)popup('原任务已移至「'+where+'」',`<p>${esc(result.reason)}</p>
        <div class="foot">${button(trash?'trash':'archiveList','打开'+where,'primary',trash?'trash':'archive')}</div>`);
      else toast(result.reason);
      await sync();return;
    }
    launchNotice=result.reason?result:null;
    $('search').value='';filter='all';
    await sync(result.id);
    if(current?.id!==result.id||!current.launch_issue)
      toast(result.reason||(result.started?'已发起任务':'已登记任务')+authReceipt(result));
  };
  preview();
}
function similarTitles(title){
  const clean=s=>s.normalize('NFKC').toLowerCase().replace(/\s+/g,'');
  const q=clean(title);
  if(q.length<2)return [];
  const pairs=s=>new Set(Array.from(s.slice(1),(_,i)=>s.slice(i,i+2)));
  const words=pairs(q);
  return tasks.map(t=>{
    const text=clean(t.title),other=pairs(text);
    const common=[...words].filter(x=>other.has(x)).length;
    const score=text===q?1:2*common/(words.size+other.size);
    return {t,score};
  }).filter(x=>x.score>=.6).sort((a,b)=>b.score-a.score).slice(0,3).map(x=>x.t);
}
function dependencyPicker(parent){
  if(!parent)return '';
  const siblings=tasks.filter(x=>x.parent===parent.id);
  if(!siblings.length)return '';
  return `<fieldset class="prereqs"><legend>前置任务（可选）</legend>
    <small>最多 12 项。所选任务全部验收且有产物版本后才能开工。</small>
    <div>${siblings.map(x=>{
      const missing=['review','audit','accept','done'].includes(x.state)&&!x.artifact;
      return `<label class="checkbox"><input type="checkbox" name="depends_on" value="${x.id}" ${x.control||missing?'disabled':''}>
        <span class="grow">#${x.id}　${esc(x.title)}</span>${missing&&!x.control?'<small>缺少版本</small>':badge(x)}</label>`;
    }).join('')}</div></fieldset>`;
}
function create(parent){
  const principal={agent:'Local',ref:signer};
  popup(parent?'拆分任务':'高级登记',`<p>${parent?'父任务 #'+parent.id+' · '+esc(parent.title):'云舟 · 统筹　'+esc(signer)}</p>
    <label>任务名称<input autofocus name="title" required maxlength="56" placeholder="例如，修复重连后的重复日志"></label>
    <div id="similar" aria-live="polite" hidden></div>
    <label>验收条件<textarea name="check" rows="3" maxlength="700" required placeholder="例如，重放相同编号的记录时只显示一次"></textarea></label>
    ${dependencyPicker(parent)}
    <div class="autoRoute" aria-live="polite" id="autoRoute"></div>
    <p id="choiceHint">创建后可在详情中开始执行。此步不调用模型。</p>
    <label class="checkbox"><input type="checkbox" name="high" ${parent?.high?'checked disabled':''}>高影响 · 增加独立监督</label>
    <p>${parent?.high?'继承上游的高影响标记。':'涉及权限、生产数据或难以回退时勾选。'}开工和验收前都要核验。</p>`,
    '创建任务',async (a,fields)=>{
      if(a.depends_on){
        a.depends_on=fields.getAll('depends_on').map(Number);
        if(a.depends_on.length>12)throw Error('请最多选择 12 个前置任务。');
      }
      const result=await api('create',{...principal,title:a.title,check:a.check,high:!!a.high||!!parent?.high,
        ...(parent?{parent:parent.id}:{}),...(a.depends_on?{depends_on:a.depends_on}:{})});
      $('search').value='';filter='all';await sync(result.id);toast('已创建任务');
    });
  const form=modal.querySelector('form');
  const fields=form.elements;
  if(!parent&&draft?.prompt&&draft.prompt.length<=700)fields.check.value=draft.prompt;
  function previewRoute(){
    const title=fields.title.value?.trim()||'';
    const check=fields.check?.value||'';
    const high=!!parent?.high||!!fields.high?.checked;
    const selected=[...(form.querySelectorAll?.('[name="depends_on"]:checked')||[])];
    const waiting=selected.some(el=>tasks.find(x=>x.id===Number(el.value))?.state!=='done');
    const route=inferRoute(title,check,high,selected.length);
    $('autoRoute').innerHTML=title?`<strong>自动分工 · ${levels[route.level]}</strong><span>${esc(route.reason)}</span>`:
      '填写任务后，将根据目标、验收条件和依赖自动分工。';
    $('choiceHint').textContent=high?'高影响任务需独立监督，请按人工流程推进。':waiting?'前置任务验收后即可执行。':
      '创建后可在详情中开始执行。此步不调用模型。';
  }
  form.oninput=previewRoute;
  previewRoute();
  form.elements.title.oninput=e=>{
    const matches=similarTitles(e.target.value);
    $('similar').hidden=!matches.length;
    $('similar').innerHTML='<p>相似任务 · 可打开已有记录，或继续创建</p>'+matches.map(t=>
      button('existing',`<span class="clip">#${t.id}　${esc(t.title)}</span>${badge(t)}`,'link','','data-id="'+t.id+'"')).join('');
  };
}
function step(action,seq){
  const t=current;
  if(!t)return;
  const who={agent:'Local',ref:signer};
  if(action==='finish'&&t.state==='accept'&&t.deliveryResult&&!t.high&&!t.parent&&!Object.keys(t.children||{}).length){
    const patch=t.deliveryResult.kind==='patch',session=instance;
    popup('确认验收',`<h3>#${t.id}　${esc(t.title)}</h3><p class="body">${esc(t.check)}</p>
      <section class="resultPreview"><strong>交付 #${t.delivery} · ${patch?'候选补丁':'报告'}</strong>
        ${reportBody(t.deliveryResult.text,patch)}</section>
      ${t.deliveryResult.truncated?'<p class="warning">预览已截断，请先核对原文件全文。</p>':''}
      <p>确认后任务将标为已完成。${patch?'补丁不会自动合入项目。':''}</p>`,
      '已核对，完成验收',async()=>{
        if(instance!==session||current?.id!==t.id||current.rev!==t.rev||!current.deliveryResult||
           current.delivery!==t.delivery||current.artifact!==t.artifact)
          throw Error('交付已变化，请核对最新结果。');
        await api('step',{...who,id:t.id,rev:t.rev,action,delivery:t.delivery,artifact:t.artifact,
          note:`已确认交付 #${t.delivery} ${patch?'的候选补丁':'的报告'}符合验收条件。`});
        await sync(t.id);toast('已完成验收');
      });
    return;
  }
  const claim=action==='claim';
  if(claim&&runBusy(t))return;
  const special=claim&&t.level>0?`<label>独占范围<input autofocus name="scope" maxlength="140" value="task/${t.id}" required></label>`:'';
  const plan=claim?`接手任务「${t.title}」。将按以下条件核对结果：${t.check}`:'';
  const role=action==='note'?`<label>本条记录的职责<select name="role"><option value="">沿用会话职责</option>
    <option value="架构">经纬 · 架构</option><option value="集成">合川 · 集成</option>
    <option value="验收设计">明澈 · 验收设计</option><option value="互测">观澜 · 互测</option><option value="协商">闻溪 · 协商</option>
    <option value="分析">知微 · 分析</option><option value="测试">观澜 · 测试</option><option value="顾问">闻溪 · 顾问</option>
    </select></label>`:'';
  const caption=claim?'手动领取':action==='flag'&&t.high?'暂停执行并重新核验':labels[action];
  const bound=t.delivery&&t.artifact&&['approve','audit','finish'].includes(action);
  const artifact=action==='submit'?`<label>产物版本${t.requires_artifact?'':'（可选）'}<input name="artifact" maxlength="160" ${t.requires_artifact?'required':''} placeholder="提交号、补丁摘要或报告版本"></label>
    <p>登记后，复核和验收须核对这个版本。返工后需重新登记。</p>`:'';
  const confirm=bound?`<div class="delivery"><strong>交付 #${t.delivery}</strong><code class="grow">${esc(t.artifact)}</code></div>
    <label class="checkbox"><input type="checkbox" required>已核对实际产物与本次交付版本一致</label>`:'';
  popup(caption,`<p>#${t.id} · ${esc(t.title)} · 记录版本 ${t.rev}</p>
    ${seq?'<h3>回应 #'+seq+'</h3><p class="body">'+esc(t.events[seq-1].note)+'</p>':''}
    ${special}${role}${artifact}${confirm}<label>${action==='note'?'交接内容':'依据与下一步'}<textarea ${special?'':'autofocus'} rows="4" required maxlength="700" name="note" placeholder="${prompts[action]}">${esc(plan.length>700?plan.slice(0,699).replace(/[\uD800-\uDBFF]$/,'')+'…':plan)}</textarea></label>
    ${action==='note'&&!seq?'<label>本任务的上游记录编号（可选）<input name="sources" placeholder="例如 2, 3 · 最多 12 条"></label>':''}
    <p>${action==='note'?'仅保存到交接记录。'+(t.question?'请在任务底部直接回复问题。':'不会发送给正在运行的 Agent。') : prompts[action]}<br>本机署名 · ${esc(signer)}</p>`,caption,async data=>{
      if(data.sources!==undefined){
        const nums=data.sources.trim();
        if(!nums)delete data.sources;
        else{
          data.sources=nums.split(/[,，\s]+/).map(x=>Number(x.replace(/^#/,'')));
          if(data.sources.length>12||new Set(data.sources).size!==data.sources.length||
             data.sources.some(n=>!Number.isInteger(n)||n<1||n>t.rev))throw Error('请填写 1 至 12 个不同的已有记录编号。');
        }
      }
      if(data.artifact==='')delete data.artifact;
      if(data.role==='')delete data.role;
      if(bound)Object.assign(data,{delivery:t.delivery,artifact:t.artifact});
      if(claim&&(current?.id!==t.id||current.rev!==t.rev||runBusy(current)))throw Error('任务状态已更新，请重新核对。');
      await api('step',{...who,...data,action,id:t.id,rev:t.rev,...(seq?{reply_to:seq}:{})});
      await sync(t.id);toast('已保存 · '+labels[action]);
    });
}
async function copy(text){
  try{await navigator.clipboard.writeText(text);toast('已复制')}
  catch{popup('复制内容',`<textarea readonly rows="6">${esc(text)}</textarea>`);modal.querySelector('textarea').select()}
}
async function download(t){
  const entries=await api('export/'+t.id);
  const a=document.createElement('a');a.download='万籁有声-会话索引-'+t.id+'.json';
  a.href=URL.createObjectURL(new Blob([JSON.stringify(entries,null,2)],{type:'application/json'}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function jump(seq){
  if(!$('record-'+seq)&&current?.events.some(e=>e.seq===seq)){
    visibleEvents=Math.max(visibleEvents,orderNewest?current.events.length-seq+1:seq);
    refreshTimeline();
  }
  const target=$('record-'+seq);
  const history=target?.closest?.('.historyPanel');
  if(history)history.open=true;
  const group=target?.closest?.('.recordGroup');
  if(group)group.open=true;
  target?.scrollIntoView({block:'center'});target?.focus({preventScroll:true});
}
$('search').oninput=()=>{visibleTasks=40;index()};
document.addEventListener('keydown',e=>{
  if(!loaded||modal.open||e.isComposing||e.altKey||e.shiftKey)return;
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'&&tasks.length){
    e.preventDefault();if(compact())leaveTask();
    $('search').focus();$('search').select();return;
  }
  if(e.ctrlKey||e.metaKey)return;
  if(e.key==='Escape'&&current&&chatSelection.has(current.id)&&!e.target.closest('input,textarea,select,[contenteditable]')){
    e.preventDefault();showOverview();return;
  }
  const item=e.target.closest('#taskList .task');
  if(e.target===$('search')&&e.key==='ArrowDown'){
    e.preventDefault();$('taskList').querySelector('.task')?.focus();
  }else if(item&&['ArrowUp','ArrowDown'].includes(e.key)){
    e.preventDefault();
    if(e.key==='ArrowUp')(item.previousElementSibling||$('search')).focus();
    else (item.nextElementSibling?.closest('.task')||item.nextElementSibling?.querySelector('button'))?.focus();
  }
});
document.addEventListener('dblclick',e=>{
  if(modal.open||!current||!chatSelection.has(current.id))return;
  if(e.target.closest('.conversation>summary, [data-do="selectChat"]')||
    (e.target.closest('#conversations')&&!e.target.closest('button,input,select,textarea,a,.chatLog,.chatGoal,.steerBox,.chatLinks'))){
    e.preventDefault();
    showOverview();
  }
});
document.addEventListener('click',async e=>{
  // 打开对话会替换图节点，折叠标题也可能让页面移位，导致浏览器不再派发 dblclick。
  const first=lastRoleClick;
  lastRoleClick=null;
  if(first&&e.detail>0&&!modal.open&&first.task===current?.id&&chatSelection.get(first.task)===first.id&&
     e.timeStamp-first.at<=450&&Math.hypot(e.clientX-first.x,e.clientY-first.y)<=5){
    e.preventDefault();showOverview();return;
  }
  const b=e.target.closest('button');
  if(!b&&e.detail>0&&!modal.open&&current&&chatSelection.has(current.id)&&e.target.closest('.conversation>summary'))
    lastRoleClick={task:current.id,id:chatSelection.get(current.id),at:e.timeStamp,x:e.clientX,y:e.clientY};
  if(!b||b.disabled)return;
  const d=b.dataset;
  try{
    if(d.task)return sync(Number(d.task));
    if(d.ref)return copy(current.events[Number(d.ref)-1].ref);
    switch(d.do){
      case 'cancel':modal.close();break;
      case 'inbox':inbox();break;
      case 'moreInbox':inboxLimit+=30;fillInbox();break;
      case 'archiveList':await archives();break;
      case 'trash':await trash();break;
      case 'purgeOne':confirmPurge(Number(d.id));break;
      case 'purgeAll':confirmPurge();break;
      case 'recover':
        if(d.instance!==instance||trashView?.key!==rootKey){$('error').textContent='当前项目已变化，请重新打开回收站。';break}
        b.disabled=true;
        try{await controlTask('restore',{id:Number(d.id),rev:Number(d.rev)});if(modal.contains(b))modal.close()}
        catch(err){$('error').textContent=err.message;b.disabled=false}
        break;
      case 'pause':
        if(canPause(current)){
          b.disabled=true;
          try{await controlTask('pause',current)}finally{b.disabled=false}
        }
        break;
      case 'delete':case 'terminate':confirmControl(d.do,current);break;
      case 'reopen':
        if(current?.control==='terminated'&&!runBusy(current))await controlTask('reopen',current);
        break;
      case 'reclaim':confirmReclaim(current);break;
      case 'archive':confirmArchive(current);break;
      case 'restore':
        b.disabled=true;
        try{await archiveAction(Number(d.id),true)}catch(e){$('error').textContent=e.message;b.disabled=false}
        break;
      case 'trace':trace(current);break;
      case 'traceTab':traceTab=d.tab;traceLimit=30;fillTrace(current);break;
      case 'moreTrace':traceLimit+=30;fillTrace(current);break;
      case 'focusNode':traceSeq=Number(d.seq);traceLimit=30;fillTrace(current);break;
      case 'filter':filter=d.key;visibleTasks=40;index();break;
      case 'moreTasks':visibleTasks=Number(d.limit)+40;index();$('taskList').querySelectorAll('.task')[Number(d.limit)]?.focus();break;
      case 'moreEvents':{
        const first=visibleEvents;
        visibleEvents+=30;
        refreshTimeline();
        jump(orderNewest?current.events.length-first:first+1);break;
      }
      case 'clear':filter='all';$('search').value='';index();break;
      case 'create':promptDialog();break;
      case 'reusePrompt':
        if(current?.id===Number(d.id)&&current.rev===Number(d.rev)&&current.prompt&&!runBusy(current))promptDialog(current);
        break;
      case 'manual':create();break;
      case 'existing':modal.close();$('search').value='';filter='all';await sync(Number(d.id));break;
      case 'run':await startRun(Number(d.id),Number(d.rev));break;
      case 'retryRestored':await startRun(Number(d.id),Number(d.rev),false,'',true);break;
      case 'answer':await answerTask(Number(d.id),Number(d.rev));break;
      case 'transfer':confirmTransfer(Number(d.id),Number(d.rev));break;
      case 'terminal':runDialog();break;
      case 'copyArtifact':await copy(current.artifact);break;
      case 'copyArtifactPath':await copyArtifactPath(current);break;
      case 'copyResult':if(current?.deliveryResult?.text)await copy(current.deliveryResult.text);break;
      case 'split':create(current);break;
      case 'identity':identity();break;
      case 'help':help();break;
      case 'setup':setup();break;
      case 'newProject':newProjectDialog();break;
      case 'diagnose':await diagnose();break;
      case 'detectAuth':await detectAuth();clearRunError();break;
      case 'copyCode':{
        const part=$(d.code);
        try{await navigator.clipboard.writeText(part.textContent);$('error').textContent='';b.innerHTML=icon('check');b.setAttribute('aria-label','已复制')}
        catch{const range=document.createRange();range.selectNodeContents(part);const s=getSelection();s.removeAllRanges();s.addRange(range);$('error').textContent='已选中内容，请按 ⌘ C 或 Ctrl C 复制。'}
        break;
      }
      case 'insights':await insights();break;
      case 'refresh':if(directoryHold)connect();else await sync();break;
      case 'reconnect':connect();break;
      case 'step':step(d.step);break;
      case 'flag':step('flag');break;
      case 'reply':step('note',Number(d.seq));break;
      case 'jump':jump(Number(d.seq));break;
      case 'sessions':showSessions(current);break;
      case 'readChat':readChat(current,d.id);break;
      case 'chatIndex':chatIndex(current);break;
      case 'showUsage':chatIndex(current,{usage:true});break;
      case 'copyChat':if($('chatTranscript'))await copy($('chatTranscript').copyText());break;
      case 'copySession':{
        const chat=current?.conversations?.find(c=>c.id===d.id);
        if(chat?.ref)await copy(chat.ref);
        break;
      }
      case 'toggleGraph':{
        const panel=$('conversations');
        panel.classList.toggle('showGraph');
        reflectGraphState(panel);
        revealSelection(panel.querySelector('.roleTopology'));
        break;
      }
      case 'previousChat':case 'selectChat':
        if(d.id&&(!d.taskId||d.taskId===String(current?.id))){
          if(d.do==='selectChat'&&e.detail>0&&current)
            lastRoleClick={task:current.id,id:d.id,at:e.timeStamp,x:e.clientX,y:e.clientY};
          selectChat(d.id);
        }
        break;
      case 'showOverview':showOverview();break;
      case 'toggleAdjusted':{
        if(d.taskId!==String(current?.id)||chatSelection.has(current.id))break;
        showAdjusted=!showAdjusted;
        renderConversations(current);
        $('conversations').querySelector('[data-do="toggleAdjusted"]')?.focus?.({preventScroll:true});
        break;
      }
      case 'locateWork':locateWork();break;
      case 'followChat':selectChat(null);break;
      case 'locate':
        modal.close();$('search').value='';filter='all';await sync(Number(d.taskId),Number(d.seq));
        if(d.seq==='0'&&selected===Number(d.taskId))$('content').scrollTop=0;
        break;
      case 'viewResult':{
        const panel=$('content').querySelector('.resultPreview');
        if(panel){
          panel.open=true;
          panel.querySelector('summary').focus({preventScroll:true});
          panel.scrollIntoView({block:'nearest'});
        }
        break;
      }
      case 'parent':await sync(current.parent,current.upstream);break;
      case 'order':
        orderNewest=!orderNewest;
        b.textContent=orderNewest?'最新在前':'最早在前';
        refreshTimeline();break;
      case 'export':await download(current);break;
      case 'back':leaveTask();break;
      case 'handoff':{
        const bound=current.delivery?'复核、核验或验收通过前，核对本次实际产物，并回传对应的 delivery 与 artifact。':'';
        await copy(`请在绑定项目调用 agent_ensemble_list 查询任务 #${current.id}。核对验收条件和最新 rev，再按分工使用 agent_ensemble_step 交接。${bound}只记录真实会话与可见证据，标题不符或缺少权限请暂停。供核对的任务标题为 ${JSON.stringify(current.title)}。`);
        break;
      }
    }
  }catch(err){toast(err.message)}
});
matchMedia('(max-width:720px)').addEventListener('change',()=>{if(loaded)sync()});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!directoryHold)refreshEnsemble()});
// 只更新当前任务的时间提示，不增加服务请求，也不触发会话或任务重绘。
if(typeof setInterval==='function')setInterval(()=>{
  const hint=$('activity');
  if(hint&&!document.hidden&&current?.running)hint.textContent=connected?activity(current):'连接中断，正在重新同步…';
},10000);
connect();
