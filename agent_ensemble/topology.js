'use strict';

// 同层只表示没有先后依赖。每次调用都保留独立节点，不能按角色名合并交接。
function topologyLayout(chats){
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

function roleTopology(task,selectedId,names,groups){
  const chats=task.conversations||[];
  if(!chats.length)return '';
  const {columns,edges,width,height,row}=topologyLayout(chats);
  const byId=new Map(chats.map(c=>[c.id,c]));
  const name=c=>names?.get(c.id)||c.role_label||c.role||'会话';
  const redirected=c=>c.redirected||c.status==='redirected';
  const lines=[],highlights=[],underlay=[];
  for(const {from,to,d,arrow} of edges){
    const active=from===selectedId||to===selectedId;
    if(active)underlay.push(`<path d="${d}"/>`);
    (active?highlights:lines).push(`<path d="${d}"${redirected(byId.get(from))?' stroke-dasharray="4 3"':''}/><path d="${arrow}"/>`);
  }
  const paths=lines.join('')+`<g stroke="white" stroke-width="3.5">${underlay.join('')}</g><g class="topoActive">${highlights.join('')}</g>`;
  function node(c){
    const parents=edges.filter(edge=>edge.to===c.id).map(edge=>byId.get(edge.from));
    const source=parents.map(p=>(redirected(p)?'调整后接续 ':'承接 ')+name(p));
    const missing=(c.prior||[]).some(id=>!byId.has(id));
    if(missing)source.push('上游未在当前记录中');
    const {label:status,tone}=chatState(c,task.question&&c===chats.at(-1));
    const step=c.step?'步骤 '+c.step:'';
    const module=task.team?.find(m=>m.step===c.step)?.module;
    const goal=maskChat(module&&module!=='目标'?module:c.goal||'').trim();
    const rounds=groups?.get(name(c));
    const turn=rounds?.length>1?roundName(task,rounds,c):'';
    const detail=[turn,step,goal&&goal!==task.prompt&&goal!==task.title?goal:''].filter(Boolean).join(' · ');
    const label=[name(c),detail,status,...source].filter(Boolean).join('，');
    return `<button type="button" class="topoNode" data-do="selectChat" data-id="${esc(c.id)}" aria-pressed="${c.id===selectedId}" data-task-id="${esc(task.id)}" aria-label="${esc(label)}" title="${esc(label)}">
      <span class="topoText"><strong class="clip">${esc(name(c))}</strong><small class="state ${tone}">${esc(status)}</small>
      <small class="clip">${esc(detail||source.join('、')||c.agent||'')}</small></span></button>`;
  }
  return `<div class="roleTopology" role="group" aria-label="会话承接关系">
    <div class="topoMap" style="--rail:${width}px;--row:${row}px">
      <svg aria-hidden="true" width="${width}" height="${height}">${paths}</svg>
      ${columns.flat().map(node).join('')}
    </div></div>`;
}
