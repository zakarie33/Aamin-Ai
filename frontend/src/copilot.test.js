import test from 'node:test';
import assert from 'node:assert/strict';
import {historyOf, linkParts, stepText, streamCopilot, textBlocks} from './copilot.js';
import {errorText, LOST, OLD_SERVER} from './errors.js';

const reply = (status, body) => new Response(typeof body === 'string' ? body : JSON.stringify(body), {status});
async function send(response, body = {question: 'Which senders need attention first?', history: []}) {
  const real = globalThis.fetch, calls = [], events = [];
  globalThis.fetch = async (...args) => { calls.push(args); if (response instanceof Error) throw response; return response; };
  try { await streamCopilot(body, e => events.push(e), new AbortController().signal); return {calls, events}; }
  catch (error) { return {calls, events, error: error.message}; } finally { globalThis.fetch = real; }
}

test('a question is posted to the address and in the shape the server expects', async () => {
  const {calls: [[url, options]], events} = await send(reply(200, '{"type":"thinking"}\n{"type":"answer","answer":"x"}\n'));
  assert.equal(url, '/api/copilot'); assert.equal(options.method, 'POST'); assert.equal(options.headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(options.body), {question: 'Which senders need attention first?', history: []});
  assert.deepEqual(events.map(e => e.type), ['thinking', 'answer']);
});

test('an older server is explained instead of showing Method Not Allowed', async () => {
  assert.equal((await send(reply(405, {detail: 'Method Not Allowed'}))).error, OLD_SERVER);
  assert.equal((await send(reply(404, {detail: 'Not Found'}))).error, OLD_SERVER);
  assert.equal((await send(reply(405, '<html>'))).error, OLD_SERVER);
});

test('useful server messages are kept and bare ones are replaced', async () => {
  assert.equal((await send(reply(429, {detail: 'Too many AI requests. Wait a minute and try again.'}))).error, 'Too many AI requests. Wait a minute and try again.');
  assert.equal(errorText(404, 'Case not found'), 'Case not found');
  assert.match(errorText(500, 'Internal Server Error'), /restart the server/);
  assert.equal((await send(new TypeError('Failed to fetch'))).error, LOST);
  assert.match((await send(reply(200, '{"type":"thinking"}\n'))).error, /cut off/);
});

test('a step describes the lookup that was made', () => {
  assert.equal(stepText({tool: 'search_investigations', filters: {risk: 'high', days: 7}, found: true, total: 6}), 'Searched investigations for high, last 7 days: 6 found');
  assert.equal(stepText({tool: 'get_investigation_report', filters: {case_id: 'AG-1'}, found: false, total: null}), 'Read the report for AG-1: nothing found');
  assert.equal(stepText({tool: 'get_fraud_statistics', filters: {}, found: true, total: null}), 'Read fraud statistics');
});

test('only confirmed IDs become links', () => {
  const ref = {id: 'AG-AAAA1111', type: 'case'};
  assert.deepEqual(linkParts('See AG-AAAA1111 and AG-BBBB2222.', [ref]), ['See ', ref, ' and ', 'AG-BBBB2222', '.']);
});

test('answers are split into paragraphs and lists without markup', () => {
  assert.deepEqual(textBlocks('Lead.\n\n- one\n- two\nEnd <b>x</b>'), [{type: 'p', text: 'Lead.'}, {type: 'ul', items: ['one', 'two']}, {type: 'p', text: 'End <b>x</b>'}]);
});

test('context holds finished answers only, six at most', () => {
  const turns = [{question: 'failed', error: 'x'}, ...Array.from({length: 8}, (_, i) => ({question: 'q' + i, result: {answer: 'a'.repeat(5000)}}))];
  const h = historyOf(turns);
  assert.equal(h.length, 6); assert.equal(h[0].question, 'q2'); assert.equal(h[0].answer.length, 4000);
});
