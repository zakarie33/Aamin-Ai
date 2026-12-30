import React, {useEffect, useRef, useState} from 'react';
import {ArrowRight, ArrowUp, Check, ChevronDown, FileSearch, FolderClosed, LoaderCircle, LockKeyhole, Plus, Square, TriangleAlert} from 'lucide-react';
import {Mark, Risk, time} from './ui.jsx';
import {capital, statusNames} from './investigation.js';
import {OLD_SERVER} from './errors.js';
import {historyOf, linkParts, stepText, streamCopilot, textBlocks} from './copilot.js';

const STARTERS = [['Senders', 'Which senders need attention first, and why?'], ['Trends', 'What are the main fraud trends this week?'], ['Decisions', 'Which cases are waiting for a decision?'],
  ['Payments', 'Which refund claims had no matching payment?'], ['Warnings', 'What warnings have customers received?'], ['Prevention', 'What should we do to prevent the fraud we are seeing?']];
const FILE_STATUS = {open: 'needs a decision', monitoring: 'being monitored', blocked: 'blocked (simulated)', closed: 'closed'};

export function useCopilot() {
  const [turns, setTurns] = useState([]), [draft, setDraft] = useState(''), control = useRef(null), next = useRef(0);
  const busy = turns.some(t => t.running), patch = (id, change) => setTurns(old => old.map(t => t.id === id ? {...t, ...change(t)} : t));
  async function ask(text) {
    const question = text.trim(); if (!question || busy) return;
    const id = ++next.current, c = control.current = new AbortController(), history = historyOf(turns);
    setDraft(''); setTurns(old => [...old, {id, question, steps: [], phase: 'thinking', running: true}]);
    try { await streamCopilot({question, history}, e => patch(id, t => e.type === 'tool' ? {steps: [...t.steps, e], phase: 'thinking'} : e.type === 'answer' ? {result: e} : e.type === 'error' ? {error: e.message} : {phase: e.type}), c.signal); }
    catch (e) { patch(id, () => c.signal.aborted ? {stopped: true} : {error: e.message}); }
    finally { patch(id, () => ({running: false})); }
  }
  return {turns, draft, setDraft, ask, busy, stop: () => control.current?.abort(), clear: () => { control.current?.abort(); setTurns([]); }};
}

function Linked({text, references, open}) {
  return linkParts(text, references).map((p, i) => typeof p === 'string' ? p : <button key={i} className="cite" onClick={() => open(p)}>{p.id}</button>);
}

function Answer({r, steps, open}) {
  const link = t => <Linked text={t} references={r.references} open={open}/>;
  return <div className="answer">
    <div className="answer-text">{textBlocks(r.answer).map((b, i) => b.type === 'p' ? <p key={i}>{link(b.text)}</p> : <ul key={i}>{b.items.map((t, n) => <li key={n}>{link(t)}</li>)}</ul>)}</div>
    {r.unmatched_figures.length > 0 && <p className="notice"><TriangleAlert size={17}/><span>Aamin could not match {r.unmatched_figures.join(', ')} to its records. Check before relying on {r.unmatched_figures.length === 1 ? 'it' : 'them'}.</span></p>}
    {r.recommendations.length > 0 && <section><h3>Recommended next steps</h3><ol className="steps">{r.recommendations.map((t, i) => <li key={i}>{link(t)}</li>)}</ol></section>}
    {r.uncertainties.length > 0 && <section className="unsure"><h3>What is uncertain</h3><ul>{r.uncertainties.map((t, i) => <li key={i}>{link(t)}</li>)}</ul></section>}
    {r.references.length > 0 && <section><h3>Records cited</h3><ul className="cards">{r.references.map(x => <li key={x.id}><button onClick={() => open(x)}>{x.type === 'case' ? <FileSearch size={18}/> : <FolderClosed size={18}/>}
      <span><b>{x.id}</b><small>{x.label}, {x.type === 'case' ? statusNames[x.status].toLowerCase() : FILE_STATUS[x.status]}</small></span>{x.risk ? <Risk level={x.risk}>{x.risk}</Risk> : <span className="file-chip">Red File</span>}</button></li>)}</ul></section>}
    {r.kind === 'data' ? <details><summary>How this was answered<span>{steps.length} lookup{steps.length === 1 ? '' : 's'}</span><ChevronDown size={17}/></summary><ul className="trail">{steps.map((s, i) => <li key={i}><Check size={16}/>{stepText(s)}</li>)}</ul>
      <p className="fine">Records as of {time(r.as_of)}. The IDs and figures were found in these records. The wording and conclusions are the AI model's, so check important points in the case.</p></details>
      : r.kind === 'general' && <p className="fine">General guidance. No Aamin records were used.</p>}
  </div>;
}

function Working({t}) {
  return <div className="working"><div className="pulse" aria-hidden="true"><Mark size={40}/></div><div><b role="status">{t.phase === 'checking' ? 'Checking the answer against the records…' : t.steps.length ? 'Reading what was found…' : 'Deciding which records to read…'}</b>
    <ul className="trail">{t.steps.map((s, i) => <li key={i}><Check size={16}/>{stepText(s)}</li>)}</ul></div></div>;
}

function Ask({copilot, off, focus}) {
  const {draft, setDraft, ask, busy, stop} = copilot, box = useRef(null);
  useEffect(() => { if (focus && matchMedia('(min-width: 701px)').matches) box.current?.focus({preventScroll: true}); }, []);
  useEffect(() => { const b = box.current; b.style.height = 'auto'; b.style.height = Math.min(b.scrollHeight + 2, 160) + 'px'; }, [draft]);
  return <form className="ask" onSubmit={e => { e.preventDefault(); ask(draft); }}><label className="sr" htmlFor="ask">Your question</label>
    <textarea id="ask" ref={box} rows={1} maxLength={600} value={draft} disabled={off} onChange={e => setDraft(e.target.value)} placeholder="Ask in English or Somali"
      onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); ask(draft); } }}/>
    {busy ? <button type="button" className="send" onClick={stop} aria-label="Stop"><Square size={16}/></button> : <button className="send" disabled={off || !draft.trim()} aria-label="Ask"><ArrowUp size={20}/></button>}</form>;
}

export default function Copilot({copilot, cfg, records, openCase, openSender, reduced}) {
  const {turns, ask, busy, clear} = copilot, old = Boolean(cfg) && !cfg.copilot, off = old || cfg?.openrouter_configured === false, last = useRef(null);
  const open = r => r.type === 'case' ? openCase(r.id) : openSender(r.sender);
  useEffect(() => { if (turns.length) last.current?.scrollIntoView({behavior: reduced ? 'auto' : 'smooth', block: 'start'}); }, [turns.length]);
  if (!turns.length) return <section className="hello theatre"><div className="hello-in"><Mark size={52}/><h1>Intelligence Copilot</h1>
    <p>Ask about cases, payments, senders, trends, warnings and decisions. Aamin looks up its own records and shows which ones it used.</p>
    {off ? <p className="notice">{old ? OLD_SERVER : 'The Copilot needs the live AI model, which is not set up. Your records are still on the Cases and Threats pages.'}</p> : <Ask copilot={copilot} focus/>}
    {!off && <ul className="starters">{STARTERS.map(([topic, q]) => <li key={q}><button onClick={() => ask(q)}><small>{topic}</small><span>{q}</span><ArrowRight size={17}/></button></li>)}</ul>}
    <p className="limits"><LockKeyhole size={16}/><span>Read-only. It cannot block a sender, hold a transfer or change a record.{records ? '' : ' There are no cases yet, so start the stream first.'} Questions and the synthetic records used are sent to the live AI model.</span></p></div></section>;
  return <div className="chat"><header className="chat-head"><div><h1>Intelligence Copilot</h1><p><LockKeyhole size={15}/>Read-only. Uses Aamin's synthetic records.</p></div><button className="btn" onClick={clear}><Plus size={16}/>New chat</button></header>
    <ol className="turns">{turns.map((t, i) => <li key={t.id} ref={i === turns.length - 1 ? last : null}><p className="question"><span className="sr">You asked: </span>{t.question}</p>
      {t.result ? <Answer r={t.result} steps={t.steps} open={open}/> : t.running ? <Working t={t}/> : <div className="failed" role="alert"><p>{t.stopped ? 'You stopped this answer.' : t.error}</p><button className="btn" onClick={() => ask(t.question)} disabled={busy}>Ask again</button></div>}</li>)}</ol>
    <div className="ask-bar"><Ask copilot={copilot} off={off} focus/></div></div>;
}
