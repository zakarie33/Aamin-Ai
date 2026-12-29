import React, {useEffect, useState} from 'react';
import {ChevronDown, ChevronLeft, ChevronUp, ShieldCheck, MessageSquare, SignalHigh, BatteryMedium} from 'lucide-react';
import {time} from './ui.jsx';

const DIGITS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '*', '0', '#'];

// A working preview: messages can be opened with the keypad, the soft keys or by tapping.
export default function Phone({device, onDevice, sender, sms, alert, at, scanning, note, disabled}) {
  const [open, setOpen] = useState(null), [cursor, setCursor] = useState(0), [english, setEnglish] = useState(false);
  const inbox = [...(alert ? [{id: 'alert', from: 'AAMIN', text: alert.text, english: alert.english, alert: true, tone: alert.tone}] : []),
    ...(sms ? [{id: 'sms', from: sender || 'Unknown sender', text: sms}] : [])];
  const message = inbox.find(m => m.id === open), basic = device === 'Basic phone';
  useEffect(() => { setEnglish(false); setCursor(0); setOpen(alert ? 'alert' : sms ? 'sms' : null); }, [alert?.text, sender, Boolean(sms)]);
  const move = by => setCursor(c => Math.max(0, Math.min(inbox.length - 1, c + by)));
  const select = () => { if (!message && inbox[cursor]) setOpen(inbox[cursor].id); };
  const body = m => <>{m.alert && english && m.english ? <p>{m.english}</p> : <p lang="so">{m.text}</p>}</>;

  return <div className="phone-zone">
    <div className="seg" role="group" aria-label="Phone type">{['Basic phone', 'Smartphone'].map(d =>
      <button key={d} type="button" aria-pressed={device === d} onClick={() => onDevice(d)} disabled={disabled}>{d}</button>)}</div>
    <div className={'phone ' + (basic ? 'basic' : 'smart')} role="group" aria-label={device + ' preview'}>
      <div className="ear"/>
      <div className="screen">
        <div className="status"><SignalHigh size={12}/><span>{at ? time(at) : 'Preview'}</span><BatteryMedium size={14}/></div>
        {message ? <div className={'reading' + (message.alert ? ' is-alert ' + message.tone : '')}>
          <div className="from">{!basic && <button type="button" onClick={() => setOpen(null)} aria-label="Back to messages"><ChevronLeft size={18}/></button>}
            {message.alert && <ShieldCheck size={14}/>}<b>{message.from}</b></div>
          <div className="bubble" key={message.id}>{body(message)}{scanning && message.id === 'sms' && <span className="scanline"/>}</div>
        </div> : <div className="inbox"><b className="inbox-title">Messages</b>
          {inbox.map((m, i) => <button type="button" key={m.id} className={(basic && i === cursor ? 'cursor ' : '') + (m.alert ? 'is-alert' : '')} onClick={() => setOpen(m.id)}>
            <b>{m.from}</b><span>{m.text}</span></button>)}
          {!inbox.length && <p className="none"><MessageSquare size={20}/>No messages yet</p>}
        </div>}
        {basic && <div className="soft" aria-hidden="true"><span>{message ? '' : 'Open'}</span><span>{message ? 'Back' : ''}</span></div>}
      </div>
      {basic ? <><div className="controls">
        <button type="button" onClick={select} aria-label="Open message" className="softkey"/>
        <div className="dpad"><button type="button" onClick={() => move(-1)} aria-label="Move up"><ChevronUp size={15}/></button>
          <button type="button" onClick={() => move(1)} aria-label="Move down"><ChevronDown size={15}/></button></div>
        <button type="button" onClick={() => setOpen(null)} aria-label="Back to messages" className="softkey"/></div>
        <div className="keys">{DIGITS.map(d => inbox[d - 1] ? <button type="button" key={d} onClick={() => setOpen(inbox[d - 1].id)} aria-label={'Open message ' + d}>{d}</button> : <span key={d} aria-hidden="true">{d}</span>)}</div></>
        : <div className="homebar"/>}
    </div>
    <div className="phone-note">{message?.alert && message.english ? <button type="button" className="link" onClick={() => setEnglish(!english)}>{english ? 'Show the Somali SMS' : 'Show in English'}</button> : null}<span>{note}</span></div>
  </div>;
}
