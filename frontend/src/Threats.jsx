import React, {useEffect, useRef, useState} from 'react';
import {Ban, ChevronDown, Eye, FolderClosed, FolderSearch, RotateCcw, ShieldAlert, X} from 'lucide-react';
import {statusNames} from './investigation.js';

const FILE_STATUS = {open: 'Needs a decision', monitoring: 'Being monitored', blocked: 'Blocked (simulated)', closed: 'Closed'};
const DONE = {block_sender: 'Sender blocked (simulated)', monitor: 'Set to monitoring', close: 'File closed', lift_block: 'Block lifted'};
const SENT = {created: 'First report', update: 'Update', correction: 'Correction'};
const date = s => s ? new Date(s).toLocaleString([], {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'}) : '—';
const kind = p => p.red_file ? p.spoofing ? 'spoof' : 'filed' : 'watch';
const label = p => p.red_file ? p.spoofing ? 'Spoofing alert' : 'Red File' : 'Watching';

function Pips({p}) {
  const total = Math.max(p.threshold, p.incident_count);
  return <span className={'pips ' + kind(p)} aria-hidden="true">{total <= 12 && Array.from({length: total}, (_, i) => <i key={i} className={i < p.incident_count ? 'on' : ''}/>)}</span>;
}

function FileDecision({p, decide, busy}) {
  const f = p.red_file, [note, setNote] = useState(''), [checked, setChecked] = useState(false), can = a => f.allowed_actions.includes(a);
  const act = action => decide(f.id, action, note, checked).then(ok => { if (ok) { setNote(''); setChecked(false); } });
  return <section className={'panel decision' + (f.status === 'open' ? ' open' : '')}>
    <h3><ShieldAlert size={18}/>{f.status === 'open' ? 'Your decision' : FILE_STATUS[f.status]}</h3>
    <p>The file and the provider report were created automatically. Blocking is not automatic: only you can approve it, and here it is only simulated.</p>
    {f.allowed_actions.length > 0 && <><label htmlFor="file-note">Note <span>optional</span></label>
      <textarea id="file-note" rows={2} maxLength={500} value={note} onChange={e => setNote(e.target.value)} placeholder="Why are you making this choice?"/></>}
    {can('block_sender') && <label className="check-line"><input type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)}/><span>I have considered that someone else may be using this sender ID.</span></label>}
    {['open', 'monitoring'].includes(f.status) && !can('block_sender') && <p className="notice">{p.spoofing ? 'Blocking is not available. This name belongs to a verified sender and may be spoofed.' : `Blocking is not available. Fewer than ${p.threshold} incidents still count.`}</p>}
    {f.status === 'blocked' && !p.reached && <p className="notice">Only {p.incident_count} incident{p.incident_count === 1 ? '' : 's'} still count, below the limit of {p.threshold}. Consider lifting the block.</p>}
    <div className="choices">
      {can('block_sender') && <button className="btn danger" disabled={busy || !checked} onClick={() => act('block_sender')}><Ban size={16}/><span>Block sender<small>Simulated. No transfer is changed</small></span></button>}
      {can('monitor') && <button className="btn" disabled={busy} onClick={() => act('monitor')}><Eye size={16}/><span>Keep monitoring<small>No restriction. New incidents are still reported</small></span></button>}
      {can('close') && <button className="btn" disabled={busy} onClick={() => act('close')}><X size={16}/><span>Close file<small>Reopens if there is a new incident</small></span></button>}
      {can('lift_block') && <button className="btn" disabled={busy} onClick={() => act('lift_block')}><RotateCcw size={16}/><span>Lift the block<small>Return the file to review</small></span></button>}</div>
    {f.history.length > 0 && <><h4>Decision history</h4><ol className="history">{f.history.map(h => <li key={h.id}><b>{DONE[h.action]}</b><span>{h.actor}, {date(h.at)}</span><p>{h.note}</p></li>)}</ol></>}
  </section>;
}

function Dossier({p, decide, busy, openCase}) {
  const f = p.red_file, most = Math.max(1, ...p.patterns.map(x => x.count));
  return <article className={'dossier ' + kind(p)}>
    <div className="tab"><FolderClosed size={16}/>{label(p)}{f && ' ' + f.id}</div>
    <header><div><p>Sender ID</p><h2>{p.sender}</h2></div>{f && <span className="file-status">{FILE_STATUS[f.status]}</span>}
      <dl><div><dt>Fraud incidents</dt><dd>{p.incident_count}</dd></div><div><dt>Customers targeted</dt><dd>{p.customers}</dd></div>
        <div><dt>First detected</dt><dd>{date(p.first_seen)}</dd></div><div><dt>Last detected</dt><dd>{date(p.last_seen)}</dd></div></dl>
      {!f && <p className="until">{p.reached ? 'The limit has been reached. The file opens at the next check.' : `A Red File opens automatically at ${p.threshold} separate incidents.`}</p>}</header>
    <div className="split"><div>
      <section className="panel"><h3>Fraud patterns</h3>{p.patterns.length ? <ul className="patterns">{p.patterns.map(x => <li key={x.name}><span>{x.name}</span><i><b style={{width: x.count / most * 100 + '%'}}/></i><em>{x.count}</em></li>)}</ul> : <p className="muted">No incident counts at the moment.</p>}</section>
      <section className="panel"><h3>Recommended provider actions</h3><ol className="steps">{p.recommended_actions.map(a => <li key={a}>{a}</li>)}</ol></section>
      <section className="panel"><h3>Incident history</h3><ol className="incidents">{p.incidents.map(i => <li key={i.case_id}>
        <div className="incident-top"><time>{date(i.at)}</time><span>{statusNames[i.status]}</span></div><b>{i.patterns.join(', ')}</b><p>Customer {i.customer}</p><blockquote lang="so">{i.message}</blockquote>
        <ul>{i.evidence.map((e, n) => <li key={n}><b>{e.label}.</b> {e.detail}</li>)}</ul>
        <div className="row"><button className="link" onClick={() => openCase(i.case_id)}>Open case {i.case_id}</button>{i.repeats.length > 0 && <span className="muted">Seen {i.repeats.length + 1} times, counted once</span>}</div></li>)}</ol></section>
      <div className="records">
        {f && <details><summary>Reports to the provider (simulated)<span>{f.escalations.length}</span><ChevronDown size={17}/></summary>
          <ol className="log">{f.escalations.map(e => <li key={e.id}><time>{date(e.at)}</time><div><b>{SENT[e.kind]}</b><p>{e.summary}</p><p>Shares {e.report.case_ids.length} case numbers and the patterns found. No message text or customer details.</p></div></li>)}</ol></details>}
        <details><summary>High-risk cases not counted<span>{p.excluded.length}</span><ChevronDown size={17}/></summary>{p.excluded.length ? <ul className="log">{p.excluded.map(x => <li key={x.case_id}><div><button className="link" onClick={() => openCase(x.case_id)}>{x.case_id}</button><p>{x.reason}</p></div></li>)}</ul> : <p className="muted pad">None. Repeats and dismissed cases would be listed here.</p>}</details></div>
    </div>{f ? <FileDecision key={f.id} p={p} decide={decide} busy={busy}/> : <section className="panel decision"><h3><Eye size={18}/>Watching</h3><p>No action is needed on this sender yet. Decide on its individual cases as usual.</p></section>}</div>
  </article>;
}

export default function Threats({threats, sender, select, decide, busy, openCase}) {
  const list = threats.senders, p = list.find(x => x.sender === sender) || list[0], files = list.filter(x => x.red_file).length, detail = useRef(null);
  const first = useRef(true);
  useEffect(() => { if (first.current) { first.current = false; return; } if (matchMedia('(max-width: 900px)').matches) detail.current?.scrollIntoView({block: 'start'}); }, [sender]);
  return <><header className="page-head"><h1>Threat Intelligence</h1><p>Aamin remembers every sender across all cases. {threats.threshold} separate, evidence-backed fraud incidents open a Red File and notify the provider (simulated).</p></header>
    {!list.length ? <div className="empty"><FolderSearch size={32}/><h2>No suspicious senders yet</h2><p>Senders appear here after their first evidence-backed fraud incident. The stream includes one repeat offender.</p></div> :
      <div className="cases"><div className="case-side"><p className="list-title">{list.length} sender{list.length === 1 ? '' : 's'}, {files} file{files === 1 ? '' : 's'}</p><ul className="case-list">{list.map(x => <li key={x.sender}><button aria-current={x.sender === p.sender} onClick={() => select(x.sender)}>
        <span className={'file-chip ' + kind(x)}>{label(x)}</span><b>{x.sender}</b><p>{x.incident_count} of {x.threshold} incidents</p><Pips p={x}/></button></li>)}</ul></div>
        <div className="case-main" ref={detail}><Dossier key={p.sender} p={p} decide={decide} busy={busy} openCase={openCase}/></div></div>}</>;
}
