'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={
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
  reply:'M9 5l-6 6 6 6 M3 11h10c6 0 8 3 8 8',
  note:'M4 5q0-2 2-2h12q2 0 2 2v10q0 2-2 2H9l-5 4Z M8 8h8M8 12h5'
};
function icon(name){return `<svg class="ico" aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>`}
document.querySelectorAll('[data-icon]').forEach(x=>x.innerHTML=icon(x.dataset.icon));
const stages={hold:'待监督',ready:'待领取',active:'执行中',stopping:'待停写',review:'待复核',audit:'待核验',accept:'待验收',done:'已完成'};
const labels={create:'创建任务',claim:'领取任务',submit:'交付',release:'停写交接',approve:'复核通过',reject:'退回',inspect:'开工核验',audit:'终验核验',finish:'完成验收',flag:'升级风险',note:'补充记录'};
const prompts={claim:'写明准备处理的内容和第一步验证。',submit:'记录交付版本、验证结果和未决项。',release:'确认已经停止写入，再交接当前进度与未决项。',approve:'用原例独立复验，记录版本和证据。',reject:'写明失败用例、实际结果与期望。',inspect:'核实范围、授权、停止与恢复条件。',audit:'核实独立复验、回退演练及数据完整性。',finish:'记录集成验收的版本、证据和遗留风险。',flag:'将暂停本任务和未完成的子任务。请写明风险及停止条件。',note:'附上可见证据、结论或下一步。'};
const levels=['只读调研','局部修改','独立复核','跨模块协作'];
const levelHints=['查资料、找原因，不改文件','范围明确，改动后可自测','有回归风险，另开会话复验','按依赖分工，互测后再复核'];
const levelBadge=i=>`${levels[i]} <span class="tierCode">L${i}</span>`;
const levelPicker=selected=>`<fieldset class="tiers"><legend>协作方式</legend>${levels.map((name,i)=>
 `<label><input type="radio" name="level" value="${i}" ${i===selected?'checked':''}>${name}<small>L${i}</small><small>${levelHints[i]}</small></label>`).join('')}</fieldset>`;
const examples=[
  ['调研前端图表库的选型','对照包体大小、可访问性和维护频率，注明来源与版本。'],
  ['修正空日志提示','只在加载成功且没有记录时显示「暂无日志」，保留加载和错误提示。'],
  ['保留退出码 0','运行时显示「运行中」，结束后分别验证退出码 0 和 1。'],
  ['修复重连后的重复日志','日志流保留原编号，时间线按编号去重。内容相同、编号不同的日志都要保留。']
];
const checks=['review','audit','accept','hold','stopping'];
const modal=$('modal');
let tasks=[],current=null,selected=null,project='',filter='all',loaded=false,requestSeq=0,toastTimer;
let entryPath='',storeDir='',instance='',preferences={level:1,calls:''},visibleTasks=40,visibleEvents=30,exampleStep=0;
let token=new URLSearchParams(location.hash.slice(1)).get('token'),signer='local';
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
function badge(s){
  const color=s==='done'?'done':s==='active'?'activeState':['hold','stopping'].includes(s)?'blocked':checks.includes(s)?'warning':'';
  return `<span class="state ${color}"><i class="dot"></i>${stages[s]}</span>`;
}
const pretty=([agent,ref])=>esc(({__proto__:null,local:'本机',codex:'Codex',dsh:'DSH'})[agent]||agent)+' · '+esc(ref);
function headers(){return {Authorization:'Bearer '+token}}
async function api(name,data){
  const opts={headers:headers(),cache:'no-store',credentials:'omit'};
  if(data){opts.method='POST';opts.body=JSON.stringify(data);opts.headers['Content-Type']='application/json'}
  const resp=await fetch('/api/'+name,opts);
  const body=await resp.json();
  if(!resp.ok)throw Object.assign(new Error(body.error||'无法读取任务'),{status:resp.status});
  return body;
}
function index(){
  const focused=document.activeElement?.dataset||{};
  $('total').textContent=tasks.length;
  const pending=tasks.filter(t=>checks.includes(t.state)).length;
  const tabs=[['all','全部',()=>true],['live','未完成',t=>t.state!=='done'],['review','待检查'+(pending?' <span class="countCheck">'+pending+'</span>':''),t=>checks.includes(t.state)],['done','已完成',t=>t.state==='done']];
  const choices=tabs.map(([id,title])=>button('filter',title,filter===id?'current':'','','data-key="'+id+'" aria-pressed="'+(filter===id)+'"')).join('');
  if($('tabs').innerHTML!==choices)$('tabs').innerHTML=choices;
  const needle=$('search').value.trim().toLowerCase();
  const accept=tabs.find(x=>x[0]===filter)[2];
  const shown=tasks.filter(t=>accept(t)&&(!needle||('#'+t.id+' '+t.title+' '+(t.scope||'')+' '+levels[t.level]+' L'+t.level+' '+stages[t.state]+' '+t.role+' '+t.actor+(t.high?' 高影响':'')).toLowerCase().includes(needle)));
  const limit=visibleTasks;
  const list=$('taskList');
  list.innerHTML=shown.slice(0,limit).map(t=>`<button class="task ${t.id===selected?'active':''} ${t.parent?'child':''}" data-task="${t.id}" aria-current="${t.id===selected}">
    <span class="between"><span class="row small">#${t.id} · ${levelBadge(t.level)} ${t.high?'<span class="blocked">高影响</span>':''}</span>${time(t.updated,true)}</span>
    <strong>${esc(t.title)}</strong><span class="between">${badge(t.state)}<small class="clip" title="${esc(t.actor)}">${esc(t.role)}</small></span>
  </button>`).join('')||`<div class="none"><p>没有符合条件的任务</p>${button('clear','查看全部','link')}</div>`;
  if(shown.length>limit)list.insertAdjacentHTML('beforeend','<div class="more">'+button('moreTasks','显示更多 · 还有 '+(shown.length-limit)+' 项','link','','data-limit="'+limit+'"')+'</div>');
  $('resultCount').textContent='符合条件的任务共 '+shown.length+' 项';
  if(focused.task)list.querySelector('[data-task="'+focused.task+'"]')?.focus({preventScroll:true});
  if(focused.key)$('tabs').querySelector('[data-key="'+focused.key+'"]')?.focus({preventScroll:true});
}
const tour=[
  ['云舟 · 统筹','先约定什么算修好','重连时先收到 #41、#42，再收到 #42、#43。每个编号只显示一次。'],
  ['行简 · 开发','把样例和改动一起交给评审','按事件编号去重，重放两次均显示 #41、#42、#43。已交付版本 v2。'],
  ['明澈 · 评审','换一个例子，独立复验同一版','让 #42 和 #43 的内容相同。复验 v2，两个编号都保留下来，再交回云舟验收。']
];
function walk(i){
  exampleStep=i;
  document.querySelectorAll('[data-do="walk"]').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.index)===i)));
  $('walkthrough').innerHTML='<strong>'+tour[i][1]+'</strong>'+tour[i][2];
}
function welcome(){
  $('actions').hidden=true;
  if($('walkthrough'))return;
  $('content').innerHTML=`<div class="intro">
    <div class="small">${icon('folder')}<span class="clip">${esc($('projectName').textContent)}</span></div>
    <h1>开始第一项协作</h1><p>先写下目标和验收条件。创建任务不会启动模型。</p>
    <div class="group">${button('create','新建任务','primary','plus')}${button('setup','项目与接入','btn','plug')}</div>
    <section class="case"><div class="between"><span class="tag">交接示例 · 只读预览</span>${button('template','用作模板','link','copy')}</div>
    <h2>修复重连后的重复日志</h2>
    <div class="switches" role="group" aria-label="查看各角色的交接示例">${tour.map(([role],i)=>button('walk',roleIcon(role)+role,'','','data-index="'+i+'"')).join('')}</div>
    <p id="walkthrough" aria-live="polite"></p></section>
  </div>`;
  walk(exampleStep);
}
function progress(t){
  const route=[['ready','领取'],['active','执行']];
  if(t.high)route.unshift(['hold','开工核验']);
  if(t.high||t.level>=2||t.returns||t.independent)route.push(['review','复核']);
  if(t.high)route.push(['audit','终验核验']);
  route.push(['accept','验收']);
  const active=t.state==='done'?route.length:route.findIndex(x=>x[0]===(t.state==='stopping'?'active':t.state));
  return '<ol class="steps">'+route.map(([s,title],i)=>`<li class="${i===active?'now':i<active?'past':''}" ${i===active?'aria-current="step"':''}><b>${i<active?icon('check'):i+1}</b>${title}</li>`).join('')+'</ol>';
}
function deliveryInfo(t){
  if(!t.delivery||!t.artifact)return '';
  return `<div class="delivery">
    ${button('jump','交付 #'+t.delivery,'link','','data-seq="'+t.delivery+'"')}
    <code class="grow">${esc(t.artifact)}</code>${iconBtn('copyArtifact','复制产物版本','copy')}</div>`;
}
function roleIcon(role){
  const name=role.split(' · ')[0];
  if(/^[\u4e00-\u9fff]{2}$/.test(name)&&document.getElementById('mark-'+name)){
    return `<svg class="avatar" viewBox="0 0 36 36" aria-hidden="true"><use href="#mark-${name}"/></svg>`;
  }
  return `<span class="avatar fallback" aria-hidden="true">${esc(Array.from(role)[0])}</span>`;
}
function record(e){
  const ref=esc(e.ref);
  const latest=e.seq===current.rev&&current.state!=='done';
  return `<div class="record" tabindex="-1" id="record-${e.seq}">
    ${roleIcon(e.role)}
    <div class="grow">
      <div class="recordHead"><strong>${esc(e.role)}</strong><span class="muted">${labels[e.action]}</span>
      <span class="tag">${esc(e.agent)}</span>${latest?'<span class="latest">最新</span>':''}${time(e.at)}</div>
      <p class="body note">${esc(e.note)}</p>
      ${e.review_detail?'<details><summary>完整复核证据</summary><p class="body note">'+esc(e.review_detail)+'</p></details>':''}
      ${e.action==='submit'&&e.artifact?'<div class="ref">产物版本 <code>'+esc(e.artifact)+'</code></div>':''}
      <div class="group small" style="margin-top:6px"><span>#${e.seq}</span>
       ${(e.sources||[e.parent]).filter(n=>n&&n!==e.delivery).map(n=>button('jump','承接 #'+n,'link','','data-seq="'+n+'" title="'+esc(current.events[n-1]?.role)+'"')).join('')}
       ${e.delivery&&e.delivery!==e.seq?button('jump','交付 #'+e.delivery,'link','','data-seq="'+e.delivery+'"'):''}
       <button class="link" style="font-size:12px;max-width:100%" title="复制会话 ID · ${ref}" data-ref="${e.seq}"><span class="clip">${ref.length>24?ref.slice(0,10)+'…'+ref.slice(-6):ref}</span>${icon('copy')}</button>
       ${current.state!=='done'?iconBtn('reply','回应这条记录','reply','data-seq="'+e.seq+'"'):''}
      </div>
    </div></div>`;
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
function showSessions(t){
  popup('参与会话',`<p>#${t.id} · ${esc(t.title)}。名字标示分工，核对身份请看客户端和会话 ID。点记录可回到时间线。</p>
    ${sessions(t).map(events=>{
      const first=events[0];
      return `<section class="session"><div class="between"><strong class="row">${roleIcon(first.role)}${esc([...new Set(events.map(e=>e.role))].join(' / '))}</strong>
        <span class="tag">${esc(first.agent)}</span></div>
        <code>${esc(first.ref)}</code>
        ${events.map(e=>button('locate',`<b>#${e.seq}</b><span class="clip">${esc(e.note)}</span>`,'link','','data-task-id="'+t.id+'" data-seq="'+e.seq+'"')).join('')}</section>`;
    }).join('')}`);
}
function nextHint(t,children){
  if(t.state==='active'&&children.some(x=>x.state!=='done'))return '等待所有子任务验收后交付';
  if(t.resumable)return '可从断点继续，已用额度累计';
  return {ready:'领取后开始，或复制交接给同伴',hold:'请独立监督核对范围与授权',active:'交付时附版本和验证结果',stopping:'先确认停写，再交接范围',
    review:'请未参与实现的会话复验',audit:'请独立监督核对本版证据',accept:'由原统筹会话验收'}[t.state]||'';
}
function timeline(t){
  const rows=orderNewest?t.events.slice(-visibleEvents).reverse():t.events.slice(0,visibleEvents);
  return rows.map(record).join('')+(rows.length<t.events.length?'<div class="more">'+button('moreEvents','显示更多 · 还有 '+(t.events.length-rows.length)+' 条','link')+'</div>':'');
}
function draw(t){
  const children=tasks.filter(x=>x.parent===t.id);
  const parent=tasks.find(x=>x.id===t.parent);
  const open=t.state!=='done';
  const participants=sessions(t).length;
  const step=(key,style,symbol='')=>button('step',labels[key],style,symbol,'data-step="'+key+'"');
  const mine=actor=>actor?.[0]==='local'&&actor[1]===signer.toLowerCase();
  const history=t.events.filter(x=>mine([x.agent.toLowerCase(),x.ref.toLowerCase()])).map(x=>x.contributor?'claim':x.action);
  const author=history.includes('claim'),supervisor=history.includes('inspect')||history.includes('audit');
  const permitted=t.next.filter(k=>{
    if(supervisor&&['claim','approve','reject'].includes(k))return false;
    if(k==='submit'&&children.some(x=>x.state!=='done'))return false;
    if(['submit','release'].includes(k))return mine(t.owner);
    if(k==='finish')return mine(t.lead);
    if(['inspect','audit'].includes(k))return !mine(t.lead)&&!author&&!history.includes('approve')&&!history.includes('reject');
    if(k==='approve')return !author;
    if(k==='reject')return !author||mine(t.lead);
    return true;
  });
  const footer=$('actions');
  footer.hidden=false;
  footer.innerHTML=`<div class="between">
    <div class="mainHint">${open?'<strong>本机 · '+esc(signer)+'</strong>'+nextHint(t,children):'已验收 · 记录只读'}</div>
    <div class="group">
     ${open&&t.state!=='stopping'&&(!t.high||t.state==='active')?iconBtn('flag',t.high?'暂停执行并重新核验':'升级风险','flag'):''}
     ${open?step('note','btn','note'):''}
     ${!children.length&&canRun(t)?button('run',t.state==='review'?'继续复核':'自主执行','btn','play'):''}
     ${permitted.reverse().map((k,i)=>step(k,i===permitted.length-1&&k!=='reject'?'primary':k==='reject'?'btn danger':'btn')).join('')}
     ${open&&!permitted.length?button('handoff','复制交接','primary','copy'):''}
    </div></div>`;
  const detail=$('content');
  const split=t.state==='active'&&(mine(t.lead)||mine(t.owner));
  detail.innerHTML=`<div class="details">
   ${button('back','任务列表','link','back','id="mobileBack"')}
   <div class="between">
    <div class="overline">${parent?button('parent','上游 #'+parent.id,'link','branch'):''}#${t.id}
    <span class="tag" title="${levelHints[t.level]}">${levelBadge(t.level)}</span>${badge(t.state)}
    ${t.high?'<span class="tag blocked">高影响</span>':''}${t.returns?'<span class="tag warning">退回 '+t.returns+' 次</span>':''}</div>
    <div class="row">${iconBtn('handoff','复制交接','copy')+iconBtn('export','导出会话索引','download')}</div>
   </div>
   <h1 class="title">${esc(t.title)}</h1><p class="body">${esc(t.check)}</p>
   <div class="facts"><span class="row">${icon('user')}${esc(t.events[0].role)}　${pretty(t.lead)}</span>
    ${t.owner?'<span class="row">'+icon('user')+esc([...t.events].reverse().find(e=>e.action==='claim')?.role||'当前执行')+'　'+pretty(t.owner)+'</span>':''}
    ${t.scope?'<span class="row">'+icon('folder')+esc(t.scope)+'</span>':''}
    <span>记录版本 ${t.rev}</span></div>
   ${deliveryInfo(t)}
   ${progress(t)}
   ${children.length||split?`<section class="subtasks"><div class="between"><h3>子任务 · ${children.length}</h3>${split?button('split','拆分任务','link','plus'):''}</div>
   ${children.map(x=>`<button data-task="${x.id}"><span>#${x.id}　${esc(x.title)}</span>${badge(x.state)}</button>`).join('')}</section>`:''}
   <div class="between"><div class="group"><h2>交接记录</h2><span class="total">${t.events.length}</span>
   ${button('sessions',participants+' 个会话','link','user')}</div>
   ${button('order',orderNewest?'最新在前':'最早在前','link')}</div>
   <div class="timeline">${timeline(t)}</div></div>`;
}
let orderNewest=true,stream=null,retry,connected=false;
const compact=()=>matchMedia('(max-width:720px)').matches;
function updateSelection(){
  const fresh=loaded&&!tasks.length;
  $('main').classList.toggle('fresh',fresh);
  $('main').classList.toggle('selected',fresh||!!selected);
  $('new').hidden=fresh;
  if(fresh)return;
  index();
}
async function sync(focus,seq){
  if(focus)selected=focus;
  if(current&&current.id!==selected){
    current=null;$('actions').hidden=true;
    $('content').innerHTML='<div class="blank"><p>正在读取任务…</p></div>';
  }
  const req=++requestSeq;
  try{
    const s=await api('state');
    if(req!==requestSeq)return;
    const sameList=loaded&&project===s.project&&tasks.length===s.tasks.length&&
      s.tasks.every((x,i)=>x.id===tasks[i].id&&x.rev===tasks[i].rev);
    if(!loaded||project!==s.project||instance!==s.instance){
      preferences={level:1,calls:''};
      try{
        const pref=JSON.parse(sessionStorage.getItem('preferences:'+s.instance));
        if(pref&&Number.isInteger(pref.level)&&levels[pref.level]&&(pref.calls===''||/^(?:[1-9]|[12]\d|3[0-2])$/.test(pref.calls)))preferences=pref;
      }catch{}
    }
    project=s.project;tasks=s.tasks;loaded=true;instance=s.instance;
    entryPath=s.entry||'';storeDir=s.storeDir||'';
    const base=project.split(/[/\\]/).filter(Boolean).pop()||project;
    $('projectName').textContent=base;$('project').title=project;
    $('mobileProject').textContent=project;$('new').disabled=$('insights').disabled=false;
    if(!tasks.some(t=>t.id===selected))selected=null;
    if(!selected&&!compact()&&tasks.length)selected=tasks[0].id;
    if(!sameList||selected!==current?.id||focus)updateSelection();
    if(!selected){current=null;welcome();return}
    const t=await api('tasks/'+selected);
    if(req!==requestSeq)return;
    if(t.id!==selected)return;
    const different=current?.id!==t.id;
    if(different)visibleEvents=30;
    if(different||!sameList||current.rev!==t.rev||current.resumable!==t.resumable||current.resume_tokens!==t.resume_tokens||current.resume_mode!==t.resume_mode){
      const keep=[...document.querySelectorAll('details[open]')].filter(x=>x.closest('.record')).map(x=>x.closest('.record').id);
      current=t;draw(t);
      if(!different)for(const id of keep){const node=$(id)?.querySelector('details');if(node)node.open=true}
    }
    if(different){
      $('content').scrollTop=0;
      if(compact())$('mobileBack')?.focus({preventScroll:true});
    }
    if(seq)jump(seq);
  }catch(e){
    if(req!==requestSeq)return;
    if(e.status===401)return locked();
    if(!loaded||!current)$('content').innerHTML='<div class="blank"><p>读取失败，请确认本机后台仍在运行。</p>'+button('refresh','重新读取')+'</div>';
    toast(e.status?e.message:'暂时无法连接，请检查本机服务');
  }
}
function locked(){
  clearTimeout(retry);stream?.abort();
  connected=false;loaded=false;tasks=[];current=null;selected=null;
  requestSeq++;entryPath='';storeDir='';project='';instance='';
  $('main').classList.remove('selected','fresh');$('search').disabled=true;
  $('new').hidden=false;$('projectName').textContent='实时控制台';$('project').title='项目与接入';$('mobileProject').textContent='';
  connection('lost','需要链接');$('new').disabled=$('insights').disabled=true;
  if(modal.open)modal.close();
  $('total').textContent='0';$('resultCount').textContent='';$('search').value='';
  $('content').innerHTML='<div class="blank"><h1>请从本机打开控制台</h1><p>使用 Mac 客户端重新连接，或在项目中运行以下命令，用返回的完整私有链接打开。</p><code class="helpCode">python3 agent-ensemble.pyz status</code></div>';
  $('taskList').innerHTML='<p class="none">请用 Mac 客户端重新连接，或在项目中运行 status 后打开完整私有链接。</p>';
  $('actions').hidden=true;$('tabs').innerHTML='';
}
async function connect(){
  clearTimeout(retry);stream?.abort();
  if(!token)return locked();
  // 以事件流首个快照触发读取，避免首次打开时发起两轮相同请求。
  const controller=new AbortController();
  stream=controller;
  connection('','连接中');
  try{
    const resp=await fetch('/api/events',{signal:controller.signal,headers:headers(),cache:'no-store',credentials:'omit'});
    if(resp.status===401)return locked();
    if(!resp.ok||!resp.body)throw Error('实时连接中断');
    const reader=resp.body.getReader(), decoder=new TextDecoder();
    let pending='';
    connection('live','实时同步');connected=true;
    while(!controller.signal.aborted){
      const part=await reader.read();
      if(part.done)break;
      pending+=decoder.decode(part.value,{stream:true});
      const blocks=pending.split('\n\n');pending=blocks.pop();
      if(blocks.some(x=>x.startsWith('data:'))||(!loaded&&blocks.length))await sync();
    }
  }catch(e){if(controller.signal.aborted)return;await sync()}
  if(!controller.signal.aborted){
    connected=false;connection('lost','重连中');
    retry=setTimeout(connect,2500);
  }
}
function popup(title,fields,ok,submit){
  modal.innerHTML=`<form><div class="between"><h2 id="modalTitle">${title}</h2>${iconBtn('cancel','关闭','close')}</div>
    ${fields}<div id="error" role="alert"></div>${ok?`<div class="foot">${button('cancel','取消')}<button class="primary" type="submit">${ok}</button></div>`:''}</form>`;
  const form=modal.querySelector('form');
  form.onsubmit=async ev=>{
    ev.preventDefault();
    if(!submit)return;
    const send=form.querySelector('[type=submit]');
    if(send.disabled)return;
    send.disabled=true;
    try{await submit(Object.fromEntries(new FormData(form)));if(modal.contains(form))modal.close()}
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
  return pythonCommand()+script+' --project '+shellQuote(path);
}
function setup(){
  if(!loaded)return help();
  let base;
  try{base=commandBase('installed',project)}catch{}
  const snippet=(id,cmd)=>base?`<div class="codeRow"><code id="${id}" class="helpCode">${esc(cmd)}</code>${iconBtn('copyCode','复制命令','copy','data-code="'+id+'"')}</div>`:'<p>路径包含控制字符，请在终端手动核对。</p>';
  popup('项目与接入',`<div class="between"><p class="body" id="projectPath">${esc(project)}</p>${iconBtn('copyCode','复制项目路径','copy','data-code="projectPath"')}</div>
    <div class="between"><h3>自主执行检查</h3>${button('diagnose','重新检查','link','refresh')}</div>
    <div id="diagnostics" class="previewList" role="status"></div>
    <p>根据后台启动环境检查。手动协作不受影响，检查不会登录或调用模型。</p>
    <details><summary>接入 Codex 或 DSH</summary>
      <h3>Codex 原生插件</h3><p>解压插件包，进入含 install.py 的目录。核对绑定项目后运行，在新会话中启用插件。</p>
      ${snippet('pluginCmd',base?pythonCommand()+'install.py install --project '+shellQuote(project):'')}
      <h3>DSH</h3><p>生成本项目的 MCP 配置，再按客户端说明启用。生成配置不会修改设置。</p>
      ${snippet('dshCmd',base+' config dsh')}
      <h3>终端检查</h3><p>终端和桌面端的环境变量可能不同。可在运行模型前再检查一次。</p>
      ${snippet('doctorCmd',base+' doctor')}
    </details>
    <details><summary>本页偏好</summary>
      <div id="settings"><div class="row"><label class="grow">默认协作方式<select name="level">${levels.map((name,i)=>`<option value="${i}" ${i===preferences.level?'selected':''}>${name}</option>`).join('')}</select></label>
      <label class="grow">调用上限<input name="calls" type="number" min="1" max="32" placeholder="默认 9 次" value="${esc(preferences.calls)}"></label></div>
      <p>仅在当前标签页的本次项目连接中保留。新任务和执行命令会预填，续作沿用原上限。授权选项每次单独确认。</p>
        <button type="submit" class="btn">保存偏好</button></div>
    </details>`,'',async a=>{
      const pref={level:Number(a.level),calls:a.calls?String(Number(a.calls)):''};
      if(!Number.isInteger(pref.level)||!levels[pref.level]||pref.calls&&(!Number.isInteger(+pref.calls)||+pref.calls<1||+pref.calls>32))throw Error('调用上限请填写 1 到 32 的整数。');
      preferences=pref;
      try{sessionStorage.setItem('preferences:'+instance,JSON.stringify(pref));toast('已保存本页偏好')}catch{toast('已应用，刷新后恢复默认')}
    });
  diagnose();
}
async function diagnose(){
  const target=$('diagnostics'),refresh=modal.querySelector('[data-do="diagnose"]');
  if(!target||!refresh||refresh.disabled)return;
  refresh.disabled=true;
  target.innerHTML='<p class="more">正在检查本机环境…</p>';
  try{
    const data=await api('doctor');
    if(!modal.open||!modal.contains(target))return;
    target.innerHTML=data.checks.map(c=>`<div class="checkLine ${c.ok?'done':'warning'}"><i class="dot"></i><div><strong>${esc(c.label)}</strong><small>${c.ok?'已检查':'需处理'}</small><p>${esc(c.message)}</p></div></div>`).join('');
  }catch(e){
    if(e.status===401)return locked();
    target.textContent='无法完成检查，请确认本机服务版本并重新检查。';
  }finally{refresh.disabled=false}
}
function help(){
  popup('使用指南',`${loaded?'<p>点项目名称或「项目与接入」检查环境、复制配置命令或调整本页偏好。</p>'+button('setup','项目与接入','link','plug'):'<p>打开本机服务返回的完整私有链接。</p>'}
    <h3>快速定位</h3><p>按 ⌘ K 或 Ctrl K 搜索任务。用上下方向键选择，按回车打开。点「待检查」集中查看需要监督、复核或验收的任务。</p>
    <h3>自主执行</h3><p>在待领取的普通主任务里点「自主执行」，核对命令后在本机终端运行。中断后如有可用进度，可从原步骤继续。高影响任务按人工监督流程推进。</p>
    <h3>如何选择协作方式</h3>${levels.map((name,i)=>`<p><strong>${name} · L${i}</strong>　${levelHints[i]}。</p>`).join('')}
    <h3>交接与复核</h3><p>点任务右上角「复制交接」，把指令发给负责的会话。通过 MCP 提交的进度会实时显示。高影响或累计退回两次会触发独立监督。</p>
    <h3>本机连接</h3><p>控制台链接含临时凭据，请勿转发。这里显示的是本项目登记的证据和会话 ID。新建任务不会自动启动模型。关闭页面后后台继续运行。</p>`);
}
function insightBody(data){
  if(!data.samples)return '<p>本项目还没有自主执行记录。首次运行后，这里将显示验证结果、Token 用量和各分工采用的方法。</p>';
  const {assessed,first_pass,first_pass_rate}=data.quality;
  const count=n=>Number.isSafeInteger(n)?n.toLocaleString('zh-CN'):'—';
  const rate=assessed&&Number.isFinite(first_pass_rate)?first_pass_rate.toLocaleString('zh-CN',{style:'percent',maximumFractionDigits:1}):'—';
  const methods=data.methods.map(m=>{
    const kind=/^(read|write)-([0-3])$/.exec(m.kind);
    const scope=kind?levels[kind[2]]+(kind[2]==='0'?'':kind[1]==='read'?' · 只读':' · 补丁'):m.kind;
    const id=m.last_failure?.task_id;
    const failure=Number.isSafeInteger(id)&&id>0?button('existing','最近失败 #'+id,'link','','data-id="'+id+'"'):'';
    return `<section class="method">
      <h3 class="group">${esc(m.role)} <small>${esc(scope)}</small></h3>
      <p>${m.active?'已启用　'+esc(m.active):'暂无已启用的方法'}</p>
      ${m.candidate?`<p>候选　${esc(m.candidate)}（验证 ${count(m.trials)}/2）</p>`:''}
      <div class="group"><small>回退 ${count(m.rollbacks)} 次${m.disabled?.length?' · 停用 '+count(m.disabled.length)+' 项':''}</small>${failure}</div>
    </section>`;
  }).join('');
  return `<div class="metrics">
    <div><small>首次通过率</small><strong>${rate}</strong><small>${assessed?count(first_pass)+' / '+count(assessed)+' 项已评分任务':'暂无已评分任务'}</small></div>
    <div><small>已记录 Token</small><strong>${count(data.known_tokens)}</strong><small>${count(data.unknown_tokens)} 条样本未计量</small></div>
    </div>
    <p>每项任务按分工记录样本。所有已评分的分工均首次通过，任务才计为首次通过。外部故障和未验证的样本不计分。</p>
    ${methods||'<p>暂无方法记录。独立验证后将按分工显示试用和回退情况。</p>'}`;
}
async function insights(){
  popup('协作成效','<div id="insightBody" aria-live="polite"><p>正在读取本项目的记录…</p></div>');
  const view=$('insightBody');
  try{
    const data=await api('insights');
    if(modal.open&&modal.contains(view))view.innerHTML=insightBody(data);
  }catch(e){
    if(e.status===401)return locked();
    view.textContent='暂时无法读取协作成效，请确认本机服务已更新并重新打开。';
  }
}
function canRun(t){
  return (t?.state==='ready'||(t?.state==='review'&&t.resumable===true))&&!t.parent&&!t.high;
}
const dshBudgetHint='DSH 暂无完整的 Token 用量记录。请留空 Token 阈值，改用调用上限。';
const inheritedBudgetHint='断点沿用原 Token 阈值。请使用 Codex 执行和复核，并取消跨客户端选择。';
const usesDSH=opts=>opts.agent==='dsh'||opts.reviewer==='dsh'||!!opts.fallback;
function shellQuote(text){
  if(/[\u0000-\u001f\u007f-\u009f\u2028-\u202e\u2066-\u2069]/.test(text))throw Error('目录或命令含控制字符，无法安全复制。');
  return "'"+text.replaceAll("'","'\\''")+"'";
}
function runCommand(t,path,options){
  if(!canRun(t)||!Number.isSafeInteger(t.id))throw Error('任务状态已更新，请重新选择。');
  const agent=options.agent==='dsh'?'dsh':'codex';
  const resume=t.state==='review'||!!options.resume;
  if(resume&&(!t.resumable||!['read','write'].includes(t.resume_mode)))throw Error('没有可用的恢复记录，请刷新任务。');
  if(resume&&t.resume_tokens!=null&&usesDSH(options))throw Error(inheritedBudgetHint);
  if(options.tokens&&usesDSH(options))throw Error(dshBudgetHint);
  let cmd=commandBase(options.entry,path)+' run '+t.id+' --agent '+agent;
  if(resume)cmd+=' --resume';
  if((resume?t.resume_mode:options.mode)==='write'){
    if(agent!=='codex'||!t.level)throw Error('此组合只支持只读分析。');
    const verify=options.verify?.trim();
    if(!verify||verify.startsWith('-'))throw Error(resume?'请重新填写原验证命令。':'请填写本机验证命令。');
    cmd+=' --write --verify '+shellQuote(verify);
  }
  if(options.reviewer==='codex'||options.reviewer==='dsh')cmd+=' --reviewer '+options.reviewer;
  if(options.fallback)cmd+=' --allow-fallback '+(agent==='codex'?'dsh':'codex');
  for(const [key,flag,max] of [['calls','max-calls',32],['tokens','max-tokens',Number.MAX_SAFE_INTEGER]]){
    const value=options[key];
    if(!value)continue;
    if(!/^\d+$/.test(value)||Number(value)<1||Number(value)>max)throw Error(key==='calls'?'调用上限应为 1 至 32 的整数。':'Token 阈值应为正整数。');
    cmd+=' --'+flag+' '+Number(value);
  }
  return cmd;
}
function runDialog(){
  const t=current,path=project;
  if(!canRun(t))return;
  popup(t.state==='review'?'继续复核':'自主执行',`<p>#${t.id} · ${esc(t.title)}</p>
    <p class="body">${esc(path)}</p>
    ${t.resumable?`<label class="checkbox"><input type="checkbox" name="resume" ${t.state==='review'?'checked disabled':''}>从中断处继续</label>
    <p>核对基线后复用已完成的步骤，沿用原模式，已用额度继续累计。${t.resume_tokens!=null?'原 Token 阈值为 '+esc(t.resume_tokens)+'，续作仅限 Codex。':''}${t.resume_mode==='write'?'生成补丁需重新填写原验证命令。':''}</p>`:''}
    <div class="row">
      <label class="grow">执行器<select name="agent"><option value="codex">Codex</option><option value="dsh">DSH · 只读</option></select></label>
      <label class="grow">运行方式<select name="mode"><option value="read">只读分析</option>
      ${t.level?'<option value="write">生成候选补丁</option>':''}</select></label>
    </div>
    <label id="verifyLabel" hidden>本机验证命令<input name="verify" autocomplete="off" maxlength="512" placeholder="例如 python3 -m unittest"></label>
    <p id="verifyHint" hidden>补丁须经独立复核。验证以本机权限运行候选代码，失败日志末尾可能发给模型。只用可信命令，不含凭据、管道或重定向。</p>
    <label>运行入口<select name="entry">${entryPath?'<option value="installed">当前后台 · 任意目录</option>':''}<option value="bundle">单文件包所在目录</option><option value="source">万籁有声源码根目录</option></select></label>
    <details><summary>独立复核与调用预算</summary>
      <label>复核方式<select name="reviewer"><option value="">按任务要求，另开独立会话</option><option value="codex">指定 Codex 复核</option><option value="dsh">指定 DSH 复核</option></select></label>
      <label class="checkbox"><input name="fallback" type="checkbox">允许只读步骤和复核按历史选择另一客户端</label>
      <p>可能向 <strong id="fallbackClient"></strong> 发送相关项目内容。已指定的复核方式优先，写入只用 Codex。</p>
      <div class="row"><label class="grow">调用上限<input name="calls" inputmode="numeric" placeholder="默认 9 次"></label>
      <label class="grow">Token 阈值<input name="tokens" inputmode="numeric" placeholder="可选" aria-describedby="budgetHint"></label></div>
      <p id="budgetHint"></p>
    </details>
    <label>终端命令<textarea class="helpCode" readonly id="runPreview" rows="4" spellcheck="false"></textarea></label>
    <p>在 macOS 或 Linux 终端中运行。请核对项目路径，确保它是 Git 仓库根目录，且没有未提交的改动。</p>
    <p>手动运行时会向模型提供项目上下文，可能产生费用。任务在隔离副本执行，结果保存在项目外。</p>`,'复制命令',async data=>{
      if(current?.id!==t.id||current.rev!==t.rev||project!==path||current.resumable!==t.resumable||current.resume_mode!==t.resume_mode||current.resume_tokens!==t.resume_tokens)throw Error('任务已更新，请关闭窗口并核对最新记录。');
      await copy(runCommand(t,path,data));
    });
  const form=modal.querySelector('form');
  const {agent,mode,verify,resume,tokens}=form.elements;
  let original,wasContinuing,callsEdited=false;
  function preview(event){
    if(event?.target===form.elements.calls)callsEdited=true;
    const continuing=!!resume?.checked;
    if(!callsEdited&&wasContinuing!==continuing){
      form.elements.calls.value=continuing?'':preferences.calls;
      wasContinuing=continuing;
    }
    form.elements.calls.placeholder=continuing?'沿用原上限':'默认 9 次';
    if(continuing&&!original)original=[agent.value,mode.value];
    if(!continuing&&original){[agent.value,mode.value]=original;original=null}
    agent.disabled=continuing&&t.resume_mode==='write';
    if(agent.disabled)agent.value='codex';
    mode.disabled=continuing||agent.value==='dsh'||!t.level;
    if(mode.disabled)mode.value=continuing?t.resume_mode:'read';
    const write=mode.value==='write';
    $('verifyLabel').hidden=$('verifyHint').hidden=verify.disabled=!write;
    verify.required=write;
    $('fallbackClient').textContent=agent.value==='codex'?'DSH':'Codex';
    const opts=Object.fromEntries(new FormData(form));
    const unmetered=usesDSH(opts),inherited=continuing&&t.resume_tokens!=null;
    $('budgetHint').textContent=inherited?'续作沿用原 Token 阈值。填写新值时取两者中较小的值。':unmetered?dshBudgetHint:'设置 Token 阈值后按顺序执行，每次返回后核对用量。单次调用可能超额。';
    tokens.disabled=unmetered&&!tokens.value;
    tokens.placeholder=inherited?'原值 '+t.resume_tokens:unmetered?'DSH 暂不支持':'可选';
    if(unmetered&&(tokens.value||inherited))form.querySelector('details').open=true;
    const send=form.querySelector('[type=submit]');
    try{
      $('runPreview').value=runCommand(t,path,opts);
      send.disabled=false;$('error').textContent='';
    }catch(e){
      $('runPreview').value='';send.disabled=true;$('error').textContent=e.message;
    }
  }
  form.oninput=preview;preview();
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
function create(parent,sample=false){
  const level=sample?2:preferences.level;
  const principal={agent:'Local',ref:signer};
  popup(parent?'拆分任务':'新建任务',`<p>${parent?'上游 #'+parent.id+' · '+esc(parent.title):'云舟 · 统筹　'+esc(signer)}</p>
    <label>任务名称<input autofocus name="title" required maxlength="56" placeholder="例如，${examples[level][0]}"></label>
    <div id="similar" aria-live="polite" hidden></div>
    ${levelPicker(level)}
    <label>验收条件<textarea name="check" rows="3" maxlength="700" required placeholder="例如，${examples[level][1]}"></textarea></label>
    <label class="checkbox"><input type="checkbox" name="high" ${parent?.high?'checked disabled':''}>高影响 · 增加独立监督</label>
    <p>${parent?.high?'继承上游的高影响标记。':'涉及权限、生产数据或难以回退时勾选。'}开工和验收前都要核验。</p>`,
    '创建任务',async a=>{
      const result=await api('create',{...a,...principal,level:Number(a.level),high:!!a.high||!!parent?.high,...(parent?{parent:parent.id}:{})});
      $('search').value='';filter='all';await sync(result.id);toast('已创建任务 #'+result.id);
    });
  const form=modal.querySelector('form');
  if(sample){
    form.elements.title.value='修复重连后的重复日志';
    form.elements.check.value='重放 #42、#43 后，依次显示 #41、#42、#43，每个编号只出现一次。\n编号不同、内容相同的日志都应保留。';
  }
  form.onchange=e=>{
    if(e.target.name!=='level')return;
    const [title,check]=examples[e.target.value];
    form.elements.title.placeholder='例如，'+title;
    form.elements.check.placeholder='例如，'+check;
  };
  form.elements.title.oninput=e=>{
    const matches=similarTitles(e.target.value);
    $('similar').hidden=!matches.length;
    $('similar').innerHTML='<p>相似任务 · 可打开已有记录，或继续创建</p>'+matches.map(t=>
      button('existing',`<span class="clip">#${t.id}　${esc(t.title)}</span>${badge(t.state)}`,'link','','data-id="'+t.id+'"')).join('');
  };
}
function step(action,seq){
  const t=current;
  if(!t)return;
  const who={agent:'Local',ref:signer};
  const special=action==='claim'&&t.level>0?'<label>独占范围<input autofocus name="scope" maxlength="140" placeholder="例如 logs/stream" required></label>':'';
  const caption=action==='flag'&&t.high?'暂停执行并重新核验':labels[action];
  const bound=t.delivery&&t.artifact&&['approve','audit','finish'].includes(action);
  const artifact=action==='submit'?`<label>产物版本${t.requires_artifact?'':'（可选）'}<input name="artifact" maxlength="160" ${t.requires_artifact?'required':''} placeholder="提交号、补丁摘要或报告版本"></label>
    <p>登记后，复核和验收须核对这个版本。返工后需重新登记。</p>`:'';
  const confirm=bound?`<div class="delivery"><strong>交付 #${t.delivery}</strong><code class="grow">${esc(t.artifact)}</code></div>
    <label class="checkbox"><input type="checkbox" required>已核对实际产物与本次交付版本一致</label>`:'';
  popup(caption,`<p>#${t.id} · ${esc(t.title)} · 记录版本 ${t.rev}</p>
    ${seq?'<h3>回应 #'+seq+'</h3><p class="body">'+esc(t.events[seq-1].note)+'</p>':''}
    ${special}${artifact}${confirm}<label>${action==='note'?'交接内容':'依据与下一步'}<textarea ${special?'':'autofocus'} rows="4" required maxlength="700" name="note" placeholder="${prompts[action]}"></textarea></label>
    ${action==='note'&&!seq?'<label>上游记录编号（可选）<input name="sources" placeholder="例如 2, 3 · 最多 4 条"></label>':''}
    <p>${prompts[action]}<br>本机署名 · ${esc(signer)}</p>`,caption,async data=>{
      if(data.sources!==undefined){
        const nums=data.sources.trim();
        if(!nums)delete data.sources;
        else{
          data.sources=nums.split(/[,，\s]+/).map(x=>Number(x.replace(/^#/,'')));
          if(data.sources.length>4||new Set(data.sources).size!==data.sources.length||
             data.sources.some(n=>!Number.isInteger(n)||n<1||n>t.rev))throw Error('请填写 1 至 4 个不同的已有记录编号。');
        }
      }
      if(data.artifact==='')delete data.artifact;
      if(bound)Object.assign(data,{delivery:t.delivery,artifact:t.artifact});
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
    $('content').querySelector('.timeline').innerHTML=timeline(current);
  }
  const target=$('record-'+seq);
  target?.scrollIntoView({block:'center'});target?.focus({preventScroll:true});
}
$('search').oninput=()=>{visibleTasks=40;index()};
document.addEventListener('keydown',e=>{
  if(!loaded||modal.open||e.isComposing||e.altKey||e.shiftKey)return;
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'&&tasks.length){
    e.preventDefault();if(compact()){selected=null;requestSeq++;updateSelection()}
    $('search').focus();$('search').select();return;
  }
  if(e.ctrlKey||e.metaKey)return;
  const item=e.target.closest('#taskList .task');
  if(e.target===$('search')&&e.key==='ArrowDown'){
    e.preventDefault();$('taskList').querySelector('.task')?.focus();
  }else if(item&&['ArrowUp','ArrowDown'].includes(e.key)){
    e.preventDefault();
    if(e.key==='ArrowUp')(item.previousElementSibling||$('search')).focus();
    else (item.nextElementSibling?.closest('.task')||item.nextElementSibling?.querySelector('button'))?.focus();
  }
});
document.addEventListener('click',async e=>{
  const b=e.target.closest('button');
  if(!b||b.disabled)return;
  const d=b.dataset;
  try{
    if(d.task)return sync(Number(d.task));
    if(d.ref)return copy(current.events[Number(d.ref)-1].ref);
    switch(d.do){
      case 'cancel':modal.close();break;
      case 'filter':filter=d.key;visibleTasks=40;index();break;
      case 'walk':walk(Number(d.index));break;
      case 'template':create(null,true);break;
      case 'moreTasks':visibleTasks=Number(d.limit)+40;index();$('taskList').querySelectorAll('.task')[Number(d.limit)]?.focus();break;
      case 'moreEvents':{
        const first=visibleEvents;
        visibleEvents+=30;
        $('content').querySelector('.timeline').innerHTML=timeline(current);
        jump(orderNewest?current.events.length-first:first+1);break;
      }
      case 'clear':filter='all';$('search').value='';index();break;
      case 'create':create();break;
      case 'existing':modal.close();$('search').value='';filter='all';await sync(Number(d.id));break;
      case 'run':runDialog();break;
      case 'copyArtifact':await copy(current.artifact);break;
      case 'split':create(current);break;
      case 'identity':identity();break;
      case 'help':help();break;
      case 'setup':setup();break;
      case 'diagnose':await diagnose();break;
      case 'copyCode':{
        const part=$(d.code);
        try{await navigator.clipboard.writeText(part.textContent);$('error').textContent='';b.innerHTML=icon('check');b.setAttribute('aria-label','已复制')}
        catch{const range=document.createRange();range.selectNodeContents(part);const s=getSelection();s.removeAllRanges();s.addRange(range);$('error').textContent='已选中内容，请按 ⌘ C 或 Ctrl C 复制。'}
        break;
      }
      case 'insights':await insights();break;
      case 'refresh':await sync();break;
      case 'reconnect':connect();break;
      case 'step':step(d.step);break;
      case 'flag':step('flag');break;
      case 'reply':step('note',Number(d.seq));break;
      case 'jump':jump(Number(d.seq));break;
      case 'sessions':showSessions(current);break;
      case 'locate':modal.close();await sync(Number(d.taskId),Number(d.seq));break;
      case 'parent':await sync(current.parent,current.upstream);break;
      case 'order':orderNewest=!orderNewest;visibleEvents=30;draw(current);$('content').querySelector('[data-do="order"]').focus({preventScroll:true});break;
      case 'export':await download(current);break;
      case 'back':selected=null;requestSeq++;updateSelection();break;
      case 'handoff':{
        const bound=current.delivery?'复核、核验或验收通过前，核对本次实际产物，并回传对应的 delivery 与 artifact。':'';
        await copy(`请在绑定项目调用 agent_ensemble_list 查询任务 #${current.id}。核对验收条件和最新 rev，再按分工使用 agent_ensemble_step 交接。${bound}只记录真实会话与可见证据，标题不符或缺少权限请暂停。供核对的任务标题为 ${JSON.stringify(current.title)}。`);
        break;
      }
    }
  }catch(err){toast(err.message)}
});
matchMedia('(max-width:720px)').addEventListener('change',()=>{if(loaded)sync()});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&token)connected?sync():connect()});
connect();
