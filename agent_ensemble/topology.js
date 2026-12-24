'use strict';

// 同层只表示没有先后依赖。每次调用都保留独立节点，不能按角色名合并交接。
function topologyLayers(chats){
  const pending=new Map(chats.map(c=>[c.id,c])),columns=[],edges=[],positions=new Map();
  while(pending.size){
    const ready=[...pending.values()].filter(c=>!(c.prior||[]).some(id=>pending.has(id)));
    if(!ready.length)ready.push(pending.values().next().value); // 兼容旧记录中的环。
    for(const c of ready){
      pending.delete(c.id);
      for(const from of new Set(c.prior||[])){
        if(positions.has(from))edges.push({from,to:c.id});
      }
      positions.set(c.id,positions.size);
    }
    columns.push(ready);
  }
  return {columns,edges,positions};
}

// 只有同源分叉、同目标汇合或完全不相交的线段能共用轨道。
function trackFor(tracks,edge,a,b,first=0){
  const lo=Math.min(a,b),hi=Math.max(a,b);
  let n=tracks.findIndex((track,i)=>i>=first&&track.every(t=>t.hi<lo||hi<t.lo||t.from===edge.from||t.to===edge.to));
  if(n<0)n=tracks.length;
  (tracks[n]??=[]).push({lo,hi,from:edge.from,to:edge.to});
  return n;
}

function topologyLayout(chats,selectedId){
  const {columns,edges,positions}=topologyLayers(chats);
  const row=58,tracks=[];
  for(const edge of edges){
    const a=positions.get(edge.from),b=positions.get(edge.to);
    if(b>a+1)edge.track=trackFor(tracks,edge,a,b);
  }
  // 窄侧栏放不下所有独立轨道时，只画所选会话的直接上下游，仍可点击所有角色。
  const focused=tracks.length>4&&positions.has(selectedId);
  const width=focused?28:tracks.length?24+4*(tracks.length-1):18;
  const x=width-9,y=id=>row*(positions.get(id)+0.5);
  for(const edge of edges){
    const a=y(edge.from),b=y(edge.to);
    if(focused&&edge.from!==selectedId&&edge.to!==selectedId)continue;
    const track=focused?Number(edge.to===selectedId):edge.track;
    edge.d=edge.track==null?`M${x} ${a}V${b}`:`M${x} ${a}H${x-12-track*4}V${b}H${x}`;
  }
  return {columns,edges,width,height:chats.length*row,row,focused};
}

// 节点和连线共用坐标。分支重做时尽量留在原列，其他分支可以直接向下汇合。
function organizationLayout(chats){
  const {columns,edges}=topologyLayers(chats);
  const across=Math.max(...columns.map(level=>level.length)),points=new Map();
  columns.forEach((level,row)=>{
    const centered=level.map((_,j)=>(across-level.length+1+2*j)*100);
    const preferred=new Map(level.map((c,j)=>{
      const xs=(c.prior||[]).map(id=>points.get(id)?.x).filter(x=>x!=null);
      return [c,xs.length?(Math.min(...xs)+Math.max(...xs))/2:centered[j]];
    }));
    // 并行结果的返回顺序可能刚好相反，按上游位置排列，避免两条独立交接画成一个框。
    level.sort((a,b)=>preferred.get(a)-preferred.get(b));
    const fits=level.every((c,j)=>!j||preferred.get(c)-preferred.get(level[j-1])>=200);
    level.forEach((c,j)=>points.set(c.id,{x:fits?preferred.get(c):centered[j],row}));
  });
  const gaps=columns.slice(1).map(()=>({moves:[],tracks:[]})),sides=[[],[]];
  for(const edge of edges){
    const a=points.get(edge.from),b=points.get(edge.to);
    edge.bends=[];
    function bend(row,x,to){
      if(x===to)return;
      const move={row,x,to};
      edge.bends.push(move);
      gaps[row].moves.push({move,edge});
    }
    if(b.row===a.row+1){
      bend(a.row,a.x,b.x);
      continue;
    }
    // 跨层优先沿空列走，穿过角色卡片时才绕到图外侧。
    const between=columns.slice(a.row+1,b.row).flat();
    let lane=[a.x,b.x].find(x=>between.every(c=>Math.abs(points.get(c.id).x-x)>=100));
    if(lane==null){
      const right=a.x+b.x>=across*200;
      const offset=trackFor(sides[+right],edge,a.row,b.row)*6;
      lane=right?across*200-4+offset:4-offset;
    }
    bend(a.row,a.x,lane);
    bend(b.row-1,lane,b.x);
  }
  // 当两个独立交接在同一列分别出发和到达，先让出发线转弯，再让到达线进入该列。
  for(const {moves,tracks} of gaps){
    const exits=new Map();
    while(moves.length){
      const sources=new Set(moves.map(({move})=>move.x));
      const next=moves.findIndex(({move})=>!sources.has(move.to));
      const [{move,edge}]=moves.splice(Math.max(0,next),1);
      move.track=trackFor(tracks,edge,move.x,move.to,exits.get(move.to));
      exits.set(move.x,Math.max(exits.get(move.x)||0,move.track+1));
    }
  }
  const pad=Math.max(0,sides[0].length-1,sides[1].length-1)*6;
  const width=across*200+2*pad,h=74,gap=Math.max(32,...gaps.map(g=>18+g.tracks.length*6));
  const y=row=>row*(h+gap);
  for(const p of points.values())p.x+=pad;
  const paths=edges.map(({from,to,bends})=>{
    const a=points.get(from),b=points.get(to);
    let d=`M${a.x} ${y(a.row)+h}`;
    for(const bend of bends){
      const offset=(bend.track-(gaps[bend.row].tracks.length-1)/2)*6;
      d+=`V${y(bend.row)+h+gap/2+offset}H${bend.to+pad}`;
    }
    return d+`V${y(b.row)}`;
  });
  return {columns,edges,points,paths,width,height:y(columns.length)-gap,h,gap};
}

// 专业名称只取自本次分工。姓名、客户端和步骤仍用于识别角色，不按图标或专业合并会话。
const developmentFields=[
  ['前端','ui',/^(?:前端|界面|页面|front[ -]?end\b|ui\b)/i],
  ['后端','server',/^(?:后端|服务端|back[ -]?end\b|server\b)/i],
  ['数据','data',/^(?:数据(?:库|层|存储|$)|存储层|database\b|storage\b)/i],
  ['性能','speed',/^(?:性能|performance\b)/i]
];
const responsibilities={__proto__:null,规划:'拆解目标与依赖',架构:'设计模块与接口',验收设计:'制定验收用例',分析:'核实需求与依据',
  开发:'实现与自测',协商:'核对上游约定',互测:'交叉验证各模块',评审:'独立复核交付结果',集成:'验证合并结果'};
function roleProfiles(task,chats=task.conversations||[]){
  const key=m=>JSON.stringify([m.agent?.toLowerCase(),m.role,m.step]);
  const modules=new Map();
  // 旧记录缺少模块快照时，仅采纳分工记录里唯一的匹配，避免把重规划后的模块套到旧步骤。
  if(chats.some(c=>c.step&&c.module==null)){
    const remember=m=>{
      if(!m.step||!m.module)return;
      const k=key(m);
      modules.set(k,modules.has(k)&&modules.get(k)!==m.module?'':m.module);
    };
    for(const e of task.events||[])e.team?.forEach(remember);
    task.team?.forEach(remember);
  }
  return new Map(chats.map(c=>{
    const label=c.role_label||task.events?.find(e=>c.ref&&e.ref===c.ref&&e.agent?.toLowerCase()===c.agent)?.role||c.role||'会话';
    const base=label==='开发'&&c.step?'开发 · 步骤 '+c.step:label;
    const raw=c.module??modules.get(key(c));
    const module=typeof raw==='string'&&!/^(目标|步骤\s*\d+)$/.test(raw.trim())?maskChat(raw.trim()):'';
    // 跨多个专业的分工保留完整模块名，避免把「前端与后端」只标作前端。
    const parts=module.split(/\s*(?:[、，,/+&和与及]| and )\s*/i);
    const fields=c.role==='开发'?developmentFields.filter(([,,pattern])=>parts.some(part=>pattern.test(part))):[];
    const field=fields.length===1&&fields[0][2].test(module)?fields[0]:null;
    const name=field?base.replace(/ · 开发$/,' · '+field[0]):base;
    const goal=c.goal&&c.goal!==task.title&&!task.prompt?.startsWith(c.goal.replace(/…（已截断）$/,''))?
      maskChat(c.goal).split('\n')[0].slice(0,80):'';
    const summary=(field&&goal)||(module!==field?.[0]&&module)||goal||responsibilities[c.role]||chatAgent(c);
    const group=JSON.stringify([base,c.agent,c.step||0,module]);
    return [c.id,{name,base,group,module,summary,mark:field?.[1]}];
  }));
}

// 仅收起同一分工内有明确接续、没有其他下游的调整历史，原始记录留给对话页。
function organizationMembers(chats,profiles){
  const children=new Map();
  for(const c of chats)for(const id of new Set(c.prior||[])){
    children.set(id,children.has(id)?null:c);
  }
  const hidden=new Map(),order=new Map(chats.map((c,i)=>[c.id,i]));
  for(const c of chats){
    const next=children.get(c.id);
    if(wasRedirected(c)&&next&&profiles.get(c.id).group===profiles.get(next.id).group&&chats.indexOf(next)>chats.indexOf(c)){
      hidden.set(c.id,c);
      order.set(next.id,order.get(c.id)); // 接续会话留在原来的分支，收起历史不改变左右顺序。
    }
  }
  if(!hidden.size)return chats;
  function parents(c){
    return [...new Set(c.prior)].flatMap(id=>hidden.has(id)?parents(hidden.get(id)):[id]);
  }
  return chats.filter(c=>!hidden.has(c.id)).sort((a,b)=>order.get(a.id)-order.get(b.id)).map(c=>c.prior?.some(id=>hidden.has(id))?
    {...c,prior:[...new Set(parents(c))],redo:true}:c);
}

// 全图和会话侧栏共享节点说明，只展示分工和状态，不读取消息正文。
function topologyLabels(task,profiles,edges,chats=task.conversations){
  const labels=new Map(),stopped=new Set(chats.filter(wasRedirected).map(c=>c.id));
  for(const c of chats){
    const profile=profiles.get(c.id);
    const {name,base,summary}=profile;
    const redo=c.redo||c.prior?.some(id=>stopped.has(id));
    const step=(redo?'重做':'')+stepLabel(c,base);
    const detail=[step,summary].filter(Boolean).join(' · ');
    const {tone,label}=chatState(c,needsAnswer(task,c));
    const module=profile.module!==summary&&!name.endsWith(' · '+profile.module)?profile.module:'';
    const title=[name,name!==base?'开发':'',module,detail,label].filter(Boolean).join('，');
    labels.set(c.id,{...profile,detail,step,title,tone,label,redirected:wasRedirected(c)});
  }
  for(const {from,to} of edges){
    const parent=labels.get(from),child=labels.get(to);
    child.title+=(parent.redirected?'，调整后接续 ':'，承接 ')+parent.name;
    parent.title+='，交给 '+child.name;
  }
  for(const c of chats)if(c.prior?.some(id=>!labels.has(id)))labels.get(c.id).title+='，上游未在当前记录中';
  return labels;
}

function organizationChart(task,profiles=roleProfiles(task),chats=task.conversations||[]){
  if(!chats.length)return '';
  const {columns,edges,points,paths,width,height,h,gap}=organizationLayout(chats);
  const labels=topologyLabels(task,profiles,edges,chats);
  const wires=paths.map((d,i)=>`<path data-from="${esc(edges[i].from)}" data-to="${esc(edges[i].to)}" d="${d}"/>`).join('');
  function node(c){
    const {name,mark,tone,label,step,summary,title}=labels.get(c.id);
    return `<button type="button" class="orgNode" data-do="selectChat" data-id="${esc(c.id)}" data-task-id="${esc(task.id)}" aria-label="${esc(title)}" title="${esc(title)}" style="--x:${points.get(c.id).x*100/width}%">
      ${roleIcon(name,mark)}<strong class="clip">${esc(name)}</strong>
      <small class="state ${tone}"><i class="dot"></i>${esc(label)}</small>
      <small class="orgDetail">${step?`<span class="orgStep">${esc(step)}</span>`:''}<span class="clip">${esc(summary||'')}</span></small>
    </button>`;
  }
  return `<div class="orgChart" role="group" aria-label="角色分工与交接">
    <div class="orgCanvas${edges.length?'':' independent'}" style="--across:${width/200};--node:${h}px;--gap:${gap}px">
      ${paths.length?`<svg aria-hidden="true" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">${wires}</svg>`:''}
      ${columns.map(level=>`<div class="orgLevel">${level.map(node).join('')}</div>`).join('')}
    </div></div>`;
}

// 键盘和鼠标都可追踪直接上下游，不改变正在查看的会话。
function bindOrganization(chart){
  let last;
  function trace(node){
    if(node===last)return;
    last=node;
    const id=node?.dataset.id,related=new Set();
    for(const path of chart.querySelectorAll('path[data-from]')){
      const {from,to}=path.dataset,active=from===id||to===id;
      path.classList.toggle('orgActive',active);
      if(active)related.add(from===id?to:from);
    }
    for(const card of chart.querySelectorAll('.orgNode'))card.classList.toggle('orgRelated',related.has(card.dataset.id));
  }
  chart.onpointerover=chart.onfocusin=e=>trace(e.target.closest('.orgNode'));
  chart.onpointerleave=chart.onfocusout=()=>trace(null);
}

function roleTopology(task,selectedId,profiles=roleProfiles(task)){
  const chats=task.conversations||[];
  if(!chats.length)return '';
  const {columns,edges,width,height,row,focused}=topologyLayout(chats,selectedId);
  const labels=topologyLabels(task,profiles,edges);
  const lines=[],highlights=[];
  for(const {from,to,d} of edges){
    if(!d)continue;
    (from===selectedId||to===selectedId?highlights:lines).push(d);
  }
  const paths=`<path d="${lines.join('')}"/><path class="topoActive" d="${highlights.join('')}"/>`;
  function node(c){
    const {name,detail,title:label,tone,label:status}=labels.get(c.id);
    return `<button type="button" class="topoNode" data-do="selectChat" data-id="${esc(c.id)}" aria-pressed="${c.id===selectedId}" data-task-id="${esc(task.id)}" aria-label="${esc(label)}" title="${esc(label)}">
      <span class="topoText"><strong class="clip">${esc(name)}</strong><small class="state ${tone}">${esc(status)}</small>
      <small class="clip">${esc(detail)}</small></span></button>`;
  }
  return `${focused?'<small>仅显示所选会话的直接交接</small>':''}<div class="roleTopology" role="group" aria-label="会话承接关系">
    <div class="topoMap" style="--rail:${width}px;--row:${row}px">
      <svg aria-hidden="true" width="${width}" height="${height}">${paths}</svg>
      ${columns.flat().map(node).join('')}
    </div></div>`;
}
