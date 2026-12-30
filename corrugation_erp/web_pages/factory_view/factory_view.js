(()=>{
/* ============================================================ helpers */
const $=(s,r=document)=>r.querySelector(s),esc=v=>String(v??"").replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const n=(v,d=0)=>Number(v||0).toLocaleString("en-IN",{maximumFractionDigits:d});
const kg=v=>Math.abs(v)>=1000?n(v/1000,1)+" t":n(v,0)+" kg";
const slug=t=>t.toLowerCase().replace(/ /g,"-");
const doc=(t,name,label)=>name?`<a href="/desk/${slug(t)}/${encodeURIComponent(name)}" target="_blank" rel="noopener">${esc(label||name)}</a>`:"";
const list=(t,label)=>`<a href="/desk/${slug(t)}" target="_blank" rel="noopener">${esc(label||t)}</a>`;
const when=s=>s?new Date(String(s).replace(" ","T")):null;
const day=s=>s?when(String(s).length<=10?s+"T00:00":s).toLocaleDateString("en-IN",{day:"numeric",month:"short"}):"";
const dt=s=>s?when(s).toLocaleString("en-IN",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",hour12:false}):"";
const daysTo=s=>s?Math.round((when(s+"T00:00")-when(TODAY+"T00:00"))/864e5):null;
const cut=(s,k)=>{s=String(s??"");return s.length>k?s.slice(0,k-1)+"…":s};
const sum=(a,f)=>a.reduce((t,x)=>t+(+f(x)||0),0);
const MOTION=!matchMedia("(prefers-reduced-motion: reduce)").matches;
let TODAY="",DATA=null,OPEN=null;

const ST={running:{l:"Running",c:"var(--ok)",i:"▶"},queued:{l:"Jobs waiting",c:"var(--blue)",i:"≡"},idle:{l:"Idle",c:"var(--idle)",i:"–"},problem:{l:"Problem",c:"var(--bad)",i:"!"},maintenance:{l:"Maintenance",c:"var(--warn)",i:"⚠",k:"#0b0b0b"}};
const stTag=s=>{const m=ST[s];return`<span class="st"><i style="background:${m.c};color:${m.k||"#fff"}">${m.i}</i>${m.l}</span>`};
const LV={critical:{l:"Critical",c:"var(--bad)",i:"!"},serious:{l:"Serious",c:"var(--serious)",i:"▲",k:"#0b0b0b"},warning:{l:"Warning",c:"var(--warn)",i:"⚠",k:"#0b0b0b"},info:{l:"Info",c:"var(--blue)",i:"i"}};

async function api(m,a={}){const r=await fetch(`/api/method/corrugation_erp.factory_view.${m}?`+new URLSearchParams(a),{headers:{Accept:"application/json"}});
 const j=await r.json().catch(()=>({}));if(r.status===403&&/(^|; )user_id=Guest/.test(document.cookie)){location.href="/login?redirect-to="+encodeURIComponent(location.pathname+location.search);return new Promise(()=>{})}if(!r.ok){let t="";try{t=JSON.parse(JSON.parse(j._server_messages)[0]).message}catch{}throw Error(t.replace(/<[^>]*>/g,"")||"The server did not answer. Try Refresh.")}return j.message}

/* ============================================================ derive */
const KINDS=[["facer","facer"],["corrugat","corr"],["flute","corr"],["past","paste"],["lamin","paste"],["press","press"],["dry","press"],["print","print"],["flexo","print"],["rotary","cut"],["crease","cut"],["cut","cut"],["slot","slot"],["die","die"],["punch","die"],["stitch","stitch"],["glu","glue"],["fold","glue"],["inspect","qc"],["qc","qc"],["quality","qc"],["strap","strap"],["bundl","strap"],["pack","strap"]];
const ORDER=["corr","facer","paste","press","print","cut","slot","die","other","stitch","glue","qc","strap"];
const kindOf=m=>{const s=(m.operations.join(" ")+" "+m.name).toLowerCase();for(const[k,v]of KINDS)if(s.includes(k))return v;return"other"};
const hallOf=k=>k==="corr"||k==="facer"?"corr":["stitch","glue","qc","strap"].includes(k)?"fin":"conv";

function derive(d){
 const S=d.stores||{rows:[],roles:{},warehouses:[]},rows=S.rows,R=S.roles||{},rej=new Set((S.warehouses||[]).filter(w=>w.is_rejected_warehouse).map(w=>w.name));
 const is=(w,role,words)=>w===R[role]||words.some(x=>w.toLowerCase().includes(x));
 const pick=f=>rows.filter(r=>f(r.warehouse,r));
 const g={
  fg:pick(w=>!rej.has(w)&&is(w,"fg",["godown","finished"])),
  scrap:pick(w=>is(w,"scrap",["scrap","bale"])),
  glue:pick((w,r)=>r.item_code===S.glue_item||w.toLowerCase().includes("glue")),
  chem:pick(w=>/chemical|consumable/i.test(w)||(/^stores/i.test(w)&&!w.includes("Reel"))),
  rejected:pick(w=>rej.has(w)),
  wip:pick(w=>is(w,"wip",["wip","work in progress"])),
 };
 const M=(d.machines||[]).map(m=>({...m,operations:m.operations||[],running:m.running||[],jobs:m.jobs||[],recent:m.recent||[]})).map(m=>({...m,kind:kindOf(m)}));M.forEach(m=>m.hall=hallOf(m.kind));
 M.sort((a,b)=>ORDER.indexOf(a.kind)-ORDER.indexOf(b.kind)||a.name.localeCompare(b.name));
 return {...g,M,reels:d.reels||[]};
}

function alerts(d,x){
 const A=[],add=(lv,text,link)=>A.push({lv,text,link});
 x.M.filter(m=>m.state==="problem").forEach(m=>add("critical",`${m.name}: ${m.msg_failed?`${m.msg_failed} machine message${m.msg_failed>1?"s":""} failed in the last 7 days`:"marked as Problem"}`,m.msg_failed?list("Machine Interface Log","Machine log"):doc("Workstation",m.name)));
 const o=d.orders;if(o){o.sales_orders.filter(s=>s.late).forEach(s=>add("serious",`${s.name} for ${s.customer} was due ${day(s.delivery_date)}; ${n(s.qty-s.delivered)} boxes still to deliver`,doc("Sales Order",s.name)));
  o.work_orders.filter(w=>w.status==="Not Started"&&w.planned_start_date&&when(w.planned_start_date)<new Date(Date.now()-864e5)).forEach(w=>add("warning",`${w.name} (${w.item_name||w.production_item}) was planned to start ${day(w.planned_start_date)} and has not started`,doc("Work Order",w.name)));
  if(o.material_requests)add("info",`${o.material_requests} material request${o.material_requests>1?"s are":" is"} waiting for a purchase order`,list("Material Request"))}
 d.scrap?.actions.forEach(w=>add("serious",`Wastage above target on ${w.workstation}: ${n(w.wastage_percent,1)}% against ${n(w.target_percent,1)}%, action still open`,doc("Production Wastage",w.name)));
 (d.glue||[]).filter(b=>b.quality_result==="Deviation"&&b.docstatus<2).forEach(b=>add("warning",`Glue batch ${b.name} is outside limits${b.docstatus===0?" and not yet submitted":""}`,doc("Glue Batch",b.name)));
 d.quality?.fifo?.forEach(f=>add("warning",`FIFO exception waiting for approval: ${f.selected_batch} picked before ${f.oldest_batch}`,doc("FIFO Exception",f.name)));
 d.quality?.rejected.forEach(q=>add("serious",`Inspection rejected: ${q.item_name||q.item_code} (${q.inspection_type}) on ${day(q.report_date)}`,doc("Quality Inspection",q.name)));
 d.quality?.issues?.forEach(i=>add("serious",`Customer complaint open: ${i.subject}${i.corr_defect_category?` (${i.corr_defect_category})`:""}`,doc("Issue",i.name)));
 x.reels.filter(r=>r.quality==="Hold"||r.quality==="Rejected").forEach(r=>add(r.quality==="Rejected"?"critical":"warning",`Reel ${r.batch_no} is on ${r.quality}: ${kg(r.qty)} in stock`,doc("Batch",r.batch_no)));
 const old=x.reels.filter(r=>r.age>60);if(old.length)add("warning",`${old.length} reel${old.length>1?"s are":" is"} older than 60 days (${kg(sum(old,r=>r.qty))}). Use them first.`,"");
 x.chem.filter(r=>r.reorder>0&&r.qty<r.reorder).forEach(r=>add("serious",`${r.item_name} is below its reorder level: ${n(r.qty,1)} ${r.uom} left, reorder at ${n(r.reorder)}`,doc("Item",r.item_code)));
 (d.tools||[]).forEach(t=>{const pct=t.life_impressions?t.used_impressions/t.life_impressions:0;if(t.next_maintenance_at&&t.used_impressions>=t.next_maintenance_at)add("warning",`${t.tool_type} ${t.name} is due for maintenance (${n(t.used_impressions)} impressions)`,doc("Plate and Die",t.name));else if(pct>=.9)add("warning",`${t.tool_type} ${t.name} has used ${n(pct*100)}% of its life`,doc("Plate and Die",t.name));if(t.status==="Under Maintenance")add("info",`${t.tool_type} ${t.name} is under maintenance`,doc("Plate and Die",t.name))});
 const DOCS=[["corr_rc_upto","RC"],["corr_insurance_upto","insurance"],["corr_fitness_upto","fitness"],["corr_permit_upto","permit"],["corr_puc_upto","pollution certificate"]];
 (d.fleet||[]).forEach(v=>DOCS.forEach(([f,l])=>{const k=daysTo(v[f]);if(k!==null&&k<0)add("critical",`Vehicle ${v.name}: ${l} expired on ${day(v[f])}`,doc("Vehicle",v.name));else if(k!==null&&k<=30)add("warning",`Vehicle ${v.name}: ${l} expires in ${k} day${k===1?"":"s"}`,doc("Vehicle",v.name))}));
 d.gate?.inside.forEach(g=>{const h=(Date.now()-when(g.in_time))/36e5;if(h>4)add("warning",`${g.vehicle_no} has been inside the gate for ${n(h,0)} hours (${g.purpose})`,doc("Vehicle Gate Entry",g.name))});
 (d.purchase||[]).filter(p=>p.schedule_date&&daysTo(p.schedule_date)<0).forEach(p=>add("warning",`${p.name} from ${p.supplier} was due ${day(p.schedule_date)}; ${n(p.per_received,1)}% received`,doc("Purchase Order",p.name)));
 x.M.filter(m=>m.msg_queued).forEach(m=>add("info",`${m.msg_queued} job${m.msg_queued>1?"s":""} queued for ${m.name} and not yet picked up by the machine`,list("Machine Interface Log","Machine log")));
 const rank={critical:0,serious:1,warning:2,info:3};return A.sort((a,b)=>rank[a.lv]-rank[b.lv]);
}

/* ============================================================ floor plan drawing */
const W=1600,H=900;
const Z={
 gate:[20,20,250,130,"Gate and weighbridge"],glue:[290,20,170,130,"Glue kitchen"],office:[480,20,400,130,"Office and planning"],lab:[900,20,270,130,"Quality lab"],tools:[1190,20,120,130,"Tool room"],fleet:[1330,20,250,130,"Vehicles"],
 reels:[20,170,250,480,"Paper reel store"],corr:[290,170,1020,220,"Corrugation"],dispatch:[1330,170,250,700,"Dispatch bay"],
 conv:[290,410,1020,220,"Printing and converting"],
 chem:[20,670,250,200,"Chemical store"],scrap:[290,650,290,220,"Scrap yard"],fin:[600,650,510,220,"Finishing and packing"],fg:[1130,650,180,220,"Box godown"],
};
const T=(x,y,s,o={})=>`<text x="${x}" y="${y}" font-size="${o.fs||14}"${o.a?` text-anchor="${o.a}"`:""}${o.w?` font-weight="${o.w}"`:""}${o.c?` class="${o.c}"`:""}${o.fill?` style="fill:${o.fill}"`:""}>${esc(s)}</text>`;
const lamp=(x,y,s,r=9)=>{const m=ST[s];return`<circle cx="${x}" cy="${y}" r="${r}" fill="${m.c}"/><text x="${x}" y="${y+r*.42}" font-size="${r*1.15}" text-anchor="middle" style="fill:${m.k||"#fff"};pointer-events:none">${m.i}</text>`};
const zone=(k,inner,stat="")=>{const[x,y,w,h,t]=Z[k];return`<g class="zone${OPEN&&OPEN.z===k?" sel":""}" data-z="${k}" tabindex="0" role="button" aria-label="${esc(t)}, open details"><rect class="zr" x="${x}" y="${y}" width="${w}" height="${h}" rx="8"/>${T(x+12,y+22,t,{w:650,fs:15})}${stat?T(x+w-12,y+22,stat,{a:"end",c:"s",fs:13}):""}${inner}</g>`};
const tipA=(v,l)=>`class="mk" data-v="${esc(v)}" data-l="${esc(l)}"`;
const arrow=(x1,y1,x2,y2,c="var(--kline)",dash=false)=>`<line class="flow" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${c}" stroke-width="4" ${dash?'stroke-dasharray="5 5"':""} marker-end="url(#fv-ah)" style="color:${c}"/>`;
const reel=(x,y,r,ring="var(--kline)",fill="var(--kraft)")=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" stroke="${ring}" stroke-width="${ring==="var(--kline)"?1:3}"/><circle cx="${x}" cy="${y}" r="${r*.6}" fill="none" stroke="var(--kline)" opacity=".35"/><circle cx="${x}" cy="${y}" r="${Math.max(2,r*.25)}" fill="var(--zone)" stroke="var(--kline)"/>`;
const truck=(x,y,len,label,st,load)=>{const c=st==="In Transit"?"var(--blue)":st==="Completed"?"var(--idle)":"var(--steel)";
 return`<g ${tipA(label,`${st}${load?`, load ${load}`:""}`)}><rect x="${x}" y="${y}" width="${len}" height="34" rx="3" fill="var(--glass)" stroke="var(--steel2)"/><rect x="${x+len+2}" y="${y+3}" width="26" height="28" rx="5" fill="${c}" stroke="var(--steel2)"/><rect x="${x+len+18}" y="${y+7}" width="6" height="20" rx="2" fill="var(--zone)" opacity=".8"/>${[0,1,2].map(i=>`<rect x="${x+8+i*(len-30)/2}" y="${y+8}" width="18" height="18" fill="var(--kraft)" stroke="var(--kline)"/>`).join("")}</g>`};

/* machine drawn from above inside a slot */
function machine(m,x,y,w,dir){
 const bw=Math.min(w-22,m.kind==="corr"?Math.max(w-22,0):150),bx=x+(w-bw)/2,by=y+56,bh=60,cx=bx+bw/2,cy=by+bh/2,live=m.state==="running";
 const roll=(px,py,r=9)=>`<circle cx="${px}" cy="${py}" r="${r}" fill="var(--steel)" stroke="var(--steel2)"/>`;
 const wave=(x0,y0,len,a=6,p=12)=>{let s=`M${x0} ${y0}`;for(let i=0;i<len/p;i++)s+=`q${p/4} ${-a} ${p/2} 0t${p/2} 0`;return`<path d="${s}" stroke="var(--kline)" fill="none" stroke-width="1.8"/>`};
 const sheet=(px,py,sw=26,sh=20)=>`<rect x="${px}" y="${py}" width="${sw}" height="${sh}" fill="var(--kraft)" stroke="var(--kline)"/>`;
 const art={
  corr:()=>reel(bx+16,cy-12,12)+reel(bx+16,cy+14,12,"var(--kline)","var(--kraft3)")+roll(bx+52,cy-10,10)+roll(bx+52,cy+12,8)+wave(bx+70,cy-6,bw-100)+wave(bx+70,cy+8,bw-100)+`<rect x="${bx+bw-26}" y="${by+10}" width="18" height="${bh-20}" fill="var(--steel)" stroke="var(--steel2)"/>`,
  facer:()=>reel(bx+18,cy,13)+roll(bx+50,cy-8,9)+roll(bx+50,cy+10,7)+wave(bx+64,cy,bw-76),
  paste:()=>sheet(cx-26,cy-14,40,26)+`<rect x="${cx-12}" y="${cy-8}" width="40" height="26" fill="var(--kraft3)" stroke="var(--kline)"/><path d="M${cx-30} ${cy+20}h60" stroke="var(--blue)" stroke-width="3" stroke-dasharray="4 3"/>`,
  press:()=>[0,1,2,3].map(i=>sheet(cx-24+i*3,cy-18+i*7,46,14)).join("")+`<rect x="${cx-32}" y="${by+4}" width="64" height="6" fill="var(--steel2)"/>`,
  print:()=>[["var(--blue)",-26],["var(--orange)",0],["var(--ink)",26]].map(([c,dx])=>`<circle cx="${cx+dx}" cy="${cy}" r="11" fill="var(--zone)" stroke="var(--steel2)"/><circle cx="${cx+dx}" cy="${cy}" r="6" fill="${c}"/>`).join(""),
  cut:()=>roll(cx,cy-8,14)+roll(cx,cy+14,9)+`<path d="M${cx-34} ${cy-8}h68" stroke="var(--ink)" stroke-width="1.5" stroke-dasharray="3 3"/>`,
  slot:()=>sheet(cx-28,cy-14,56,28)+[0,1,2].map(i=>`<path d="M${cx-14+i*14} ${cy-14}v9M${cx-14+i*14} ${cy+14}v-9" stroke="var(--ink)" stroke-width="2"/>`).join(""),
  die:()=>`<rect x="${cx-30}" y="${cy-20}" width="60" height="40" rx="3" fill="var(--steel)" stroke="var(--steel2)"/><path d="M${cx-18} ${cy-10}h36v20h-36z" fill="var(--kraft)" stroke="var(--ink)" stroke-dasharray="3 2"/>`,
  stitch:()=>sheet(cx-30,cy-12,60,24)+`<path d="M${cx-24} ${cy}l6-6 6 6 6-6 6 6 6-6 6 6 6-6" stroke="var(--ink)" fill="none" stroke-width="1.8"/>`,
  glue:()=>`<path d="M${cx-34} ${cy+14}l14-28h40l14 28z" fill="var(--kraft)" stroke="var(--kline)"/><path d="M${cx-20} ${cy}h40" stroke="var(--blue)" stroke-width="3" stroke-dasharray="2 4"/>`,
  qc:()=>sheet(cx-30,cy-10,38,26)+`<circle cx="${cx+10}" cy="${cy-2}" r="13" fill="var(--glass)" fill-opacity=".85" stroke="var(--steel2)" stroke-width="3"/><path d="M${cx+19} ${cy+8}l10 10" stroke="var(--steel2)" stroke-width="4" stroke-linecap="round"/>`,
  strap:()=>[0,1,2].map(i=>sheet(cx-26,cy-16+i*10,52,10)).join("")+`<path d="M${cx-10} ${cy-20}v38M${cx+10} ${cy-20}v38" stroke="var(--blue)" stroke-width="3"/>`,
  other:()=>roll(cx-16,cy)+roll(cx+16,cy)};
 const job=m.running[0]||m.jobs[0],top=m.jobs[0],pct=top&&top.for_quantity?Math.min(1,top.total_completed_qty/top.for_quantity):0;
 const wpct=m.waste_input_kg?m.waste_kg/m.waste_input_kg*100:null,over=wpct!==null&&m.target&&wpct>m.target;
 const chars=Math.max(10,Math.floor(w/8.2)),lines=[];
 if(m.open_jobs)lines.push(`${n(m.open_qty)} to make`,`${m.open_jobs} open job${m.open_jobs>1?"s":""}`);else lines.push("No open jobs",m.done_qty?`${n(m.done_qty)} made, ${DATA.days} d`:"");
 if(wpct!==null)lines.push(`Waste ${n(wpct,1)}%${m.target?` (${n(m.target,1)}%)`:""}${over?" ▲":""}`);
 const sheets=live&&MOTION?[0,1,2].map(i=>`<rect y="${cy-5}" width="12" height="10" fill="var(--kraft)" stroke="var(--kline)"><animate attributeName="x" from="${dir>0?bx:bx+bw-12}" to="${dir>0?bx+bw-12:bx}" dur="3s" begin="${-i}s" repeatCount="indefinite"/></rect>`).join(""):"";
 return`<g class="mach${live?" live":""}" data-ws="${esc(m.name)}" tabindex="0" role="button" aria-label="${esc(m.name)}, ${ST[m.state].l}">
 <rect x="${x+4}" y="${y+32}" width="${w-8}" height="${184}" rx="6" fill="transparent"/>
 ${T(x+w/2,y+48,cut(m.name,chars),{a:"middle",w:600,fs:13})}
 <rect class="body" x="${bx}" y="${by}" width="${bw}" height="${bh}" rx="5" fill="var(--glass)" stroke="var(--steel2)" stroke-width="1.5"/>
 <line class="belt" x1="${bx-8}" y1="${by+bh+8}" x2="${bx+bw+8}" y2="${by+bh+8}" stroke="var(--kline)" stroke-width="2.5"/>
 ${(art[m.kind]||art.other)()}${sheets}${lamp(bx+bw-2,by+2,m.state)}
 ${T(x+w/2,by+bh+30,ST[m.state].l,{a:"middle",fs:13,w:600})}
 ${lines.map((l,i)=>T(x+w/2,by+bh+44+i*15,cut(l,chars+2),{a:"middle",fs:12,c:"s"})).join("")}
 ${top?`<rect x="${x+16}" y="${by+bh+86}" width="${w-32}" height="5" rx="2.5" fill="var(--waitbg)"/><rect x="${x+16}" y="${by+bh+86}" width="${Math.max(pct?3:0,(w-32)*pct)}" height="5" rx="2.5" fill="var(--blue)"/>`:""}
 </g>`}

function hall(k,ms,dir){const[x,y,w,h]=Z[k];if(!ms.length)return T(x+w/2,y+h/2,"No machines in this area",{a:"middle",c:"s"});
 const list=dir<0?[...ms].reverse():ms,sw=(w-16)/list.length;
 return list.map((m,i)=>machine(m,x+8+i*sw,y,sw,dir)).join("")}

function plan(d,x){
 const by=h=>x.M.filter(m=>m.hall===h),live=x.M.some(m=>m.state==="running");
 let g="";
 /* gate */
 {const[zx,zy,zw]=Z.gate,G=d.gate,inside=G?G.inside:[],rec=G?G.recent:[],today=rec.filter(r=>String(r.in_time).slice(0,10)===TODAY);
  const ins=today.filter(r=>r.direction==="Inward").length,outs=today.filter(r=>r.direction==="Outward").length,tat=rec.filter(r=>r.turnaround_minutes);
  let inner=`<rect x="${zx+12}" y="${zy+36}" width="96" height="40" rx="3" fill="var(--steel)" opacity=".35" stroke="var(--steel2)"/>${T(zx+60,zy+61,"weighbridge",{a:"middle",fs:11,c:"s"})}<path d="M${zx+116} ${zy+40}v36" stroke="var(--steel2)" stroke-width="4"/><path d="M${zx+116} ${zy+42}h52" stroke="var(--bad)" stroke-width="5" stroke-dasharray="8 6"/>`;
  inner+=inside.slice(0,2).map((v,i)=>`<g ${tipA(v.vehicle_no,`Inside since ${dt(v.in_time)}, ${v.purpose}`)}><rect x="${zx+128+i*58}" y="${zy+54}" width="34" height="20" rx="2" fill="var(--glass)" stroke="var(--steel2)"/><rect x="${zx+163+i*58}" y="${zy+56}" width="12" height="16" rx="3" fill="var(--blue)"/></g>`).join("");
  inner+=G?T(zx+12,zy+94,`Today: ${ins} in, ${outs} out · ${inside.length} inside now`,{fs:13})+T(zx+12,zy+109,`${d.days} d: ${rec.length} vehicles${tat.length?`, avg ${n(sum(tat,r=>r.turnaround_minutes)/tat.length)} min inside`:""}`,{fs:12,c:"s"}):T(zx+12,zy+100,"No access to gate entries",{c:"s",fs:13});
  if(d.purchase)inner+=T(zx+12,zy+123,`${d.purchase.length} purchase order${d.purchase.length===1?"":"s"} still to arrive`,{fs:12,c:"s"});
  g+=zone("gate",inner)}
 /* glue kitchen */
 {const[zx,zy]=Z.glue,B=d.glue||[],stock=sum(x.glue,r=>r.item_code===d.stores?.glue_item?r.qty:0)||sum(x.glue,r=>r.uom==="Kg"?r.qty:0),last=B.find(b=>b.docstatus===1),cap=Math.max(stock,...B.map(b=>b.actual_qty||0),1),f=Math.min(1,stock/cap);
  let inner=`<rect x="${zx+14}" y="${zy+36}" width="44" height="78" rx="8" fill="var(--glass)" stroke="var(--steel2)" stroke-width="1.5"/><rect x="${zx+16}" y="${zy+112-74*f}" width="40" height="${74*f}" rx="6" fill="var(--kraft3)"/><path d="M${zx+36} ${zy+114}v10h-10" stroke="var(--steel2)" stroke-width="3" fill="none"/>`;
  inner+=T(zx+70,zy+50,kg(stock),{fs:16,w:650})+T(zx+70,zy+66,"glue ready",{fs:12,c:"s"});
  inner+=last?T(zx+70,zy+88,`Last ${day(last.posting_date)}`,{fs:12})+T(zx+70,zy+104,`${n(last.actual_qty)} kg, ${last.viscosity?`visc ${n(last.viscosity)}`:""}`,{fs:12,c:"s"})+T(zx+70,zy+120,last.quality_result==="Deviation"?"▲ Deviation":"✓ In limits",{fs:12,w:600}):T(zx+70,zy+92,d.glue?"No batches yet":"No access",{fs:12,c:"s"});
  g+=zone("glue",inner)}
 /* office */
 {const[zx,zy,zw]=Z.office,o=d.orders,P=d.people;let inner="";
  if(o){const late=o.sales_orders.filter(s=>s.late).length,sent=sum(d.trend||[],t=>t.sent),steps=[["Box specs",o.specs??"–"],["Open quotes",o.quotations??"–"],["Open orders",o.sales_orders.length,late?`${late} late`:""],["Work orders",o.work_orders.length],["Samples out",o.samples??"–"]],bw=(zw-24-4*12)/5;
   inner=steps.map(([l,v,sub],i)=>{const bx=zx+12+i*(bw+12);return`<rect x="${bx}" y="${zy+32}" width="${bw}" height="56" rx="6" fill="var(--waitbg)"/>${T(bx+bw/2,zy+57,v,{a:"middle",fs:20,w:650})}${T(bx+bw/2,zy+78,sub||l,{a:"middle",fs:11.5,c:sub?"":"s",w:sub?650:null})}${i<4?`<path d="M${bx+bw+3} ${zy+60}l6 0" stroke="var(--axis)" stroke-width="2"/>`:""}`}).join("");
   inner+=T(zx+12,zy+106,`${o.draft_orders} draft order${o.draft_orders===1?"":"s"} · ${o.plans??0} production plan${o.plans===1?"":"s"} running`,{fs:12,c:"s"})+(P?T(zx+12,zy+122,`${P.active} staff${P.checked_in_today!=null?`, ${P.checked_in_today} checked in today`:""}`,{fs:12,c:"s"}):"")}
  else inner=T(zx+12,zy+70,"No access to sales orders",{c:"s"});
  g+=zone("office",inner)}
 /* quality lab */
 {const[zx,zy]=Z.lab,q=d.quality;let inner="";
  if(q){const acc=sum(q.inspections.filter(i=>i.status==="Accepted"),i=>i.n),rj=sum(q.inspections.filter(i=>i.status==="Rejected"),i=>i.n),rs=sum(x.rejected,r=>r.qty);
   inner=`<circle cx="${zx+34}" cy="${zy+66}" r="18" fill="var(--glass)" stroke="var(--steel2)" stroke-width="4"/><path d="M${zx+47} ${zy+79}l12 12" stroke="var(--steel2)" stroke-width="5" stroke-linecap="round"/>`+
   T(zx+76,zy+52,`${acc} passed · ${rj} rejected`,{fs:14,w:600})+T(zx+76,zy+70,`inspections in ${d.days} d`,{fs:12,c:"s"})+
   T(zx+76,zy+88,`${q.issues?q.issues.length:"–"} open complaint${q.issues?.length===1?"":"s"}`,{fs:12})+T(zx+76,zy+104,`${q.fifo?q.fifo.length:"–"} FIFO exception${q.fifo?.length===1?"":"s"} pending`,{fs:12})+T(zx+76,zy+120,rs?`${n(rs)} in rejected stock`:"Rejected stock empty",{fs:12,c:"s"})}
  else inner=T(zx+12,zy+70,"No access",{c:"s"});
  g+=zone("lab",inner)}
 /* tools */
 {const[zx,zy,zw]=Z.tools,t=d.tools||[];let inner=t.slice(0,4).map((p,i)=>{const f=p.life_impressions?Math.min(1,p.used_impressions/p.life_impressions):0,yy=zy+44+i*20;return`<g ${tipA(p.name,`${p.tool_type}, ${n(f*100)}% of life used, ${p.status}`)}><rect x="${zx+12}" y="${yy}" width="${zw-24}" height="8" rx="4" fill="var(--waitbg)"/><rect x="${zx+12}" y="${yy}" width="${Math.max(3,(zw-24)*f)}" height="8" rx="4" fill="${f>=.9?"var(--serious)":"var(--steel2)"}"/>${T(zx+12,yy+19,cut(p.name,13),{fs:10.5,c:"s"})}</g>`}).join("");
  inner+=T(zx+12,zy+124,d.tools?`${t.filter(p=>p.tool_type==="Printing Plate").length} plates, ${t.filter(p=>p.tool_type==="Cutting Die").length} dies`:"No access",{fs:12,c:"s"});
  g+=zone("tools",inner)}
 /* fleet */
 {const[zx,zy]=Z.fleet,F=d.fleet||[];let inner=F.slice(0,3).map((v,i)=>{const bad=["corr_rc_upto","corr_insurance_upto","corr_fitness_upto","corr_permit_upto","corr_puc_upto"].some(f=>{const k=daysTo(v[f]);return k!==null&&k<=30});return`<g ${tipA(v.name,`${v.corr_ownership||""} ${v.corr_vehicle_type||v.model||""}${v.corr_capacity_kg?`, ${kg(v.corr_capacity_kg)} capacity`:""}${bad?", papers expiring":""}`)}><rect x="${zx+12+i*78}" y="${zy+40}" width="46" height="26" rx="2" fill="var(--glass)" stroke="var(--steel2)"/><rect x="${zx+60+i*78}" y="${zy+43}" width="14" height="20" rx="3" fill="${bad?"var(--warn)":"var(--steel)"}"/>${T(zx+12+i*78,zy+82,cut(v.name,11),{fs:11})}${T(zx+12+i*78,zy+96,v.corr_ownership||"",{fs:11,c:"s"})}</g>`}).join("");
  inner+=T(zx+12,zy+122,d.fleet?`${F.length} vehicle${F.length===1?"":"s"} · ${F.filter(v=>v.corr_ownership==="Own").length} own, ${F.filter(v=>v.corr_ownership==="Hired").length} hired`:"No access",{fs:12,c:"s"});
  g+=zone("fleet",inner)}
 /* reels */
 {const[zx,zy,zw,zh]=Z.reels,Rl=x.reels,cols=4,cw=(zw-24)/cols,ch=58,rows=Math.floor((zh-110)/ch),cap=cols*rows,max=Math.max(...Rl.map(r=>r.qty),1);
  let inner=T(zx+12,zy+42,"Oldest first, from the top left",{fs:12,c:"s"});
  for(let i=0;i<cap;i++){const cx=zx+12+cw*(i%cols)+cw/2,cy=zy+76+ch*Math.floor(i/cols);inner+=`<circle cx="${cx}" cy="${cy}" r="17" fill="none" stroke="var(--zline)" stroke-dasharray="3 3"/>`;if(i%cols===0)inner+=`<line x1="${zx+12}" x2="${zx+zw-12}" y1="${cy+39}" y2="${cy+39}" stroke="var(--zline)"/>`}
  inner+=Rl.slice(0,cap).map((r,i)=>{const cx=zx+12+cw*(i%cols)+cw/2,cy=zy+76+ch*Math.floor(i/cols),rad=8+13*Math.sqrt(r.qty/max),ring=r.quality==="Rejected"?"var(--bad)":r.quality==="Hold"?"var(--warn)":r.age>60?"var(--serious)":r.age>30?"var(--warn)":"var(--kline)";
   return`<g ${tipA(kg(r.qty),`${r.batch_no}: ${r.gsm} GSM ${r.bf} BF, ${n(r.deckle)} mm. ${r.age!=null?`${r.age} days old`:"no inward date"}${r.location?`, rack ${r.location}`:""}${r.quality&&r.quality!=="Released"?`, ${r.quality}`:""}`)}>${reel(cx,cy,rad,ring)}${T(cx,cy+rad+12,r.location||cut(r.batch_no,8),{a:"middle",fs:10.5,c:"s"})}</g>`}).join("");
  if(Rl.length>cap)inner+=T(zx+zw/2,zy+zh-62,`+ ${Rl.length-cap} more reels`,{a:"middle",fs:12,c:"s"});
  inner+=d.reels?T(zx+12,zy+zh-36,`${kg(sum(Rl,r=>r.qty))} in ${Rl.length} reels`,{fs:15,w:650})+T(zx+12,zy+zh-16,Rl.length?`Oldest ${Math.max(...Rl.map(r=>r.age||0))} days · ${new Set(Rl.map(r=>r.gsm+"/"+r.bf)).size} grades`:"Store is empty",{fs:12,c:"s"}):T(zx+12,zy+80,"No access to reels",{c:"s"});
  g+=zone("reels",inner)}
 /* halls */
 const wip=sum(x.wip,r=>r.uom==="Kg"?r.qty:0);
 g+=zone("corr",hall("corr",by("corr"),1),`flow →   ${by("corr").filter(m=>m.state==="running").length} of ${by("corr").length} running`);
 g+=zone("conv",hall("conv",by("conv"),-1),`← flow   ${by("conv").filter(m=>m.state==="running").length} of ${by("conv").length} running${wip?` · ${kg(wip)} paper in WIP`:""}`);
 g+=zone("fin",hall("fin",by("fin"),1),`flow →   ${by("fin").filter(m=>m.state==="running").length} of ${by("fin").length} running`);
 /* scrap */
 {const[zx,zy,zw,zh]=Z.scrap,S=d.scrap,stock=sum(x.scrap,r=>r.uom==="Kg"?r.qty:0),wst=sum(x.M,m=>m.waste_kg);
  let inner=`<path d="M${zx+14} ${zy+120}l40-56 44 56z" fill="var(--kraft2)" stroke="var(--kline)"/><path d="M${zx+70} ${zy+120}l30-38 32 38z" fill="var(--kraft)" stroke="var(--kline)"/>`;
  const nb=Math.min(6,(S?.bales||[]).length);for(let i=0;i<nb;i++)inner+=`<rect x="${zx+150+(i%3)*36}" y="${zy+92-Math.floor(i/3)*28}" width="32" height="26" fill="var(--kraft3)" stroke="var(--kline)"/><path d="M${zx+158+(i%3)*36} ${zy+92-Math.floor(i/3)*28}v26M${zx+174+(i%3)*36} ${zy+92-Math.floor(i/3)*28}v26" stroke="var(--blue)" stroke-width="2"/>`;
  inner+=S?T(zx+12,zy+148,`${kg(wst)} waste weighed in ${d.days} d`,{fs:14,w:600})+(S.by_item.slice(0,2).map((s,i)=>T(zx+12,zy+168+i*17,`${s.label}: ${kg(s.kg)}`,{fs:12,c:"s"})).join(""))+T(zx+12,zy+zh-12,`${kg(stock)} in yard · ${S.bales.length} bale${S.bales.length===1?"":"s"} made`,{fs:12}):T(zx+12,zy+150,"No access to wastage",{c:"s"});
  g+=zone("scrap",inner)}
 /* godown */
 {const[zx,zy,zw,zh]=Z.fg,q=sum(x.fg,r=>r.qty),stacks=q>0?Math.min(8,Math.max(1,Math.ceil(Math.log10(q+1)*2))):0;let inner="";
  for(let i=0;i<stacks;i++){const sx=zx+16+(i%4)*38,sy=zy+96-Math.floor(i/4)*46;inner+=[0,1,2].map(j=>`<rect x="${sx}" y="${sy-j*13}" width="32" height="13" fill="${j%2?"var(--kraft3)":"var(--kraft)"}" stroke="var(--kline)"/>`).join("")+`<rect x="${sx-2}" y="${sy+13}" width="36" height="4" fill="var(--steel2)"/>`}
  if(!stacks)inner+=`<rect x="${zx+16}" y="${zy+50}" width="${zw-32}" height="70" rx="4" fill="none" stroke="var(--axis)" stroke-dasharray="6 5"/>`+T(zx+zw/2,zy+90,"Empty",{a:"middle",c:"s"});
  inner+=T(zx+12,zy+150,`${n(q)} boxes`,{fs:16,w:650})+T(zx+12,zy+168,`${new Set(x.fg.filter(r=>r.qty>0).map(r=>r.item_code)).size} box types in stock`,{fs:12,c:"s"});
  const ready=d.orders?sum(d.orders.sales_orders,s=>Math.max(0,Math.min(s.produced,s.qty)-s.delivered)):0;if(d.orders)inner+=T(zx+12,zy+188,`${n(ready)} made, not yet delivered`,{fs:12,c:"s"});
  g+=zone("fg",inner)}
 /* chemicals */
 {const[zx,zy,zw]=Z.chem,C=x.chem.filter(r=>r.qty>0).slice(0,5),max=Math.max(...C.map(r=>r.reorder>0?Math.max(r.qty,r.reorder*2):r.qty),1);
  let inner=C.map((r,i)=>{const yy=zy+44+i*28,low=r.reorder>0&&r.qty<r.reorder;return`<g ${tipA(`${n(r.qty,1)} ${r.uom}`,`${r.item_name}${r.reorder?`, reorder at ${n(r.reorder)}`:""}`)}>${T(zx+12,yy+10,cut(r.item_name,18),{fs:12})}${T(zx+zw-12,yy+10,`${n(r.qty,1)} ${r.uom}${low?" ▲":""}`,{a:"end",fs:12,w:low?700:null})}<rect x="${zx+12}" y="${yy+15}" width="${zw-24}" height="5" rx="2.5" fill="var(--waitbg)"/><rect x="${zx+12}" y="${yy+15}" width="${Math.max(2,(zw-24)*r.qty/max)}" height="5" rx="2.5" fill="${low?"var(--bad)":"var(--steel2)"}"/></g>`}).join("");
  if(!C.length)inner+=T(zx+12,zy+70,d.stores?"No stock":"No access",{c:"s"});
  g+=zone("chem",inner)}
 /* dispatch */
 {const[zx,zy,zw,zh]=Z.dispatch,D=d.dispatch,trips=D?D.trips:[],act=trips.filter(t=>t.status==="Scheduled"||t.status==="In Transit"||t.status==="Draft"),done=trips.filter(t=>t.status==="Completed");
  let inner="";for(let i=0;i<4;i++){const yy=zy+48+i*70,t=act[i];inner+=`<rect x="${zx+zw-22}" y="${yy-4}" width="10" height="50" fill="var(--steel)" opacity=".5"/>${T(zx+zw-30,yy+56,`Dock ${i+1}`,{a:"end",fs:10.5,c:"s"})}`;
   if(t)inner+=truck(zx+14,yy+4,150,t.vehicle||t.name,t.status,t.corr_capacity_kg?`${kg(t.corr_total_weight)} of ${kg(t.corr_capacity_kg)}`:"")+T(zx+14,yy+52,`${t.status} · ${t.stops.length} stop${t.stops.length===1?"":"s"}`,{fs:11.5,c:"s"})}
  const yb=zy+340,N=D?.notes||[],sent=N.filter(x=>x.docstatus===1),pod=sent.filter(x=>!x.corr_pod_status||x.corr_pod_status==="Pending");
  inner+=D?T(zx+12,yb,`${act.length} trip${act.length===1?"":"s"} loading or on the road`,{fs:13.5,w:600})+T(zx+12,yb+22,`${done.length} completed recently`,{fs:12,c:"s"})+
   T(zx+12,yb+56,`${n(sum(sent,x=>x.total_qty))} boxes`,{fs:20,w:650})+T(zx+12,yb+76,`sent on ${sent.length} delivery note${sent.length===1?"":"s"} in ${d.days} d`,{fs:12,c:"s"})+
   T(zx+12,yb+104,`${pod.length} awaiting proof of delivery`,{fs:12})+done.slice(0,6).map((t,i)=>T(zx+12,yb+140+i*20,`${day(t.departure_time)}  ${cut(t.vehicle||"",12)}  ${t.corr_route?cut(t.corr_route,16):""}`,{fs:11.5,c:"s"})).join("")
   :T(zx+12,yb,"No access to delivery trips",{c:"s"});
  g+=zone("dispatch",inner)}
 /* flows between areas */
 const fl=arrow(145,150,145,168)+arrow(270,300,288,300)+arrow(375,150,375,168,"var(--blue)",true)+arrow(1250,390,1250,408)+arrow(650,630,650,648)+arrow(1110,760,1128,760)+arrow(1310,760,1328,760)+arrow(435,630,435,648,"var(--orange)",true)+arrow(600,840,582,840,"var(--orange)",true);
 return`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Factory floor plan. Select an area or machine for details." class="${live?"live":""}">
 <defs><marker id="fv-ah" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="4" markerHeight="4" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="currentColor"/></marker></defs>
 <rect width="${W}" height="${H}" rx="10" fill="var(--aisle)"/>${g}<g>${fl}</g></svg>`}

/* ============================================================ trend chart */
function chart(d){const t=d.trend;if(!t)return'<p class="soft">No access to stock entries.</p>';
 const max=Math.max(...t.map(r=>Math.max(r.made,r.sent)),1),step=[1,2,5].map(s=>s*10**Math.floor(Math.log10(max))).find(s=>max/s<=5)||10**Math.ceil(Math.log10(max)),top=Math.ceil(max/step)*step;
 const L=58,R=10,Tp=14,B=30,w=760,h=240,iw=w-L-R,ih=h-Tp-B,cw=iw/t.length,bw=Math.max(2,(cw-4)/2-1),Y=v=>Tp+ih-v/top*ih;
 let g="";for(let v=0;v<=top;v+=step)g+=`<line x1="${L}" x2="${w-R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${L-8}" y="${Y(v)+4}" text-anchor="end" font-size="12" class="s">${n(v)}</text>`;
 const bar=(x,v,c,l,dd)=>v?`<path class="mk" data-v="${n(v)} boxes" data-l="${l}, ${day(dd)}" d="M${x} ${Y(0)}V${Y(v)+Math.min(4,(Y(0)-Y(v))/2)}q0-4 4-4h${bw-8}q4 0 4 4V${Y(0)}z" fill="${c}"/>`:"";
 t.forEach((r,i)=>{const x=L+i*cw+2;g+=bar(x,r.made,"var(--blue)","Made",r.date)+bar(x+bw+2,r.sent,"var(--orange)","Dispatched",r.date);if(i%5===0)g+=`<text x="${L+i*cw+cw/2}" y="${h-10}" text-anchor="middle" font-size="12" class="s">${day(r.date)}</text>`});
 g+=`<line x1="${L}" x2="${w-R}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--axis)"/>`;
 const days=t.filter(r=>r.made||r.sent);
 return`<div class="legend"><span><i style="background:var(--blue)"></i>Made ${n(sum(t,r=>r.made))}</span><span><i style="background:var(--orange)"></i>Dispatched ${n(sum(t,r=>r.sent))}</span><button type="button" id="fv-tt" aria-expanded="false">Show as table</button></div>
 <svg class="num" viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;display:block;margin-top:8px" role="img" aria-label="Boxes made and dispatched per day, last ${d.days} days">${g}</svg>
 <div id="fv-ttab" hidden class="scroll"><table class="num"><thead><tr><th>Day</th><th class="r">Made</th><th class="r">Dispatched</th></tr></thead><tbody>${days.length?days.map(r=>`<tr><td>${day(r.date)}</td><td class="r">${n(r.made)}</td><td class="r">${n(r.sent)}</td></tr>`).join(""):'<tr><td colspan="3" class="soft">Nothing made or sent in this period</td></tr>'}</tbody></table></div>`}

/* ============================================================ machine flow (side view, one production line at a time) */
let LINE=null;
const aRoll=(x,y,r,c="var(--kraft)")=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${c}" stroke="var(--kline)"/><circle cx="${x}" cy="${y}" r="${r*.62}" fill="none" stroke="var(--kline)" opacity=".4"/><circle cx="${x}" cy="${y}" r="${r*.26}" fill="var(--card)" stroke="var(--kline)"/>`;
const aCyl=(x,y,r)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="var(--steel)" stroke="var(--steel2)"/><circle cx="${x}" cy="${y}" r="2.5" fill="var(--steel2)"/>`;
const aBelt=`<line class="belt" x1="0" y1="84" x2="162" y2="84" stroke="var(--kline)" stroke-width="3"/>`;
const aFrame=(x,y,w,h)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="4" fill="var(--glass)" stroke="var(--steel2)"/>`;
const aLegs=(...x)=>x.map(v=>`<path d="M${v} 86V108m-6 0h12" stroke="var(--steel2)" stroke-width="2.5" fill="none"/>`).join("");
const aWave=(x,y,w,a,p)=>{let s=`M${x} ${y}`;for(let i=0;i<w/p;i++)s+=`q${p/4} ${-a} ${p/2} 0t${p/2} 0`;return s};
const aCrate=(x,y,w,h,c="var(--kraft)")=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${c}" stroke="var(--kline)"/><path d="M${x+w/2} ${y}v${h*.35}" stroke="var(--kline)"/>`;
const aTruck=(load)=>`<rect x="6" y="40" width="98" height="52" rx="3" fill="var(--steel2)" stroke="var(--kline)" stroke-opacity=".3"/><rect x="12" y="46" width="86" height="40" fill="var(--glass)"/>`+(load?[0,1,2].map(i=>aCrate(16+i*27,60,24,26)).join(""):"")+`<path d="M106 54h26l18 20v18h-44z" fill="var(--steel)" stroke="var(--steel2)"/><path d="M113 60h16l11 13h-27z" fill="var(--card)"/>`+[30,80,128].map(x=>`<circle cx="${x}" cy="96" r="10" fill="var(--ink)"/><circle cx="${x}" cy="96" r="4" fill="var(--card)"/>`).join("");
const FART={
 truck:()=>aTruck(true),
 rack:()=>`<path d="M14 18v90M148 18v90" stroke="var(--steel2)" stroke-width="4"/><path d="M14 50h134M14 80h134M14 106h134" stroke="var(--steel2)" stroke-width="3"/>`+[28,58,88,118].map((x,i)=>aRoll(x+4,36,13,i%2?"var(--kraft3)":"var(--kraft)")).join("")+[36,74,112].map((x,i)=>aRoll(x,66,12,i%2?"var(--kraft)":"var(--kraft3)")).join("")+`<rect x="30" y="88" width="34" height="16" fill="var(--kraft2)" stroke="var(--kline)"/><rect x="92" y="88" width="40" height="16" fill="var(--kraft)" stroke="var(--kline)"/>`,
 corrugate:()=>aLegs(26,136)+aFrame(12,18,138,56)+aCyl(46,40,15)+aCyl(46,66,11)+aCyl(82,46,15)+aCyl(116,40,12)+aCyl(116,65,12)+aBelt+`<path d="${aWave(6,94,150,8,15)}" stroke="var(--kline)" fill="none" stroke-width="1.8"/><line x1="0" y1="100" x2="162" y2="100" stroke="var(--kline)" stroke-width="2"/>`,
 print:()=>aLegs(26,136)+aFrame(16,14,130,62)+[["var(--blue)",48],["var(--orange)",104]].map(([c,x])=>aCyl(x,34,10)+`<circle cx="${x}" cy="60" r="17" fill="var(--card)" stroke="var(--steel2)"/><path d="M${x-12} 72a17 17 0 0 0 24 0" stroke="${c}" stroke-width="5" fill="none"/>`).join("")+aBelt,
 glue:()=>aLegs(26,136)+aBelt+`<path d="M22 80l30-34h58l30 34z" fill="var(--kraft)" stroke="var(--kline)"/><path d="M52 46l28 34 30-34" fill="var(--kraft3)" stroke="var(--kline)"/><rect x="72" y="8" width="18" height="20" rx="3" fill="var(--steel)" stroke="var(--steel2)"/><path d="M81 28v12" stroke="var(--blue)" stroke-width="3" stroke-dasharray="4 3"/>`,
 inspect:()=>aLegs(26,136)+aBelt+aCrate(44,40,56,42)+`<circle cx="104" cy="46" r="20" fill="var(--glass)" fill-opacity=".85" stroke="var(--steel2)" stroke-width="4"/><path d="M118 61l16 17" stroke="var(--steel2)" stroke-width="6" stroke-linecap="round"/><path d="M95 46l7 7 12-14" stroke="var(--ok)" stroke-width="4" fill="none"/>`,
 strap:()=>aLegs(26,136)+aBelt+[0,1,2,3,4].map(i=>`<rect x="40" y="${70-i*11}" width="82" height="11" fill="${i%2?"var(--kraft3)":"var(--kraft)"}" stroke="var(--kline)"/>`).join("")+`<path d="M62 25v57M100 25v57" stroke="var(--blue)" stroke-width="4"/>`,
 press:()=>aLegs(26,136)+aBelt+aFrame(30,12,102,16)+`<path d="M60 28v22M102 28v22" stroke="var(--steel2)" stroke-width="6"/><rect x="36" y="50" width="90" height="12" rx="2" fill="var(--steel)" stroke="var(--steel2)"/><rect x="42" y="66" width="78" height="16" fill="var(--kraft)" stroke="var(--kline)"/><path d="M42 74h78" stroke="var(--kline)"/>`,
 cut:()=>aLegs(26,136)+aFrame(24,14,114,60)+aCyl(81,36,17)+aCyl(81,68,13)+`<path d="M81 53l-5 8h10z" fill="var(--ink)"/>`+aBelt+`<path d="M108 78v14M126 78v14M144 78v14" stroke="var(--ink)" stroke-width="2"/>`,
 die:()=>aLegs(26,136)+aFrame(30,10,102,20)+`<path d="M58 30v16M104 30v16" stroke="var(--steel2)" stroke-width="6"/><rect x="34" y="46" width="94" height="16" rx="2" fill="var(--steel)" stroke="var(--steel2)"/><path d="M46 66h70v14H46z" fill="var(--kraft)" stroke="var(--ink)" stroke-dasharray="4 3"/>`+aBelt,
 stitch:()=>aLegs(26,136)+aBelt+`<path d="M96 12h34v64h-14V34H70v24h-10V20q0-8 8-8z" fill="var(--steel)" stroke="var(--steel2)"/><rect x="22" y="64" width="78" height="18" fill="var(--kraft)" stroke="var(--kline)"/><path d="M32 70h9m6 0h9m6 0h9" stroke="var(--ink)" stroke-width="2.5"/>`,
 machine:()=>aLegs(26,136)+aFrame(24,22,114,54)+aCyl(60,50,15)+aCyl(102,50,15)+aBelt,
 godown:()=>`<path d="M6 108V44L81 12l75 32v64" fill="var(--glass)" stroke="var(--steel2)" stroke-width="2"/>`+[[22,78],[58,78],[94,78],[40,50],[76,50]].map(([x,y],i)=>aCrate(x,y,34,30,i%2?"var(--kraft3)":"var(--kraft)")).join("")+`<rect x="124" y="64" width="22" height="44" fill="var(--steel)" opacity=".5"/>`,
};
const ARTOF={corr:"corrugate",facer:"corrugate",paste:"glue",press:"press",print:"print",cut:"cut",slot:"cut",die:"die",stitch:"stitch",glue:"glue",qc:"inspect",strap:"strap",other:"machine"};
const chip=(c,label,href,tipText)=>`<a class="chip ${c} mk" data-v="${esc(label)}" data-l="${esc(tipText)}" ${href?`href="${href}" target="_blank" rel="noopener"`:""}><i></i>${esc(label)}</a>`;
const jcHref=nm=>`/desk/job-card/${encodeURIComponent(nm)}`;
function lines(d,x){
 const byName=Object.fromEntries(x.M.map(m=>[m.name,m])),out=[];
 (d.routings||[]).forEach(r=>{const seen=new Set(),ms=[];r.steps.forEach(s=>{const m=byName[s.workstation];if(m&&!seen.has(m.name)){seen.add(m.name);ms.push({m,op:s.operation,step:s.sequence_id})}});if(ms.length)out.push({name:r.name,ms})});
 out.push({name:"All machines",ms:x.M.map((m,i)=>({m,op:m.operations[0]||"",step:null}))});
 return out}
function station(o){
 const shown=o.chips.slice(0,3),more=o.chips.length-shown.length;
 return`<div class="ms${o.live?" live":""}" ${o.ws?`data-ws="${esc(o.ws)}"`:`data-z="${o.z}"`} tabindex="0" role="button" aria-label="${esc(o.title)}, open details">
 <div class="chips">${more>0?`<span class="chip more">+${more} more</span>`:""}${shown.reverse().join("")}</div>
 <svg class="art" viewBox="0 0 162 118" aria-hidden="true">${FART[o.art]()}</svg>${o.state?`<span class="lamp" style="background:${ST[o.state].c};color:${ST[o.state].k||"#fff"}" title="${ST[o.state].l}">${ST[o.state].i}</span>`:""}
 <div class="lab"><b title="${esc(o.title)}">${esc(o.title)}</b>${o.sub.filter(Boolean).map(s=>`<span>${s}</span>`).join("")}</div></div>`}
const conveyor=on=>`<div class="cv${on?" on":""}" aria-hidden="true"><svg viewBox="0 0 46 18"><line class="ln" x1="3" y1="9" x2="34" y2="9"/><path d="M33 3l8 6-8 6" fill="none" stroke="${on?"var(--blue)":"var(--steel2)"}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg></div>`;
function machineFlow(d,x){
 const L=lines(d,x);
 if(!LINE||!L.some(l=>l.name===LINE)){const score=l=>l.name==="All machines"?-1:sum(l.ms,s=>(s.m.running.length?100:0)+s.m.open_jobs+(s.m.recent.length?.5:0));LINE=[...L].sort((a,b)=>score(b)-score(a))[0].name}
 const line=L.find(l=>l.name===LINE),G=d.gate,Rl=x.reels,D=d.dispatch,o=d.orders;
 const inward=G?G.recent.filter(r=>r.direction==="Inward"):[],insideIn=G?G.inside.filter(v=>v.direction==="Inward"):[];
 const S=[];
 S.push({z:"gate",art:"truck",title:"Receiving dock",live:insideIn.length>0,sub:[G?`${inward.length} lot${inward.length===1?"":"s"} received, ${d.days} d`:"No access",G?`${insideIn.length} vehicle${insideIn.length===1?"":"s"} inside now`:""],
  chips:[...insideIn.map(v=>chip("run",v.vehicle_no,`/desk/vehicle-gate-entry/${encodeURIComponent(v.name)}`,`Inside since ${dt(v.in_time)}, ${v.purpose}`)),...inward.filter(r=>r.out_time).slice(0,2).map(r=>chip("done",r.vehicle_no,`/desk/vehicle-gate-entry/${encodeURIComponent(r.name)}`,`${r.purpose} on ${dt(r.in_time)}${r.net_weight?`, ${kg(r.net_weight)}`:""}`))]});
 const bad=Rl.filter(r=>r.quality==="Hold"||r.quality==="Rejected");
 S.push({z:"reels",art:"rack",title:"Paper reel store",sub:[d.reels?`${Rl.length} reels · ${kg(sum(Rl,r=>r.qty))}`:"No access",Rl.length?`oldest ${Math.max(...Rl.map(r=>r.age||0))} days`:""],
  chips:[...bad.map(r=>chip("hold",r.batch_no,`/desk/batch/${encodeURIComponent(r.batch_no)}`,`${r.quality}: ${kg(r.qty)}`)),...Rl.filter(r=>!bad.includes(r)).slice(0,2).map(r=>chip("wait",r.batch_no,`/desk/batch/${encodeURIComponent(r.batch_no)}`,`Next out (oldest first): ${r.gsm} GSM ${r.bf} BF, ${kg(r.qty)}${r.location?`, rack ${r.location}`:""}`))]});
 line.ms.forEach(({m,op,step},i)=>{
  const runSet=new Set(m.running.map(r=>r.name)),w=m.waste_input_kg?m.waste_kg/m.waste_input_kg*100:null;
  const run=m.jobs.filter(j=>runSet.has(j.name)),rest=m.jobs.filter(j=>!runSet.has(j.name));
  const chips=[...run.map(j=>chip("run",j.name,jcHref(j.name),`Running: ${j.item_name||j.production_item}, ${n(j.total_completed_qty)} of ${n(j.for_quantity)}`)),
   ...rest.map(j=>chip(j.status==="On Hold"?"hold":"wait",j.name,jcHref(j.name),`${j.status}: ${j.item_name||j.production_item}, ${n(j.for_quantity)} boxes (${j.work_order})`)),
   ...m.recent.map(j=>chip("done",j.name,jcHref(j.name),`Done: ${j.item_name||""}, ${n(j.total_completed_qty)} boxes${j.actual_end_date?`, ${dt(j.actual_end_date)}`:""}`))];
  S.push({ws:m.name,art:ARTOF[m.kind]||"machine",title:m.name,state:m.state,live:m.state==="running",chips,
   sub:[`<em title="${esc(op)}">${step!=null?`Step ${step} · ${esc(op)}`:esc(Z[m.hall][4])}</em>`,`<span class="stl"><i style="background:${ST[m.state].c};color:${ST[m.state].k||"#fff"}">${ST[m.state].i}</i>${ST[m.state].l}</span>`,m.open_qty?`${n(m.open_qty)} to make`:m.done_qty?`${n(m.done_qty)} made, ${d.days} d`:"",w!==null?`waste ${n(w,1)}%${m.target?` / ${n(m.target,1)}%`:""}${m.target&&w>m.target?" ▲":""}`:""]})});
 const fg=sum(x.fg,r=>r.qty),ready=o?o.sales_orders.filter(s=>Math.min(s.produced,s.qty)>s.delivered):[];
 S.push({z:"fg",art:"godown",title:"Box godown",sub:[`${n(fg)} boxes in stock`,o?`${n(sum(ready,s=>Math.min(s.produced,s.qty)-s.delivered))} made, not sent`:""],
  chips:ready.slice(0,3).map(s=>chip("done",s.name,`/desk/sales-order/${encodeURIComponent(s.name)}`,`${s.customer}: ${n(Math.min(s.produced,s.qty)-s.delivered)} boxes ready`))});
 const trips=D?D.trips:[],act=trips.filter(t=>["Draft","Scheduled","In Transit"].includes(t.status)),sent=D?sum(D.notes.filter(x=>x.docstatus===1),x=>x.total_qty):0;
 S.push({z:"dispatch",art:"truck",title:"Dispatch",live:trips.some(t=>t.status==="In Transit"),sub:[D?`${act.length} trip${act.length===1?"":"s"} active`:"No access",D?`${n(sent)} boxes sent, ${d.days} d`:""],
  chips:trips.slice(0,4).map(t=>chip(t.status==="In Transit"?"run":t.status==="Completed"?"done":"wait",t.vehicle||t.name,`/desk/delivery-trip/${encodeURIComponent(t.name)}`,`${t.name}: ${t.status}, ${dt(t.departure_time)}`))});
 let track="";S.forEach((s,i)=>{if(i)track+=conveyor(!!(s.live||S[i-1].live));track+=station(s)});
 const M=x.M;
 return`<div class="mhead"><div><h2>Machine flow</h2><p class="soft">${esc(LINE)}: paper comes in on the left and leaves as boxes on the right. Select a station for details, or a job to open it.</p></div>
 <div class="seg" role="group" aria-label="Production line">${L.map(l=>`<button type="button" data-line="${esc(l.name)}" aria-pressed="${l.name===LINE}">${esc(l.name)}</button>`).join("")}</div></div>
 <div class="mflow" tabindex="0" aria-label="Machine flow, scrolls sideways"><div class="mtrack">${track}</div></div>
 <div class="keys mlegend"><span><b class="dot" style="background:var(--blue)"></b>running</span><span><b class="dot" style="background:var(--idle)"></b>waiting</span><span><b class="dot" style="background:var(--bad)"></b>on hold</span><span><b class="dot" style="background:var(--ok)"></b>done</span><span class="soft">moving blue line = material flowing · chips are job cards, gate vehicles, reels, orders and trips</span>
 <button type="button" id="fv-mt" aria-expanded="false">Show as table</button></div>
 <div id="fv-mtab" hidden><p class="soft" style="margin-top:12px">Open jobs come from job cards that are not yet submitted. Wastage and output cover the last ${d.days} days.</p>
 <div class="scroll"><table class="num"><thead><tr><th>Machine</th><th>Area</th><th>State</th><th>Now or next</th><th class="r">Open jobs</th><th class="r">To make</th><th class="r">Made</th><th class="r">Machine time</th><th class="r">Wastage</th></tr></thead><tbody>
 ${M.map(m=>{const j=m.running[0]||m.jobs[0],w=m.waste_input_kg?m.waste_kg/m.waste_input_kg*100:null;return`<tr><td>${doc("Workstation",m.name)}</td><td>${Z[m.hall][4]}</td><td>${stTag(m.state)}</td><td>${j?`${doc("Job Card",j.name)} ${esc(j.operation||"")}`:'<span class="soft">Nothing planned</span>'}</td><td class="r">${m.open_jobs||""}</td><td class="r">${m.open_qty?n(m.open_qty):""}</td><td class="r">${m.done_qty?n(m.done_qty):""}</td><td class="r">${m.done_mins?n(m.done_mins/60,1)+" h":""}</td><td class="r">${w!==null?`${n(w,1)}%${m.target?` <span class="soft">/ ${n(m.target,1)}%</span>`:""}${m.target&&w>m.target?" ▲":""}`:""}</td></tr>`}).join("")}
 </tbody></table></div></div>`}

/* ============================================================ page */
function render(d){
 const x=derive(d),A=alerts(d,x),o=d.orders,t=d.trend||[];DATA=d;DATA.x=x;
 const run=x.M.filter(m=>m.state==="running").length,openQty=sum(x.M,m=>m.open_qty),openJobs=sum(x.M,m=>m.open_jobs);
 const toDeliver=o?sum(o.sales_orders,s=>Math.max(0,s.qty-s.delivered)):0,late=o?o.sales_orders.filter(s=>s.late).length:0;
 const wk=sum(x.M,m=>m.waste_kg),wi=sum(x.M,m=>m.waste_input_kg),Rl=x.reels;
 const kpi=(l,v,s)=>`<div class="card kpi"><span class="soft">${l}</span><b class="num">${v}</b><p class="soft num">${s}</p></div>`;
 $("#fv-sub").innerHTML=`${esc(d.company)} &nbsp;·&nbsp; updated ${dt(d.now)} &nbsp;·&nbsp; refreshes every 30 seconds`;
 const grades={};Rl.forEach(r=>{const k=`${r.grade||"Paper"} ${n(r.gsm)} GSM ${n(r.bf)} BF, ${n(r.deckle)} mm`;(grades[k]??={k,qty:0,n:0,age:0}).qty+=r.qty;grades[k].n++;grades[k].age=Math.max(grades[k].age,r.age||0)});
 const G=Object.values(grades).sort((a,b)=>b.qty-a.qty),gmax=Math.max(...G.map(g=>g.qty),1);
 $("#fv-app").innerHTML=`
 <section class="kpis">
  ${kpi("Boxes to deliver",o?n(toDeliver):"–",o?`${o.sales_orders.length} open orders${late?`, ${late} late`:""}`:"No access")}
  ${kpi("On the machines",n(openQty),`${openJobs} open jobs · ${run} of ${x.M.length} machines running`)}
  ${kpi(`Made, last ${d.days} days`,n(sum(t,r=>r.made)),"boxes booked as finished")}
  ${kpi(`Dispatched, last ${d.days} days`,n(sum(t,r=>r.sent)),"boxes on delivery notes")}
  ${kpi("Wastage",wi?n(wk/wi*100,1)+"%":"–",wi?`${kg(wk)} of ${kg(wi)} paper, ${d.days} d`:"Nothing weighed yet")}
  ${kpi("Paper in store",d.reels?kg(sum(Rl,r=>r.qty)):"–",d.reels?`${Rl.length} reels${Rl.length?`, oldest ${Math.max(...Rl.map(r=>r.age||0))} days`:""}`:"No access")}
 </section>
 <section class="card"><h2>Factory floor</h2><p class="soft">Paper comes in at the gate on the left, becomes board on the corrugator, is printed and cut, then finished, packed and dispatched on the right. Select any area or machine for details.</p>
  <div class="plan" tabindex="0" aria-label="Floor plan, scrolls sideways on small screens">${plan(d,x)}</div>
  <div class="keys">${Object.values(ST).map(s=>`<span><i style="background:${s.c};color:${s.k||"#fff"}">${s.i}</i>${s.l}</span>`).join("")}<span class="soft">Reel ring: amber over 30 days, orange over 60 days · blue dashed line: glue · orange dashed: scrap</span></div>
 </section>
 <div class="grid">
  <section class="card c5"><h2>Needs attention</h2><p class="soft">${A.length?`${A.length} item${A.length>1?"s":""}, most urgent first`:"Nothing needs attention right now."}</p>
   <ul class="alerts">${A.map(a=>{const l=LV[a.lv];return`<li><span class="st"><i style="background:${l.c};color:${l.k||"#fff"}">${l.i}</i></span><div><span class="lv">${l.l}</span> &nbsp;${esc(a.text)} ${a.link}</div></li>`}).join("")}</ul></section>
  <section class="card c7"><h2>Boxes made and dispatched</h2><p class="soft">Per day, last ${d.days} days</p>${chart(d)}</section>
  <section class="card c12" id="fv-mflow">${machineFlow(d,x)}</section>
  <section class="card c7"><h2>Open sales orders</h2><p class="soft">Bar: delivered, made but not delivered, still to make</p>${o?`<div class="scroll"><table class="num"><thead><tr><th>Order</th><th>Customer</th><th>Due</th><th>Progress</th><th class="r">Boxes</th></tr></thead><tbody>
   ${o.sales_orders.map(s=>{const dl=Math.min(s.delivered,s.qty),mk=Math.max(0,Math.min(s.produced,s.qty)-dl),rest=Math.max(0,s.qty-dl-mk);return`<tr><td>${doc("Sales Order",s.name)}</td><td>${esc(s.customer)}</td><td>${day(s.delivery_date)}${s.late?' <span class="st"><i style="background:var(--serious);color:#0b0b0b">▲</i>Late</span>':""}</td><td><div class="pbar mk" data-v="${n(dl)} delivered" data-l="${n(mk)} made and waiting, ${n(rest)} still to make"><span style="flex:${dl};background:var(--blue)"></span><span style="flex:${mk};background:var(--blue2)"></span><span style="flex:${rest};background:var(--waitbg)"></span></div></td><td class="r">${n(s.qty)}</td></tr>`}).join("")||'<tr><td colspan="5" class="soft">No open sales orders</td></tr>'}
   </tbody></table></div>`:'<p class="soft">No access to sales orders.</p>'}</section>
  <section class="card c5"><h2>Paper stock by grade</h2><p class="soft">${d.reels?`${kg(sum(Rl,r=>r.qty))} in ${Rl.length} reels`:"No access to reels"}</p>
   <div class="bars num">${G.map(g=>`<span>${esc(g.k)}</span><div><div class="b mk" data-v="${kg(g.qty)}" data-l="${g.n} reel${g.n>1?"s":""}, oldest ${g.age} days" style="width:${g.qty/gmax*100}%"></div></div><span>${kg(g.qty)}</span>`).join("")}</div></section>
  <section class="card c6"><h2>Gate register</h2><p class="soft">Last ${d.days} days</p>${d.gate?`<div class="scroll"><table class="num"><thead><tr><th>Entry</th><th>Vehicle</th><th>Purpose</th><th>In</th><th>Out</th><th class="r">Net weight</th></tr></thead><tbody>
   ${d.gate.recent.slice(0,12).map(r=>`<tr><td>${doc("Vehicle Gate Entry",r.name)}</td><td>${esc(r.vehicle_no)}</td><td>${r.direction==="Inward"?"↓ ":"↑ "}${esc(r.purpose)}</td><td>${dt(r.in_time)}</td><td>${r.out_time?dt(r.out_time):"<b>Inside</b>"}</td><td class="r">${r.net_weight?kg(r.net_weight):""}</td></tr>`).join("")||'<tr><td colspan="6" class="soft">No vehicles in this period</td></tr>'}</tbody></table></div>`:'<p class="soft">No access to gate entries.</p>'}</section>
  <section class="card c6"><h2>Delivery trips</h2><p class="soft">Latest first</p>${d.dispatch?`<div class="scroll"><table class="num"><thead><tr><th>Trip</th><th>Vehicle</th><th>Status</th><th>Departs</th><th>Customers</th><th class="r">Load</th></tr></thead><tbody>
   ${d.dispatch.trips.slice(0,10).map(t=>`<tr><td>${doc("Delivery Trip",t.name)}</td><td>${esc(t.vehicle||"")}</td><td>${esc(t.status)}</td><td>${dt(t.departure_time)}</td><td>${esc([...new Set(t.stops.map(s=>s.customer).filter(Boolean))].join(", "))}</td><td class="r">${t.corr_total_weight?kg(t.corr_total_weight):""}</td></tr>`).join("")||'<tr><td colspan="6" class="soft">No trips yet</td></tr>'}</tbody></table></div>`:'<p class="soft">No access to delivery trips.</p>'}</section>
 </div>`;
 if(OPEN)openPanel(OPEN,true);
}

/* ============================================================ details panel */
const tbl=(head,rows,empty="Nothing to show")=>rows.length?`<div class="scroll"><table class="num"><thead><tr>${head.map(h=>`<th${h.endsWith(" ")?' class="r"':""}>${h.trim()}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map((c,i)=>`<td${head[i].endsWith(" ")?' class="r"':""}>${c??""}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`:`<p class="soft">${empty}</p>`;
const noAcc='<p class="soft">You do not have access to this area.</p>';
function machinePanel(m){const w=m.waste_input_kg?m.waste_kg/m.waste_input_kg*100:null;
 return`<h2>${esc(m.name)}</h2><p>${stTag(m.state)} <span class="soft">&nbsp;Workstation status: ${esc(m.status||"not set")} · ${doc("Workstation",m.name,"open")}</span></p>
 <p class="soft" style="margin-top:6px">${esc(m.operations.join(", "))}</p>
 ${m.running.length?`<h3>Running now</h3>${tbl(["Job card","Operation","Since"],m.running.map(r=>[doc("Job Card",r.name),esc(r.operation),dt(r.since)]))}`:""}
 <h3>Open jobs</h3>${tbl(["Job card","Box","Work order","Done ","Qty "],m.jobs.map(j=>[doc("Job Card",j.name),esc(j.item_name||j.production_item),doc("Work Order",j.work_order),n(j.total_completed_qty),n(j.for_quantity)]),"No open jobs on this machine.")}
 ${m.recent.length?`<h3>Recently finished</h3>${tbl(["Job card","Box","Boxes ","Finished"],m.recent.map(j=>[doc("Job Card",j.name),esc(j.item_name||""),n(j.total_completed_qty),dt(j.actual_end_date)]))}`:""}
 <h3>Last ${DATA.days} days</h3><p class="num">${n(m.done_qty)} made on ${m.done_jobs} job${m.done_jobs===1?"":"s"}, ${n(m.done_mins/60,1)} hours of machine time${m.last_end?`, last finished ${dt(m.last_end)}`:""}.</p>
 <p class="num">${w!==null?`Wastage ${kg(m.waste_kg)} of ${kg(m.waste_input_kg)} paper: ${n(w,1)}%${m.target?`, target ${n(m.target,1)}%`:""}. ${m.waste_open?`${m.waste_open} corrective action open.`:""}`:"No wastage weighed on this machine."}</p>
 ${m.msg_queued||m.msg_failed?`<p class="note">Machine messages, last 7 days: ${m.msg_queued} waiting to be picked up, ${m.msg_failed} failed. ${list("Machine Interface Log","Open the machine log")}</p>`:""}`}
function zonePanel(k){const d=DATA,x=d.x,t=Z[k][4];let h=`<h2>${t}</h2>`;
 const hallP=hh=>{const ms=x.M.filter(m=>m.hall===hh);return h+`<p class="soft">${ms.length} machine${ms.length===1?"":"s"}</p>`+tbl(["Machine","State","Open jobs ","To make ","Made ("+d.days+" d) "],ms.map(m=>[`<a href="#" data-ws="${esc(m.name)}">${esc(m.name)}</a>`,stTag(m.state),m.open_jobs||"",m.open_qty?n(m.open_qty):"",m.done_qty?n(m.done_qty):""]))};
 const stock=(rows,e)=>tbl(["Item","Warehouse","Qty "],rows.filter(r=>r.qty).map(r=>[doc("Item",r.item_code,r.item_name),esc(r.warehouse),`${n(r.qty,2)} ${esc(r.uom)}`]),e);
 switch(k){
 case"corr":case"conv":case"fin":return hallP(k);
 case"gate":return d.gate?h+`<h3>Inside now</h3>${tbl(["Entry","Vehicle","Purpose","In since"],d.gate.inside.map(g=>[doc("Vehicle Gate Entry",g.name),esc(g.vehicle_no),esc(g.purpose),dt(g.in_time)]),"No vehicle is inside.")}
  <h3>Last ${d.days} days</h3>${tbl(["Entry","Vehicle","Purpose","In","Minutes ","Net "],d.gate.recent.map(r=>[doc("Vehicle Gate Entry",r.name),esc(r.vehicle_no),`${r.direction==="Inward"?"↓":"↑"} ${esc(r.purpose)}`,dt(r.in_time),r.turnaround_minutes?n(r.turnaround_minutes):"",r.net_weight?kg(r.net_weight):""]))}
  ${d.purchase?`<h3>Purchase orders still to arrive</h3>${tbl(["Order","Supplier","Due","Received "],d.purchase.map(p=>[doc("Purchase Order",p.name),esc(p.supplier),day(p.schedule_date)+(daysTo(p.schedule_date)<0?" ▲":""),n(p.per_received,1)+"%"]),"Nothing pending.")}`:""}`:h+noAcc;
 case"glue":return d.glue?h+`<h3>Stock</h3>${stock(x.glue,"No glue in stock.")}<h3>Recent batches</h3>${tbl(["Batch","Date","Line","Kg ","Viscosity ","Result"],d.glue.map(b=>[doc("Glue Batch",b.name),day(b.posting_date),esc(b.production_line||""),n(b.actual_qty,1),b.viscosity?n(b.viscosity,1):"",`${esc(b.quality_result||"")}${b.docstatus===0?' <span class="soft">(draft)</span>':""}`]),"No glue batches.")}`:h+noAcc;
 case"office":{const o=d.orders;if(!o)return h+noAcc;return h+`<h3>Open sales orders</h3>${tbl(["Order","Customer","Due","Delivered "],o.sales_orders.map(s=>[doc("Sales Order",s.name),esc(s.customer),day(s.delivery_date)+(s.late?" ▲ late":""),`${n(s.delivered)} / ${n(s.qty)}`]),"None.")}
  <h3>Work orders not finished</h3>${tbl(["Work order","Box","Status","Made "],o.work_orders.map(w=>[doc("Work Order",w.name),esc(w.item_name||w.production_item),esc(w.status),`${n(w.produced_qty)} / ${n(w.qty)}`]),"None.")}
  ${d.people?`<h3>People</h3>${tbl(["Department","Active staff "],d.people.departments.map(p=>[esc(p.department||"Not set"),p.n]),"No employees.")}<p class="soft">${d.people.checked_in_today!=null?`${d.people.checked_in_today} checked in today.`:""}</p>`:""}
  <p style="margin-top:14px">${list("Box Specification","Box specifications")} · ${list("Quotation","Quotations")} · ${list("Sample Request","Sample requests")} · ${list("Production Plan","Production plans")} · ${list("Material Request","Material requests")}</p>`}
 case"lab":{const q=d.quality;if(!q)return h+noAcc;return h+`<h3>Inspections, last ${d.days} days</h3>${tbl(["Type","Result","Count "],q.inspections.map(i=>[esc(i.inspection_type),esc(i.status),i.n]),"No inspections.")}
  <h3>Rejected</h3>${tbl(["Inspection","Item","Date"],q.rejected.map(r=>[doc("Quality Inspection",r.name),esc(r.item_name||r.item_code),day(r.report_date)]),"Nothing rejected.")}
  ${q.issues?`<h3>Open complaints</h3>${tbl(["Issue","Subject","Defect"],q.issues.map(i=>[doc("Issue",i.name),esc(i.subject),esc(i.corr_defect_category||"")]),"No open complaints.")}`:""}
  ${q.fifo?`<h3>FIFO exceptions waiting</h3>${tbl(["Exception","Picked","Older reel","Reason"],q.fifo.map(f=>[doc("FIFO Exception",f.name),esc(f.selected_batch),esc(f.oldest_batch),esc(f.reason_code||"")]),"None waiting.")}`:""}
  <h3>Rejected stock</h3>${stock(x.rejected,"Nothing in rejected stock.")}`}
 case"tools":return d.tools?h+tbl(["Tool","Type","Customer","Status","Life used "],d.tools.map(p=>[doc("Plate and Die",p.name),esc(p.tool_type),esc(p.customer||""),esc(p.status),p.life_impressions?`${n(p.used_impressions/p.life_impressions*100)}%`:n(p.used_impressions)]),"No plates or dies."):h+noAcc;
 case"fleet":{const f=v=>{const k=daysTo(v);return v?`${day(v)}${k<0?" ▲ expired":k<=30?" ▲":""}`:""};return d.fleet?h+tbl(["Vehicle","Type","Own / hired","Capacity ","Insurance","Fitness","PUC"],d.fleet.map(v=>[doc("Vehicle",v.name),esc(v.corr_vehicle_type||v.model||""),esc(v.corr_ownership||""),v.corr_capacity_kg?kg(v.corr_capacity_kg):"",f(v.corr_insurance_upto),f(v.corr_fitness_upto),f(v.corr_puc_upto)]),"No vehicles."):h+noAcc}
 case"reels":return d.reels?h+`<p class="soft">Oldest first. Rack is the location recorded on the reel.</p>`+tbl(["Reel","Paper","Rack","Age","Quality","Kg "],x.reels.map(r=>[doc("Batch",r.batch_no),`${n(r.gsm)} GSM ${n(r.bf)} BF, ${n(r.deckle)} mm`,esc(r.location||""),r.age!=null?r.age+" d"+(r.age>60?" ▲":""):"",esc(r.quality||""),n(r.qty,1)]),"No reels in stock."):h+noAcc;
 case"scrap":{const s=d.scrap;if(!s)return h+noAcc;return h+`<h3>Waste weighed, last ${d.days} days</h3>${tbl(["Type","Weight "],s.by_item.map(i=>[esc(i.label),kg(i.kg)]),"Nothing weighed.")}
  <h3>Open corrective actions</h3>${tbl(["Record","Machine","Wastage ","Target "],s.actions.map(a=>[doc("Production Wastage",a.name),esc(a.workstation),n(a.wastage_percent,1)+"%",n(a.target_percent,1)+"%"]),"None open.")}
  <h3>Bales</h3>${tbl(["Bale","Date","Location","Net "],s.bales.map(b=>[doc("Scrap Bale",b.name),day(b.posting_date),esc(b.storage_location||""),kg(b.net_weight)]),"No bales.")}<h3>Stock in yard</h3>${stock(x.scrap,"The yard is empty.")}`}
 case"fg":return h+stock(x.fg,"No finished boxes in stock.");
 case"chem":return h+stock(x.chem,"No chemicals or consumables in stock.");
 case"dispatch":{const D=d.dispatch;if(!D)return h+noAcc;return h+`<h3>Trips</h3>${tbl(["Trip","Vehicle","Status","Departs","Stops "],D.trips.map(t=>[doc("Delivery Trip",t.name),esc(t.vehicle||""),esc(t.status),dt(t.departure_time),t.stops.length]),"No trips.")}
  <h3>Delivery notes, last ${d.days} days</h3>${tbl(["Note","Customer","Date","Proof of delivery","Boxes "],D.notes.map(x=>[doc("Delivery Note",x.name),esc(x.customer),day(x.posting_date),esc(x.corr_pod_status||(x.docstatus?"Pending":"Draft")),n(x.total_qty)]),"No delivery notes.")}`}
 }return h}
function openPanel(o,keep){OPEN=o;const p=$("#fv-panel");
 const m=o.ws&&DATA.x.M.find(v=>v.name===o.ws);$("#fv-pbody").innerHTML=o.ws?(m?machinePanel(m):"<p class='soft'>This machine is no longer shown.</p>"):zonePanel(o.z);
 document.querySelectorAll(".zone.sel").forEach(e=>e.classList.remove("sel"));if(o.z)document.querySelector(`.zone[data-z="${o.z}"]`)?.classList.add("sel");
 p.classList.add("open");p.setAttribute("aria-hidden","false");if(!keep)$("#fv-close").focus()}
function closePanel(){OPEN=null;$("#fv-panel").classList.remove("open");$("#fv-panel").setAttribute("aria-hidden","true");document.querySelectorAll(".zone.sel").forEach(e=>e.classList.remove("sel"))}
function activate(e){const ws=e.target.closest("[data-ws]");if(ws){e.preventDefault();e.stopPropagation();openPanel({ws:ws.dataset.ws});return true}
 const z=e.target.closest(".zone, .ms[data-z]");if(z){openPanel({z:z.dataset.z});return true}return false}
document.addEventListener("click",e=>{const lb=e.target.closest("#fv-mflow [data-line]");if(lb){LINE=lb.dataset.line;$("#fv-mflow").innerHTML=machineFlow(DATA,DATA.x);return}
 if(e.target.id==="fv-mt"){const tb=$("#fv-mtab"),on=tb.hidden;tb.hidden=!on;e.target.textContent=on?"Hide table":"Show as table";e.target.setAttribute("aria-expanded",on);return}
 if(e.target.id==="fv-tt"){const tb=$("#fv-ttab"),on=tb.hidden;tb.hidden=!on;e.target.textContent=on?"Hide table":"Show as table";e.target.setAttribute("aria-expanded",on);return}
 if(e.target.closest("a[href^='/desk']"))return;if(e.target.closest("#fv svg, #fv-panel [data-ws], #fv .ms"))activate(e)});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&OPEN)return closePanel();if((e.key==="Enter"||e.key===" ")&&e.target.matches(".zone,.mach,.ms")){e.preventDefault();activate(e)}});
$("#fv-close").onclick=closePanel;

/* tooltip */
const tip=$("#fv-tip"),show=(e,x,y)=>{tip.replaceChildren();const v=document.createElement("b");v.textContent=e.dataset.v;tip.append(v,e.dataset.l);tip.style.display="block";tip.style.left=Math.min(x+14,innerWidth-tip.offsetWidth-8)+"px";tip.style.top=Math.max(8,y-tip.offsetHeight-10)+"px"};
addEventListener("pointermove",e=>{const m=e.target.closest?.(".mk");m?show(m,e.clientX,e.clientY):tip.style.display="none"});

/* load */
let turn=0;
async function load(){const me=++turn,co=$("#fv-co").value;$("#fv-app").classList.add("busy");
 try{const d=await api("get_data",co?{company:co}:{});if(me!==turn)return;TODAY=d.today;const sx=$(".plan")?.scrollLeft,fx=$("#fv .mflow")?.scrollLeft,mt=$("#fv-mtab")&&!$("#fv-mtab").hidden,sy=scrollY;render(d);if(sx)$(".plan").scrollLeft=sx;if(fx)$("#fv .mflow").scrollLeft=fx;if(mt){$("#fv-mtab").hidden=false;$("#fv-mt").textContent="Hide table";$("#fv-mt").setAttribute("aria-expanded",true)}scrollTo(0,sy)}
 catch(e){if(me===turn){const q=document.createElement("p");q.className="card";q.textContent=e.message;$("#fv-app").replaceChildren(q)}}
 finally{if(me===turn)$("#fv-app").classList.remove("busy")}}
async function start(){try{const c=await api("get_companies"),want=new URLSearchParams(location.search).get("company");
  $("#fv-co").replaceChildren(...c.companies.map(x=>new Option(x,x)));$("#fv-co").value=c.companies.includes(want)?want:c.default||"";await load()}catch(e){$("#fv-app").textContent=e.message}}
$("#fv-co").onchange=()=>{history.replaceState(null,"","?company="+encodeURIComponent($("#fv-co").value));closePanel();load()};
$("#fv-refresh").onclick=load;
$("#fv-tv").onclick=()=>{if(document.fullscreenElement)document.exitFullscreen();else $("#fv").requestFullscreen?.().catch(()=>{})};
document.addEventListener("fullscreenchange",()=>{$("#fv").classList.toggle("tv",!!document.fullscreenElement);$("#fv-tv").textContent=document.fullscreenElement?"Exit full screen":"Full screen"});
setInterval(()=>document.hidden||load(),30000);start();
})();
