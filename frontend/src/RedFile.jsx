import React, {useEffect, useRef, useState} from 'react';
import {ArrowRight, X} from 'lucide-react';

// Plays only when a recorded "red_file" step arrives while this screen is open. One sheet per real incident.
export function RedFileReveal({file, onOpen}) {
  const already = useRef(file?.id), [closed, setClosed] = useState(null);
  useEffect(() => { if (!file) already.current = null; }, [file]);
  if (!file || file.id === already.current || closed === file.id) return null;
  const sheets = file.case_ids.slice(-6), after = .5 + sheets.length * .32;
  return <div className={'reveal' + (file.spoofing ? ' spoof' : '')} style={{'--after': after + 's'}}>
    <button className="reveal-close" onClick={() => setClosed(file.id)} aria-label="Close"><X size={20}/></button>
    <div className="folder" aria-hidden="true"><div className="folder-back"/>
      {sheets.map((id, i) => <div className="sheet" key={id} style={{'--i': i, '--x': (i - (sheets.length - 1) / 2) * 15 + 'px', '--r': (i - (sheets.length - 1) / 2) * 2.5 + 'deg'}}><b>{id}</b><i/><i/><i/></div>)}
      <div className="folder-front"><span>{file.sender}</span></div>
      <div className="stamp">{file.spoofing ? 'Spoofing alert' : 'Red File'}</div></div>
    <div className="reveal-text" role="status"><h2>{file.spoofing ? 'Spoofing alert opened' : 'Red File opened'}</h2>
      <p>{file.incidents} separate fraud incidents used the sender ID {file.sender}. The provider was notified (simulated). Nobody has been blocked.</p>
      <button className="btn light" onClick={onOpen}>Open {file.id}<ArrowRight size={16}/></button></div>
  </div>;
}

export function RecordNote({record, onOpen}) {
  if (!record) return null;
  const f = record.red_file;
  return <button className={'record-note' + (f ? ' filed' : '')} onClick={onOpen}><span><b>{f ? `${record.spoofing ? 'Spoofing alert' : 'Red File'} ${f.id}` : 'Sender record'}</b>
    {record.sender}: {record.incident_count} separate fraud incident{record.incident_count === 1 ? '' : 's'}{f ? '' : `. A Red File opens at ${record.threshold}`}</span><ArrowRight size={17}/></button>;
}
