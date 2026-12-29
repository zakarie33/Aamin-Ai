import React, {useEffect, useRef, useState} from 'react';
import {FileAudio, Image, LoaderCircle, MessageSquareText, ScanSearch, Upload} from 'lucide-react';
import {money} from './investigation.js';
import {readFile} from './ui.jsx';

const MODES = [['text', 'Message', MessageSquareText], ['screenshot', 'Screenshot', Image], ['voice_note', 'Voice', FileAudio]];
const FILES = {
  screenshot: {accept: 'image/png,image/jpeg,image/webp', max: 20, title: 'Choose a screenshot', hint: 'PNG, JPEG or WebP', action: 'Read the screenshot', busy: 'Reading the screenshot…', none: 'No readable message was found in this picture.'},
  voice_note: {accept: '.mp3,.wav,.ogg,.opus,.m4a,.flac,audio/*', max: 8, title: 'Choose a voice note', hint: 'MP3, WAV, OGG, M4A or FLAC, up to 8 MB', action: 'Turn speech into text', busy: 'Listening to the voice note…', none: 'No understandable speech was found in this recording.'},
};

function FileReader({mode, form, setForm, cfg}) {
  const [file, setFile] = useState(null), [url, setUrl] = useState(null), [agreed, setAgreed] = useState(false), [state, setState] = useState({}), f = FILES[mode], input = useRef(null), turn = useRef(0);
  useEffect(() => { if (!file) { setUrl(null); return; } const u = URL.createObjectURL(file); setUrl(u); return () => URL.revokeObjectURL(u); }, [file]);
  useEffect(() => () => { turn.current = -1; }, []);
  function choose(next) {
    if (!next) return;
    turn.current++; setForm(old => ({...old, sms: ''}));
    if (next.size > f.max * 1e6) { setFile(null); setState({error: `This file is too large. The limit is ${f.max} MB.`}); return; }
    setFile(next); setState({});
  }
  async function read() {
    const mine = ++turn.current; setState({busy: true});
    try {
      const r = await readFile(mode, file); if (turn.current !== mine) return;
      if (!r.found) { setState({error: f.none}); return; }
      setForm(old => ({...old, sms: r.text})); setState({done: r});
    } catch (e) { if (turn.current === mine) setState({error: e.message}); }
  }
  if (cfg && !cfg.openrouter_configured) return <p className="notice">Reading files needs the live AI model, which is not set up. Type the words under Message instead.</p>;
  return <div className="reader">
    <input ref={input} className="sr" type="file" id="file" accept={f.accept} onChange={e => { choose(e.target.files[0]); e.target.value = ''; }}/>
    <label htmlFor="file" className={'drop' + (file ? ' has' : '')} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); choose(e.dataTransfer.files[0]); }}>
      {file && mode === 'screenshot' && url ? <img src={url} alt="Your chosen screenshot"/> : <Upload size={22}/>}<span><b>{file ? file.name : f.title}</b><small>{file ? 'Choose a different file' : f.hint}</small></span></label>
    {file && mode === 'voice_note' && url && <audio controls src={url} aria-label="Play the voice note"/>}
    {file && !state.done && <><label className="check-line"><input type="checkbox" checked={agreed} onChange={e => setAgreed(e.target.checked)}/><span>This file is made up. It may be sent to the AI model, unmasked, to be read.</span></label>
      <button type="button" className="btn" onClick={read} disabled={!agreed || state.busy}>{state.busy && <LoaderCircle className="spin" size={18}/>}{state.busy ? f.busy : f.action}</button></>}
    <div aria-live="polite">{state.error && <p className="notice">{state.error}</p>}
      {state.done?.amounts?.length > 0 && <p className="notice">Check the amount: Aamin {mode === 'voice_note' ? 'heard' : 'read'} <b>{state.done.amounts.map(money).join(', ')}</b>. If that is wrong, correct the text below.</p>}
      {state.done && <p className="fine">{state.done.truncated ? 'Only the first 1,000 characters are shown. Check the rest separately. ' : ''}{state.done.unclear ? 'Some words were not clear and are marked [unclear]. ' : ''}Compare the text with your file and correct any mistakes.</p>}</div>
  </div>;
}

export default function Composer({scenarios, form, setForm, run, cfg}) {
  const amount = Number(form.amount), bad = form.amount !== '' && !(amount >= 0 && amount <= 100000), text = form.mode === 'text';
  const pick = s => setForm({...form, scenario: s.id, sms: s.sms, amount: s.amount ?? '', device: s.device});
  const mode = id => { if (id === form.mode) return; if (id === 'text') setForm({...form, mode: id, ...(scenarios[0] ? {scenario: scenarios[0].id, sms: scenarios[0].sms, amount: scenarios[0].amount ?? ''} : {})}); else setForm({...form, mode: id, scenario: 'own_message', sms: '', amount: ''}); };
  return <form className="composer" onSubmit={e => { e.preventDefault(); run(); }}>
    <h3>What do you want to check?</h3>
    <div className="seg modes" role="group" aria-label="Type of message">{MODES.map(([id, label, I]) => <button type="button" key={id} aria-pressed={form.mode === id} onClick={() => mode(id)}><I size={16}/>{label}</button>)}</div>
    {text ? <div className="examples" role="group" aria-label="Example messages">{scenarios.map(s => <button type="button" key={s.id} aria-pressed={form.scenario === s.id} onClick={() => pick(s)}>{s.title}</button>)}
      <button type="button" className="own" aria-pressed={form.scenario === 'own_message'} onClick={() => setForm({...form, scenario: 'own_message', sms: '', amount: ''})}>Write my own</button></div>
      : <FileReader key={form.mode} {...{form, setForm, cfg}} mode={form.mode}/>}
    {(text || form.sms) && <><label htmlFor="sms">{text ? 'Message text' : 'Text found'} <span>{text ? 'Somali or English' : 'check and correct it'}</span></label>
      <textarea id="sms" rows={4} maxLength={1000} value={form.sms} onChange={e => setForm({...form, sms: e.target.value})}/></>}
    {text && form.scenario !== 'own_message' && <><label htmlFor="amount">Amount claimed, in USD <span>optional</span></label>
      <input id="amount" type="number" inputMode="decimal" min="0" max="100000" step="0.01" value={form.amount} onChange={e => setForm({...form, amount: e.target.value})} aria-invalid={bad} placeholder="None"/></>}
    <button className="btn primary big" disabled={!form.sms.trim() || !form.scenario || bad}><ScanSearch size={19}/>Investigate message</button>
    <p className="fine">Use made-up data only. {cfg?.openrouter_configured ? 'The message is sent to the live AI model.' : 'Runs on this computer with offline rules.'}{form.scenario === 'own_message' ? ' Payments are checked against an empty simulated account.' : ''}</p>
  </form>;
}
