// Unit tests for stats edge cases in compute()
import { JSDOM, VirtualConsole } from 'jsdom';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';

const file = process.argv[2];
if (!file) { console.error('usage: node tests/stats_edge_cases.mjs <page.html>'); process.exit(2); }
const html = readFileSync(file, 'utf8');

const errors = [];
const vc = new VirtualConsole();
vc.on('jsdomError', e => errors.push(e.message));

function openWithData(raw) {
  const customHtml = html.replace(/const RAW = \{[\s\S]*?\};/, `const RAW = ${JSON.stringify(raw)};`);
  return new JSDOM(customHtml, {
    url: 'https://example.test/wrapped.html',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole: vc,
    beforeParse(w) {
      w.IntersectionObserver = class { observe() {} disconnect() {} };
      w.HTMLElement.prototype.scrollIntoView = function () {};
    },
  }).window;
}

let n = 0;
const ok = name => console.log(`ok ${++n} - ${name}`);

// 1. Empty year (no commits, no PRs)
{
  const emptyData = {
    login: 'testuser',
    name: 'Test User',
    year: 2026,
    demo: true,
    generated: '2026-12-31T23:59:59Z',
    repos: [{ name: 'testuser/repo1', private: true, language: 'Python', stars: 0, owner_is_user: true }],
    commits: [],
    prs: [],
    reviewed: 0,
  };
  const w = openWithData(emptyData);
  const stats = w.eval('compute()');
  assert.equal(stats.total, 0, 'total should be 0');
  assert.equal(stats.priv, 0, 'priv should be 0');
  assert.equal(stats.activeDays, 0, 'activeDays should be 0');
  assert.equal(stats.streak, 0, 'streak should be 0');
  assert.equal(stats.repoCount, 0, 'repoCount should be 0');
  assert.deepEqual(stats.langs, [], 'langs should be empty array');
  ok('empty year stats edge case');
}

// 2. Timezone boundary (23:30 UTC lands on next day in UTC+2)
{
  const tzData = {
    login: 'testuser',
    name: 'Test User',
    year: 2026,
    demo: true,
    generated: '2026-12-31T23:59:59Z',
    repos: [{ name: 'testuser/repo1', private: false, language: 'JS', stars: 0, owner_is_user: true }],
    commits: [[0, '2026-01-01T23:30:00Z']],
    prs: [],
    reviewed: 0,
  };
  const w = openWithData(tzData);

  // Test UTC
  w.eval("ST.tz = 'UTC';");
  const statsUTC = w.eval('compute()');
  const calUTC = statsUTC.cal.filter(([_, count]) => count > 0);
  assert.equal(calUTC.length, 1);
  assert.equal(calUTC[0][0], '2026-01-01', 'UTC date should be Jan 1');

  // Test Europe/Helsinki (UTC+2)
  w.eval("ST.tz = 'Europe/Helsinki';");
  const statsHelsinki = w.eval('compute()');
  const calHelsinki = statsHelsinki.cal.filter(([_, count]) => count > 0);
  assert.equal(calHelsinki.length, 1);
  assert.equal(calHelsinki[0][0], '2026-01-02', 'UTC+2 date should be Jan 2');
  ok('timezone boundary shift edge case');
}

// 3. Streak across month boundary (Jan 31 and Feb 1)
{
  const streakData = {
    login: 'testuser',
    name: 'Test User',
    year: 2026,
    demo: true,
    generated: '2026-12-31T23:59:59Z',
    repos: [{ name: 'testuser/repo1', private: false, language: 'JS', stars: 0, owner_is_user: true }],
    commits: [
      [0, '2026-01-31T12:00:00Z'],
      [0, '2026-02-01T12:00:00Z'],
    ],
    prs: [],
    reviewed: 0,
  };
  const w = openWithData(streakData);
  w.eval("ST.tz = 'UTC';");
  const stats = w.eval('compute()');
  assert.equal(stats.streak, 2, 'streak across month boundary should be 2 days');
  assert.equal(stats.streakStart, '2026-01-31');
  assert.equal(stats.streakEnd, '2026-02-01');
  ok('streak across month boundary edge case');
}

// 4. Everything excluded
{
  const exclData = {
    login: 'testuser',
    name: 'Test User',
    year: 2026,
    demo: true,
    generated: '2026-12-31T23:59:59Z',
    repos: [
      { name: 'testuser/repo1', private: true, language: 'Python', stars: 0, owner_is_user: true },
      { name: 'testuser/repo2', private: false, language: 'Go', stars: 0, owner_is_user: true },
    ],
    commits: [
      [0, '2026-05-10T10:00:00Z'],
      [1, '2026-05-11T10:00:00Z'],
    ],
    prs: [[0, '2026-05-10T10:00:00Z', 1]],
    reviewed: 5,
  };
  const w = openWithData(exclData);
  w.eval("ST.repos['testuser/repo1'] = { m: 'exclude' };");
  w.eval("ST.repos['testuser/repo2'] = { m: 'exclude' };");
  const stats = w.eval('compute()');
  assert.equal(stats.total, 0, 'all commits excluded');
  assert.equal(stats.prTotal, 0, 'all PRs excluded');
  assert.equal(stats.repoCount, 0, 'repo count should be 0');
  ok('everything excluded edge case');
}

assert.deepEqual(errors, [], 'page errors: ' + errors.join('; '));
ok('no script errors');
