import React, {useEffect, useMemo, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {ScanSearch, RadioTower, FolderOpen, ShieldAlert, MessagesSquare, Play, Square, RotateCcw, Plus, TriangleAlert, X, ArrowRight, ArrowDown, SkipForward, MessageSquare, Phone as PhoneIcon, Wallet} from 'lucide-react';
import '@fontsource-variable/onest/wght.css';
import '@fontsource/familjen-grotesk/600.css';
import './style.css';
import {api, Dialog, Mark, Risk, time, timeExact, usePlayback, useReducedMotion} from './ui.jsx';
import {capital, isOpen, manualCaseId, money, readSteps, statusNames, streamIncidents} from './investigation.js';
import Composer from './Composer.jsx';
import Phone from './Phone.jsx';
import Theatre, {Stages} from './Theatre.jsx';
import Threats from './Threats.jsx';
import Copilot, {useCopilot} from './Copilot.jsx';
import CaseDetail from './CaseDetail.jsx';

const IDLE = {active: [], stream: {running: false, stopping: false, incident: 0, total: 0}};
const RUN_KEY = 'aamin-stream-start';
const ended = steps => steps.some(s => ['completed', 'failed', 'cancelled'].includes(s.kind));
const stepsOf = (activity, id) => activity.filter(s => s.case_id === id);
const EventIcon = {SMS: MessageSquare, CALL: PhoneIcon, TRANSFER: Wallet};

function Badge({steps, behind, replaying}) {
  const mode = steps.find(s => s.kind === 'started')?.data.mode, over = ended(steps);
  const state = replaying ? 'Replay of recorded steps' : over && behind ? 'Playing back recorded steps' : over ? 'Finished' : 'Live';
  return <><span className={'badge' + (state === 'Live' ? ' live' : '')}>{state}</span>{mode && <span className="badge">{mode === 'openrouter' ? 'Live AI model + rules' : 'Offline rules'}</span>}</>;
}

function Workspace({session, setSession, scenarios, form, setForm, run, cfg, play, steps, c, decide, busy, reduced, activity, records, openSender}) {
  const stage = useRef(null), outcome = useRef(null), view = useMemo(() => readSteps(play.shown), [play.shown.length, steps.length, session]);
  const [preview, setPreview] = useState(null);
  const running = Boolean(session) && !session.error && !session.noSteps && !['done', 'failed'].includes(view.status);
  const finished = session && c && (session.noSteps || session.replaying || (view.status === 'done' && !play.behind));
  useEffect(() => { setPreview(null); if (session) stage.current?.scrollIntoView({behavior: reduced ? 'auto' : 'smooth', block: 'start'}); }, [session?.after]);
  const template = scenarios.find(s => s.id === form.scenario), device = session ? preview || session.device : form.device;
  const smsSender = steps.find(s => s.kind === 'started')?.data.sender || c?.context.sender;
  const alert = view.alert ? {text: view.alert.text, tone: view.alert.tone, english: c?.analysis.alert?.english} : null;
  return <>
    <header className="page-head"><h1>Is this message a scam?</h1><p>Check a message, screenshot or voice note. Aamin compares it with payment, sender and case records, then drafts a warning in Somali. You make the final decision.</p></header>
    <Theatre view={view} running={running} focusRef={stage} openSender={openSender} badge={session && !session.error ? <Badge steps={steps} behind={play.behind} replaying={session.replaying && running}/> : null}
      phone={<Phone device={device} onDevice={d => session ? setPreview(d) : setForm({...form, device: d})} sender={smsSender || (session ? 'Sender' : 'Incoming SMS')} sms={session ? session.sms : form.sms} alert={alert} at={c?.created_at}
        scanning={running && view.checks.message_rules.state === 'active'} note={view.alert ? 'Delivery is simulated' : finished && view.status === 'done' ? 'No customer message for this case' : 'What the customer sees'}/>}>
      {!session ? <Composer {...{scenarios, form, setForm, run, cfg}}/> : <div className="progress">
        {session.error ? <div className="stopped" role="alert"><h3>The investigation did not finish</h3><p>{session.error}</p></div> : <Stages view={view}/>}
        <div className="row">{running && c && play.behind > 2 && <button className="btn ghost" onClick={play.skip}><SkipForward size={16}/>Skip to result</button>}
          {finished && <button className="btn light" onClick={() => outcome.current?.scrollIntoView({behavior: reduced ? 'auto' : 'smooth', block: 'start'})}>{isOpen(c) ? 'See result and decide' : 'See result'}<ArrowDown size={16}/></button>}
          {finished && !session.noSteps && !reduced && <button className="btn ghost" onClick={() => { setSession({...session, replaying: true}); play.replay(); }}><RotateCcw size={16}/>Replay</button>}
          {(finished || session.error) && <button className={'btn ' + (finished ? 'ghost' : 'light')} onClick={() => { setSession(null); if (form.mode !== 'text') setForm({...form, sms: ''}); }}><Plus size={16}/>New message</button>}</div></div>}
    </Theatre>
    {finished ? <div className="result" ref={outcome}><CaseDetail c={c} steps={stepsOf(activity, c.id)} {...{decide, busy, records, openSender}}/></div> : null}
    {!session && template && <p className="about-example"><b>{template.title}.</b> {template.description}</p>}
  </>;
}

function StreamPage({live, toggle, play, incidents, cases, openCase, busy, openSender}) {
  const {running, stopping, incident, total} = live.stream;
  const last = play.shown.at(-1), shown = play.shown.filter(s => s.case_id === last?.case_id), all = incidents.find(i => i.id === last?.case_id)?.steps || [];
  const view = readSteps(shown), c = cases.find(x => x.id === last?.case_id), working = Boolean(last) && ['waiting', 'running'].includes(view.status) && (running || play.behind > 0);
  const sms = view.events.find(e => e.type === 'SMS'), alert = view.alert && {text: view.alert.text, tone: view.alert.tone, english: c?.analysis.alert?.english};
  const [device, setDevice] = useState('Basic phone');
  useEffect(() => { if (c) setDevice(c.context.device); }, [c?.id]);
  const feed = play.shown.filter(s => s.kind === 'event').reverse(), count = Math.max(total, incidents.length);
  return <>
    <header className="page-head with-action"><div><h1>Telecom stream</h1><p>Simulated messages, calls and transfers arrive on their own. Aamin investigates each one without being asked.</p></div>
      <button className={'btn big ' + (running ? '' : 'primary')} onClick={toggle} disabled={busy || stopping}>{running ? <Square size={16}/> : <Play size={17}/>}{stopping ? 'Stopping…' : running ? 'Stop stream' : 'Start stream'}</button></header>
    <ol className="track" style={{'--n': count}} aria-label="Incidents in this stream">{Array.from({length: count}, (_, i) => {
      const item = incidents[i], seen = item && play.shown.some(s => s.case_id === item.id), v = seen ? readSteps(play.shown.filter(s => s.case_id === item.id)) : null;
      const label = !v ? 'Not arrived' : v.status === 'done' ? v.risk : v.status === 'waiting' ? 'Arriving' : v.status === 'running' ? 'Checking' : 'Stopped';
      const saved = v?.status === 'done' && cases.some(x => x.id === item.id);
      return <li key={i} className={(v?.status === 'done' ? v.risk : v ? 'busy' : '') + (item?.id === last?.case_id ? ' current' : '')}>
        <button onClick={() => openCase(item.id)} disabled={!saved} aria-label={`Incident ${i + 1}: ${label}${saved ? '. Open case' : ''}`}><i>{i + 1}</i><span>{capital(label)}</span></button></li>; })}</ol>
    <Theatre view={view} running={working} openSender={openSender} badge={last ? <Badge steps={all} behind={play.behind}/> : null}
      phone={<Phone device={device} onDevice={setDevice} sender={sms?.sender} sms={sms?.message} alert={alert} at={last?.at} scanning={working && view.checks.message_rules.state === 'active'} note={alert ? 'Delivery is simulated' : 'What the customer sees'}/>}>
      {last ? <div className="progress"><Stages view={view}/>{view.status === 'done' && c && <button className="btn light" onClick={() => openCase(c.id)}>{isOpen(c) ? 'Review and decide' : 'Open case'}<ArrowRight size={16}/></button>}</div>
        : <div className="stopped"><h3>{running ? 'Waiting for the first event' : 'The stream is not running'}</h3><p>{running ? 'It will appear here as soon as it arrives.' : `Start it to send ${total || 'several'} simulated incidents, one after another. It stops by itself.`}</p></div>}
    </Theatre>
    <section className="panel feed"><h3>Events as they arrived</h3>{feed.length ? <ol className="log">{feed.map(s => { const d = s.data, I = EventIcon[d.type] || MessageSquare;
      return <li key={s.id}><time>{timeExact(s.at)}</time><I size={17}/><div><b>{d.type === 'SMS' ? 'SMS from ' + d.sender : d.type === 'CALL' ? 'Call details' : 'Transfer ' + d.status}</b>
        <p lang={d.type === 'SMS' ? 'so' : undefined}>{d.type === 'SMS' ? d.message : d.type === 'CALL' ? `${d.count} call(s) from ${d.caller}. No audio was analysed.` : `${money(d.amount)} to ${d.recipient}`}</p></div></li>; })}</ol> : <p className="muted">No events yet.{incident ? ` Incident ${incident} is on its way.` : ''}</p>}</section>
  </>;
}

const FILTERS = [['open', 'Needs a decision', isOpen], ['all', 'All', () => true], ['closed', 'Closed', c => !isOpen(c)]];
function CasesPage({cases, selected, select, activity, decide, busy, locked, askReset, records, openSender}) {
  const [filter, setFilter] = useState('open'), detail = useRef(null);
  const c = cases.find(x => x.id === selected), list = cases.filter(FILTERS.find(f => f[0] === filter)[2]);
  const waiting = cases.filter(isOpen).length, held = cases.filter(x => x.status === 'held').length;
  const pick = id => { select(id); if (matchMedia('(max-width: 900px)').matches) setTimeout(() => detail.current?.scrollIntoView({block: 'start'}), 0); };
  return <>
    <header className="page-head with-action"><div><h1>{waiting ? `${waiting} case${waiting === 1 ? '' : 's'} need${waiting === 1 ? 's' : ''} your decision` : 'Cases'}</h1>
      <p>{cases.length} investigated, {held} simulated hold{held === 1 ? '' : 's'}. Only a person can hold a transfer or close a case.</p></div>
      {askReset && <button className="btn" onClick={askReset} disabled={busy || locked || !cases.length}><RotateCcw size={16}/>Reset demo</button>}</header>
    <div className="cases"><div className="case-side"><div className="seg" role="group" aria-label="Filter cases">{FILTERS.map(([id, label, f]) => <button key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}>{label} <em>{cases.filter(f).length}</em></button>)}</div>
      {list.length ? <ul className="case-list">{list.map(x => <li key={x.id}><button aria-current={x.id === selected} onClick={() => pick(x.id)}>
        <Risk level={x.analysis.risk}>{x.analysis.risk}</Risk><b>{x.context.title}</b><p lang="so">{x.context.sms}</p><small>{statusNames[x.status]}, {time(x.created_at)}</small></button></li>)}</ul>
        : <p className="muted pad">{cases.length ? 'No cases in this list.' : 'No cases yet. Investigate a message or start the stream.'}</p>}</div>
      <div ref={detail} className="case-main">{c ? <><div className="case-title"><h2>{c.context.title}</h2><p>{c.id}, customer {c.context.customer}, {c.context.device.toLowerCase()}</p><blockquote lang="so">{c.context.sms}</blockquote>
        {c.analysis.warning && <div className="sent"><b>Somali SMS to the customer (simulated)</b><p lang="so">{c.analysis.warning}</p>{c.analysis.alert?.english && <small>{c.analysis.alert.english}</small>}</div>}</div>
        <CaseDetail c={c} steps={stepsOf(activity, c.id)} {...{decide, busy, records, openSender}}/></> : <div className="empty"><FolderOpen size={30}/><h2>Select a case</h2><p>Its evidence, result and decision options appear here.</p></div>}</div></div>
  </>;
}

const NAV = [['investigate', 'Investigate', ScanSearch], ['stream', 'Stream', RadioTower], ['cases', 'Cases', FolderOpen], ['threats', 'Threats', ShieldAlert], ['copilot', 'Copilot', MessagesSquare]];
function App() {
  const [scenarios, setScenarios] = useState([]), [cases, setCases] = useState([]), [cfg, setCfg] = useState(null), [page, setPage] = useState('investigate');
  const [form, setForm] = useState({mode: 'text', scenario: '', sms: '', amount: '', device: 'Basic phone'}), [session, setSession] = useState(null);
  const [activity, setActivity] = useState([]), [live, setLive] = useState(IDLE), [ready, setReady] = useState(false), [offline, setOffline] = useState(false);
  const [selected, setSelected] = useState(null), [busy, setBusy] = useState(false), [error, setError] = useState(''), [confirm, setConfirm] = useState(false);
  const [threats, setThreats] = useState({threshold: 4, senders: []}), [sender, setSender] = useState(null);
  const loadThreats = () => api('/threats').then(setThreats).catch(() => { /* the next update retries */ });
  const openSender = id => { setSender(id); setPage('threats'); }, openCase = id => { setSelected(id); setPage('cases'); };
  const copilot = useCopilot();
  const [runStart, setRunStart] = useState(() => Number(sessionStorage.getItem(RUN_KEY)) || 0);
  const reduced = useReducedMotion(), cursor = useRef(0), newest = useRef(0), fast = useRef(false), freshRun = useRef(false);
  const merge = items => { if (!items.length) return; newest.current = Math.max(newest.current, items.at(-1).id);
    setActivity(old => { const m = new Map(old.map(i => [i.id, i])); items.forEach(i => m.set(i.id, i)); return [...m.values()].sort((a, b) => a.id - b.id).slice(-3000); }); };
  const working = Boolean(session) && !session.result && !session.error;
  fast.current = working || live.stream.running || live.active.length > 0;

  useEffect(() => { loadThreats(); Promise.all([api('/scenarios'), api('/cases'), api('/config')]).then(([s, c, k]) => {
    setScenarios(s); setCases(c); setCfg(k); setSelected((c.find(isOpen) || c[0])?.id || null);
    if (s[0]) setForm({mode: 'text', scenario: s[0].id, sms: s[0].sms, amount: s[0].amount ?? '', device: s[0].device}); }).catch(e => setError(e.message)); }, []);
  useEffect(() => { let stop = false, timer;
    (async function poll() {
      try {
        const r = await api('/activity?after=' + cursor.current); if (stop) return;
        const first = !cursor.current;
        if (r.items.length) { cursor.current = r.items.at(-1).id; merge(r.items); }
        setLive({active: r.active, stream: r.stream}); setReady(true); setOffline(false);
        if (!first && r.items.some(i => ['completed', 'decision'].includes(i.kind))) { const c = await api('/cases'); if (stop) return; setCases(c); loadThreats(); }
      } catch { if (!stop) setOffline(true); }
      if (!stop) timer = setTimeout(poll, fast.current ? 450 : 1500);
    })(); return () => { stop = true; clearTimeout(timer); }; }, []);
  useEffect(() => { if (selected) api('/activity?case_id=' + encodeURIComponent(selected)).then(r => merge(r.items)).catch(() => {}); }, [selected]);
  useEffect(() => { window.scrollTo(0, 0); }, [page]);

  const caseId = session ? session.result || manualCaseId(activity, session.after) : null;
  const steps = useMemo(() => caseId ? stepsOf(activity, caseId).filter(s => s.kind !== 'decision') : [], [activity, caseId]);
  const manual = usePlayback(steps, session?.after ?? 'none', 0, reduced);
  // The server knows how many incidents this run has played; older runs in the log are not shown.
  const incidents = useMemo(() => { const all = streamIncidents(activity, runStart); return live.stream.incident ? all.slice(-live.stream.incident) : []; }, [activity, runStart, live.stream.incident]);
  const streamSteps = useMemo(() => incidents.flatMap(i => i.steps).sort((a, b) => a.id - b.id), [incidents]);
  const flow = usePlayback(streamSteps, ready ? 'run' + runStart : 'loading', ready && !freshRun.current ? streamSteps.length : 0, reduced);

  async function run() {
    const after = newest.current, now = {after, sms: form.sms, device: form.device, result: null};
    setSession(now); setError('');
    try {
      const c = await api('/run', 'POST', {scenario_id: form.scenario, sms: form.sms, amount: form.amount === '' ? null : Number(form.amount), device: form.device, input_type: form.mode});
      let noSteps = false;
      try { const r = await api('/activity?case_id=' + encodeURIComponent(c.id)); merge(r.items); noSteps = !r.items.length; } catch { noSteps = true; }
      setCases(old => [c, ...old.filter(x => x.id !== c.id)]); setSelected(c.id);
      setSession(s => s?.after === after ? {...s, result: c.id, noSteps} : s);
    } catch (e) { setSession(s => s?.after === after ? {...s, error: e.message} : s); }
  }
  async function toggle() {
    setBusy(true); setError('');
    try { const start = !live.stream.running;
      if (start) { const stream = await api('/stream/start', 'POST'), from = newest.current; freshRun.current = true; sessionStorage.setItem(RUN_KEY, from); setRunStart(from); setLive(l => ({...l, stream})); }
      else { const stream = await api('/stream/stop', 'POST'); setLive(l => ({...l, stream})); }
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function decide(id, action, note) {
    setBusy(true); setError('');
    try { const c = await api('/cases/' + id + '/decision', 'POST', {action, note: note.trim() || 'Reviewed in the demonstration.'}); setCases(old => old.map(x => x.id === c.id ? c : x)); loadThreats(); return true; }
    catch (e) { setError(e.message); return false; } finally { setBusy(false); }
  }
  async function decideFile(id, action, note, considered) {
    setBusy(true); setError('');
    try { await api('/threats/' + id + '/decision', 'POST', {action, note: note.trim() || 'Reviewed in the demonstration.', spoofing_considered: considered}); await loadThreats(); return true; }
    catch (e) { setError(e.message); return false; } finally { setBusy(false); }
  }
  async function reset() {
    setBusy(true);
    try { await api('/cases', 'DELETE'); setCases([]); setActivity([]); setSelected(null); setSession(null); copilot.clear(); loadThreats(); } catch (e) { setError(e.message); } finally { setConfirm(false); setBusy(false); }
  }
  const files = threats.senders.filter(t => t.red_file?.status === 'open').length, records = threats.senders;
  const waiting = cases.filter(isOpen).length, result = session?.result ? cases.find(c => c.id === session.result) : null;
  return <>
    <a className="skip" href="#main">Skip to content</a>
    <div className="bar"><div className="bar-in"><div className="brand"><Mark/><b>Aamin AI</b></div>
      <nav aria-label="Main">{NAV.map(([id, label, I]) => <button key={id} aria-current={page === id ? 'page' : undefined} onClick={() => setPage(id)}><I size={19}/><span>{label}</span>
        {id === 'cases' && waiting > 0 && <em aria-label={waiting + ' need a decision'}>{waiting}</em>}{id === 'threats' && files > 0 && <em className="red" aria-label={files + ' files need a decision'}>{files}</em>}{id === 'stream' && live.stream.running && <i className="dot" aria-label="running"/>}</button>)}</nav>
      <div className="system"><span className={'state ' + (offline ? 'off' : cfg?.openrouter_configured ? 'on' : '')}>{offline ? 'Server not responding' : !cfg ? 'Connecting' : cfg.openrouter_configured ? 'Live AI configured' : 'Offline rules'}</span><span className="sim">Simulation</span></div></div></div>
    <main id="main" tabIndex={-1}>
      {error && <div className="error" role="alert"><TriangleAlert size={18}/><span>{error}</span><button onClick={() => setError('')} aria-label="Dismiss"><X size={18}/></button></div>}
      {page === 'investigate' && <Workspace {...{session, setSession, scenarios, form, setForm, run, cfg, steps, decide, busy, reduced, activity, records, openSender}} play={manual} c={result}/>}
      {page === 'stream' && <StreamPage {...{live, toggle, incidents, cases, busy, openCase, openSender}} play={flow}/>}
      {page === 'cases' && <CasesPage {...{cases, selected, activity, decide, busy, records, openSender}} select={setSelected} locked={live.stream.running || live.active.length > 0} askReset={cfg?.public_demo ? null : () => setConfirm(true)}/>}
      {page === 'threats' && <Threats {...{threats, sender, busy, openCase}} select={setSender} decide={decideFile}/>}
      {page === 'copilot' && <Copilot {...{copilot, cfg, openCase, openSender, reduced}} records={cases.length}/>}
    </main>
    <footer>Aamin AI prototype. All people, payments and messages are made up. Not connected to any telecom, bank or wallet.{cfg?.public_demo && ' Public demo: use made-up data only. Your cases are private to this browser and are deleted after 7 days without use.'}</footer>
    {confirm && <Dialog title="Reset the demo?" onClose={() => setConfirm(false)} actions={<><button className="btn" onClick={() => setConfirm(false)}>Keep everything</button><button className="btn primary" onClick={reset} disabled={busy}>Reset demo</button></>}><p>This deletes every synthetic case, Red File, decision and recorded step on this computer.</p></Dialog>}
  </>;
}
createRoot(document.getElementById('root')).render(<App/>);
