'use strict';

// Only link recorded handoffs. The history window can start halfway through a run.
function topologyLayout(chats){
  // Match .topoNode and the two flex gaps in console.html.
  const w=138,h=52,dx=w+24,dy=h+8;
  const pending=new Map(chats.map(c=>[c.id,c])),columns=[],edges=[],positions=new Map();
  function center(c){
    const parents=(c.prior||[]).map(id=>positions.get(id)).filter(Boolean);
    return parents.reduce((sum,p)=>sum+p.row,0)/(parents.length||1);
  }
  while(pending.size){
    const ready=[...pending.values()].filter(c=>!(c.prior||[]).some(id=>pending.has(id)));
    if(!ready.length)ready.push(pending.values().next().value); // Break a malformed cycle.
    ready.sort((a,b)=>center(a)-center(b));
    for(const [i,c] of ready.entries()){
      pending.delete(c.id);
      for(const from of new Set(c.prior||[])){
        if(positions.has(from))edges.push({from,to:c.id});
      }
      positions.set(c.id,{column:columns.length,row:i+(1-ready.length)/2});
    }
    columns.push(ready);
  }
  if(!columns.length)return {columns,edges,width:0,height:0};
  if(columns.length===1)return {columns:columns[0].map(c=>[c]),edges,width:(columns[0].length-1)*dx+w,height:h};

  // Long edges share a track above the intervening columns per destination.
  const tracks=new Map();
  for(const {from,to} of edges){
    if(positions.get(to).column-positions.get(from).column>1&&!tracks.has(to))tracks.set(to,tracks.size);
  }
  const top=tracks.size?tracks.size*6+8:0,rows=Math.max(...columns.map(col=>col.length));
  const height=top+h+(rows-1)*dy;
  for(const p of positions.values())p.y=top+(height-top)/2+dy*p.row;
  for(const edge of edges){
    const a=positions.get(edge.from),b=positions.get(edge.to);
    const x=a.column*dx+w+2,end=b.column*dx-4;
    const line=b.column-a.column===1?`C${x+10} ${a.y} ${end-10} ${b.y} ${end} ${b.y}`:
      `h3q5 0 5 -5V${9+tracks.get(edge.to)*6}q0 -5 5 -5H${end-13}q5 0 5 5V${b.y-5}q0 5 5 5h3`;
    edge.d=`M${x} ${a.y}${line}`;
    edge.arrow=`M${end-4} ${b.y-3}l4 3-4 3`;
  }
  return {columns,edges,width:(columns.length-1)*dx+w,height};
}

function roleTopology(task,selectedId){
  const chats=task.conversations||[];
  if(!chats.length)return '';
  const {columns,edges,width,height}=topologyLayout(chats);
  const byId=new Map(chats.map(c=>[c.id,c]));
  const name=c=>c.role_label||c.role||'会话';
  const redirected=c=>c.redirected||c.status==='redirected';
  const paths=edges.map(({from,to,d,arrow})=>{
    const active=from===selectedId||to===selectedId;
    return `<g${active?' class="topoActive"':''}><path d="${d}"${redirected(byId.get(from))?' stroke-dasharray="4 3"':''}/><path d="${arrow}"/></g>`;
  }).join('');
  function node(c){
    const parents=edges.filter(edge=>edge.to===c.id).map(edge=>byId.get(edge.from));
    const source=parents.map(p=>(redirected(p)?'调整后接续 ':'承接 ')+name(p)).join('、');
    const status=redirected(c)?'已调整':chatStatus[c.status]||'待确认';
    const tone=inProgress(c)?'activeState':c.status==='completed'?'done':c.status==='failed'?'blocked':c.status==='interrupted'?'warning':'';
    const label=[name(c),c.step?'步骤 '+c.step:'',status,source].filter(Boolean).join('，');
    return `<button type="button" class="topoNode" data-do="selectChat" data-id="${esc(c.id)}" aria-pressed="${c.id===selectedId}" aria-label="${esc(label)}" title="${esc(label)}">
      ${roleIcon(name(c))}<span class="topoText"><strong class="clip">${esc(name(c))}</strong>
      <small>${c.step?'步骤 '+esc(c.step):''}<span class="state ${tone}"><i class="dot"></i>${esc(status)}</span></small></span></button>`;
  }
  return `<div class="roleTopology" role="group" aria-label="会话承接关系"><div class="topoMap">
    <svg aria-hidden="true" width="${width}" height="${height}">${paths}</svg>
    <div class="topoColumns">${columns.map(col=>`<div>${col.map(node).join('')}</div>`).join('')}</div>
  </div></div>`;
}
