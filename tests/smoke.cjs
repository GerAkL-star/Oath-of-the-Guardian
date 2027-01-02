#!/usr/bin/env node
/* Runtime smoke test for index.html using jsdom (devDependency).
 * Covers: story structure, keyboard-first controls, theme/font persistence,
 * bookmark set + old-format migration + corrupt storage + shared #pN links,
 * and the "eye" overlay with its mute control.
 * Run:  npm install && npm test   (or: npx jsdom@31 node tests/smoke.cjs)
 */
const fs = require('fs');
const path = require('path');
const { JSDOM, VirtualConsole } = require('jsdom');

const ROOT = path.join(__dirname, '..');
const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');

function makeAny() {
  const fn = function () {};
  return new Proxy(fn, {
    get(t, p) {
      if (p === Symbol.toPrimitive) return () => 0;
      if (p === 'length') return 0;
      return makeAny();
    },
    set() { return true; },
    apply() { return makeAny(); },
  });
}

function load(seed, url) {
  const vc = new VirtualConsole();
  const errs = [];
  vc.on('jsdomError', e => errs.push(String((e.detail && e.detail.stack) || e.message)));
  vc.on('error', (...a) => errs.push(a.join(' ')));
  const dom = new JSDOM(html, {
    url: url || 'http://localhost/',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole: vc,
    beforeParse(window) {
      window.HTMLCanvasElement.prototype.getContext = function () { return makeAny(); };
      window.scrollTo = function () {};
      if (!window.matchMedia) {
        window.matchMedia = q => ({
          matches: false, media: q,
          addEventListener() {}, removeEventListener() {},
          addListener() {}, removeListener() {},
        });
      }
      for (const [k, v] of Object.entries(seed || {})) {
        try { window.localStorage.setItem(k, v); } catch (e) { /* ignore */ }
      }
    },
  });
  return { dom, errs };
}

const sleep = ms => new Promise(r => setTimeout(r, ms));
let failures = 0;
function assert(cond, label) {
  console.log((cond ? 'PASS' : 'FAIL') + ' ' + label);
  if (!cond) failures++;
}

(async () => {
  // ---- main session: structure, keyboard, persistence, bookmark, eye ----
  let { dom, errs } = load();
  const { window } = dom;
  const { document } = window;
  await sleep(400);

  const paras = document.querySelectorAll('#story .chapter p');
  assert(paras.length === 816, `paragraph count = ${paras.length}`);
  assert(document.querySelectorAll('[data-ch]').length === 5, '5 chapters by data-ch');
  const scenes = [...document.querySelectorAll('[data-scene]')].map(e => e.getAttribute('data-scene'));
  assert(JSON.stringify(scenes) === JSON.stringify(Array.from({ length: 29 }, (_, i) => String(i + 1))),
    'scenes 1..29 contiguous');
  assert(document.getElementById('p0') && document.getElementById('p0').textContent.includes('История начинается'),
    'p0 text present without JS decode');

  const tocbtn = document.getElementById('tocbtn');
  assert(tocbtn.getAttribute('tabindex') === '0', 'tocbtn is keyboard-focusable');
  tocbtn.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
  await sleep(60);
  assert(document.getElementById('ckToc').checked === true, 'Enter on «Главы» opens TOC');
  assert(tocbtn.getAttribute('aria-expanded') === 'true', 'aria-expanded=true after open');
  document.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
  await sleep(60);
  assert(document.getElementById('ckToc').checked === false, 'Escape closes TOC');

  const ckTheme = document.getElementById('ckTheme');
  ckTheme.checked = true;
  ckTheme.dispatchEvent(new window.Event('change', { bubbles: true }));
  assert(window.localStorage.getItem('akoy-t2') === '1', 'theme persisted');

  const fs3 = document.getElementById('fs3');
  fs3.checked = true;
  fs3.dispatchEvent(new window.Event('change', { bubbles: true }));
  assert(window.localStorage.getItem('akoy-f2') === '3', 'font size persisted');

  const p = document.getElementById('p200');
  document.getElementById('bm-set').click();
  await sleep(30);
  p.dispatchEvent(new window.MouseEvent('click', { bubbles: true, cancelable: true }));
  await sleep(80);
  let bm = null;
  try { bm = JSON.parse(window.localStorage.getItem('akoy-bm')); } catch (e) { /* ignore */ }
  assert(bm && bm.pid === 'p200', 'bookmark stored with stable pid p200');
  assert(p.classList.contains('bm'), 'paragraph p200 marked .bm');
  assert(window.location.hash === '#p200', 'hash updated to #p200');

  const moon = document.querySelector('.hero .moon');
  const tap = () => {
    moon.dispatchEvent(new window.Event('pointerdown', { bubbles: true, cancelable: true }));
    moon.dispatchEvent(new window.Event('pointerup', { bubbles: true, cancelable: true }));
  };
  tap(); tap(); tap();
  moon.dispatchEvent(new window.Event('pointerdown', { bubbles: true, cancelable: true }));
  await sleep(1250);
  const eye = document.getElementById('eye');
  assert(!!eye, 'eye overlay opens after 3 taps + hold');
  if (eye) {
    const mute = eye.querySelector('.eye-mute');
    assert(!!mute, 'eye mute button exists');
    if (mute) {
      mute.click();
      await sleep(30);
      assert(mute.getAttribute('aria-pressed') === 'true' && /выкл/.test(mute.textContent),
        'mute toggles sound off');
    }
    document.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    await sleep(900);
    assert(!document.getElementById('eye'), 'eye overlay removed after Escape');
  }

  const realErrors = errs.filter(e => !/Not implemented/.test(e) && !/Could not parse CSS/.test(e));
  assert(realErrors.length === 0,
    'no page script errors' + (realErrors.length ? ' -> ' + realErrors.slice(0, 2).join(' | ') : ''));
  window.close();

  // ---- old-format bookmark migrates, corrupt storage is ignored ----
  const plainParas = [...html.matchAll(/<p id="p\d+"[^>]*>([\s\S]*?)<\/p>/g)]
    .map(m => m[1].replace(/<[^>]+>/g, ' ').replace(/&nbsp;/g, ' ').replace(/\s+/g, ' ').trim());
  const oldRec = JSON.stringify({ i: 200, s: plainParas[200].slice(0, 48), c: 0, t: 123 });
  ({ dom } = load({ 'akoy-bm': oldRec }));
  await sleep(300);
  assert(dom.window.document.getElementById('p200').classList.contains('bm'),
    'old-format bookmark (no pid) still resolves');
  dom.window.close();

  ({ dom } = load({ 'akoy-bm': '{"i":"oops"', 'akoy-last': '{"i":99999,"s":123,"c":-1}' }));
  await sleep(300);
  assert(dom.window.document.querySelectorAll('#story .chapter p').length === 816,
    'corrupt storage: story still parsed');
  assert(!dom.window.document.querySelector('.chapter p.bm'), 'corrupt bookmark ignored');
  dom.window.close();

  // ---- shared #pN link must not overwrite the recipient's own bookmark ----
  const mine = JSON.stringify({ i: 10, s: plainParas[10].slice(0, 48), c: 0, t: 1 });
  ({ dom } = load({ 'akoy-bm': mine }, 'http://localhost/#p200'));
  await sleep(500);
  const after = JSON.parse(dom.window.localStorage.getItem('akoy-bm'));
  assert(after.i === 10, 'shared #p200 link keeps own bookmark');
  dom.window.close();

  console.log(failures === 0 ? 'ALL OK' : `FAILURES=${failures}`);
  process.exit(failures ? 1 : 0);
})().catch(e => { console.error('HARNESS ERROR', e); process.exit(2); });
