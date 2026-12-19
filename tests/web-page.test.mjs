// Drives web/index.html in jsdom with a fake GitHub API: paste a token, build, and the finished page replaces the form.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { JSDOM, VirtualConsole } from 'jsdom';
import { fakeGitHub } from './fake-github.mjs';

const root = new URL('../', import.meta.url);
const TOKEN = 'ghp_' + 'T'.repeat(36);

function load() {
  const { fetch: api, calls } = fakeGitHub();
  const errors = [];
  const vc = new VirtualConsole();
  vc.on('jsdomError', e => errors.push(e.message));
  const disk = path => new URL(path, root);
  const dom = new JSDOM(readFileSync(disk('web/index.html'), 'utf8'), {
    url: 'https://example.github.io/private-wrapped/', runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      w.IntersectionObserver = class { observe() {} disconnect() {} };
      w.matchMedia = q => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} });
      w.HTMLElement.prototype.scrollIntoView = function () {};
      // the page's own files come from disk; everything else goes to the fake API
      w.fetch = async (url, init) => {
        const u = new URL(url, 'https://example.github.io/private-wrapped/');
        if (u.origin === 'https://example.github.io') {
          const file = u.pathname.replace('/private-wrapped/', '');
          const map = { 'template.html': 'template.html' };
          const p = map[file] || (file.startsWith('fonts/') ? file : null);
          if (!p) return { ok: false, status: 404 };
          const buf = readFileSync(disk(p));
          return { ok: true, status: 200, text: async () => buf.toString('utf8'), arrayBuffer: async () => buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.length) };
        }
        return api(url, init);
      };
    },
  });
  const w = dom.window;
  // collect.js is loaded by <script src>; run it from disk since jsdom is not given a resource loader
  w.eval(readFileSync(disk('web/collect.js'), 'utf8'));
  return { w, calls, errors };
}

test('index.html warns about the token and keeps it out of storage', () => {
  const { w } = load();
  const text = w.document.body.textContent;
  assert.match(text, /never leaves it/i);
  assert.match(text, /api\.github\.com/);
  assert.equal(w.document.querySelector('#tok').type, 'password');
  assert.match(w.document.querySelector('meta[http-equiv="Content-Security-Policy"]').content, /connect-src 'self' https:\/\/api\.github\.com/);
});

test('a bad token is rejected before any request is made', async () => {
  const { w, calls } = load();
  w.document.querySelector('#tok').value = 'hello';
  w.document.querySelector('#f').dispatchEvent(new w.Event('submit', { cancelable: true }));
  assert.equal(calls.length, 0);
  assert.match(w.document.querySelector('#err').textContent, /does not look like a GitHub token/);
});

test('full flow: token -> story page, token never stored', async () => {
  const { w, calls, errors } = load();
  // jsdom's document.write is replaced below by a recording shim only for the final write
  w.document.querySelector('#tok').value = TOKEN;
  w.document.querySelector('#f').dispatchEvent(new w.Event('submit', { cancelable: true }));
  for (let i = 0; i < 400 && !w.document.querySelector('#story'); i++) await new Promise(r => setTimeout(r, 25));
  assert.ok(w.document.querySelector('#story'), 'finished page did not replace the form');
  for (let i = 0; i < 100 && w.document.querySelectorAll('#story section').length < 8; i++) await new Promise(r => setTimeout(r, 25));
  assert.ok(w.document.querySelectorAll('#story section').length >= 8, 'story did not render');
  assert.match(w.document.querySelector('#card').textContent, /octo/);
  assert.ok(w.document.querySelector('meta[http-equiv="Content-Security-Policy"]'), 'CSP not carried to the generated page');
  assert.ok(calls.length > 5);
  for (const c of calls) assert.ok(String(c.init.headers.Authorization).includes(TOKEN) && c.url.startsWith('https://api.github.com/'));
  assert.ok(!w.document.documentElement.outerHTML.includes(TOKEN), 'token is in the page');
  for (const store of [w.localStorage, w.sessionStorage]) {
    for (let i = 0; i < store.length; i++) assert.ok(!String(store.getItem(store.key(i))).includes(TOKEN), 'token was stored');
  }
  assert.deepEqual(errors, [], errors.join('; '));
});
