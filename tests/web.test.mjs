// Tests for web/collect.js (the browser port of wrapped.py's data collection).
// 1. Pure helpers must give the same answers as the Python versions (tests/parity.json is checked by both).
// 2. A whole run against a fake GitHub API, checking that the token only goes to api.github.com.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { fakeGitHub } from './fake-github.mjs';

const PW = createRequire(import.meta.url)('../web/collect.js');
const parity = JSON.parse(readFileSync(new URL('./parity.json', import.meta.url), 'utf8'));

test('parseMessage matches Python', () => {
  for (const { in: msg, out } of parity.messages) assert.deepEqual(PW.parseMessage(msg), out, JSON.stringify(msg));
});

test('isAi matches Python', () => {
  for (const { name, email, out } of parity.ai) assert.equal(PW.isAi(name, email), out, `${name} <${email}>`);
});

test('linesQuery matches Python', () => {
  const { query, index } = PW.linesQuery(parity.lines.items);
  assert.equal(query, parity.lines.query);
  assert.deepEqual(index, parity.lines.index);
});

test('buildPayload matches Python', () => {
  const { in: inp, out } = parity.payload;
  const got = PW.buildPayload('octo', 'Octo Cat', 2026, inp.commits, inp.prs, 3, inp.repos,
    [['2026-01-01', 2]], { '2026': 9 }, [['2026-01-01T00:00:00Z', 0, 1]]);
  delete got.generated;
  assert.deepEqual(JSON.parse(JSON.stringify(got)), out);
});

test('embed escapes "<" and survives "$" in data', () => {
  const html = PW.embed('<head><style>/*__FONTS__*/</style></head><script>/*__DATA__*/null</script>',
    { a: '</script>$&$1' }, 'F', "default-src 'none'");
  assert.ok(!html.includes('</script>$'), 'raw </script> leaked');
  assert.ok(html.includes('\\u003c/script>$&$1'));
  assert.ok(html.startsWith('<head><meta http-equiv="Content-Security-Policy"'));
  assert.ok(html.includes('<style>F</style>'));
});

test('run() builds a payload and only talks to api.github.com', async () => {
  const { fetch, calls } = fakeGitHub();
  const logs = [];
  const data = await PW.run('ghp_' + 'x'.repeat(36), 2026, { fetch, sleep: async () => {}, log: m => logs.push(m) });
  assert.equal(data.login, 'octo');
  assert.equal(data.commits.length, 2, 'duplicate commit should be dropped');
  assert.deepEqual(data.repos.map(r => r.name), ['acme/b', 'octo/a']);
  assert.equal(data.prs.length, 1);
  assert.equal(data.reviewed, 4);
  assert.deepEqual(data.calendar, [['2026-01-02', 3]]);
  assert.deepEqual(data.years, { 2025: 40, 2026: 7 });
  assert.deepEqual(data.newRepos, [['2026-01-09T00:00:00Z', 0, 1]]);
  assert.deepEqual(data.commits.map(c => [c[2], c[3]]).sort(), [[3, 1], [9, 9]]);
  for (const c of calls) {
    assert.equal(new URL(c.url).origin, 'https://api.github.com');
    assert.equal(c.init.credentials, 'omit');
  }
  assert.ok(!JSON.stringify(data).includes('ghp_'), 'token leaked into the payload');
  assert.ok(!logs.join('\n').includes('ghp_'), 'token leaked into the log');
});

test('a 401 gives a readable AuthError', async () => {
  const fetch = async () => ({ ok: false, status: 401, headers: new Map(), text: async () => '{}' });
  await assert.rejects(PW.run('ghp_bad', 2026, { fetch, sleep: async () => {} }), PW.AuthError);
});

test('cancelling stops the run', async () => {
  const { fetch } = fakeGitHub();
  const ctl = new AbortController();
  ctl.abort();
  await assert.rejects(PW.run('ghp_x', 2026, { fetch, sleep: async () => {}, signal: ctl.signal }), e => e instanceof PW.CancelError || e.name === 'AbortError');
});
