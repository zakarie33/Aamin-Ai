import React from 'react';
import {Check, Minus, CircleAlert} from 'lucide-react';
import {RedFileReveal} from './RedFile.jsx';
import {capital, CHECKS, toneWord} from './investigation.js';

const RADIUS = {good: 158, neutral: 138, warn: 102, bad: 74}, OUTER = 170;
const at = (i, r) => { const a = (i * 60 - 90) * Math.PI / 180; return [Math.cos(a) * r, Math.sin(a) * r]; };

export function Radar({view, running}) {
  const checks = CHECKS.map(c => view.checks[c.id]);
  const centre = view.final ? [view.risk, 'risk'] : view.risk ? [view.risk, 'so far'] : running ? ['···', 'checking'] : null;
  const summary = checks.filter(c => c.state === 'done').map(c => `${c.label}: ${toneWord[c.tone]}`).join('. ');
  return <figure className={'radar' + (running ? ' running' : '')}>
    <div className="dish"><div className="sweep"/>
      <svg viewBox="-300 -222 600 444" role="img" aria-label={summary ? `Checks completed. ${summary}` : 'Radar of the six checks. None completed yet.'}>
        {[OUTER, 120, 74].map(r => <circle key={r} r={r} className="ring"/>)}
        {checks.map((c, i) => { const [x, y] = at(i, OUTER); return <line key={c.id} x2={x} y2={y} className={'spoke ' + c.state}/>; })}
        {checks.map((c, i) => {
          const [x, y] = at(i, c.state === 'done' ? RADIUS[c.tone] : OUTER), [lx, ly] = at(i, OUTER + 20);
          const anchor = Math.abs(lx) < 5 ? 'middle' : lx > 0 ? 'start' : 'end', dy = i === 0 ? -18 : i === 3 ? 12 : 0;
          return <g key={c.id} className={`check ${c.state} ${c.tone || ''}`}>
            {c.state === 'done' && <circle key="ping" cx={x} cy={y} r="8" className="ping"/>}
            <circle cx={x} cy={y} r={c.state === 'done' ? 8 : 5} className="blip"/>
            <text x={lx} y={ly + dy} textAnchor={anchor}>{c.short}</text>
            <text x={lx} y={ly + dy} dy="1.25em" textAnchor={anchor} className="word">{c.state === 'done' ? toneWord[c.tone] : c.state === 'active' ? 'Checking' : ''}</text>
          </g>;
        })}
        <circle r="46" className={'core ' + (view.risk || '') + (view.final ? ' final' : '')}/>
        {centre ? <><text className="core-word" y="1" textAnchor="middle">{capital(centre[0])}</text><text className="core-sub" y="19" textAnchor="middle">{centre[1]}</text></>
          : <path className="core-mark" d="M-15 14 0-15l15 29M-7.500 9a11 11 0 0 1 15 0"/>}
      </svg>
    </div>
    <figcaption>Closer to the centre means more concern</figcaption>
  </figure>;
}

const icon = s => s.state === 'done' ? (['warn', 'bad'].includes(s.tone) ? <CircleAlert size={15}/> : <Check size={15}/>) : s.state === 'skipped' ? <Minus size={15}/> : null;
const said = {waiting: 'Not started', active: 'In progress', partial: 'Partly done', done: 'Done', skipped: 'Not needed'};

export function Stages({view}) {
  return <ol className="stages">{view.stages.map(s => <li key={s.id} className={s.state + ' ' + (s.tone || '')}>
    <span className="node">{icon(s)}</span>
    <div><b>{s.label}</b><span className="sr">{said[s.state]}</span>
      {s.state !== 'waiting' && s.detail && <p key={s.detail}>{s.detail}</p>}
      {s.by && s.state !== 'waiting' && <small>{s.by}</small>}</div></li>)}</ol>;
}

export default function Theatre({view, running, badge, phone, children, focusRef, openSender}) {
  const idle = !running && view.status === 'waiting';
  return <section className={'theatre' + (idle ? ' idle' : '')} ref={focusRef} aria-label="Investigation">
    <div className="zone-phone">{phone}</div>
    <div className="zone-radar">
      <div className="now"><div className="now-top">{badge}</div>
        <h2 aria-live="polite">{idle ? 'Ready to investigate' : view.headline}</h2>
        <p>{idle ? 'Six checks run on every message.' : view.detail}</p></div>
      <Radar view={view} running={running}/>
      {!idle && <div className="meter" role="progressbar" aria-label="Stages complete" aria-valuemin={0} aria-valuemax={7} aria-valuenow={view.stagesDone}>
        <div>{view.stages.map(s => <i key={s.id} className={s.state}/>)}</div><span>{view.stagesDone} of 7 stages complete</span></div>}
    </div>
    <div className="zone-side">{children}</div>
    <RedFileReveal file={view.redFile} onOpen={() => openSender(view.redFile.sender)}/>
  </section>;
}
