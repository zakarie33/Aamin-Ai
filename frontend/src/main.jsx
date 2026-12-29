import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {ShieldCheck, LayoutDashboard, ScanSearch, RadioTower, MessageSquare, Phone, Wallet, ChevronDown, ChevronRight, Play, CheckCircle2, AlertTriangle, CircleDot, Fingerprint, ListChecks, Database, Smartphone, ArrowUpRight, Clock, RefreshCw, X, LockKeyhole, Bot, Menu, PanelLeftClose, Activity, FileCheck2} from 'lucide-react';
import './style.css';

const fmtTime=(s)=>new Date(s).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit',second:'2-digit'});
const money=(n)=>n==null?'—':'$'+Number(n).toLocaleString('en-US',{maximumFractionDigits:2});
const statusNames={review:'Pending review',cleared:'Cleared',held:'Hold simulated',escalated:'Escalated',dismissed:'Dismissed'};
const deciders={agreement:'Model and rules agree',llm:'Raised by live model',rules:'Set by local rules',rules_only:'Local rules only'};
const llmStatus={failed:'Unavailable',not_configured:'Not configured'};
function Verdicts({analysis,status}){
 const v=analysis.verdicts;if(!v)return null; // cases saved before verdicts were recorded
 const u=analysis.usage;
 const items=[['Live model (LLM)',v.llm.risk,v.llm.summary||llmStatus[v.llm.status],u&&u.requests+' request(s) · '+(u.latency_ms/1000).toFixed(1)+'s'],['Local rules',v.rules.risk,v.rules.summary,'Deterministic, not a trained model'],['Final system risk',v.final.risk,deciders[v.final.decided_by],v.final.reason],['Analyst decision',null,statusNames[status],status==='cleared'?'Low risk: no analyst review was required':'Only an analyst can approve a simulated hold']];
 return <div className="verdicts">{items.map(([name,risk,text,detail])=><div className="verdict" key={name}><div><b>{name}</b>{risk&&<Pill tone={risk}>{risk}</Pill>}</div><p>{text}</p>{detail&&<small>{detail}</small>}</div>)}</div>
}
const toolNames={message_rules:'Message screening',verify_credit:'Ledger check',trace_payment_origin:'Payer check',lookup_sender:'Sender lookup',correlate_events:'Event correlation',search_case_history:'Case history search'};
const decisionNames={simulate_hold:'Simulated hold approved',escalate:'Escalated',dismiss:'Dismissed'};
function describeStep({kind,data:d}){
 switch(kind){
  case 'event':return d.type==='SMS'?['SMS received',d.sender+': '+d.message]:d.type==='CALL'?['Call metadata received',d.caller+' · '+d.count+' call(s); no audio analysed']:['Transfer '+d.status,money(d.amount)+' to '+d.recipient];
  case 'started':return ['Investigation started',d.title+' · '+d.customer+' · '+(d.mode==='openrouter'?'live model':'offline rules')];
  case 'model_request':return ['Live model consulted','Round '+d.round];
  case 'tool_call':return [(d.origin==='OpenRouter agent'?'Model chose: ':'Local check: ')+(toolNames[d.tool]||d.tool),d.reason?'Stated reason: '+d.reason:''];
  case 'evidence':return ['Evidence: '+(toolNames[d.tool]||d.tool),d.items.map(i=>i.detail).join(' ')];
  case 'risk':return [(d.provisional?'Provisional risk: ':'Final system risk: ')+(d.previous&&d.previous!==d.risk?d.previous+' → ':'')+d.risk,d.summary,d.risk];
  case 'model_verdict':return ['Live model verdict: '+d.risk,d.summary,d.risk];
  case 'model_failed':return ['Live model unavailable',d.message+' Continuing with local rules.','medium'];
  case 'alert':return [(d.tone==='warning'?'Somali warning':'Somali caution')+' · delivery simulated',d.text];
  case 'recommendation':return ['Recommendation',d.text+(d.needs_analyst?' · waiting for an analyst':'')];
  case 'completed':return ['Case saved',statusNames[d.status]||d.status];
  case 'decision':return ['Analyst: '+(decisionNames[d.action]||d.action),d.note];
  default:return [kind==='failed'?'Investigation failed':'Investigation not run',d.message||'','medium'];
 }
}
function Timeline({items}){
 const list=useRef(null);
 useEffect(()=>{if(list.current)list.current.scrollTop=list.current.scrollHeight},[items.length,items[0]?.case_id]);
 return <ol className="live-steps" ref={list} aria-label="Investigation steps">{items.map(i=>{const [title,text,tone]=describeStep(i);return <li key={i.id} className={'live-step '+(tone||'')}><small>{fmtTime(i.at)}</small><div><b>{title}</b>{text&&<p>{text}</p>}</div></li>})}</ol>
}
async function api(path,method='GET',body){
  const r=await fetch('/api'+path,{method,headers:{'Content-Type':'application/json'},...(body!==undefined?{body:JSON.stringify(body)}:{})});
  if(!r.ok){let msg;try{msg=(await r.json()).detail}catch{}throw new Error(typeof msg==='string'?msg:'Request could not be completed.')}
  return r.json();
}
function Pill({tone='neutral',children}){return <span className={'pill '+tone}><span className="dot"/>{children}</span>}
function Card({children,className=''}){return <section className={'card '+className}>{children}</section>}
function SectionHead({title,sub,extra}){return <div className="section-head"><div><h2>{title}</h2>{sub&&<p>{sub}</p>}</div>{extra}</div>}
function Stats({cases}){
 const metrics=[['Events analysed',cases.reduce((a,c)=>a+c.context.events.length,0),Activity,'All synthetic events'],['Cases identified',cases.filter(c=>c.analysis.risk!=='low').length,ScanSearch,'Medium & high concern'],['Awaiting decision',cases.filter(c=>['review','escalated'].includes(c.status)).length,Clock,'Human decision required'],['Simulated holds',cases.filter(c=>c.status==='held').length,LockKeyhole,'No real money restricted']];
 return <div className="stats">{metrics.map(([name,value,Icon,detail])=><Card key={name} className="stat"><div className="stat-top"><span>{name}</span><Icon size={17}/></div><strong>{value}</strong><small>{detail}</small></Card>)}</div>
}
function App(){
 const [scenarios,setScenarios]=useState([]),[cases,setCases]=useState([]),[cfg,setCfg]=useState(null);
 const [scenario,setScenario]=useState('fake_refund'),[sms,setSms]=useState(''),[amount,setAmount]=useState(''),[device,setDevice]=useState('Basic phone');
 const [selected,setSelected]=useState(null),[page,setPage]=useState('Overview'),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [mobileNav,setMobileNav]=useState(false),[note,setNote]=useState(''),[confirmReset,setConfirmReset]=useState(false);
 const [activity,setActivity]=useState([]),[live,setLive]=useState({active:[],stream:{running:false,stopping:false,incident:0,total:0}}),[follow,setFollow]=useState(true);
 const cursor=useRef(0),followRef=useRef(true);
 const isLive=live.stream.running||live.active.length>0,following=follow&&live.stream.running;
 followRef.current=follow;
 const merge=items=>setActivity(old=>{const map=new Map(old.map(i=>[i.id,i]));items.forEach(i=>map.set(i.id,i));return [...map.values()].sort((a,b)=>a.id-b.id).slice(-3000)});
 const chosen=cases.find(c=>c.id===selected);
 const shownId=following?activity.filter(i=>i.kind!=='decision').at(-1)?.case_id:busy&&live.active.length?live.active.at(-1):selected;
 const steps=activity.filter(i=>i.case_id===shownId);
 const open=chosen&&['review','escalated'].includes(chosen.status);
 const [alertHead,alertBody]=(chosen?.analysis.warning||'').split(/: (.*)/s);
 const template=scenarios.find(s=>s.id===scenario);
 const previewDevice=chosen?.context.device||device;
 useEffect(()=>{Promise.all([api('/scenarios'),api('/cases'),api('/config')]).then(([s,c,k])=>{setScenarios(s);setCases(c);setCfg(k);setSelected(c[0]?.id||null);if(s[0]){setScenario(s[0].id);setSms(s[0].sms);setAmount(s[0].amount??'');setDevice(s[0].device)}}).catch(e=>setError(e.message))},[]);
 useEffect(()=>{let stopped=false,timer;
  async function poll(){
   try{
    const r=await api('/activity?after='+cursor.current);if(stopped)return;
    const first=cursor.current===0;
    if(r.items.length){cursor.current=r.items.at(-1).id;merge(r.items)}
    setLive({active:r.active,stream:r.stream});
    const done=r.items.filter(i=>i.kind==='completed');
    if(done.length&&!first){const c=await api('/cases');if(stopped)return;setCases(c);if(followRef.current&&r.stream.running)setSelected(done.at(-1).case_id)}
   }catch{/* the next poll retries */}
   if(!stopped)timer=setTimeout(poll,1000);
  }
  poll();return()=>{stopped=true;clearTimeout(timer)}},[]);
 useEffect(()=>{if(selected)api('/activity?case_id='+encodeURIComponent(selected)).then(r=>merge(r.items)).catch(()=>{})},[selected]);
 async function toggleStream(){setError('');const start=!live.stream.running;try{const stream=await api('/stream/'+(start?'start':'stop'),'POST');setLive(l=>({...l,stream}));if(start)setFollow(true)}catch(e){setError(e.message)}}
 function pick(id){setSelected(id);setNote('');setFollow(false)}
 function choose(id){const s=scenarios.find(x=>x.id===id);setScenario(id);setSms(s.sms);setAmount(s.amount??'');setDevice(s.device)}
 async function run(){setBusy(true);setError('');try{const c=await api('/run','POST',{scenario_id:scenario,sms,amount:amount===''?null:Number(amount),device});setCases(old=>[c,...old.filter(x=>x.id!==c.id)]);setSelected(c.id);setFollow(false);setNote('')}catch(e){setError(e.message)}finally{setBusy(false)}}
 async function decision(action){if(!chosen)return;setBusy(true);setError('');try{const c=await api('/cases/'+chosen.id+'/decision','POST',{action,note:note.trim()||'Reviewed in the demonstration.'});setCases(old=>old.map(x=>x.id===c.id?c:x));setNote('')}catch(e){setError(e.message)}finally{setBusy(false)}}
 async function reset(){setBusy(true);try{await api('/cases','DELETE');setCases([]);setActivity([]);setSelected(null)}catch(e){setError(e.message)}finally{setConfirmReset(false);setBusy(false)}}
 const nav=[['Overview',LayoutDashboard],['Case queue',ScanSearch],['Simulation lab',RadioTower]];
 return <div className="app">
  <aside className={'sidebar '+(mobileNav?'mobile-open':'')}>
   <div className="brand"><div className="brand-icon"><ShieldCheck size={25} strokeWidth={2.1}/></div><div><b>Aamin<span>AI</span></b><small>Fraud intelligence</small></div></div>
   <div className="nav-label">WORKSPACE</div>{nav.map(([n,I])=><button className={'nav '+(page===n?'active':'')} key={n} onClick={()=>{setPage(n);setMobileNav(false)}}><I size={18}/><span>{n}</span>{n==='Case queue'&&<i>{cases.filter(c=>['review','escalated'].includes(c.status)).length}</i>}</button>)}
   <div className="side-bottom"><div className="connection"><div className="conn-icon"><Bot size={19}/></div><div><b>{cfg?.openrouter_configured?'OpenRouter configured':'Offline demo'}</b><small>{cfg?.openrouter_configured?'Live tool-calling available':'Rule-based fallback'}</small></div></div><div className="legal">Synthetic data only. No connection to real payment or telecom networks.</div></div>
  </aside>
  <main>
   <header className="topbar"><div className="crumb"><button className="mobile-menu" aria-label="Menu" onClick={()=>setMobileNav(!mobileNav)}><Menu size={22}/></button><span>Workspace</span><ChevronRight size={15}/><b>{page}</b></div><div className="top-right"><Pill tone="teal">Simulation mode</Pill><div className="avatar">AA</div></div></header>
   <div className="content">
    <div className="hero"><div><div className="eyebrow"><span className="online"/> FRAUD OPERATIONS</div><h1>{page==='Overview'?'Fraud intelligence overview':page==='Case queue'?'Investigation queue':'Simulation lab'}</h1><p>{page==='Overview'?'Detect, investigate and protect every mobile wallet.':page==='Case queue'?'Review evidence before recommending protective action.':'Send synthetic network events into the agent.'}</p></div><button className="secondary" onClick={()=>setConfirmReset(true)} disabled={busy||isLive||!cases.length}><RefreshCw size={15}/> Reset demo</button></div>
    {error&&<div className="error" role="alert"><AlertTriangle size={17}/>{error}<button onClick={()=>setError('')} aria-label="Dismiss error"><X size={17}/></button></div>}
    {page==='Overview'&&<Stats cases={cases}/>}
    {page!=='Case queue'&&<div className="main-grid">
      <Card className="sim-card">
        <SectionHead title="Telecom simulator" sub="Select a synthetic event stream to investigate." extra={<span className="mini-icon"><RadioTower size={19}/></span>}/>
        <label htmlFor="scenario">Scenario</label><div className="select-wrap"><select id="scenario" value={scenario} onChange={e=>choose(e.target.value)} disabled={busy}>{scenarios.map(s=><option value={s.id} key={s.id}>{s.title}</option>)}</select><ChevronDown size={17}/></div>
        <div className="scenario-detail"><span className="scenario-device"><Smartphone size={15}/>{device}</span><p>{template?.description}</p></div>
        <label htmlFor="device">Customer device</label><div className="device-toggle">{["Basic phone","Smartphone"].map(d=><button key={d} className={device===d?"chosen":""} onClick={()=>setDevice(d)} disabled={busy}><Smartphone size={13}/>{d}</button>)}</div><label htmlFor="sms">Incoming SMS <span>Somali · test data</span></label>
        <textarea id="sms" maxLength={1000} value={sms} onChange={e=>setSms(e.target.value)} disabled={busy} rows={3}/>
        <label htmlFor="amount">Claimed payment amount (USD)</label><input id="amount" type="number" min="0" max="100000" step=".01" value={amount} onChange={e=>setAmount(e.target.value)} placeholder="No claimed amount" disabled={busy}/>
        <button className="primary run" onClick={run} disabled={busy||!sms.trim()||!template||Number(amount)<0||Number(amount)>100000}>{busy?<span className="spinner"/>:<Play size={17} fill="currentColor"/>}{busy?'Investigating events…':'Run investigation'}<ArrowUpRight size={17} className="run-end"/></button>
        <div className="caption"><LockKeyhole size={13}/> Synthetic data only. No real SMS or funds are sent.</div>
      </Card>
      <Card className="phone-card">
        <SectionHead title="Customer experience" sub={"Simulated SMS delivery · "+previewDevice} extra={<Pill tone="neutral">Preview</Pill>}/>
        <div className="phone-stage"><div className={"phone "+(previewDevice==="Smartphone"?"smart":"")}><div className="speaker"/><div className="phone-screen">
          <div className="phone-top"><span>▮▮▮</span><span>AAMIN</span><span>▰</span></div>
          <div className="phone-time">{chosen?fmtTime(chosen.created_at).slice(0,5):'09:41'}</div>
          {chosen?(chosen.analysis.warning?<div className="sms-alert"><div><MessageSquare size={13}/><strong>AAMIN ALERT</strong></div><b>{alertHead}</b><p>{alertBody}</p></div>:<div className="sms-ok"><CheckCircle2 size={23}/><b>No warning generated</b><p>{chosen.analysis.alert_status?.startsWith('withheld')?'Not enough evidence to alarm the customer. An analyst will review.':'Available evidence does not show strong fraud indicators.'}</p></div>):<div className="sms-ok"><MessageSquare size={27}/><b>Messages</b><p>Run a scenario to see the warning here.</p></div>}
          <div className="softkeys"><span>{previewDevice==="Smartphone"?"Messages":"Options"}</span><span>Back</span></div></div>{previewDevice==="Basic phone"?<><div className="phone-controls"><span>—</span><div><ChevronDown size={18}/></div><span>—</span></div><div className="keypad">{["1","2","3","4","5","6","7","8","9","*","0","#"].map(x=><span key={x}>{x}</span>)}</div></>:<div className="smart-home"/>}</div></div>
        <div className="phone-footer"><div className="foot-icon"><MessageSquare size={17}/></div><div><b>{chosen?.analysis.warning?'Warning generated · delivery simulated':'SMS-based protection'}</b><small>{chosen?.analysis.alert?.english?'English: '+chosen.analysis.alert.english:'No smartphone app or mobile data required in the proposed integrated service.'}</small></div></div>
      </Card>
    </div>}
    {page!=='Case queue'&&<Card className="live-card">
      <SectionHead title="Live investigation" sub={live.stream.running?'Simulated telecom stream · incident '+live.stream.incident+' of '+live.stream.total+(live.stream.stopping?' · stopping':''):'Start the simulated telecom stream to investigate incoming events automatically.'} extra={<div className="live-controls">{live.stream.running&&!follow&&<button className="secondary" onClick={()=>setFollow(true)}>Follow live</button>}<button className={live.stream.running?'secondary':'primary'} onClick={toggleStream} disabled={busy||live.stream.stopping}>{live.stream.running?<X size={15}/>:<Play size={15}/>}{live.stream.running?(live.stream.stopping?'Stopping…':'Stop stream'):'Start stream'}</button></div>}/>
      {steps.length?<><div className="live-case">{shownId}{live.active.includes(shownId)&&<Pill tone="teal">Investigating</Pill>}</div><Timeline items={steps}/></>:<div className="empty"><Activity size={26}/><b>No live steps to show</b><p>{chosen?'This case has no recorded timeline.':'Steps appear here as they happen.'}</p></div>}
    </Card>}
    {page!=='Simulation lab'&&<div className="invest-grid">
      <Card className="queue">
        <SectionHead title="Recent investigations" sub={cases.length+' case'+(cases.length===1?'':'s')+' in this session'}/>
        {cases.length?<div className="case-list">{cases.map(c=><button key={c.id} className={'case-row '+(c.id===selected?'selected':'')} onClick={()=>pick(c.id)}><div className={'risk-icon '+c.analysis.risk}>{c.analysis.risk==='low'?<CheckCircle2 size={19}/>:<AlertTriangle size={19}/>}</div><div className="case-meta"><b>{c.context.title}</b><small>{c.id} · {c.context.device}</small><span>{statusNames[c.status]}</span></div><div className="case-side"><Pill tone={c.analysis.risk}>{c.analysis.risk}</Pill><small>{fmtTime(c.created_at)}</small></div></button>)}</div>:<div className="empty"><ScanSearch size={28}/><b>No investigations yet</b><p>Run the telecom simulator to create your first case.</p></div>}
      </Card>
      <Card className="detail">
        <SectionHead title="Investigation details" extra={chosen&&<Pill tone={chosen.analysis.risk}>{chosen.analysis.risk} concern</Pill>}/>
        {!chosen?<div className="empty detail-empty"><FileCheck2 size={36}/><b>Waiting for an investigation</b><p>Evidence, tool results and analyst approval will appear here.</p></div>:<>
          <div className="case-heading"><div><small>{chosen.id} · {chosen.context.customer}</small><h3>{chosen.analysis.summary}</h3></div><Pill tone={chosen.analysis.mode==='openrouter'?'teal':'neutral'}>{chosen.analysis.mode==='openrouter'?(chosen.analysis.verdicts?.final.decided_by==='rules'?'OpenRouter agent · rules override':'OpenRouter agent'):'Offline rules'}</Pill></div>
          {chosen.analysis.fallback_reason&&<div className="inline-warning">{chosen.analysis.fallback_message||'Live model unavailable ('+chosen.analysis.fallback_reason+').'} Result generated using local rules.</div>}
          <p className="explanation">{chosen.analysis.explanation}</p>
          {chosen.analysis.verdicts&&<h4>How this result was reached</h4>}<Verdicts analysis={chosen.analysis} status={chosen.status}/>
          <h4>Verified synthetic evidence</h4>
          <div className="evidence">{chosen.analysis.evidence.map(e=><div className="evidence-row" key={e.label}><span className={'e-dot '+e.tone}>{e.tone==='good'?<CheckCircle2 size={16}/>:e.tone==='neutral'?<CircleDot size={16}/>:<AlertTriangle size={16}/>}</span><div><b>{e.label}</b><p>{e.detail}</p></div></div>)}</div>
          <h4>Event timeline</h4><div className="timeline">{chosen.context.events.map((e,i)=>{const I=e.type==='SMS'?MessageSquare:e.type==='CALL'?Phone:Wallet;return <div key={i} className="event"><span className="event-icon"><I size={16}/></span><div><b>{e.type==='TRANSFER'?'Transfer '+e.status:e.type==='CALL'?'Incoming call metadata':'Incoming SMS'}</b><p>{e.type==='SMS'?e.message:e.type==='CALL'?e.caller+' · '+e.count+' call(s); no audio analysed':money(e.amount)+' · '+e.recipient}</p></div><small>{fmtTime(e.timestamp)}</small></div>})}</div>
          <details className="tool-details"><summary><ListChecks size={16}/> Tool execution log <span>{chosen.analysis.trace.length} tools used</span><ChevronDown size={16}/></summary>{chosen.analysis.trace.map(t=><div className="tool" key={t.tool}><b>{t.tool}</b><small>{t.origin}</small>{t.reason&&<p>Model's stated reason: {t.reason}</p>}<pre>{JSON.stringify(t.result,null,2)}</pre></div>)}</details>
          <div className="approval"><div className="approval-head"><LockKeyhole size={19}/><div><b>Human approval</b><p>{chosen.analysis.recommendation}</p></div></div>{open&&following?<div className="decision-buttons"><button className="primary" onClick={()=>setFollow(false)}>Pause following to decide on this case</button></div>:open?<><label htmlFor="note">Analyst note (optional)</label><input id="note" value={note} maxLength={500} onChange={e=>setNote(e.target.value)} placeholder="Add a review note"/><div className="decision-buttons">{chosen.context.has_pending&&<button className="primary" onClick={()=>decision('simulate_hold')} disabled={busy}><LockKeyhole size={15}/> Simulate hold</button>}{chosen.status==='review'&&<button className="secondary" onClick={()=>decision('escalate')} disabled={busy}>Escalate</button>}<button className="secondary" onClick={()=>decision('dismiss')} disabled={busy}>Dismiss</button></div></>:<div className="decision-result"><CheckCircle2 size={17}/><b>{statusNames[chosen.status]}</b>{chosen.decision&&<span>{chosen.decision.note} · simulation only</span>}</div>}{chosen.history?.length>0&&<ol className="decision-history" aria-label="Decision history">{chosen.history.map(h=><li key={h.id}><b>{decisionNames[h.action]||h.action}</b> · {h.actor} · {new Date(h.at).toLocaleString()}<p>{h.note}</p></li>)}</ol>}</div>
        </>}
      </Card>
    </div>}
    {page==='Simulation lab'&&<Card className="lab-info"><SectionHead title="Agent workflow" sub="All actions are bounded to this synthetic environment."/><div className="flow">{[[RadioTower,'Receive events'],[Fingerprint,'Evaluate SMS'],[Database,'Verify ledger'],[MessageSquare,'Generate alert'],[FileCheck2,'Request approval']].map(([I,label],i)=><React.Fragment key={label}><div><I size={23}/><b>{label}</b></div>{i<4&&<ChevronRight size={17}/>}</React.Fragment>)}</div></Card>}
    <footer>© 2026 Aamin AI <span>Agent Week 01 · Prototype</span></footer>
   </div>
  </main>
  {confirmReset&&<div className="overlay"><div className="dialog"><h2>Reset demo data?</h2><p>This removes all synthetic investigations and saved decisions from the local database.</p><div><button className="secondary" onClick={()=>setConfirmReset(false)}>Cancel</button><button className="primary" onClick={reset} disabled={busy}>Reset demo</button></div></div></div>}
 </div>
}
createRoot(document.getElementById('root')).render(<App/>);
