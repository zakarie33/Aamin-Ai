import test from 'node:test';
import assert from 'node:assert/strict';
import {CHECKS, describeStep, manualCaseId, pause, readSteps, streamIncidents} from './investigation.js';

const s = (kind, data = {}, case_id = 'A') => ({id: 0, case_id, kind, data});
const tool = (name, tone = 'neutral', origin = 'Local evidence check') => [
  s('tool_call', {tool: name, origin, reason: null}), s('evidence', {tool: name, items: [{label: name, detail: name + ' result', tone}]})];
const start = [s('started', {mode: 'offline_rules'}), s('evidence', {tool: 'message_rules', items: [{detail: 'Refund wording', tone: 'warn'}]})];
const tools = CHECKS.slice(1).flatMap(c => tool(c.id));
const state = steps => Object.fromEntries(readSteps(steps).stages.map(x => [x.id, x.state]));

test('nothing is shown as done before a step is recorded', () => {
  const v = readSteps([]);
  assert.equal(v.stagesDone, 0);
  assert.equal(v.risk, null);
  assert.ok(Object.values(v.checks).every(c => c.state === 'waiting'));
});

test('a stage runs only between its tool call and its evidence', () => {
  assert.equal(state(start).sender, 'waiting');
  assert.equal(state([...start, tool('lookup_sender')[0]]).sender, 'active');
  assert.equal(state([...start, ...tool('lookup_sender')]).sender, 'done');
});

test('a stage with two checks is not done after one', () => {
  assert.equal(state([...start, ...tool('verify_credit')]).verify, 'partial');
  assert.equal(state([...start, ...tool('verify_credit'), ...tool('trace_payment_origin')]).verify, 'done');
});

test('checks can arrive in any order and record who chose them', () => {
  const v = readSteps([...start, ...tool('search_case_history', 'good', 'OpenRouter agent')]);
  assert.equal(v.checks.search_case_history.origin, 'OpenRouter agent');
  assert.equal(v.stages.find(x => x.id === 'related').by, 'Chosen by the live model');
  assert.equal(v.stages.find(x => x.id === 'verify').state, 'waiting');
});

test('provisional risk is never presented as final', () => {
  const v = readSteps([...start, s('risk', {risk: 'medium', provisional: true, summary: ''})]);
  assert.equal(v.final, false);
  assert.notEqual(v.stages.find(x => x.id === 'risk').state, 'done');
});

test('a case without a customer alert says so', () => {
  const end = [...start, ...tools, s('risk', {risk: 'medium', provisional: false, summary: 'Rules decided.'})];
  assert.equal(state(end).warning, 'active');
  const v = readSteps([...end, s('recommendation', {text: 'Escalate'}), s('completed', {status: 'review'})]);
  assert.equal(v.stages.find(x => x.id === 'warning').state, 'skipped');
  assert.equal(v.stagesDone, 7);
  assert.equal(v.status, 'done');
});

test('failure leaves unfinished stages unfinished', () => {
  const v = readSteps([...start, tool('verify_credit')[0], s('failed', {message: 'Stopped'})]);
  assert.equal(v.status, 'failed');
  assert.equal(v.stages.find(x => x.id === 'verify').state, 'waiting');
  assert.ok(v.stagesDone < 7);
});

test('model failure is reported and later local checks still count', () => {
  const v = readSteps([...start, s('model_failed', {message: 'Timed out.'}), ...tools]);
  assert.match(v.modelFailed, /Timed out/);
  assert.equal(v.stages.find(x => x.id === 'sender').state, 'done');
});

test('analyst decisions do not change the investigation view', () => {
  const steps = [...start, ...tools];
  assert.deepEqual(readSteps([...steps, s('decision', {action: 'dismiss'})]), readSteps(steps));
});

test('stream and manual cases are told apart', () => {
  const rows = [s('event', {type: 'SMS'}, 'OLD'), s('event', {type: 'SMS'}, 'S1'), s('started', {}, 'S1'), s('started', {}, 'M1'), s('completed', {}, 'S1')]
    .map((x, i) => ({...x, id: i + 1}));
  assert.deepEqual(streamIncidents(rows, 1).map(x => x.id), ['S1']);
  assert.equal(manualCaseId(rows, 1), 'M1');
  assert.equal(manualCaseId(rows, 4), null);
});

test('a Red File is shown only once its step is recorded', () => {
  const rep = s('reputation', {sender: 'DEMO-1', incidents: 4, threshold: 4, counted: true, reason: null});
  assert.equal(readSteps([...start, rep]).redFile, null);
  const v = readSteps([...start, rep, s('red_file', {id: 'RF-1', sender: 'DEMO-1', incidents: 4, case_ids: ['A'], patterns: []})]);
  assert.equal(v.redFile.id, 'RF-1');
  assert.match(describeStep(s('reputation', {sender: 'D', incidents: 1, threshold: 4, counted: false, reason: 'Repeat of A'}))[1], /Not counted: Repeat of A/);
  assert.ok(pause(s('red_file'), 100) > 4000);
});

test('every step kind has a description and a positive pause', () => {
  for (const [kind, data] of [['event', {type: 'CALL', count: 1, caller: 'D'}], ['tool_call', {tool: 'x'}], ['failed', {}], ['cancelled', {}], ['decision', {action: 'escalate'}]]) {
    assert.ok(describeStep(s(kind, data))[0]);
    if (kind === 'event') assert.equal(describeStep(s(kind, data))[0], 'Call details received');
    assert.ok(pause(s(kind), 1) > 0);
  }
});
