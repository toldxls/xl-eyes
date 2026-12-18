// Drives the review page (app.js) and the Manuscript mode (ms.js) in jsdom against a live test server (tests/test_gui_js.py).
//   node tests/js/app_flows.mjs http://127.0.0.1:PORT
// Prints one JSON object: {flow: {ok, detail}}. The flows are about WHICH record a click is saved under and what the page
// says was written — state no Python test reaches. The Manuscript flows run against the real routes (alpha.docx,
// beta.docx, plain.docx in the server's folder); a reply is held back where a flow needs the page mid-load. The test
// server has no entries folder, so the review-mode routes are answered here, the way the server answers them
// (POST /api/triage/<key> REPLACES that key's record).
import { JSDOM } from 'jsdom';

const base = process.argv[2];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const hold = () => { let release; const p = new Promise(r => { release = r; }); return { p, release }; };
const FAIL = Symbol('fail');
const routes = [];                       // [regex, method | null, handler(match, body)] — undefined from a handler = go on to the server
const log = [];
const route = (re, fn, method) => { const r = [re, method || null, fn]; routes.unshift(r); return () => routes.splice(routes.indexOf(r), 1); };
const server = (u, o) => fetch(new URL(u, base).href, o).then(x => x.json());

// ---- review mode, answered here -------------------------------------------------------------------------------------
const analysis = (key, over) => Object.assign({ key, eid: 'I00000' + key.charCodeAt(0), name: 'Testite ' + key, badges: [], fixes: 1,
  files: { pdf: false, cif: false, dft: false }, preview: { output_name: key + '_edited.docx', accept: 'blank (decide manually)' },
  cell: { status: 'investigate', dev: 0.1, ncomp: 3 }, params: {}, lam: null, findings: [],
  docx: { authors_cell: [], radiation: '', lam: null, comments: [] }, entry: null, cif: {}, dft: {}, mindat: null, pdf: null }, over || {});
const B0 = () => ({ reviewed: true, accept: 'agree', findings: { cell: { verdict: 'confirm', note: 'checked against the paper', label: 'CELL: no exact cell match' } } });
const triage = { A: {}, B: B0(), C: {}, D: {} };
const entry = { A: analysis('A'), B: analysis('B'),
  C: analysis('C', { lam: ['flag', 'anode: the entry says Cu, the paper Mo'] }),                                             // anode mismatch, cell NOT matched
  D: analysis('D', { lam: ['flag', 'anode: the entry says Cu, the paper Mo'], cell: { status: 'match', nmatch: 3, ncomp: 3, mode: 'exact', dev: 0 } }) };
const ent = { pending: 0, fail: 0, calls: 0, folder: '/batch/ICDD_set' };
const docx = { version: 1, calls: 0 };
let gateB = null;
route(/^\/api\/entries/, () => { ent.calls++; if (ent.fail > 0) { ent.fail--; return FAIL; }
  return { folder: ent.folder, pending: ent.pending, choose: null, mindat: null,
    entries: Object.keys(entry).map(k => ({ key: k, eid: entry[k].eid, name: entry[k].name, badges: [], fixes: 1, reviewed: !!triage[k].reviewed, pending: false })) }; });
route(/^\/api\/entry\/(\w+)/, async m => { if (m[1] === 'B' && gateB) await gateB.p; return { analysis: entry[m[1]], triage: triage[m[1]], user_edits: [] }; });
route(/^\/api\/triage\/(\w+)/, (m, body) => { triage[m[1]] = JSON.parse(body); return { ok: true }; }, 'POST');
route(/^\/api\/docx\/(\w+)\.html/, () => { docx.calls++; return { html: '<p>version ' + docx.version + '</p>', name: 'x.docx' }; });

const dom = await JSDOM.fromURL(base + '/', {
  runScripts: 'dangerously', resources: 'usable', pretendToBeVisual: true,
  beforeParse(w) {
    w.matchMedia = w.matchMedia || (() => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} }));
    w.ResizeObserver = w.ResizeObserver || class { observe() {} unobserve() {} disconnect() {} };
    w.IntersectionObserver = w.IntersectionObserver || class { observe() {} unobserve() {} disconnect() {} };
    w.navigator.sendBeacon = () => true;
    w.scrollTo = () => {}; w.HTMLElement.prototype.scrollIntoView = function () {};
    w.fetch = async (u, o) => {
      const method = (o && o.method) || 'GET', body = o && typeof o.body === 'string' ? o.body : null;
      log.push({ method, url: u, body });
      for (const [re, m, fn] of [...routes]) {
        const hit = re.exec(u);
        if (!hit || (m && m !== method)) continue;
        const d = await fn(hit, body);
        if (d === FAIL) throw new TypeError('fetch failed');
        if (d !== undefined) return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(d)) };
      }
      return fetch(new URL(u, base).href, o);                              // node's fetch, relative URLs against the server
    };
  },
});
const w = dom.window;
await new Promise(r => (w.document.readyState === 'complete' ? r() : w.addEventListener('load', r)));
await sleep(300);
const E = s => w.eval(s);
const $ = s => w.document.querySelector(s);
const $$ = s => [...w.document.querySelectorAll(s)];
const posts = (prefix, from) => log.slice(from || 0).filter(l => l.method === 'POST' && l.url.startsWith(prefix));
const out = {};
const check = (name, ok, detail) => { out[name] = { ok: !!ok, detail }; };

try {
  // 1. a verdict given on the entry still on screen while the next one loads is saved under the entry it was given on,
  //    and the next entry's own record is not replaced
  await E("openEntry('A')");
  gateB = hold();
  let mark = log.length;
  const pB = E("openEntry('B')"); await sleep(50);
  const shown = $('#e-name').textContent;
  $('#findings-body .finding[data-fkey="cell"] .tbtn.dismiss').click();
  $$('#e-accept-triage button').find(b => /disagree/.test(b.textContent)).click();
  await sleep(500);                                                        // past the save's debounce
  const sent = posts('/api/triage/', mark).map(p => p.url);
  check('verdict_while_next_entry_loads_goes_to_its_own_entry',
        shown === 'Testite A' && sent.length > 0 && sent.every(u => u === '/api/triage/A') && (triage.A.findings.cell || {}).verdict === 'dismiss' && triage.A.accept === 'disagree'
        && JSON.stringify(triage.B) === JSON.stringify(B0()), { shown, sent, A: triage.A, B: triage.B });
  gateB.release(); await pB; await sleep(50);
  check('next_entry_opens_with_its_own_record', $('#e-name').textContent === 'Testite B' && $('#e-reviewed').checked
        && !!$('#findings-body .finding[data-fkey="cell"] .tbtn.confirm.on') && !$('#findings-body .finding[data-fkey="cell"] .tbtn.dismiss.on'),
        { name: $('#e-name').textContent, reviewed: $('#e-reviewed').checked });

  // 2. a save still inside its debounce when the next entry arrives is sent, not overwritten by a click on that entry
  await E("openEntry('A')"); triage.A = {}; await E("openEntry('A')");
  gateB = hold(); mark = log.length;
  const pB2 = E("openEntry('B')"); await sleep(20);
  $('#findings-body .finding[data-fkey="cell"] .tbtn.confirm').click();     // on A, still on screen
  gateB.release(); await pB2;
  const rv = $('#e-reviewed'); rv.checked = false; rv.onchange();           // on B, at once
  await sleep(500);
  check('pending_save_survives_the_next_entry', (triage.A.findings && triage.A.findings.cell || {}).verdict === 'confirm' && triage.B.reviewed === false
        && (triage.B.findings.cell || {}).verdict === 'confirm', { sent: posts('/api/triage/', mark).map(p => p.url), A: triage.A, B: triage.B });
  gateB = null;

  // 3. an anode mismatch is tagged and counted as written only where the cell matched (the writer puts it beside a matched cell)
  const lamRow = () => { const r = $('#findings-body .finding[data-fkey="lam"]'); return { tags: r ? [...r.querySelectorAll('.wtag')].map(x => x.textContent) : null, preview: $('#e-preview').textContent }; };
  await E("openEntry('C')"); const c = lamRow();
  await E("openEntry('D')"); const d = lamRow();
  check('radiation_flag_written_only_beside_a_matched_cell', c.tags && !c.tags.includes('written to docx') && c.preview === 'rerun writes 1'
        && d.tags && d.tags.includes('written to docx') && d.preview === 'rerun writes 1', { unmatched: c, matched: d });

  // 4. the docx view is rendered again when the entry is opened again (the file may have changed on disk)
  await E("openEntry('A')"); E("setMidMode('docx')"); await sleep(100);
  const v1 = $('#docx-view').textContent;
  docx.version = 2;
  await E("openEntry('A')"); E("setMidMode('docx')"); await sleep(100);
  const v2 = $('#docx-view').textContent;
  E("setMidMode('pdf'); setMidMode('docx')"); await sleep(50);               // within one open the rendering is reused
  check('docx_view_rendered_again_on_reopen', v1.includes('version 1') && v2.includes('version 2') && docx.calls === 2, { v1, v2, calls: docx.calls });

  // 5. one failed poll of the entry list does not end the polling
  ent.pending = 1; ent.fail = 1; ent.calls = 0;
  await E('loadEntries()').catch(() => {});                                // the failed one
  const afterFail = ent.calls;
  await sleep(1700);                                                       // the retry, 1.2 s later
  const afterRetry = ent.calls;
  ent.pending = 0; await E('loadEntries()');                               // analysis done: the poll stops by itself
  check('entry_poll_survives_a_failed_request', afterFail === 1 && afterRetry >= 2, { afterFail, afterRetry });

  // 6. the header's folder chip belongs to the mode on screen: a late manuscript-list reply leaves it alone in review
  //    mode, and the entry poll leaves it alone in Manuscript mode
  const chip = () => ({ text: $('#folder').textContent, path: $('#folder').dataset.path });
  const en0 = chip();
  await E('msLoad()');                                                     // as a reply that lands after the switch back to review mode
  const en1 = chip();
  E("setMode('manuscript', { quiet: true })"); await E('msLoad()'); await sleep(100);
  const ms0 = chip();
  await E('loadEntries()');                                                // what the 1.2 s poll does while entries are still being analysed
  const ms1 = chip();
  check('folder_chip_follows_the_mode_on_screen', en0.path === ent.folder && en1.path === ent.folder && ms0.path && ms0.path !== ent.folder && ms1.path === ms0.path && ms1.text === ms0.text,
        { review: [en0, en1], manuscript: [ms0, ms1] });

  // 6b. one failed poll of the manuscript list is asked again
  let stateCalls = 0, stateFail = 1;
  let offState = route(/^\/api\/ms\/state/, () => { stateCalls++; if (stateFail > 0) { stateFail--; return FAIL; } });
  await E('msLoad()'); const sc0 = stateCalls;
  await sleep(1400); offState();
  check('manuscript_poll_survives_a_failed_request', sc0 === 1 && stateCalls >= 2, { afterFail: sc0, afterRetry: stateCalls });

  // 7. Manuscript mode, real routes: a dismissal given on the paper on screen while the next one loads is saved under
  //    that paper; the next paper's record (reviewed, a confirm with a note) is still there
  const docOf = async k => server('/api/ms/doc/' + k);
  const beta0 = await docOf('beta');
  const bkey = beta0.analysis.findings[0].fkey;
  await server('/api/ms/triage/beta', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reviewed: true, companions: [], findings: { [bkey]: { verdict: 'confirm', note: 'checked', label: 'x' } } }) });
  await server('/api/ms/triage/alpha', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ companions: [], findings: {} }) });
  await E("msOpen('alpha')"); await sleep(100);
  let gate = hold(), off = route(/^\/api\/ms\/doc\/beta/, async () => { await gate.p; });
  mark = log.length;
  const pb = E("msOpen('beta')"); await sleep(50);
  const msShown = $('#ms-name').textContent;
  const row = $('#ms-findings-body .finding'), akey = row.getAttribute('data-fkey');
  row.querySelector('.tbtn.dismiss').click();
  await sleep(500);
  const msSent = posts('/api/ms/triage/', mark).map(p => p.url);
  const sa = (await docOf('alpha')).triage, sb = (await docOf('beta')).triage;
  check('ms_verdict_while_next_paper_loads_goes_to_its_own_paper',
        msShown === 'alpha.docx' && msSent.length > 0 && msSent.every(u => u === '/api/ms/triage/alpha') && ((sa.findings || {})[akey] || {}).verdict === 'dismiss'
        && sb.reviewed === true && ((sb.findings || {})[bkey] || {}).verdict === 'confirm' && sb.findings[bkey].note === 'checked', { msShown, msSent, alpha: sa, beta: sb });
  gate.release(); await pb; off(); await sleep(100);
  check('ms_next_paper_opens_with_its_own_record', $('#ms-name').textContent === 'beta.docx' && $('#ms-reviewed').checked, { name: $('#ms-name').textContent, reviewed: $('#ms-reviewed').checked });

  // 8. a companion chip of the paper on screen, clicked while the next paper loads, changes that paper's companions
  await E("msOpen('alpha')"); await sleep(100);
  gate = hold(); off = route(/^\/api\/ms\/doc\/beta/, async () => { await gate.p; });
  mark = log.length;
  const pb2 = E("msOpen('beta')"); await sleep(50);
  $$('#ms-companions .ms-comp').find(x => x.textContent === 'plain').click();
  await sleep(200);
  const compSent = posts('/api/ms/triage/', mark).map(p => p.url);
  const ca = (await docOf('alpha')).triage, cb = (await docOf('beta')).triage;
  check('ms_companion_click_while_next_paper_loads', compSent.length === 1 && compSent[0] === '/api/ms/triage/alpha' && JSON.stringify(ca.companions) === '["plain"]'
        && JSON.stringify(cb.companions) === '[]' && cb.reviewed === true, { compSent, alpha: ca.companions, beta: cb });
  gate.release(); await pb2; off(); await sleep(100);
  await server('/api/ms/triage/alpha', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ companions: [], findings: {} }) });

  // 9. Run on one paper, another opened while it runs: the reply is applied to the paper that ran
  await E("msOpen('alpha')"); await sleep(100);
  E("MSS.docxHtml['alpha|annotated'] = '<p>the copy as rendered before the run</p>'");
  gate = hold(); off = route(/^\/api\/ms\/run\/alpha/, async () => { await gate.p; }, 'POST');
  const prun = E('msRun(false)'); await sleep(80);
  await E("msOpen('beta')"); await sleep(100);
  gate.release(); await prun; off(); await sleep(150);
  const rows = JSON.parse(E("JSON.stringify(MSS.files.map(f => [f.key, !!f.has_annotated]))"));
  const st9 = $('#rerun-status').textContent;
  check('ms_run_reply_goes_to_the_paper_that_ran', E('MSS.key') === 'beta' && $('#ms-name').textContent === 'beta.docx'
        && rows.find(r => r[0] === 'alpha')[1] === true && rows.find(r => r[0] === 'beta')[1] === false && E("MSS.docxHtml['alpha|annotated']") === undefined
        && st9.includes('alpha.docx') && st9.includes('annotated copy written'), { key: E('MSS.key'), rows, status: st9, stale: E("MSS.docxHtml['alpha|annotated']") });

  // 9b. the manuscript view is rendered again when the paper is opened again (the file may have changed on disk)
  E("MSS.docxHtml['beta|source'] = '<p>the source as rendered before it changed</p>'");
  await E("msOpen('beta')"); await sleep(150);
  const view9 = $('#ms-docx-view').textContent;
  check('ms_view_rendered_again_on_reopen', view9.includes('Testite is common') && !view9.includes('before it changed'), { view: view9.slice(0, 120) });

  // 10. a paper with no reference list: Run writes no copy, and the page does not say it did
  await E("msOpen('plain')"); await sleep(100);
  const pv10 = $('#ms-preview').textContent;
  await E('msRun(false)'); await sleep(100);
  const st10 = $('#rerun-status').textContent;
  const plainRow = JSON.parse(E("JSON.stringify(MSS.files.find(f => f.key === 'plain'))"));
  check('ms_run_without_a_copy_says_so', !/annotated copy written/.test(st10) && /nothing written/.test(st10) && !plainRow.has_annotated && !/comment/.test(pv10.replace('no comments', '')),
        { status: st10, preview: pv10, has_annotated: plainRow.has_annotated });

  // 11. only the citation findings of a .docx are tagged and counted as comments; a .pdf paper is promised none
  const F = (kind, i) => ({ kind, fkey: kind + ':' + i, label: 'testite ' + i, msg: 'synthetic line', para: null, start: 0, end: 0, text: '' });
  const mock = name => ({ analysis: { key: 'mock', name, list: [3, 9], n_entries: 4, n_cites: 6, style: 'author-year', note: null,
      findings: [F('orphan', 1), F('calc', 2), F('calcinfo', 3), F('calcinfo', 4), F('calcinfo', 5)], summary: { orphan: 1, uncited: 0, pair: 0, form: 0, calc: 1, calcinfo: 3 } },
    triage: {}, companions: [], others: [], has_annotated: false, has_report: false });
  let name = 'mock.docx';
  const offs = [route(/^\/api\/ms\/doc\/mock/, () => mock(name)), route(/^\/api\/ms\/docx\/mock\.html/, () => ({ html: '<p data-p="0">synthetic</p>', name, which: 'source' })),
                route(/^\/api\/ms\/report\/mock/, () => ({ text: '' })), route(/^\/api\/ms\/triage\/mock/, () => ({ ok: true }), 'POST'),
                route(/^\/api\/ms\/run\/mock/, () => ({ ok: true, annotated: false, findings: true }), 'POST')];
  const tags = () => $$('#ms-findings-body .finding').map(r => r.getAttribute('data-fkey') + '=' + r.querySelector('.wtag').textContent);
  await E("msOpen('mock')"); await sleep(50);
  const dx = { preview: $('#ms-preview').textContent, tags: tags() };
  $('#ms-findings-body .finding[data-fkey="orphan:1"] .tbtn.dismiss').click(); await sleep(20);
  const dxDismissed = { preview: $('#ms-preview').textContent, tags: tags() };
  name = 'mock.pdf';
  await E("msOpen('mock')"); await sleep(50);
  const pf = { preview: $('#ms-preview').textContent, tags: tags() };
  await E('msRun(false)'); await sleep(50);
  const st11 = $('#rerun-status').textContent;
  check('ms_only_citation_findings_of_a_docx_are_comments',
        dx.preview === 'run writes comments for 1 finding' && dx.tags.filter(t => t.endsWith('=comment on run')).join() === 'orphan:1=comment on run'
        && dxDismissed.preview === '1 suppressed (clean)' && dxDismissed.tags.includes('orphan:1=suppressed') && !dxDismissed.tags.some(t => t.endsWith('=comment on run'))
        && !pf.tags.some(t => t.endsWith('=comment on run')) && /report only/.test(pf.preview) && !/annotated copy written/.test(st11) && /report written/.test(st11),
        { docx: dx, dismissed: dxDismissed, pdf: pf, status: st11 });
  offs.forEach(f => f());

  // 12. a paper whose only lines are information is clean: listed under Clean, not counted as having findings
  const sum = (o, c) => ({ orphan: o, uncited: 0, pair: 0, form: 0, calc: 0, calcinfo: c });
  const frow = (key, s) => ({ key, name: key + '.docx', reviewed: false, has_annotated: false, pending: false, summary: s, error: null, pdf: null, mtime: 1, size: 1, kind: 'docx', no_list: false });
  const folder = E("document.querySelector('#folder').dataset.path");
  off = route(/^\/api\/ms\/state/, () => ({ folder, out_dir: folder, initial: false, pending: 0, cifs: [], files: [frow('info_only', sum(0, 5)), frow('one_orphan', sum(1, 0))] }));
  await E('msLoad()');
  const listed = () => $$('#ms-list li .nm').map(x => x.textContent);
  const click = v => $$('#ms-views button').find(b => b.dataset.view === v).click();
  click('clean'); const clean = listed(), counts = $('#ms-counts').textContent;
  click('findings'); const withF = listed();
  E("localStorage.setItem('ms-sort', 'findings')"); click('all'); const sorted = listed(); E("localStorage.removeItem('ms-sort')");
  off(); click('findings'); await E('msLoad()');
  check('information_lines_are_not_findings', clean.join() === 'info_only.docx' && withF.join() === 'one_orphan.docx' && /1\/2 with findings/.test(counts)
        && sorted.join() === 'one_orphan.docx,info_only.docx', { clean, withF, counts, sorted });

  // 13. a packaged build (xl-eyes.exe / the .app) updates itself: Update now asks the server, the progress is shown, and a
  //     failure leaves the download on offer. Where the copy cannot be replaced where it is (opened from the disk
  //     image), the button opens the download and never asks the server. No command is offered to copy either way.
  const ver = (over, res) => Object.assign({ status: 'done', installed: '1.0.0', checkout: null, command: 'pxrd update', pip: 'python -m pip install --upgrade "x"',
    releases_url: 'https://example.test/releases', result: Object.assign({ main: '1.2.0', release: '1.1.0', newest: '1.1.0', newer: true, error: null,
      release_url: 'https://example.test/releases/v1.1.0', bundle: 'https://example.test/dl/xl-eyes-1.1.0.dmg' }, res || {}) }, over || {});
  const opened = []; const realOpen = w.open; w.open = u => { opened.push(u); return null; };
  const panel = () => ({ chip: $('#version-chip').textContent, tip: $('#version-chip').title, text: $('#upd-text').textContent, btn: $('#upd-now').textContent,
    off: $('#upd-now').disabled, copy: !$('#upd-copy').classList.contains('hidden'), log: $('#upd-log').textContent });
  const there = { frozen: true, command: 'https://example.test/releases', pip: 'https://example.test/releases' };
  // (a) it cannot replace itself here: the reason, the download, no request to the server
  off = route(/^\/api\/version/, () => ver(Object.assign({ in_place: false, why_not: 'this copy is running from the disk image' }, there)));
  await E('loadVersion(99)'); $('#version-chip').click();
  const fz = panel(); mark = log.length;
  $('#upd-now').click(); await sleep(50);
  const fzPosts = posts('/api/update', mark).length;
  // (b) it can: Update now is the server's — and when the server says the new copy failed its checks, nothing was
  //     changed, the page says so, and the button becomes the download
  //     … and a try that failed before is said on the CHIP (the old copy reopens looking exactly as before the try),
  //     for the version on offer only: a complaint about another version, or one the copy has since reached, is not kept
  off(); off = route(/^\/api\/version/, () => ver(Object.assign({ in_place: true, why_not: '', last: { ok: false, to: '0.9.0', when: 'long ago', error: 'an old complaint' } }, there)));
  await E('loadVersion(99)'); $('#version-chip').click();
  const stale = panel();
  off(); off = route(/^\/api\/version/, () => ver(Object.assign({ in_place: true, why_not: '', last: { ok: false, to: '1.1.0', when: 'then', error: 'an earlier try failed' } }, there)));
  const offPost = route(/^\/api\/update$/, () => ({ ok: true, state: 'running' }), 'POST');
  const offStat = route(/^\/api\/update\/status/, () => ({ state: 'failed', rc: 1, how: 'download', log: 'the download is not the file the release published' }));
  await E('loadVersion(99)'); $('#version-chip').click();
  const inPlace = panel(); mark = log.length; const fzBefore = opened.length;
  E('UPD_SPEED = 0.02');                                   // the page's waits, fifty times faster
  $('#upd-now').click(); $('#upd-now').click(); await sleep(20);
  $('#version-chip').click();                              // the chip clicked while it runs: the panel is not redrawn under it
  const during = panel(); await sleep(200);
  const ipPosts = posts('/api/update', mark).length, fzFailed = panel();
  $('#upd-now').click(); await sleep(50);
  const fzAfterFail = opened.slice(fzBefore);
  offPost(); offStat();
  // (c) an update that goes through: the new copy is prepared (minutes: a status answer lost on the way is NOT the
  //     restart, and reloading then would land in the old copy), the tool says it is restarting, goes away, comes back
  //     — and only then is the page reloaded, once
  off(); off = route(/^\/api\/version/, () => ver(Object.assign({ in_place: true, why_not: '' }, there)));
  await E('loadVersion(99)'); $('#version-chip').click();
  let phase = 'staging', asked = 0, reloads = 0, reloadedIn = null; const seen = [];
  E('UPD_SPEED = 0.02'); w.reloadPage = () => { reloads += 1; reloadedIn = phase; };
  const okPost = route(/^\/api\/update$/, () => ({ ok: true, state: 'running' }), 'POST');
  const okStat = route(/^\/api\/update\/status/, () => {
    asked += 1;
    if (phase === 'staging') { if (asked === 2 || asked === 3) return FAIL; return { state: 'running', how: 'download', log: 'downloading: 12 MB of 43' }; }
    if (phase === 'restarting') return { state: 'restarting', rc: 0, how: 'download', log: 'closing' };
    return FAIL;
  });
  off(); off = route(/^\/api\/version/, () => { if (phase === 'gone') return FAIL; return ver(Object.assign({ in_place: true }, there)); });
  $('#upd-now').click(); await sleep(260);
  seen.push(panel().log); const reloadsWhileStaging = reloads;       // six status answers in, two of them lost: still preparing
  phase = 'restarting'; await sleep(160);
  seen.push(panel().log); const reloadsWhileStillUp = reloads;       // it said restarting and still answers: not reloaded into the copy that is closing
  phase = 'gone'; await sleep(200);
  const reloadsWhileGone = reloads;
  phase = 'back'; await sleep(200);
  okPost(); okStat(); w.reloadPage = () => {}; E('UPD_BUSY = false; UPD_SPEED = 1');
  off(); off = route(/^\/api\/version/, () => ver(Object.assign({ in_place: true }, there), { newer: false, newest: '1.0.0', release: '1.0.0', bundle: null }));
  await E('loadVersion(99)'); $('#version-chip').click();
  const fzCurrent = panel();
  off(); off = route(/^\/api\/version/, () => ver());                     // an ordinary install on the same page afterwards: as before
  await E('loadVersion(99)'); $('#version-chip').click();
  const pipPanel = panel();
  off(); w.open = realOpen; $('#upd-close').click();
  check('packaged_build_updates_in_place_or_offers_the_download',
        /⬆/.test(fz.chip) && /packaged build/.test(fz.text) && /packaged build/.test(fz.tip) && /disk image/.test(fz.text) && !/pip|pxrd update/.test(fz.tip + fz.text)
        && fz.btn === 'Download ↗' && !fz.off && !fz.copy && opened[0] === 'https://example.test/dl/xl-eyes-1.1.0.dmg' && fzPosts === 0
        && inPlace.btn === 'Update now' && !inPlace.off && !inPlace.copy && /SHA-256/.test(inPlace.text) && !/pip|pxrd update/.test(inPlace.tip + inPlace.text)
        && /not updated/.test(inPlace.chip) && /earlier try failed/.test(inPlace.tip) && /earlier try failed/.test(inPlace.text)
        && !/not updated/.test(stale.chip) && !/old complaint/.test(stale.text + stale.tip)
        && during.btn === 'Updating…' && during.off && during.log !== ''
        && reloadsWhileStaging === 0 && /preparing the new copy/.test(seen[0]) && /12 MB of 43/.test(seen[0])
        && reloadsWhileStillUp === 0 && /the tool closes/.test(seen[1]) && reloadsWhileGone === 0 && reloads === 1 && reloadedIn === 'back'
        && ipPosts === 1 && /NOT updated/.test(fzFailed.log) && /not the file the release published/.test(fzFailed.log) && /xl-eyes-1\.1\.0\.dmg/.test(fzFailed.log) && fzFailed.btn === 'Download ↗'
        && fzAfterFail.join() === 'https://example.test/dl/xl-eyes-1.1.0.dmg'
        && fzCurrent.off && /Nothing newer to install/.test(fzCurrent.text) && !fzCurrent.copy
        && pipPanel.btn === 'Update now' && pipPanel.copy && /pxrd update/.test(pipPanel.text),
        { cannot: fz, opened, posts: fzPosts, can: inPlace, stale, during, canPosts: ipPosts, failed: fzFailed, afterFail: fzAfterFail, current: fzCurrent, install: pipPanel,
          through: { reloadsWhileStaging, reloadsWhileStillUp, reloadsWhileGone, reloads, reloadedIn, asked, seen } });
  // 14. the Mindat key is typed into the window (⚙ settings; the Mindat chip opens it): a reviewer with the packaged
  //     build has no command line to set one on. A key Mindat refuses is said and stays in the field; a saved key
  //     leaves the page; where it comes from and its last four characters are shown, never the key; Refresh is
  //     followed to its end; Remove takes it away.
  const GOOD = '0123456789abcdef0123456789abcdef', BADKEY = 'ffffffffffffffffffffffffffffffff';
  let keyState = { ok: true, source: null, hint: '', cache: { state: 'ok', text: 'mindat cache: 3 days old', action: { kind: 'upgrade', text: 'https://example.test/releases' } },
                   refresh: { state: 'idle', text: '' } };
  const keySent = []; let keyRefreshes = 0;
  const offs14 = [
    route(/^\/api\/mindat\/key$/, () => keyState, 'GET'),
    route(/^\/api\/mindat\/key$/, (m, body) => {
      keySent.push(JSON.parse(body).key);
      if (JSON.parse(body).key.trim() === BADKEY) return { ok: false, error: 'Mindat did not accept this key (HTTP 401): it was not saved.' };
      keyState = Object.assign({}, keyState, { source: 'file', hint: '…cdef' });
      return Object.assign({ note: 'Mindat accepted the key: saved.', checked: true }, keyState);
    }, 'POST'),
    route(/^\/api\/mindat\/key$/, () => { keyState = Object.assign({}, keyState, { source: null, hint: '' }); return Object.assign({ note: 'The key was removed.' }, keyState); }, 'DELETE'),
    route(/^\/api\/mindat\/refresh$/, () => { keyRefreshes += 1; keyState = Object.assign({}, keyState, { refresh: { state: 'running', text: 'asking Mindat for the IMA species …' } }); return keyState; }, 'POST'),
  ];
  const keyPanel = () => ({ open: !$('#settings').classList.contains('hidden'), state: $('#mk-state').textContent, msg: $('#mk-msg').textContent, warn: $('#mk-msg').classList.contains('warn'),
    field: $('#mk-input').value, edit: !$('#mk-edit').classList.contains('hidden'), remove: !$('#mk-remove').classList.contains('hidden'),
    refresh: !$('#mk-refresh').classList.contains('hidden'), refreshing: $('#mk-refresh').disabled, label: $('#mk-refresh').textContent });
  E('UPD_SPEED = 0.02'); $('#settings').classList.add('hidden');
  E("renderMindatChip({ state: 'stale', text: 'mindat cache: 40 days old', action: { kind: 'upgrade', text: 'https://example.test/releases' } })");
  const chipTip = $('#mindat-chip').title;
  $('#mindat-chip').click(); await sleep(60);
  const k0 = keyPanel();
  $('#mk-input').value = '  ' + BADKEY + ' '; $('#mk-save').click(); await sleep(60);
  const kBad = keyPanel();
  $('#mk-input').value = GOOD; $('#mk-save').click(); await sleep(60);
  const kSaved = keyPanel(), kShown = w.document.body.textContent + ' ' + w.document.body.innerHTML;
  $('#mk-refresh').click(); await sleep(30);
  const kRunning = keyPanel();
  $('#mk-refresh').click(); await sleep(10);                                 // a second click while it runs: the button is off
  keyState = Object.assign({}, keyState, { refresh: { state: 'done', text: 'refreshed: 6123 minerals, 480 groups' }, cache: Object.assign({}, keyState.cache, { state: 'ok', text: 'mindat cache: fresh' }) });
  await sleep(160);
  const kDone = keyPanel(), chipAfter = $('#mindat-chip').textContent;
  $('#mk-remove').click(); await sleep(60);
  const kGone = keyPanel();
  offs14.forEach(f => f()); $('#settings').classList.add('hidden'); E('UPD_SPEED = 1');
  check('mindat_key_is_set_in_the_window',
        /Mindat key/.test(chipTip) && k0.open && /^none/.test(k0.state) && k0.edit && !k0.remove && !k0.refresh
        && kBad.warn && /did not accept/.test(kBad.msg) && kBad.field.trim() === BADKEY && /^none/.test(kBad.state)
        && keySent.length === 2 && keySent[1] === GOOD
        && /saved on this machine …cdef/.test(kSaved.state) && kSaved.field === '' && !kSaved.warn && /accepted/.test(kSaved.msg) && kSaved.remove && kSaved.refresh
        && !kShown.includes(GOOD) && !kShown.includes(GOOD.slice(0, 12))
        && kRunning.refreshing && kRunning.label === 'Refreshing…' && keyRefreshes === 1
        && !kDone.refreshing && /refreshed: 6123 minerals/.test(kDone.msg) && chipAfter === 'mindat ✓'
        && /^none/.test(kGone.state) && !kGone.remove && !kGone.refresh && /removed/.test(kGone.msg),
        { chipTip, k0, kBad, keySent: keySent.map(k => k.slice(0, 4) + '…'), kSaved, kRunning, keyRefreshes, kDone, chipAfter, kGone });
} catch (ex) {
  out._error = { ok: false, detail: String(ex && ex.stack || ex) };
}
process.stdout.write(JSON.stringify(out));
w.close();
process.exit(0);
