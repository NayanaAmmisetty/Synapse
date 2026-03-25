'use strict';
/* ── Synapse — Dashboard JS ─────────────────────────────────────────────── */

let network = null, _nodes = null, _edges = null;
let allGraphs = [], currentGraphId = null, currentGraphData = null;
let showEdgeLabels = true;

// ── Theme ─────────────────────────────────────────────────────────────────────
(function(){ applyTheme(localStorage.getItem('theme')||'light'); })();
function applyTheme(t){
  document.documentElement.setAttribute('data-theme',t);
  localStorage.setItem('theme',t);
  const el=document.getElementById('themeIcon');
  if(el) el.textContent = t==='dark'?'☀️':'🌙';
  if(network) rebuildColors();
}
document.getElementById('themeToggleBtn').addEventListener('click',()=>{
  applyTheme(document.documentElement.getAttribute('data-theme')==='dark'?'light':'dark');
});

// ── Toast ─────────────────────────────────────────────────────────────────────
function toast(msg,type='info',dur=3000){
  const icons={success:'✓',error:'✕',info:'ℹ'};
  const el=document.createElement('div');
  el.className=`toast ${type}`;
  el.innerHTML=`<span>${icons[type]}</span>${msg}`;
  document.getElementById('toastContainer').appendChild(el);
  setTimeout(()=>{ el.style.transition='all 0.3s'; el.style.opacity='0'; el.style.transform='translateX(30px)'; setTimeout(()=>el.remove(),300); },dur);
}

// ── Char counter ──────────────────────────────────────────────────────────────
const noteContent=document.getElementById('noteContent');
noteContent.addEventListener('input',()=>{
  const n=noteContent.value.length;
  document.getElementById('charCount').textContent=`${n.toLocaleString()} chars`;
  document.getElementById('charCountHeader').textContent=`${n.toLocaleString()} chars`;
});

// ── Helpers ───────────────────────────────────────────────────────────────────
function esc(s){ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function fmtDate(str){
  const d=new Date(str),now=new Date(),diff=(now-d)/1000;
  if(diff<60) return 'just now';
  if(diff<3600) return `${Math.floor(diff/60)}m ago`;
  if(diff<86400) return `${Math.floor(diff/3600)}h ago`;
  return d.toLocaleDateString('en-US',{month:'short',day:'numeric'});
}

// ── Sidebar ───────────────────────────────────────────────────────────────────
function renderSidebar(graphs){
  const c=document.getElementById('sidebarGraphs');
  const e=document.getElementById('sidebarEmpty');
  c.querySelectorAll('.graph-item').forEach(el=>el.remove());
  document.getElementById('graphCountBadge').textContent=graphs.length;
  if(!graphs.length){ e.style.display='block'; return; }
  e.style.display='none';
  const cols=['#e8a0a0','#b5a8d4','#90c9b8','#f0b897','#95bfe0','#e8d48a'];
  graphs.forEach((g,i)=>{
    const col=cols[i%cols.length];
    const item=document.createElement('div');
    item.className='graph-item'+(g.id===currentGraphId?' active':'');
    item.dataset.id=g.id;
    item.innerHTML=`
      <div class="graph-item-icon" style="background:${col}22;color:${col}">
        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="12" cy="12" r="3"/><circle cx="5" cy="5" r="2"/><circle cx="19" cy="19" r="2"/>
          <line x1="12" y1="12" x2="5" y2="5"/><line x1="12" y1="12" x2="19" y2="19"/>
        </svg>
      </div>
      <div class="graph-item-info">
        <div class="graph-item-title">${esc(g.title)}</div>
        <div class="graph-item-meta">${g.keyword_count} concepts · ${fmtDate(g.created_at)}</div>
        <div class="graph-item-tags">${g.preview_keywords.map(k=>`<span class="graph-tag">${esc(k.replace(/_/g,' '))}</span>`).join('')}</div>
      </div>
      <button class="graph-item-del" data-id="${g.id}" title="Delete">✕</button>`;
    item.addEventListener('click',ev=>{ if(!ev.target.classList.contains('graph-item-del')) loadGraph(g.id); });
    item.querySelector('.graph-item-del').addEventListener('click',ev=>{ ev.stopPropagation(); deleteGraph(g.id); });
    c.appendChild(item);
  });
}
function updateStats(){
  document.getElementById('statGraphs').textContent=allGraphs.length;
  document.getElementById('statKeywords').textContent=allGraphs.reduce((s,g)=>s+g.keyword_count,0);
  document.getElementById('statNodes').textContent=allGraphs.reduce((s,g)=>s+g.keyword_count,0);
}
async function fetchGraphs(){
  try{
    const d=await(await fetch('/api/graphs')).json();
    if(d.success){ allGraphs=d.graphs; renderSidebar(d.graphs); updateStats();
      const nm=document.getElementById('userName').textContent;
      document.getElementById('userAvatar').textContent=nm.charAt(0).toUpperCase();
    }
  }catch(e){console.error(e);}
}

// ── Colour palettes ───────────────────────────────────────────────────────────
const PAL_LIGHT=[
  {bg:'#fde8e8',border:'#e8a0a0',font:'#7f1d1d'},
  {bg:'#ede9f8',border:'#b5a8d4',font:'#4c1d95'},
  {bg:'#e0f5ee',border:'#90c9b8',font:'#064e3b'},
  {bg:'#fef3e2',border:'#f0b897',font:'#78350f'},
  {bg:'#dbeafe',border:'#95bfe0',font:'#1e3a8a'},
  {bg:'#fce7f3',border:'#e8a8c4',font:'#831843'},
];
const PAL_DARK=[
  {bg:'#3b1218',border:'#e8a0a0',font:'#fca5a5'},
  {bg:'#2d2352',border:'#b5a8d4',font:'#c4b5fd'},
  {bg:'#0d2e22',border:'#90c9b8',font:'#6ee7b7'},
  {bg:'#2d1e08',border:'#f0b897',font:'#fcd34d'},
  {bg:'#0c1d3b',border:'#95bfe0',font:'#93c5fd'},
  {bg:'#2e0d1f',border:'#e8a8c4',font:'#f9a8d4'},
];
const HUB_L ={bg:'#fff0f0',border:'#c97b84',font:'#7f1d1d'};
const HUB_D ={bg:'#4a1a20',border:'#e8a0a0',font:'#fca5a5'};
const GLO_L ={bg:'#f0faf5',border:'#72b8a0',font:'#064e3b'};
const GLO_D ={bg:'#0d2e22',border:'#72b8a0',font:'#6ee7b7'};
const SEC_L ={bg:'#f4f0fc',border:'#9880d0',font:'#3b1f7a'};
const SEC_D ={bg:'#2a1f44',border:'#9880d0',font:'#c4b5fd'};

function buildVisData(nodes, edges){
  const dark = document.documentElement.getAttribute('data-theme')==='dark';
  const pal  = dark ? PAL_DARK : PAL_LIGHT;
  const hub  = dark ? HUB_D : HUB_L;
  const glo  = dark ? GLO_D : GLO_L;
  const sec  = dark ? SEC_D : SEC_L;
  const edgeBase = dark ? '#3a3330' : '#ddd8d4';

  const visNodes = new vis.DataSet(nodes.map(n=>{
    const ci = n.cluster !== null && n.cluster !== undefined ? n.cluster % pal.length : 0;
    let st,sz,fs,shape='dot';
    if     (n.type==='hub')     { st=hub; sz=26; fs=14; }
    else if(n.type==='global')  { st=glo; sz=14; fs=11; }
    else if(n.type==='section') { st={bg:pal[ci].bg,border:pal[ci].border,font:pal[ci].font}; sz=18; fs=12; }
    else                        { st={bg:pal[ci].bg,border:pal[ci].border,font:pal[ci].font}; sz=10; fs=10; }
    return {
      id:n.id, label:n.label,
      title:`<div style="font:11px Inter,sans-serif;padding:5px 9px;line-height:1.5"><strong>${n.label}</strong><br>Type: ${n.type}<br>Score: ${n.score}</div>`,
      color:{background:st.bg,border:st.border,highlight:{background:st.border,border:st.border},hover:{background:st.bg,border:st.border}},
      font:{size:fs,color:st.font,face:'Inter',bold:n.type==='hub'?{size:fs,color:st.font,face:'Inter',vadjust:0}:undefined},
      size:sz, borderWidth:n.type==='hub'?3:n.type==='section'?2:1.5, borderWidthSelected:3,
      shadow:{enabled:true,color:'rgba(0,0,0,0.10)',size:4,x:1,y:2},
    };
  }));

  const visEdges = new vis.DataSet(edges.map(e=>{
    const isHub = e.type==='section'||e.type==='global';
    return {
      from:e.from, to:e.to,
      label: showEdgeLabels ? (e.label||'') : '',
      font: showEdgeLabels ? {size:9,color: dark?'#5a5250':'#a09490',face:'Inter',align:'middle',background: dark?'#1e1b19':'#ffffff'} : {size:0},
      color:{color: isHub?(dark?'#5a5250':'#c0b8b4'):(dark?'#3a3330':'#ddd8d4'), highlight:'#c97b84', hover:'#e8a0a0', opacity: e.type==='semantic'?0.35:e.type==='bridge'?0.5:0.85},
      width: isHub?1.8:e.type==='bridge'?1.2:1,
      dashes: e.type==='semantic'||e.type==='bridge',
      smooth: isHub?{type:'straightCross',roundness:0}:{type:'curvedCW',roundness:0.15},
      arrows:{to:{enabled:isHub,scaleFactor:0.35}},
    };
  }));
  return {visNodes,visEdges};
}

function rebuildColors(){
  if(!network||!_nodes||!_edges) return;
  const {visNodes,visEdges}=buildVisData(_nodes,_edges);
  network.body.data.nodes.clear(); network.body.data.edges.clear();
  network.body.data.nodes.add(visNodes.get()); network.body.data.edges.add(visEdges.get());
}

// ── Render graph ──────────────────────────────────────────────────────────────
function renderGraph(nodes, edges){
  _nodes=nodes; _edges=edges;
  const container=document.getElementById('graph-canvas');
  const {visNodes,visEdges}=buildVisData(nodes,edges);
  const options={
    nodes:{shape:'dot',scaling:{min:8,max:28}},
    edges:{hoverWidth:1.5,selectionWidth:2.5},
    physics:{enabled:true,solver:'forceAtlas2Based',
      forceAtlas2Based:{gravitationalConstant:-42,centralGravity:0.014,springLength:100,springConstant:0.06,avoidOverlap:1.5},
      stabilization:{iterations:260,updateInterval:10}},
    interaction:{hover:true,tooltipDelay:100,zoomView:true,dragView:true,navigationButtons:false,keyboard:false},
    layout:{improvedLayout:true},
  };
  if(network) network.destroy();
  network=new vis.Network(container,{nodes:visNodes,edges:visEdges},options);

  // Node click → dim others + show info panel
  network.on('click',params=>{
    if(params.nodes.length>0){
      const nid=params.nodes[0];
      const connected=new Set([nid,...network.getConnectedNodes(nid)]);
      visNodes.update(visNodes.getIds().map(id=>({id,opacity:connected.has(id)?1:0.12})));
      const node=nodes.find(n=>n.id===nid);
      if(node) showNodeInfo(node,edges,nodes);
    } else {
      visNodes.update(visNodes.getIds().map(id=>({id,opacity:1})));
      document.getElementById('nodeInfoPanel').style.display='none';
    }
  });

  network.once('stabilized',()=>{
    network.setOptions({physics:{enabled:false}});
    network.fit({animation:{duration:700,easingFunction:'easeInOutQuad'}});
  });

  // Controls
  document.getElementById('zoomInBtn').onclick  =()=>network.moveTo({scale:network.getScale()*1.3,animation:true});
  document.getElementById('zoomOutBtn').onclick =()=>network.moveTo({scale:network.getScale()*0.77,animation:true});
  document.getElementById('fitBtn').onclick     =()=>network.fit({animation:{duration:400,easingFunction:'easeInOutQuad'}});
  document.getElementById('shuffleBtn').onclick =()=>{ network.setOptions({physics:{enabled:true}}); setTimeout(()=>network.setOptions({physics:{enabled:false}}),2200); };
  document.getElementById('edgeLabelBtn').onclick=()=>{
    showEdgeLabels=!showEdgeLabels;
    document.getElementById('edgeLabelBtn').classList.toggle('active-ctrl',showEdgeLabels);
    rebuildColors();
  };
  document.getElementById('nodeInfoClose').onclick=()=>document.getElementById('nodeInfoPanel').style.display='none';
}

// ── Node info panel ────────────────────────────────────────────────────────────
function showNodeInfo(node,edges,nodes){
  const panel=document.getElementById('nodeInfoPanel');
  const title=document.getElementById('nodeInfoTitle');
  const body =document.getElementById('nodeInfoBody');
  title.textContent=node.label;
  const connCount=[...new Set(edges.filter(e=>e.from===node.id||e.to===node.id).map(e=>e.from===node.id?e.to:e.from))].length;
  const props={...node.properties, connections:connCount, type:node.type, score:node.score};
  body.innerHTML=Object.entries(props).map(([k,v])=>
    `<div class="node-info-row"><span class="prop-key">${k}</span><span class="prop-val">${v}</span></div>`
  ).join('');
  panel.style.display='block';
}

// ── Table view ────────────────────────────────────────────────────────────────
function renderTable(nodes, edges){
  const tbody=document.getElementById('graphTableBody');
  const maxScore=Math.max(...nodes.map(n=>n.score),0.001);
  tbody.innerHTML=nodes.map(n=>{
    const connCount=edges.filter(e=>e.from===n.id||e.to===n.id).length;
    const pct=Math.round((n.score/maxScore)*100);
    const clusterCols=['#e8a0a0','#b5a8d4','#90c9b8','#f0b897','#95bfe0','#e8d48a'];
    const clrDot = n.cluster!==null && n.cluster!==undefined ? `<span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${clusterCols[n.cluster%clusterCols.length]};margin-right:5px"></span>` : '';
    return `<tr>
      <td><strong>${esc(n.label)}</strong></td>
      <td><span class="table-type-badge table-type-${n.type}">${n.type}</span></td>
      <td>${clrDot}${n.cluster!==null&&n.cluster!==undefined?`Cluster ${n.cluster+1}`:'—'}</td>
      <td><div style="font-size:0.72rem;color:var(--text-muted)">${n.score}</div><div class="score-bar"><div class="score-fill" style="width:${pct}%"></div></div></td>
      <td style="font-weight:600;color:var(--text-secondary)">${connCount}</td>
    </tr>`;
  }).join('');
}

// ── Keywords ──────────────────────────────────────────────────────────────────
function renderKeywords(kws){
  const area=document.getElementById('keywordsArea');
  area.innerHTML='';
  kws.forEach((kw,i)=>{
    const chip=document.createElement('span');
    chip.className='keyword-chip';
    chip.textContent=kw.replace(/_/g,' ');
    chip.style.animationDelay=`${i*30}ms`;
    area.appendChild(chip);
  });
}

// ── Section legend ────────────────────────────────────────────────────────────
function renderLegend(sections){
  const leg=document.getElementById('graphLegend');
  if(!leg||!sections||!sections.length){ if(leg)leg.style.display='none'; return; }
  const cols=['#e8a0a0','#b5a8d4','#90c9b8','#f0b897','#95bfe0','#e8d48a'];
  leg.innerHTML=sections.map((s,i)=>`<span class="legend-item"><span class="legend-dot" style="background:${cols[i%cols.length]}"></span>${esc(s)}</span>`).join('');
  leg.style.display='flex';
}

// ── View toggle ───────────────────────────────────────────────────────────────
document.getElementById('viewNetworkBtn').addEventListener('click',()=>{
  document.getElementById('graphNetworkView').style.display='block';
  document.getElementById('graphTableView').style.display='none';
  document.getElementById('viewNetworkBtn').classList.add('active');
  document.getElementById('viewTableBtn').classList.remove('active');
  if(network) setTimeout(()=>network.fit({animation:true}),50);
});
document.getElementById('viewTableBtn').addEventListener('click',()=>{
  document.getElementById('graphNetworkView').style.display='none';
  document.getElementById('graphTableView').style.display='block';
  document.getElementById('viewTableBtn').classList.add('active');
  document.getElementById('viewNetworkBtn').classList.remove('active');
  if(_nodes&&_edges) renderTable(_nodes,_edges);
});

// ── Generate ──────────────────────────────────────────────────────────────────
document.getElementById('generateBtn').addEventListener('click',async()=>{
  const content=noteContent.value.trim();
  const title=document.getElementById('noteTitle').value.trim();
  if(content.length<20){ toast('Please write at least 20 characters.','error'); return; }
  const btn=document.getElementById('generateBtn');
  btn.classList.add('loading'); btn.disabled=true;
  try{
    const d=await(await fetch('/api/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({content,title})})).json();
    if(d.success){
      currentGraphId=d.graph_id; currentGraphData=d;
      document.getElementById('currentGraphTitle').textContent=d.title;
      renderKeywords(d.keywords);
      renderGraph(d.nodes,d.edges);
      renderLegend(d.sections);
      renderTable(d.nodes,d.edges);
      document.getElementById('keywordsPanel').style.display='block';
      document.getElementById('graphPanel').style.display='block';
      document.getElementById('keywordCount').textContent=`${d.keywords.length} concepts`;
      document.getElementById('graphMeta').textContent=`${d.nodes.length} nodes · ${d.edges.length} edges · ${(d.sections||[]).length} clusters`;
      document.getElementById('exportBtn').style.display='flex';
      // Switch to network view
      document.getElementById('graphNetworkView').style.display='block';
      document.getElementById('graphTableView').style.display='none';
      document.getElementById('viewNetworkBtn').classList.add('active');
      document.getElementById('viewTableBtn').classList.remove('active');
      await fetchGraphs();
      toast(`"${d.title}" generated — ${d.nodes.length} nodes!`,'success');
      document.getElementById('graphPanel').scrollIntoView({behavior:'smooth',block:'nearest'});
    } else { toast(d.message||'Generation failed','error'); }
  }catch(e){ toast('Network error','error'); }
  finally{ btn.classList.remove('loading'); btn.disabled=false; }
});

// ── Load graph ────────────────────────────────────────────────────────────────
async function loadGraph(id){
  try{
    const d=await(await fetch(`/api/graphs/${id}`)).json();
    if(d.success){
      currentGraphId=d.id; currentGraphData=d;
      document.getElementById('noteTitle').value=d.title;
      noteContent.value=d.content;
      const n=d.content.length;
      document.getElementById('charCount').textContent=`${n.toLocaleString()} chars`;
      document.getElementById('charCountHeader').textContent=`${n.toLocaleString()} chars`;
      document.getElementById('currentGraphTitle').textContent=d.title;
      renderKeywords(d.keywords);
      renderGraph(d.nodes,d.edges);
      renderTable(d.nodes,d.edges);
      document.getElementById('keywordsPanel').style.display='block';
      document.getElementById('graphPanel').style.display='block';
      document.getElementById('keywordCount').textContent=`${d.keywords.length} concepts`;
      document.getElementById('graphMeta').textContent=`${d.nodes.length} nodes · ${d.edges.length} edges`;
      document.getElementById('exportBtn').style.display='flex';
      document.getElementById('graphNetworkView').style.display='block';
      document.getElementById('graphTableView').style.display='none';
      document.getElementById('viewNetworkBtn').classList.add('active');
      document.getElementById('viewTableBtn').classList.remove('active');
      document.querySelectorAll('.graph-item').forEach(el=>el.classList.toggle('active',parseInt(el.dataset.id)===id));
      document.getElementById('graphPanel').scrollIntoView({behavior:'smooth',block:'nearest'});
    }
  }catch(e){ toast('Failed to load graph','error'); }
}

// ── Delete graph ───────────────────────────────────────────────────────────────
async function deleteGraph(id){
  if(!confirm('Delete this graph?')) return;
  await fetch(`/api/graphs/${id}`,{method:'DELETE'});
  if(currentGraphId===id){
    currentGraphId=null; currentGraphData=null;
    document.getElementById('noteTitle').value='';
    noteContent.value='';
    document.getElementById('charCount').textContent='0 chars';
    document.getElementById('charCountHeader').textContent='0 chars';
    ['keywordsPanel','graphPanel'].forEach(id=>document.getElementById(id).style.display='none');
    document.getElementById('currentGraphTitle').textContent='New Graph';
    document.getElementById('exportBtn').style.display='none';
    if(network){ network.destroy(); network=null; _nodes=null; _edges=null; }
  }
  await fetchGraphs(); toast('Graph deleted','info');
}

// ── New graph ─────────────────────────────────────────────────────────────────
document.getElementById('newGraphBtn').addEventListener('click',()=>{
  currentGraphId=null; currentGraphData=null;
  document.getElementById('noteTitle').value='';
  noteContent.value='';
  document.getElementById('charCount').textContent='0 chars';
  document.getElementById('charCountHeader').textContent='0 chars';
  ['keywordsPanel','graphPanel'].forEach(id=>document.getElementById(id).style.display='none');
  document.getElementById('currentGraphTitle').textContent='New Graph';
  document.getElementById('exportBtn').style.display='none';
  document.querySelectorAll('.graph-item').forEach(el=>el.classList.remove('active'));
  document.getElementById('nodeInfoPanel').style.display='none';
  if(network){ network.destroy(); network=null; _nodes=null; _edges=null; }
  document.getElementById('inputPanel').scrollIntoView({behavior:'smooth'});
  noteContent.focus();
});

// ── Chatbot ───────────────────────────────────────────────────────────────────
let chatOpen=false;
function openChat(){
  chatOpen=true;
  document.getElementById('chatPanel').classList.add('open');
  document.getElementById('chatInput').focus();
}
function closeChat(){
  chatOpen=false;
  document.getElementById('chatPanel').classList.remove('open');
}
document.getElementById('chatToggleBtn').addEventListener('click',()=>chatOpen?closeChat():openChat());
document.getElementById('chatCloseBtn').addEventListener('click',closeChat);

function addChatMsg(text,role){
  const msgs=document.getElementById('chatMessages');
  const div=document.createElement('div');
  div.className=`chat-msg ${role}`;
  const bubble=document.createElement('div');
  bubble.className='chat-bubble';
  // Convert markdown bold/italic
  bubble.innerHTML=text.replace(/\*\*(.*?)\*\*/g,'<strong>$1</strong>').replace(/\*(.*?)\*/g,'<em>$1</em>').replace(/\n/g,'<br>');
  div.appendChild(bubble);
  msgs.appendChild(div);
  msgs.scrollTop=msgs.scrollHeight;
}

function showTyping(){
  const msgs=document.getElementById('chatMessages');
  const div=document.createElement('div');
  div.className='chat-msg assistant'; div.id='typingIndicator';
  div.innerHTML=`<div class="chat-bubble"><div class="chat-typing"><span></span><span></span><span></span></div></div>`;
  msgs.appendChild(div); msgs.scrollTop=msgs.scrollHeight;
}
function hideTyping(){ const el=document.getElementById('typingIndicator'); if(el) el.remove(); }

async function sendChat(msg){
  if(!msg.trim()) return;
  addChatMsg(msg,'user');
  document.getElementById('chatSuggestions').style.display='none';
  showTyping();
  document.getElementById('chatStatus').textContent='Thinking…';
  try{
    const d=await(await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({message:msg,graph_id:currentGraphId})})).json();
    hideTyping();
    if(d.success){ addChatMsg(d.answer,'assistant'); }
    else { addChatMsg('Sorry, I encountered an error.','assistant'); }
  }catch(e){ hideTyping(); addChatMsg('Network error — please try again.','assistant'); }
  document.getElementById('chatStatus').textContent='Ask about your graph';
}

document.getElementById('chatSendBtn').addEventListener('click',()=>{
  const inp=document.getElementById('chatInput');
  const msg=inp.value.trim();
  if(msg){ sendChat(msg); inp.value=''; }
});
document.getElementById('chatInput').addEventListener('keydown',ev=>{
  if(ev.key==='Enter'&&!ev.shiftKey){ ev.preventDefault(); document.getElementById('chatSendBtn').click(); }
});
function sendSuggestion(text){ if(!chatOpen) openChat(); setTimeout(()=>sendChat(text),50); }

// ── Export ────────────────────────────────────────────────────────────────────
document.getElementById('exportBtn').addEventListener('click',()=>{
  document.getElementById('exportModal').style.display='flex';
});
function exportJSON(){
  if(!currentGraphData) return;
  const blob=new Blob([JSON.stringify({title:currentGraphData.title,nodes:_nodes,edges:_edges},null,2)],{type:'application/json'});
  dlBlob(blob,`${currentGraphData.title||'synapse-graph'}.json`);
  document.getElementById('exportModal').style.display='none';
}
function exportCSV(){
  if(!_nodes) return;
  const rows=['Concept,Type,Cluster,Score,Connections'];
  _nodes.forEach(n=>{
    const conn=(_edges||[]).filter(e=>e.from===n.id||e.to===n.id).length;
    rows.push(`"${n.label}","${n.type}",${n.cluster!==null?n.cluster+1:''},${n.score},${conn}`);
  });
  dlBlob(new Blob([rows.join('\n')],{type:'text/csv'}),`${currentGraphData?.title||'synapse'}-nodes.csv`);
  document.getElementById('exportModal').style.display='none';
}
function exportMarkdown(){
  if(!_nodes||!currentGraphData) return;
  const hub=_nodes.find(n=>n.type==='hub');
  const secs=_nodes.filter(n=>n.type==='section');
  let md=`# ${currentGraphData.title}\n\n`;
  md+=`**Central concept:** ${hub?hub.label:'—'}\n\n`;
  secs.forEach(s=>{
    md+=`## ${s.label}\n`;
    const leaves=_nodes.filter(n=>n.type==='leaf'&&n.cluster===s.cluster);
    leaves.forEach(l=>{ md+=`- ${l.label}\n`; });
    md+='\n';
  });
  md+=`---\n*Generated by Synapse — ${new Date().toLocaleDateString()}*\n`;
  dlBlob(new Blob([md],{type:'text/markdown'}),`${currentGraphData.title||'synapse'}.md`);
  document.getElementById('exportModal').style.display='none';
}
function dlBlob(blob,filename){
  const a=document.createElement('a'); a.href=URL.createObjectURL(blob);
  a.download=filename; a.click(); URL.revokeObjectURL(a.href);
}

// ── Init ──────────────────────────────────────────────────────────────────────
fetchGraphs();
