const icons={library:'<path d="M3 5h4v14H3zm7 0h3v14h-3zm5 1 3-1 4 13-3 1z"/>',car:'<path d="m5 11 2-5h10l2 5m-15 0h16v7H4zm2 7v2m12-2v2m-11-6h1m8 0h1"/>',flag:'<path d="M5 21V3m1 2c5-4 8 4 14 0v9c-6 4-9-4-14 0"/>',play:'<path d="m7 4 13 8-13 8z" fill="currentColor" stroke="none"/>',pause:'<path d="M7 5v14m10-14v14" stroke-width="4"/>',x:'<path d="m5 5 14 14m0-14L5 19"/>',terminal:'<rect x="2" y="4" width="20" height="16" rx="3"/><path d="m6 8 4 4-4 4m7 0h4"/>',save:'<path d="M4 3h13l3 3v15H4zm4 0v7h8V3m-8 18v-7h8v7"/>',center:'<circle cx="12" cy="12" r="6"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4"/>'};
export const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const extra = {close:icons.x,barrier:'<path d="M3 9h18v6H3zm2 6v5m14-5v5M6 9l-3 4m9-4-4 6m10-6-4 6"/>',objects:'<circle cx="8" cy="7" r="3"/><path d="M2 20v-4a6 6 0 0 1 10-4m2 1h7v7h-7z"/>',term:'<path d="M3 4h18v16H3zM6 8l4 4-4 4m7 0h5"/>',fit:'<path d="M3 9V3h6m6 0h6v6m0 6v6h-6M9 21H3v-6"/>',focus:'<circle cx="12" cy="12" r="7"/><path d="M12 1v6m0 10v6M1 12h6m10 0h6"/>',person:'<circle cx="13" cy="4" r="2"/><path d="m6 12 4-5 4 1 4 5m-6-4-2 6 4 6m-4-6-5 6"/>'};
export function icon(name) {
  return '<svg aria-hidden="true" viewBox="0 0 24 24">'+(icons[name]||extra[name]||icons.close)+'</svg>';
}
export function button(action, label, attributes='') {
  return '<button type="button" data-act="'+esc(action)+'" aria-label="'+esc(label)+'" '+attributes+'>'+esc(label)+'</button>';
}
export function control(node, label, reason='') {
  node.setAttribute('aria-label',label);
  node.dataset.tip=reason || label;
  if(node.getAttribute('aria-describedby')==='tip')document.getElementById('tip').textContent=node.dataset.tip;
  node.setAttribute('aria-disabled',String(Boolean(reason)));
}
export function installTips() {
  let owner;
  const tip=document.getElementById('tip');
  const hide=()=>{owner?.removeAttribute('aria-describedby');owner=null;tip.hidden=true;};
  function show(node) {
    hide();
    if (!node) return;
    owner=node;
    const dialog=node.closest('dialog');
    (dialog||document.body).append(tip);
    tip.textContent=node.dataset.tip||node.getAttribute('aria-label')||node.textContent.trim();
    tip.hidden=false;
    node.setAttribute('aria-describedby','tip');
    const r=node.getBoundingClientRect(),w=tip.offsetWidth,h=tip.offsetHeight;
    tip.style.left=Math.max(4,Math.min(innerWidth-w-4,r.left+(r.width-w)/2))+'px';
    tip.style.top=(r.bottom+h+10<innerHeight?r.bottom+5:Math.max(4,r.top-h-5))+'px';
  }
  for (const event of ['pointerover','focusin']) document.addEventListener(event,e=>{
    const n=e.target.closest?.('button');if(n!==owner)show(n);
  });
  for(const event of ['pointerout','focusout']) document.addEventListener(event,e=>{
    if(owner && e.target.closest?.('button')===owner && !owner.contains(e.relatedTarget))hide();
  });
  document.addEventListener('click',()=>{if(owner&&!owner.isConnected)hide();});
  document.addEventListener('scroll',hide,true);
}
export const issueText=r=>[r.error_code, r.message||r.detail].filter(Boolean).join(' · ');
export async function api(path, data) {
  const options={cache:'no-store',signal:AbortSignal.timeout(data?.action==='library_open'?300000:data?20000:5000)};
  if(data) Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
  const response=await fetch(path,options);
  const result=await response.json();
  if(!response.ok || result.accepted===false || result.error) {
    const error=Error(issueText(result)||result.error||'服务拒绝操作');
    error.status=response.status;
    throw error;
  }
  return result;
}
