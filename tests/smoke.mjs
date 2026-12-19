// Smoke test for the generated page. Usage: node tests/smoke.mjs <generated-demo.html>
// Loads the page in jsdom, drives the privacy controls, and checks that the
// "safe copy" export really removes the names it should.
import { JSDOM, VirtualConsole } from 'jsdom';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';

const file = process.argv[2];
if (!file) { console.error('usage: node tests/smoke.mjs <page.html>'); process.exit(2); }
const html = readFileSync(file, 'utf8');

const errors = [];
const vc = new VirtualConsole();
vc.on('jsdomError', e => errors.push(e.message));

function open(source) {
  return new JSDOM(source, {
    url: 'https://example.test/wrapped.html', runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      w.IntersectionObserver = class { observe() {} disconnect() {} };
      w.matchMedia = q => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
      w.HTMLElement.prototype.scrollIntoView = function () {};
    },
  }).window;
}
const readBlob = (w, blob) => new Promise(res => { const fr = new w.FileReader(); fr.onload = () => res(fr.result); fr.readAsText(blob); });
let n = 0;
const ok = name => console.log(`ok ${++n} - ${name}`);

// 1. renders
const w = open(html);
const secs = () => w.document.querySelectorAll('#story section').length;
assert.ok(secs() >= 8, `expected >= 8 slides, got ${secs()}`);
assert.match(w.document.querySelector('#card').textContent, /Wrapped/);
ok('story and card render');

// 2. privacy controls change what is shown and what is counted
const ev = code => w.eval(code);
const total0 = ev('compute().total');
assert.ok(total0 > 0);
ev(`ST.owners['acme-corp'] = { alias: 'company' }`);
ev(`ST.repos['acme-corp/billing-api'] = { m: 'hide' }`);
ev(`ST.repos['acme-corp/mobile-app'] = { m: 'rename', t: 'Secret Project' }`);
ev(`ST.repos['octo-demo/atlas-dashboard'] = { m: 'blur' }`);
ev(`ST.repos['octo-demo/dotfiles'] = { m: 'exclude' }`);
ev('render()');
const story = w.document.querySelector('#story').innerHTML;
assert.ok(!story.includes('billing-api'), 'hidden repo name leaked into the story');
assert.ok(!story.includes('acme-corp'), 'aliased org name leaked into the story');
assert.ok(story.includes('Secret Project'), 'rename not applied');
assert.ok(story.includes('class="blur"'), 'blur not applied');
assert.ok(ev('compute().total') < total0, 'exclude did not reduce the total');
ok('hide / rename / blur / alias / exclude behave');

// 3. safe copy removes everything that was hidden
let blob;
w.confirm = () => true;
w.URL.createObjectURL = b => { blob = b; return 'blob:test'; };
w.HTMLAnchorElement.prototype.click = function () {};
ev('saveSafeCopy()');
assert.ok(blob, 'no file was produced');
const safe = await readBlob(w, blob);
for (const secret of ['billing-api', 'acme-corp', 'atlas-dashboard', 'dotfiles', 'mobile-app']) {
  assert.ok(!safe.includes(secret), `safe copy still contains "${secret}"`);
}
assert.ok(safe.includes('Hidden repo #'), 'safe copy has no hidden-repo placeholder');
ok('safe copy contains none of the hidden names');

// 4. the safe copy itself opens and renders
const w2 = open(safe);
assert.ok(w2.document.querySelectorAll('#story section').length >= 8, 'safe copy did not render');
ok('safe copy renders');

assert.deepEqual(errors, [], 'page errors: ' + errors.join('; '));
ok('no script errors');
