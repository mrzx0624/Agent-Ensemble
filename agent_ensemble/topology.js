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

function topologyLayout(chats){
  const {columns,edges,positions}=topologyLayers(chats);
  // 收窄到侧栏内，跨行交接从左侧绕过中间节点。边和节点共享同一行高。
  const row=58,width=edges.some(e=>positions.get(e.to)-positions.get(e.from)>1)?36:18;
  const x=width-9, y=id=>row*(positions.get(id)+0.5),ends=[-1,-1,-1,-1];
  for(const edge of edges){
    const a=y(edge.from),b=y(edge.to),span=(b-a)/row;
    if(span===1){
      edge.d=`M${x} ${a+5}V${b-7}`;
      edge.arrow=`M${x-3} ${b-10}l3 3 3-3`;
    }else{
      // 同跨度的并行交接也要分轨。密集汇合时优先复用最早结束的轨道。
      let track=ends.findIndex(end=>end<a);
      if(track<0)track=ends.indexOf(Math.min(...ends));
      ends[track]=b;
      const lane=x-12-track*4;
      edge.d=`M${x-4} ${a+3}Q${lane} ${a+3} ${lane} ${a+13}V${b-13}Q${lane} ${b-3} ${x-6} ${b-3}`;
      edge.arrow=`M${x-9} ${b-6}l3 3-3 3`;
    }
  }
  return {columns,edges,width,height:chats.length*row,row};
}

function roundName(task,rounds,item){
  const n=rounds.indexOf(item)+1;
  if(!task.hasEarlier)return '第 '+n+' 次';
  return n===rounds.length?'最近一次':'倒数第 '+(rounds.length-n+1)+' 次';
}

// 全图和会话侧栏共享节点说明，只展示分工和状态，不读取消息正文。
function topologyLabels(task,names,groups,edges){
  const chats=task.conversations,labels=new Map();
  for(const c of chats){
    const name=names?.get(c.id)||c.role_label||c.role||'会话';
    const rounds=groups?.get(name);
    const turn=rounds?.length>1?roundName(task,rounds,c):'';
    const module=task.team?.find(m=>m.step===c.step)?.module;
    const goal=module&&module!=='目标'?module:c.goal;
    const brief=goal&&goal!==task.prompt&&goal!==task.title&&!task.prompt?.startsWith(goal.replace(/…（已截断）$/,''))?
      maskChat(goal).split('\n')[0].slice(0,48):'';
    const detail=[turn,c.step?'步骤 '+c.step:'',brief||chatAgent(c)].filter(Boolean).join(' · ');
    const {tone,label}=chatState(c,task.question&&c===chats.at(-1));
    const title=[name,detail,label].filter(Boolean).join('，');
    labels.set(c.id,{name,detail,title,tone,label,redirected:c.redirected||c.status==='redirected'});
  }
  for(const {from,to} of edges){
    const parent=labels.get(from);
    labels.get(to).title+=(parent.redirected?'，调整后接续 ':'，承接 ')+parent.name;
  }
  for(const c of chats)if(c.prior?.some(id=>!labels.has(id)))labels.get(c.id).title+='，上游未在当前记录中';
  return labels;
}

// 全图以真实交接分层。每个横向单元占 200 个 SVG 单位，随画布等比伸缩。
function organizationChart(task,names,groups){
  const chats=task.conversations||[];
  if(!chats.length)return '';
  const {columns,edges}=topologyLayers(chats);
  const across=Math.max(...columns.map(level=>level.length)),width=across*200;
  const h=74,gap=36,height=columns.length*(h+gap)-gap;
  const points=new Map();
  const labels=topologyLabels(task,names,groups,edges);
  columns.forEach((level,i)=>level.forEach((c,j)=>points.set(c.id,{
    x:(across-level.length+1+2*j)*100,y:i*(h+gap)
  })));
  const paths=edges.map(({from,to})=>{
    const a=points.get(from),b=points.get(to),start=a.y+h,end=b.y;
    const adjusted=labels.get(from).redirected;
    let line=`M${a.x} ${start}C${a.x} ${start+gap*.65} ${b.x} ${end-gap*.65} ${b.x} ${end-4}`;
    if(end-start>gap){
      // 跨层交接沿侧边经过，不穿过中间角色。
      const lane=a.x+b.x<width?5:width-5;
      line=`M${a.x} ${start}V${start+12}Q${a.x} ${start+18} ${lane} ${start+18}V${end-18}H${b.x}V${end-4}`;
    }
    return `<path d="${line}"${adjusted?' stroke-dasharray="4 3"':''}/><path d="M${b.x-3} ${end-7}l3 4 3-4"/>`;
  }).join('');
  function node(c){
    const {name,tone,label,detail,title}=labels.get(c.id);
    return `<button type="button" class="orgNode" data-do="selectChat" data-id="${esc(c.id)}" data-task-id="${esc(task.id)}" aria-label="${esc(title)}" title="${esc(title)}">
      ${roleIcon(name)}<span class="orgInfo"><strong class="clip">${esc(name)}</strong>
      <small class="state ${tone}"><i class="dot"></i>${esc(label)}</small><small class="clip">${esc(detail)}</small></span>
    </button>`;
  }
  return `<div class="orgChart" role="group" aria-label="角色分工与交接">
    <div class="orgCanvas${edges.length?'':' independent'}" style="--across:${across};--node:${h}px;--gap:${gap}px">
      ${paths?`<svg aria-hidden="true" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">${paths}</svg>`:''}
      ${columns.map(level=>`<div class="orgLevel">${level.map(node).join('')}</div>`).join('')}
    </div></div>`;
}

function roleTopology(task,selectedId,names,groups){
  const chats=task.conversations||[];
  if(!chats.length)return '';
  const {columns,edges,width,height,row}=topologyLayout(chats);
  const labels=topologyLabels(task,names,groups,edges);
  const lines=[],highlights=[],underlay=[];
  for(const {from,to,d,arrow} of edges){
    const active=from===selectedId||to===selectedId;
    if(active)underlay.push(`<path d="${d}"/>`);
    (active?highlights:lines).push(`<path d="${d}"${labels.get(from).redirected?' stroke-dasharray="4 3"':''}/><path d="${arrow}"/>`);
  }
  const paths=lines.join('')+`<g stroke="white" stroke-width="3.5">${underlay.join('')}</g><g class="topoActive">${highlights.join('')}</g>`;
  function node(c){
    const {name,detail,title:label,tone,label:status}=labels.get(c.id);
    return `<button type="button" class="topoNode" data-do="selectChat" data-id="${esc(c.id)}" aria-pressed="${c.id===selectedId}" data-task-id="${esc(task.id)}" aria-label="${esc(label)}" title="${esc(label)}">
      <span class="topoText"><strong class="clip">${esc(name)}</strong><small class="state ${tone}">${esc(status)}</small>
      <small class="clip">${esc(detail)}</small></span></button>`;
  }
  return `<div class="roleTopology" role="group" aria-label="会话承接关系">
    <div class="topoMap" style="--rail:${width}px;--row:${row}px">
      <svg aria-hidden="true" width="${width}" height="${height}">${paths}</svg>
      ${columns.flat().map(node).join('')}
    </div></div>`;
}
