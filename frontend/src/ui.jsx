import React, {useEffect, useRef, useState} from 'react';
import {capital, pause} from './investigation.js';

export async function api(path, method = 'GET', body) {
  let r;
  try { r = await fetch('/api' + path, {method, headers: {'Content-Type': 'application/json'}, ...(body !== undefined ? {body: JSON.stringify(body)} : {})}); }
  catch { throw new Error('Aamin could not reach its server. Check that it is still running, then try again.'); }
  if (!r.ok) {
    let msg; try { msg = (await r.json()).detail; } catch { /* not JSON */ }
    throw new Error(typeof msg === 'string' ? msg : 'The request could not be completed. Check that the server is running.');
  }
  return r.json();
}

// Redraws a picture before upload: this removes hidden data such as location and shrinks large photos.
export async function cleanImage(file) {
  let bitmap; try { bitmap = await createImageBitmap(file); } catch { throw new Error('This picture could not be opened. Use a PNG, JPEG or WebP image.'); }
  const scale = Math.min(1, 2000 / Math.max(bitmap.width, bitmap.height)), canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(bitmap.width * scale)); canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const g = canvas.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, canvas.width, canvas.height); g.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return new Promise((ok, no) => canvas.toBlob(b => b ? ok(b) : no(new Error('This picture could not be prepared.')), 'image/jpeg', .92));
}

export async function readFile(kind, file) {
  const body = kind === 'screenshot' ? await cleanImage(file) : file;
  let r; try { r = await fetch(`/api/extract/${kind}?synthetic=true`, {method: 'POST', headers: {'Content-Type': 'application/octet-stream'}, body}); }
  catch { throw new Error('Aamin could not reach its server. Check that it is still running, then try again.'); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The file could not be read.');
  return data;
}

export const time = s => new Date(s).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
export const timeExact = s => new Date(s).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit', second: '2-digit'});

export function Mark({size = 34}) {
  return <svg className="mark" width={size} height={size} viewBox="0 0 40 40" aria-hidden="true">
    <rect width="40" height="40" rx="11"/><path d="M9 30 20 9l11 21" /><path className="arc" d="M14.6 26.5a8 8 0 0 1 10.8 0"/><circle cx="20" cy="29.5" r="2.4"/>
  </svg>;
}

export function Risk({level, children}) { return <span className={'risk ' + level}><i/>{capital(children || level + ' risk')}</span>; }

export function useReducedMotion() {
  const query = '(prefers-reduced-motion: reduce)';
  const [reduced, set] = useState(() => matchMedia(query).matches);
  useEffect(() => { const m = matchMedia(query), f = () => set(m.matches); m.addEventListener('change', f); return () => m.removeEventListener('change', f); }, []);
  return reduced;
}

// Reveals recorded steps one at a time so they can be read. It never runs ahead of the backend.
export function usePlayback(steps, key, initial, reduced) {
  const [state, set] = useState({key, n: initial});
  if (state.key !== key) set({key, n: initial});
  const n = state.key === key ? Math.min(state.n, steps.length) : initial, behind = steps.length - n;
  useEffect(() => {
    if (behind <= 0) return;
    if (reduced) { set({key, n: steps.length}); return; }
    const t = setTimeout(() => set({key, n: n + 1}), n ? pause(steps[n - 1], behind) : 0);
    return () => clearTimeout(t);
  }, [n, behind > 0, key, reduced]);
  return {shown: steps.slice(0, n), behind, replay: () => set({key, n: 0}), skip: () => set({key, n: steps.length})};
}

export function Dialog({title, children, onClose, actions}) {
  const ref = useRef(null);
  useEffect(() => { ref.current.showModal(); }, []);
  return <dialog ref={ref} onClose={onClose} onCancel={onClose} aria-labelledby="dialog-title"><h2 id="dialog-title">{title}</h2>{children}<div className="row">{actions}</div></dialog>;
}
