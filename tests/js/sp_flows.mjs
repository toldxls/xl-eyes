// Drives the spectrum window (/spectra) in jsdom against a live test server (tests/test_gui_js.py starts it).
//   node tests/js/sp_flows.mjs http://127.0.0.1:PORT <folder> <second folder>
// Prints one JSON object: {flow: {ok, detail}}. Both folders hold a spectrum called 'testite raman.txt' (other bands in the
// second); the first holds a manuscript that states three bands. Each flow is about what the window remembers and what it
// belongs to: the comparison with the manuscript chosen, a fit kept under a file name, the folder the window was opened on.
import { JSDOM } from 'jsdom';
import fs from 'node:fs';

const [base, folder, folder2] = process.argv.slice(2);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const LOG = [];
async function page(url) {
  const dom = await JSDOM.fromURL(base + url, {
    runScripts: 'dangerously', resources: 'usable', pretendToBeVisual: true,
    beforeParse(w) {
      w.matchMedia = w.matchMedia || (() => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} }));
      w.ResizeObserver = w.ResizeObserver || class { observe() {} unobserve() {} disconnect() {} };
      w.navigator.sendBeacon = () => true; w.scrollTo = () => {}; w.open = () => null;
      w.fetch = (u, o) => {                                                // node's fetch, relative URLs against the server, every call noted
        LOG.push(((o && o.method) || 'GET') + ' ' + u);
        if (String(u) === '/api/sp/upload' && o && o.body && o.body.get) { // the page's FormData is jsdom's: the same file, by name, as node's
          const fd = new FormData(); fd.append('file', new Blob([w.__body], { type: 'text/plain' }), o.body.get('file').name);
          return fetch(new URL(u, base).href, { method: 'POST', body: fd });
        }
        return fetch(new URL(u, base).href, o);
      };
    },
  });
  const w = dom.window;
  await new Promise(r => (w.document.readyState === 'complete' ? r() : w.addEventListener('load', r)));
  const E = s => w.eval(s);
  const until = async (cond, ms = 30000) => { const t = Date.now(); while (Date.now() - t < ms) { if (typeof cond === 'string' ? E(cond) : cond()) return true; await sleep(60); } return false; };
  return { w, D: w.document, E, until };
}
const openFolder = f => fetch(base + '/api/ms/folder', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ folder: f, confirm: true }) }).then(x => x.json());
const written = f => { try { return fs.readdirSync(f + '/review_out').filter(n => /_sp\./.test(n)); } catch (_) { return []; } };
// Lorentzian bands on a flat floor, as a two-column text file
const spectrum = (bands, floor) => { let s = ''; for (let x = 700; x <= 1000; x += 0.5) { let y = floor; for (const [p, h, wd] of bands) y += h / (1 + 4 * ((x - p) / wd) ** 2); s += x.toFixed(2) + '\t' + y.toFixed(3) + '\n'; } return s; };
const out = {};
const check = (name, ok, detail) => { out[name] = { ok: !!ok, detail }; };

try {
  // ---- the window on the first folder's spectrum, a region fitted
  const { w, D, E, until } = await page('/spectra?file=' + encodeURIComponent('testite raman.txt'));
  const set = (id, v) => { const s = D.querySelector('#' + id); s.value = v; s.dispatchEvent(new w.Event('change', { bubbles: true })); };
  const compare = () => D.querySelector('#sp-compare').textContent;
  const bands = () => E('SP.regions.map(r => r.comps.map(c => c.pos.toFixed(1) + " h " + c.height.toFixed(0)).join(", ")).join(" / ")');
  await until('SP.d && SP.ready');
  E('setRegion(790, 890, false)'); D.querySelector('#sp-auto').click(); await until('SP.regions[0] && SP.regions[0].fit && !SP.fits');

  // 1. the 'stated in the manuscript' lines are of the manuscript chosen NOW: they come when one is chosen beside a fit
  //    already made, and go when it is set back to none — with nothing fitted again
  const none0 = compare(), fitted = bands();
  set('sp-ms', 'testite'); const came = await until(() => /Stated in the manuscript/.test(compare()), 15000);
  const chosen = compare();
  set('sp-ms', ''); const went = await until(() => compare() === '', 15000);
  check('stated_lines_follow_the_manuscript', none0 === '' && came && /832/.test(chosen) && went && bands() === fitted && E('!SP.regions[0].dirty'),
        { none0, chosen, after: compare(), fitted, bands: bands() });

  // 2. the main window opens another folder, which holds a spectrum of the same name: this window stops — no fit of that
  //    file under the curve drawn here, no export into that folder's review_out — and says so
  await sleep(500);
  const moved = await openFolder(folder2);
  const n = LOG.length;
  D.querySelector('[data-fmt="text"]').click(); await sleep(1200);
  E('SP.cur = 0; SP.sel = 0'); D.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true })); await sleep(1200);
  const sent = LOG.slice(n).filter(x => /^POST \/api\/sp\/(fit|export|process|d2)/.test(x));
  const said = D.querySelector('#sp-status').textContent;
  check('another_folder_stops_the_window', moved.ok && sent.length === 0 && written(folder).length === 0 && written(folder2).length === 0 && E('SP.moved != null')
        && /another folder is open in the main window/.test(said) && E('SP.state.folder') !== E('SP.moved'), { moved: moved.ok, sent, in_first: written(folder), in_second: written(folder2), said });
  w.close();
  await openFolder(folder);

  // 3. a fit is kept under a file's name, and goes back only onto the curve it was made on: another spectrum opened under
  //    the same name starts with none (and is told), and the first one, opened again, has its fit back
  const p2 = await page('/spectra');
  const open = async (p, body) => { p.w.__body = body; p.E(`window.__f = new File(['x'], 'Raman.txt', { type: 'text/plain' })`); await p.E('upload(window.__f)'); await p.until('SP.d && SP.ready && SP.file === "Raman.txt" && !SP.busy'); await sleep(300); };
  const shown = p => ({ status: p.D.querySelector('#sp-status').textContent, bands: p.E('SP.regions.map(r => r.comps.map(c => Math.round(c.pos)).join(", ")).join(" / ")'), peak: p.E('SP.d && SP.d.x[SP.d.y.indexOf(Math.max(...SP.d.y))]') });
  const A = spectrum([[830, 1000, 12], [846, 600, 10]], 5), B = spectrum([[760, 300, 9], [952, 800, 14]], 5);
  await p2.until('SP.state'); await sleep(300);
  await open(p2, A);
  p2.E('setRegion(790, 890, false)'); p2.D.querySelector('#sp-auto').click(); await p2.until('SP.regions[0] && SP.regions[0].fit && !SP.fits');
  const fitA = shown(p2); await sleep(700);
  await open(p2, B); const onB = shown(p2);
  p2.E('draw(); renderResult()'); await sleep(600);                           // the window used on, with no fit of this curve: the kept one is not thrown away
  await open(p2, A); const backA = shown(p2);
  check('kept_fit_goes_back_onto_its_own_curve_only', /830/.test(fitA.bands) && onB.bands === '' && /another spectrum/.test(onB.status) && onB.peak === 952
        && backA.bands === fitA.bands && /is back/.test(backA.status), { fitA, onB, backA });

  // 4. a spectrum opened here is the window's, not a folder's: with another folder open, the window started again finds
  //    the fit of that same curve — while a file OF a folder never takes a fit kept under another folder
  await sleep(600);
  const kept = p2.w.localStorage.getItem('pxrd-sp-work');
  p2.w.close();
  await openFolder(folder2);
  const p3 = await page('/spectra');
  await p3.until('SP.state'); await sleep(300);
  const all = JSON.parse(kept || '{}'), mine = Object.keys(all).find(k => k.endsWith('|Raman.txt|0'));
  if (mine) all[mine.replace('|Raman.txt|0', '|testite raman.txt|0')] = all[mine];              // … as if the first folder's own file had a kept fit too
  p3.w.localStorage.setItem('pxrd-sp-work', JSON.stringify(all));
  await p3.E("chooseFile('Raman.txt')"); await p3.until('SP.ready && !SP.busy'); await sleep(300);
  const here = shown(p3);
  await p3.E("chooseFile('testite raman.txt')"); await p3.until('SP.ready && !SP.busy'); await sleep(300);
  const theirs = shown(p3);
  check('opened_here_fit_follows_the_window', !!mine && !mine.startsWith(p3.E('SP.state.folder') + '|') && here.bands === fitA.bands && theirs.bands === '', { mine, folder_now: p3.E('SP.state.folder'), here, theirs });
  p3.w.close();
} catch (ex) {
  out._error = { ok: false, detail: String(ex && ex.stack || ex) };
}
process.stdout.write(JSON.stringify(out));
process.exit(0);
