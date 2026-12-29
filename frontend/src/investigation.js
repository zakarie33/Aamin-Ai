// Turns recorded backend steps into what the screen shows. Pure functions: every state below
// comes from an activity row. Nothing is inferred from elapsed time.

export const CHECKS = [
  {id: 'message_rules', label: 'Message wording', short: 'Wording', headline: 'Scanning fraud indicators…'},
  {id: 'verify_credit', label: 'Payment record', short: 'Payment', headline: 'Verifying transaction…'},
  {id: 'trace_payment_origin', label: 'Original payer', short: 'Payer', headline: 'Verifying transaction…'},
  {id: 'lookup_sender', label: 'Sender', short: 'Sender', headline: 'Checking sender reputation…'},
  {id: 'correlate_events', label: 'Calls & transfers', short: 'Activity', headline: 'Investigating related activity…'},
  {id: 'search_case_history', label: 'Past cases', short: 'Past cases', headline: 'Investigating related cases…'},
];
const byId = Object.fromEntries(CHECKS.map(c => [c.id, c]));
const TOOLS = CHECKS.slice(1).map(c => c.id);
const TONES = ['good', 'neutral', 'warn', 'bad'];
export const toneWord = {good: 'Clear', neutral: 'Noted', warn: 'Caution', bad: 'Concern'};
export const statusNames = {review: 'Needs a decision', cleared: 'Cleared', held: 'Hold simulated', escalated: 'Escalated', dismissed: 'Dismissed'};
export const decisionNames = {simulate_hold: 'Simulated hold approved', escalate: 'Escalated', dismiss: 'Dismissed'};
export const isOpen = c => ['review', 'escalated'].includes(c.status);
export const money = n => n == null ? '—' : '$' + Number(n).toLocaleString('en-US', {maximumFractionDigits: 2});
export const worstTone = items => items.reduce((t, i) => TONES.indexOf(i.tone) > TONES.indexOf(t) ? i.tone : t, 'good');
export const capital = s => s ? s[0].toUpperCase() + s.slice(1) : s;
export const checkName = id => byId[id]?.label || id;

const text = items => items.map(i => i.detail).join(' ');
const recordText = d => (d.counted ? '' : `Not counted: ${d.reason}. `) + `${d.sender} has ${d.incidents} separate incident(s). The limit is ${d.threshold}.`;
const eventText = d => d.type === 'SMS' ? `SMS received from ${d.sender}` :
  d.type === 'CALL' ? `${d.count} call(s) from ${d.caller}. Call details only, no audio` :
  `Transfer of ${money(d.amount)} to ${d.recipient} is ${d.status}`;

export function readSteps(steps) {
  const checks = Object.fromEntries(CHECKS.map(c => [c.id, {...c, state: 'waiting', tone: null, items: [], origin: null, reason: null}]));
  const v = {checks, status: 'waiting', mode: null, risk: null, final: false, riskReason: '', round: 0, thinking: false,
    modelVerdict: null, modelFailed: null, alert: null, recommendation: null, record: null, redFile: null, events: [],
    headline: 'Analyzing incoming message…', detail: ''};
  for (const {kind, data: d} of steps) {
    if (kind === 'decision') continue;
    v.thinking = kind === 'model_request';
    if (kind === 'event') { v.events.push(d); v.detail = eventText(d); }
    else if (kind === 'started') {
      v.status = 'running'; v.mode = d.mode; checks.message_rules.state = 'active';
      v.headline = byId.message_rules.headline; v.detail = '';
    } else if (kind === 'model_request') {
      v.round = d.round; v.headline = d.round === 1 ? 'Choosing what to check first…' : 'Reviewing the evidence so far…';
      v.detail = `Waiting for the live model, round ${d.round}`;
    } else if (kind === 'tool_call' && checks[d.tool]) {
      Object.assign(checks[d.tool], {state: 'active', origin: d.origin, reason: d.reason});
      v.headline = checks[d.tool].headline; v.detail = d.reason || '';
    } else if (kind === 'evidence' && checks[d.tool]) {
      Object.assign(checks[d.tool], {state: 'done', items: d.items, tone: worstTone(d.items)});
      v.headline = checks[d.tool].headline; v.detail = text(d.items);
    } else if (kind === 'risk') {
      v.risk = d.risk; v.final = !d.provisional; v.riskReason = d.summary;
      v.headline = v.final ? 'Preparing customer warning…' : 'Assessing risk…';
      v.detail = v.final ? d.summary : d.previous ? `Risk so far moved from ${d.previous} to ${d.risk}` : `Risk so far: ${d.risk}`;
    } else if (kind === 'model_verdict') {
      v.modelVerdict = d; v.headline = 'Assessing risk…'; v.detail = `The live model says ${d.risk}. ${d.summary}`;
    } else if (kind === 'model_failed') {
      v.modelFailed = d.message; v.headline = 'Assessing risk…'; v.detail = `${d.message} Continuing with the local rules.`;
    } else if (kind === 'alert') { v.alert = d; v.detail = d.tone === 'warning' ? 'Warning written in Somali' : 'Caution written in Somali'; }
    else if (kind === 'recommendation') { v.recommendation = d; v.detail = d.text; }
    else if (kind === 'reputation') {
      v.record = d; v.headline = 'Updating the sender record…'; v.detail = recordText(d);
    } else if (kind === 'red_file') { v.redFile = d; v.headline = 'Opening a Red File…'; v.detail = `${d.sender} reached ${d.incidents} separate incidents`; }
    else if (kind === 'provider_escalation') { v.headline = 'Notifying the provider…'; v.detail = 'Simulated report. Nothing leaves this computer.'; }
    else if (kind === 'completed') { v.status = 'done'; v.headline = 'Investigation complete'; v.detail = v.riskReason; }
    else if (kind === 'failed' || kind === 'cancelled') {
      v.status = kind; v.headline = kind === 'failed' ? 'Investigation failed' : 'Not investigated'; v.detail = d.message || '';
    }
  }
  v.stages = stages(v);
  v.stagesDone = v.stages.filter(s => ['done', 'skipped'].includes(s.state)).length;
  return v;
}

function stages(v) {
  const c = v.checks, begun = v.status !== 'waiting' && v.status !== 'cancelled', stopped = ['failed', 'cancelled'].includes(v.status);
  const group = ids => {
    const all = ids.map(id => c[id]), done = all.filter(x => x.state === 'done');
    const state = all.some(x => x.state === 'active') ? 'active' : done.length === all.length ? 'done' : done.length ? 'partial' : 'waiting';
    return {state, detail: done.length ? text(done.flatMap(x => x.items)) : '', tone: done.length ? worstTone(done.flatMap(x => x.items)) : null,
      by: [...new Set(all.map(x => x.origin).filter(Boolean))].map(o => o === 'OpenRouter agent' ? 'Chosen by the live model' : 'Local check').join(' + ')};
  };
  const toolsDone = TOOLS.every(id => c[id].state === 'done'), toolActive = TOOLS.some(id => c[id].state === 'active');
  const assessing = !v.final && !toolActive && (v.modelVerdict || v.modelFailed || toolsDone);
  const list = [
    {id: 'message', label: 'Analyzing incoming message', state: begun ? 'done' : 'active', detail: v.events.map(eventText).join('. ')},
    {id: 'scan', label: 'Scanning fraud indicators', ...group(['message_rules'])},
    {id: 'verify', label: 'Verifying transaction', ...group(['verify_credit', 'trace_payment_origin'])},
    {id: 'sender', label: 'Checking sender reputation', ...group(['lookup_sender'])},
    {id: 'related', label: 'Investigating related cases', ...group(['correlate_events', 'search_case_history'])},
    {id: 'risk', label: 'Assessing risk', state: v.final ? 'done' : assessing ? 'active' : 'waiting',
      detail: v.final ? `Final risk: ${v.risk}. ${v.riskReason}` : v.risk ? `So far: ${v.risk}` : ''},
    {id: 'warning', label: 'Preparing customer warning', state: v.alert ? 'done' : !v.final ? 'waiting' : v.recommendation ? 'skipped' : 'active',
      detail: v.alert ? 'Somali SMS ready. Delivery is simulated.' : v.final && v.recommendation ? 'No customer message was sent for this case.' : ''},
  ];
  return stopped ? list.map(s => s.state === 'active' ? {...s, state: 'waiting'} : s) : list;
}

// How long a revealed step stays on screen before the next recorded one. Display pacing only.
export function pause(step, backlog) {
  if (step?.kind === 'red_file') return 4600; // long enough for the animation, whatever the backlog
  const base = {tool_call: 620, evidence: 720, event: 700, started: 1100, risk: 520, model_verdict: 800, alert: 600}[step?.kind] ?? 320;
  return backlog > 40 ? 30 : backlog > 14 ? base * .4 : base;
}

export function describeStep({kind, data: d}) {
  switch (kind) {
    case 'event': return [d.type === 'SMS' ? 'SMS received' : d.type === 'CALL' ? 'Call details received' : 'Transfer ' + d.status, eventText(d)];
    case 'started': return ['Investigation started', d.mode === 'openrouter' ? 'Live model with local rules' : 'Offline rules'];
    case 'model_request': return ['Live model consulted', 'Round ' + d.round];
    case 'tool_call': return [(d.origin === 'OpenRouter agent' ? 'Model chose: ' : 'Local check: ') + checkName(d.tool), d.reason ? 'Stated reason: ' + d.reason : ''];
    case 'evidence': return ['Found: ' + checkName(d.tool), text(d.items)];
    case 'risk': return [(d.provisional ? 'Risk so far: ' : 'Final risk: ') + d.risk, d.summary];
    case 'model_verdict': return ['Live model verdict: ' + d.risk, d.summary];
    case 'model_failed': return ['Live model unavailable', d.message + ' Continuing with the local rules.'];
    case 'alert': return [d.tone === 'warning' ? 'Somali warning (simulated)' : 'Somali caution (simulated)', d.text];
    case 'recommendation': return ['Recommendation', d.text];
    case 'reputation': return ['Sender record updated', recordText(d)];
    case 'red_file': return [(d.spoofing ? 'Spoofing alert opened: ' : 'Red File opened: ') + d.id, `${d.sender}, ${d.incidents} separate incidents`];
    case 'provider_escalation': return ['Provider notified (simulated)', d.summary];
    case 'completed': return ['Case saved', statusNames[d.status] || d.status];
    case 'decision': return ['Analyst: ' + (decisionNames[d.action] || d.action), d.note];
    default: return [kind === 'failed' ? 'Investigation failed' : 'Not investigated', d.message || ''];
  }
}

// Incidents of the current stream run, oldest first. Stream cases are the ones that began with a telecom event.
export function streamIncidents(activity, startedAfter = 0) {
  const map = new Map();
  for (const step of activity) {
    if (step.id <= startedAfter || step.kind === 'decision') continue;
    if (step.kind === 'event' && !map.has(step.case_id)) map.set(step.case_id, []);
    map.get(step.case_id)?.push(step);
  }
  return [...map].map(([id, steps]) => ({id, steps}));
}

// A manual run's case ID is only returned at the end, so find it by its first recorded step.
export function manualCaseId(activity, startedAfter) {
  const streamed = new Set(activity.filter(s => s.kind === 'event').map(s => s.case_id));
  return activity.find(s => s.id > startedAfter && s.kind === 'started' && !streamed.has(s.case_id))?.case_id ?? null;
}
