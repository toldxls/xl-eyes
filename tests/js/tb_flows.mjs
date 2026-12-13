// Drives the GUI's Tables ▸ EPMA flows in jsdom against a live test server (tests/test_gui_js.py starts it).
//   node tests/js/tb_flows.mjs http://127.0.0.1:PORT
// Prints one JSON object: {flow: {ok, detail}}. Every flow is a state bug a review found in the page scripts, which no
// Python test reaches: a block / range / sheet picked for one file carried to the next, the sheet panel left on the last
// file, a typed sheet keeping a block number of the whole-file list, a folder switch keeping the hidden picks.
import { JSDOM } from 'jsdom';

const base = process.argv[2], folder2 = process.argv[3];
const LOG = [], CANNED = {};                                               // every request the page makes; a reply to give for Fill ▸, per paper
const sleep = ms => new Promise(r => setTimeout(r, ms));
const dom = await JSDOM.fromURL(base + '/', {
  runScripts: 'dangerously', resources: 'usable', pretendToBeVisual: true,
  beforeParse(w) {
    w.matchMedia = w.matchMedia || (() => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} }));
    w.ResizeObserver = w.ResizeObserver || class { observe() {} unobserve() {} disconnect() {} };
    w.navigator.sendBeacon = () => true;
    w.fetch = (u, o) => {                                                  // node's fetch, relative URLs against the server
      LOG.push(((o && o.method) || 'GET') + ' ' + u);
      const m = /^\/api\/tb\/extract\?pdf=([^&]+)/.exec(String(u)), canned = m && CANNED[decodeURIComponent(m[1])];
      if (canned) return Promise.resolve(new Response(JSON.stringify(canned), { headers: { 'Content-Type': 'application/json' } }));
      return fetch(new URL(u, base).href, o);
    };
    w.scrollTo = () => {}; w.HTMLElement.prototype.scrollIntoView = function () {};
  },
});
const w = dom.window;
await new Promise(r => (w.document.readyState === 'complete' ? r() : w.addEventListener('load', r)));
await sleep(300);
const E = s => w.eval(s);
const opt = k => E(`tbOpt('epma', '${k}')`);
const out = {};
const check = (name, ok, detail) => { out[name] = { ok: !!ok, detail }; };

try {
  E("setMode('tables', { quiet: true })"); await E('tbLoad()'); await sleep(200);
  E("tbSetTab('epma')");

  // 1. another probe file from the sidebar starts from its own default: block, range and sheet cleared
  E("tbPickData('probe.csv', 'probe')");
  E("tbSetOpt('epma', 'block', '2'); tbSetOpt('epma', 'region', 'A1:C3'); tbSetOpt('epma', 'sheet', 'probe.csv')");
  E("tbPickData('probe2.csv', 'probe')");
  check('sidebar_file_change_clears_picks', opt('file') === 'probe2.csv' && opt('block') === '' && opt('region') === '' && opt('sheet') === '',
        { file: opt('file'), block: opt('block'), region: opt('region'), sheet: opt('sheet') });

  // 2. picking the SAME file again keeps the picks (only a change of file resets them)
  E("tbSetOpt('epma', 'block', '1')"); E("tbPickData('probe2.csv', 'probe')");
  check('same_file_keeps_picks', opt('block') === '1', { block: opt('block') });

  // 3. a typed sheet drops a block number of the whole-file list (and a range of another sheet)
  E("tbSetOpt('epma', 'block', '1'); tbSetOpt('epma', 'region', 'A1:C3')");
  E(`(() => { const i = tbPane('epma').querySelector('[data-opt="sheet"]'); i.value = 'probe2.csv'; i.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  check('typed_sheet_clears_block_and_range', opt('block') === '' && opt('region') === '', { block: opt('block'), region: opt('region') });

  // 4. the sheet panel follows a change of file: opened on probe.csv, it is refetched for probe2.csv
  E("tbEpmaFileSet('probe.csv')"); await E('tbSheetOpen()'); await sleep(150);
  const before = E('TBSH.data && TBSH.data.sheet');
  E("tbPickData('probe2.csv', 'probe')"); await sleep(400);
  const after = E('TBSH.data && TBSH.data.sheet');
  check('sheet_panel_follows_the_file', before === 'probe.csv' && after === 'probe2.csv', { before, after });

  // 5. a late sheet reply never draws over a newer one: two opens in a row, the second file's wins
  E("tbEpmaFileSet('probe.csv')"); const p1 = E('tbSheetOpen()'); E("tbEpmaFileSet('probe2.csv')"); const p2 = E('tbSheetOpen()');
  await Promise.all([p1, p2]); await sleep(100);
  check('late_sheet_reply_ignored', E('TBSH.data && TBSH.data.sheet') === 'probe2.csv', { sheet: E('TBSH.data && TBSH.data.sheet') });

  // 6. another folder: the hidden picks of the last one do not carry over
  E("tbSetOpt('epma', 'block', '3'); tbSetOpt('epma', 'region', 'B2:C4')");
  E("TBS.folder = '/somewhere/else'"); await E('tbLoad()'); await sleep(100);
  check('folder_switch_clears_hidden_picks', opt('block') === '' && opt('region') === '', { block: opt('block'), region: opt('region') });

  // 7. options are saved per tab: two tabs set in one go are both saved (one shared timer had saved only the last)
  E("TBS.saveTimers = {}; tbSaveOpts('epma'); tbSaveOpts('gd')");
  check('per_tab_save_timers', E("Object.keys(TBS.saveTimers).sort().join(',')") === 'epma,gd', { timers: E("Object.keys(TBS.saveTimers).join(',')") });

  // 8. the Bond valence tab: a cation's column opens its options; an R0 typed there reaches the table's note and is kept
  //    per .cif; an anion's row sets its composition; 'clear all' drops them
  E("TBS.key = 'rutile'; tbSetTab('bvs')"); await E('tbRender()'); await sleep(100);
  const th = () => [...w.document.querySelectorAll('#tb-body .pubtable[data-kind="bvs"] thead th')].find(x => x.textContent.trim() === 'Ti1');
  const hooked = !!(th() && th().classList.contains('tb-site-click'));
  th() && th().click(); await sleep(50);
  const r0 = w.document.querySelector('.tb-site-panel input[data-an="O"][data-f="r0"]');
  if (r0) r0.value = '1.800';
  const applyBtn = () => [...w.document.querySelectorAll('.tb-site-panel button')].find(b => b.textContent === 'Apply');
  applyBtn() && applyBtn().click(); await sleep(600);
  const note = (w.document.querySelector('#tb-body .pubtable[data-kind="bvs"] .pubnote') || {}).textContent || '';
  check('bv_column_click_sets_site_params', hooked && E("tbSitesFor('rutile')") === 'Ti1 O=1.800/0.37' && note.includes('Ti1–O: R0 = 1.800 Å'),
        { hooked, spec: E("tbSitesFor('rutile')"), note });
  const td = [...w.document.querySelectorAll('#tb-body .pubtable[data-kind="bvs"] tbody td:first-child')].find(x => x.textContent.trim() === 'O1');
  td && td.click(); await sleep(50);
  const comp = w.document.querySelector('.tb-site-panel input[data-k="comp"]');
  if (comp) comp.value = 'O0.9F0.1';
  applyBtn() && applyBtn().click(); await sleep(600);
  const note2 = (w.document.querySelector('#tb-body .pubtable[data-kind="bvs"] .pubnote') || {}).textContent || '';
  check('bv_row_click_sets_composition', E("tbSitesFor('rutile')") === 'Ti1 O=1.800/0.37; O1 comp=O0.9F0.1' && note2.includes('O1 taken as O0.90F0.10'),
        { spec: E("tbSitesFor('rutile')"), note: note2 });
  const clr = [...w.document.querySelectorAll('.tb-site-bar button')].find(b => b.textContent === 'clear all');
  clr && clr.click(); await sleep(600);
  check('bv_site_options_clear', E("tbSitesFor('rutile')") === '' && E("tbOpt('bvs', 'sites')") === '', { spec: E("tbSitesFor('rutile')"), raw: E("tbOpt('bvs', 'sites')") });

  const D = w.document, pane = t => D.querySelector('.tb-pane[data-pane="' + t + '"]');
  const until = async (cond, ms = 15000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (cond()) return true; await sleep(50); } return false; };
  const type = (tab, name, v) => { const i = pane(tab).querySelector('[data-opt="' + name + '"]'); i.value = v; i.dispatchEvent(new w.Event('change', { bubbles: true })); };
  const collect = t => E(`JSON.stringify(tbCollect('${t}'))`);
  const mark = (tab, name) => { const l = pane(tab).querySelector('[data-opt="' + name + '"]').closest('.opt'); return (l.getAttribute('data-verified') || '') + '|' + (l.getAttribute('title') || ''); };

  // 9. the bond-valence workbook is written from the Bond valence tab (its button stood in the Gladstone–Dale pane, which
  //    wrote the Gladstone–Dale workbook again), and 'open' finds it
  E("TBS.key = 'rutile'; tbSetTab('bvs')"); await sleep(300);
  const buttons = t => [...pane(t).querySelectorAll('[data-export]')].map(b => b.dataset.export).sort().join(',');
  const n9 = LOG.length; pane('bvs').querySelector('[data-export="xlsx"]')?.click();
  await until(() => E("TBS.last.bvs") === 'rutile_bv.xlsx');
  const posted = LOG.slice(n9).filter(x => x.startsWith('POST') && /export/.test(x));
  E('TBS.last = {}');
  check('bv_workbook_from_its_own_tab', buttons('bvs') === 'word,xlsx' && buttons('gd') === 'word,xlsx' && posted.length === 1 && posted[0].startsWith('POST /api/tb/bvs/rutile/export?')
        && E("tbOutputName('bvs')") === 'rutile_bv.xlsx', { bvs: buttons('bvs'), gd: buttons('gd'), posted, open: E("tbOutputName('bvs')") });

  // 10. a symmetry code that is no n_klm is written as the .cif gives it — as text, in the cheat sheet too
  E("tbSetTab('coords'); tbPickCif('oddcode')"); await until(() => !!D.querySelector('#tb-body .tb-symcodes'));
  const sheet = (D.querySelector('#tb-body .tb-symcodes') || {}).textContent || '';
  check('symmetry_code_label_is_text', !D.querySelector('#tb-body #injected') && sheet.includes('<i id=injected>3</i>'), { injected: !!D.querySelector('#tb-body #injected'), sheet: sheet.slice(-160) });

  // 11. a restored Gladstone–Dale mode lights its button and shows its field: 'wt' restored into the hidden input alone
  //     left the formula field on screen while the wt% values were the ones sent
  const gdShown = () => D.querySelector('#tb-gd-mode button.on').dataset.gdmode + ' formula ' + (D.querySelector('#tb-gd-formula').classList.contains('hidden') ? 'hidden' : 'shown')
    + ' wt ' + (D.querySelector('#tb-gd-wt').classList.contains('hidden') ? 'hidden' : 'shown');
  E("tbApplyOpts({ gd: { mode: 'wt', wt: 'CaO=56.03,CO2=43.97' } })"); const asWt = gdShown();
  E("tbApplyOpts({ gd: { mode: 'formula' } })"); const asFormula = gdShown();
  check('gd_mode_restored_with_its_field', asWt === 'wt formula hidden wt shown' && asFormula === 'formula formula shown wt hidden', { asWt, asFormula });
  E("tbSetOpt('gd', 'wt', '')");

  // 12. '← EPMA' hands over the means of the file the EPMA tab has now: none after another file is picked, none after a
  //     reduction that failed
  const body = () => D.querySelector('#tb-body').textContent;
  E("tbSetTab('epma'); tbPickData('probe.csv', 'probe')"); type('epma', 'basis', 'O=8');
  await until(() => E("!!TBS.epmaWt && TBS.epmaWt.file") === 'probe.csv');
  const reduced = E("JSON.stringify(TBS.epmaWt)");
  E("tbPickData('probe2.csv', 'probe')"); const onPick = E('TBS.epmaWt');
  await until(() => E("!!TBS.epmaWt && TBS.epmaWt.file") === 'probe2.csv');
  E("tbPickData('notes.csv', 'probe')"); await until(() => body().includes('⚠'));
  const failed = { body: body().slice(0, 80), means: E('TBS.epmaWt') };
  E("tbSetTab('gd')"); D.querySelector('#tb-gd-from-epma').click(); await sleep(100);
  const refused = { wt: E("tbOpt('gd', 'wt')"), mode: E("tbOpt('gd', 'mode')") };
  E("tbSetTab('epma'); tbPickData('probe.csv', 'probe')"); await until(() => E("!!TBS.epmaWt && TBS.epmaWt.file") === 'probe.csv');
  E("tbSetTab('gd')"); D.querySelector('#tb-gd-from-epma').click(); await sleep(100);
  const handed = { wt: E("tbOpt('gd', 'wt')"), mode: E("tbOpt('gd', 'mode')"), said: D.querySelector('#rerun-status').textContent };
  check('epma_means_follow_the_file', /probe\.csv/.test(reduced) && onPick === null && failed.body.includes('⚠') && failed.means === null && refused.wt === '' && refused.mode === 'formula'
        && /^CaO=/.test(handed.wt) && handed.mode === 'wt' && handed.said.includes('probe.csv'), { reduced, onPick, failed, refused, handed });
  D.querySelector('#tb-gd-mode button[data-gdmode="formula"]').click(); E("tbSetOpt('gd', 'wt', '')");

  // 13. Fill ▸ (the extractor's reply given here: what the PAGE does with it is under test). A value typed over loses the
  //     mark of the reading it replaced; the other marks stay
  CANNED.testite = { ok: true, readers: 'read', notes: [], checks: 'composition: agrees', bvcheck: 'bond valence: the table agrees',
    fill: { epma: { basis: 'O=21', add: 'H2O=difference', charge: 'Fe', standards: 'CaO=anorthite', name: 'testite', method: 'basis: 21 O' },
            gd: { n: '1.7000', density: '3.100', name: 'testite', cif: 'rutile' }, bvs: { params: 'bo', u6set: '1' }, pxrd: { name: 'testite' }, _cif: 'rutile' },
    status: { epma: { basis: 'agrees', name: 'agrees' }, gd: { n: 'agrees', density: 'unverified', name: 'agrees' }, bvs: { params: 'agrees' }, pxrd: { name: 'agrees' } } };
  CANNED.otherite = { ok: true, readers: 'read', notes: [], fill: { epma: { name: 'otherite', method: '' }, gd: { name: 'otherite' }, bvs: {}, pxrd: { name: 'otherite' } },
    status: { epma: { name: 'agrees' }, gd: { name: 'agrees' }, pxrd: { name: 'agrees' } } };
  const fillFrom = async key => { D.querySelector('#tb-paper').value = key; await E('tbFillFromPaper()'); await sleep(100); };
  await fillFrom('testite');
  const filled = { n: E("tbOpt('gd', 'n')"), mark: mark('gd', 'n') };
  type('gd', 'n', '1.9'); await sleep(50);
  check('typed_value_loses_its_mark', filled.n === '1.7000' && filled.mark.startsWith('agrees|an oracle agrees') && mark('gd', 'n') === '|' && mark('gd', 'density').startsWith('unverified|'),
        { filled, typed: mark('gd', 'n'), density: mark('gd', 'density') });

  // 14. another paper filled: what it does not state is empty — not the paper's before it. The same paper filled again
  //     keeps what was typed since
  await fillFrom('otherite');
  const second = { epma: collect('epma'), gd: collect('gd'), bvs: collect('bvs'), pxrd: collect('pxrd'), lit: D.querySelector('#tb-params button.on').dataset.params };
  type('epma', 'basis', 'O=8'); await fillFrom('otherite');
  check('second_paper_starts_empty', second.epma === '{"name":"otherite"}' && second.gd === '{"mode":"formula","name":"otherite"}' && second.bvs === '{"params":"gh","hb":"oo"}'
        && second.pxrd === '{"name":"otherite"}' && second.lit === 'gh' && E("tbOpt('epma', 'basis')") === 'O=8', { second, refilled_basis: E("tbOpt('epma', 'basis')") });

  // 15. another folder (LAST: the server moves to it): every input back at the page's default, no mark, no check of the
  //     last folder's paper — and nothing of the last folder written into this one's saved options
  await fillFrom('testite'); await sleep(600);
  const had = { marks: D.querySelectorAll('.tb-opts .opt[data-verified]').length, checks: E('!!TBS.mscheck && !!TBS.papercheck') };
  await E(`msOpenFolder(${JSON.stringify(folder2)})`); await sleep(500);
  const clean = { folder: E('TBS.folder'), epma: collect('epma'), gd: collect('gd'), bvs: collect('bvs'), pxrd: collect('pxrd'), marks: D.querySelectorAll('.tb-opts .opt[data-verified]').length,
    checks: E('!!TBS.mscheck || !!TBS.papercheck'), lit: D.querySelector('#tb-params button.on').dataset.params };
  E("tbSetTab('epma'); tbPickData('probe.csv', 'probe')"); await sleep(900);                  // an option set here: this folder's options are saved
  const saved = JSON.stringify((await fetch(base + '/api/tb/state').then(x => x.json())).opts);
  check('another_folder_starts_clean', had.marks > 0 && had.checks && clean.folder.endsWith(folder2.split('/').pop()) && clean.epma === '{}' && clean.gd === '{"mode":"formula"}'
        && clean.bvs === '{"params":"gh","hb":"oo"}' && clean.pxrd === '{}' && clean.marks === 0 && !clean.checks && clean.lit === 'gh'
        && saved.includes('probe.csv') && !/testite|O=21|anorthite|1\.7000/.test(saved), { had, clean, saved });
} catch (ex) {
  out._error = { ok: false, detail: String(ex && ex.stack || ex) };
}
process.stdout.write(JSON.stringify(out));
w.close();
process.exit(0);
