import React, {useState} from 'react';
import {ChevronDown, Lock, ShieldAlert, ArrowUpRight, X, CircleCheck} from 'lucide-react';
import {Risk, timeExact} from './ui.jsx';
import {RecordNote} from './RedFile.jsx';
import {checkName, decisionNames, describeStep, isOpen, money, statusNames, toneWord} from './investigation.js';

const HEAD = {high: 'Strong signs of fraud', medium: 'Not certain. Check before acting', low: 'No strong signs of fraud'};
const DECIDER = {agreement: 'The live model and the rules agree.', llm: 'The live model raised the rules’ result.', rules: 'The rules set a minimum the model cannot lower.', rules_only: 'Only the local rules were used.'};

export function Verdict({c}) {
  const a = c.analysis, v = a.verdicts;
  return <section className={'verdict ' + a.risk}>
    <div className="verdict-main"><Risk level={a.risk}/><h2>{HEAD[a.risk]}</h2><p className="lead">{a.summary}</p><p>{a.explanation}</p>
      {a.fallback_reason && <p className="notice">{a.fallback_message || 'The live model was unavailable.'} This result comes from the local rules.</p>}</div>
    {v ? <div className="reached"><h3>How Aamin reached this</h3>
      <dl><div><dt>Live AI model</dt><dd>{v.llm.risk ? <Risk level={v.llm.risk}/> : <span className="muted">{v.llm.status === 'failed' ? 'Unavailable' : 'Not configured'}</span>}</dd></div>
        <div><dt>Local rules</dt><dd><Risk level={v.rules.risk}/></dd></div>
        <div className="final"><dt>Final result</dt><dd><Risk level={v.final.risk}/></dd></div></dl>
      <p>{DECIDER[v.final.decided_by]}{a.usage ? ` ${a.usage.requests} model request(s) in ${(a.usage.latency_ms / 1000).toFixed(1)} s.` : ''}</p></div>
      : <div className="reached"><h3>How Aamin reached this</h3><p>{a.mode === 'openrouter' ? 'Live model' : 'Local rules'}. Separate verdicts were not recorded for this older case.</p></div>}
  </section>;
}

const SOURCE = {screenshot: 'Text read from a screenshot by the AI model, then checked by the user.', voice_note: 'Text taken from a voice note by the AI model, then checked by the user.'};

export function Guidance({c}) {
  const steps = c.analysis.guidance;
  if (!steps?.length) return null; // cases saved before guidance existed
  return <section className="panel guidance"><h3>What the customer should do now</h3><ol className="steps">{steps.map(s => <li key={s.en}><b>{s.en}</b><span lang="so">{s.so}</span></li>)}</ol></section>;
}

export function Evidence({c}) {
  return <section className="panel"><h3>What Aamin found</h3>{SOURCE[c.context.input_type] && <p className="muted">{SOURCE[c.context.input_type]}</p>}
    <ul className="evidence">{c.analysis.evidence.map((e, i) => <li key={e.label + i} className={e.tone}><span className="tone">{toneWord[e.tone]}</span><div><b>{e.label}</b><p>{e.detail}</p></div></li>)}</ul></section>;
}

export function Decision({c, decide, busy}) {
  const [note, setNote] = useState(''), open = isOpen(c), act = action => decide(c.id, action, note).then(ok => ok && setNote(''));
  return <section className={'panel decision' + (open ? ' open' : '')}>
    <h3>{open ? <><ShieldAlert size={18}/>Your decision</> : <><CircleCheck size={18}/>{statusNames[c.status]}</>}</h3>
    {open ? <><p>{c.analysis.recommendation}. Nothing happens until you choose.</p>
      <label htmlFor={'note-' + c.id}>Note <span>optional</span></label>
      <textarea id={'note-' + c.id} rows={2} maxLength={500} value={note} onChange={e => setNote(e.target.value)} placeholder="Why are you making this choice?"/>
      <div className="choices">
        {c.context.has_pending && <button className="btn primary" onClick={() => act('simulate_hold')} disabled={busy}><Lock size={16}/><span>Hold the transfer<small>Simulated. No real money is touched</small></span></button>}
        {c.status === 'review' && <button className="btn" onClick={() => act('escalate')} disabled={busy}><ArrowUpRight size={16}/><span>Escalate<small>Keep open for a later decision</small></span></button>}
        <button className="btn" onClick={() => act('dismiss')} disabled={busy}><X size={16}/><span>Dismiss<small>Close without action</small></span></button></div></>
      : <p>{c.status === 'cleared' ? 'Low risk, so no decision was needed.' : 'This case is closed. Simulation only.'}</p>}
    {c.history?.length > 0 && <><h4>Decision history</h4><ol className="history">{c.history.map(h => <li key={h.id}><b>{decisionNames[h.action] || h.action}</b><span>{h.actor}, {new Date(h.at).toLocaleString()}</span><p>{h.note}</p></li>)}</ol></>}
  </section>;
}

export function Records({c, steps}) {
  return <section className="records">
    <details><summary>Messages, calls and transfers<span>{c.context.events.length}</span><ChevronDown size={17}/></summary>
      <ol className="log">{c.context.events.map((e, i) => <li key={i}><time>{timeExact(e.timestamp)}</time><div><b>{e.type === 'SMS' ? 'SMS from ' + e.sender : e.type === 'CALL' ? 'Call details' : 'Transfer ' + e.status}</b>
        <p lang={e.type === 'SMS' ? 'so' : undefined}>{e.type === 'SMS' ? e.message : e.type === 'CALL' ? `${e.count} call(s) from ${e.caller}. No audio was analysed.` : `${money(e.amount)} to ${e.recipient}`}</p></div></li>)}</ol></details>
    <details><summary>Recorded investigation steps<span>{steps.length}</span><ChevronDown size={17}/></summary>
      {steps.length ? <ol className="log">{steps.map(s => { const [t, d] = describeStep(s); return <li key={s.id}><time>{timeExact(s.at)}</time><div><b>{t}</b>{d && <p>{d}</p>}</div></li>; })}</ol> : <p className="muted">No steps were recorded for this case.</p>}</details>
    <details><summary>Technical tool results<span>{c.analysis.trace.length}</span><ChevronDown size={17}/></summary>
      {c.analysis.trace.map(t => <div className="tool" key={t.tool}><b>{checkName(t.tool)}</b> <span>{t.origin === 'OpenRouter agent' ? 'Chosen by the live model' : t.origin}</span>{t.reason && <p>Stated reason: {t.reason}</p>}<pre tabIndex={0}>{JSON.stringify(t.result, null, 2)}</pre></div>)}</details>
  </section>;
}

export default function CaseDetail({c, steps, decide, busy, records, openSender}) {
  const record = records.find(r => r.sender === c.context.sender);
  return <div className="case-detail"><Verdict c={c}/><RecordNote record={record} onOpen={() => openSender(record.sender)}/><div className="split"><div><Guidance c={c}/><Evidence c={c}/><Records c={c} steps={steps}/></div><Decision key={c.id} c={c} decide={decide} busy={busy}/></div></div>;
}
