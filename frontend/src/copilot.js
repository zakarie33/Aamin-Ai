// Turns Copilot events and answers into what the screen shows. Pure functions, except the request itself.
import {errorText, LOST} from './errors.js';

// Reads the Copilot's answer line by line, so each lookup appears when the server really makes it.
export async function streamCopilot(body, onEvent, signal) {
  let r; try { r = await fetch('/api/copilot', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), signal}); }
  catch (e) { if (signal.aborted) throw e; throw new Error(LOST); }
  if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(errorText(r.status, d.detail, 'The question could not be sent.')); }
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader(); let rest = '', ended = false;
  try {
    for (;;) { const {value, done} = await reader.read(); if (done) break;
      const lines = (rest + value).split('\n'); rest = lines.pop();
      for (const line of lines) if (line) { const e = JSON.parse(line); ended ||= ['answer', 'error'].includes(e.type); onEvent(e); } }
  } catch (e) { if (signal.aborted) throw e; throw new Error(LOST); }
  if (!ended) throw new Error('The answer was cut off. Ask again.');
}

const TOOLS = {search_investigations: 'Searched investigations', get_investigation_report: 'Read the report', get_transaction_evidence: 'Read the payment check',
  list_sender_records: 'Read senders and Red Files', get_sender_record: 'Read the sender record', get_fraud_statistics: 'Read fraud statistics',
  get_warning_history: 'Read customer warnings', get_decision_history: 'Read analyst decisions'};

export function stepText({tool, filters = {}, found, total}) {
  const {days, ...rest} = filters, about = Object.values(rest).join(', ');
  return (TOOLS[tool] || 'Read records') + (about ? ` for ${about}` : '') + (days ? `, last ${days} day${days === 1 ? '' : 's'}` : '') +
    (found === false ? ': nothing found' : Number.isInteger(total) ? `: ${total} found` : '');
}

// Splits text so that only IDs the server confirmed become links.
export function linkParts(text, references) {
  const known = new Map(references.map(r => [r.id, r]));
  return text.split(/\b((?:AG|RF)-[0-9A-Z]+)\b/i).map((t, i) => i % 2 && known.has(t.toUpperCase()) ? known.get(t.toUpperCase()) : t).filter(t => t !== '');
}

export function textBlocks(text) {
  const out = [];
  for (const line of text.split('\n').map(l => l.trim()).filter(Boolean)) {
    const item = /^[-•*]\s+(.*)/.exec(line), last = out.at(-1);
    if (!item) out.push({type: 'p', text: line}); else if (last?.type === 'ul') last.items.push(item[1]); else out.push({type: 'ul', items: [item[1]]});
  }
  return out;
}

// Only finished answers are sent back as context. Failed and stopped questions are left out.
export const historyOf = turns => turns.filter(t => t.result).slice(-6).map(t => ({question: t.question, answer: t.result.answer.slice(0, 4000)}));
