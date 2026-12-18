// The download page (docs/index.html) in jsdom: which file each visitor is offered. Prints one JSON object.
import { JSDOM } from 'jsdom';
import fs from 'node:fs';

const html = fs.readFileSync(process.argv[2], 'utf-8');
const V = '9.0.0', BASE = `https://github.com/toldxls/xl-eyes/releases/download/v${V}/`;
const NAMES = ['-windows-x64-setup.exe', '-windows-x64.zip', '-macos-arm64.dmg', '-macos-x86_64.dmg'].map(e => `xl-eyes-${V}${e}`);
function release(names = NAMES, base = BASE) {
  const files = ['SHA256SUMS.txt', `pxrd_review-${V}-py3-none-any.whl`, ...names];
  return { tag_name: 'v' + V, html_url: 'https://github.com/toldxls/xl-eyes/releases/tag/v' + V, published_at: '2027-01-02T10:00:00Z',
           assets: files.map(n => ({ name: n, size: 91e6, browser_download_url: base + n })) };
}
async function visit(nav, rel) {
  let asked = 0;
  const dom = new JSDOM(html, { runScripts: 'dangerously', url: 'https://toldxls.github.io/xl-eyes/',
    beforeParse(w) { w.NO_AUTOSTART = true; w.fetch = () => { asked++; return Promise.reject(new Error('no network in a test')); }; } });
  const w = dom.window, d = w.document;
  const before = d.getElementById('primary').innerHTML;
  const ok = await w.show(rel || release(), nav);
  const out = {
    ok, asked, unchanged: d.getElementById('primary').innerHTML === before,
    title: d.getElementById('for').textContent,
    buttons: [...d.querySelectorAll('#primary a')].map(a => ({ href: a.href, text: a.textContent, second: a.classList.contains('second') })),
    hint: d.getElementById('hint').textContent,
    whichMac: !d.getElementById('which-mac').classList.contains('hidden'),
    version: d.getElementById('version').textContent,
    all: [...d.querySelectorAll('#all tr')].map(tr => [tr.children[0].textContent, tr.querySelector('a').href]),
    allTitle: d.getElementById('all-title').textContent,
  };
  w.close();
  return out;
}
const chip = a => ({ platform: 'macOS', getHighEntropyValues: async () => ({ architecture: a }) });
const out = {
  windows: await visit({ platform: 'Win32', userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)' }),
  mac_arm: await visit({ platform: 'MacIntel', userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/130', userAgentData: chip('arm') }),
  mac_intel: await visit({ platform: 'MacIntel', userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/130', userAgentData: chip('x86') }),
  mac_unknown: await visit({ platform: 'MacIntel', userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18 Safari/605' }),
  linux: await visit({ platform: 'Linux x86_64', userAgent: 'Mozilla/5.0 (X11; Linux x86_64)' }),
  phone: await visit({ platform: 'iPhone', userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)' }),
  short: await visit({ platform: 'Win32', userAgent: 'Windows' }, release(NAMES.slice(1))),
  elsewhere: await visit({ platform: 'Win32', userAgent: 'Windows' }, release(NAMES, 'https://example.test/dl/')),
};
// and the page as a visitor's browser runs it: GitHub not reached → the plain links stay
{
  const dom = new JSDOM(html, { runScripts: 'dangerously', url: 'https://toldxls.github.io/xl-eyes/',
    beforeParse(w) { w.fetch = url => { out.asks = url; return Promise.reject(new Error('offline')); }; } });
  await new Promise(r => setTimeout(r, 30));
  out.offline = [...dom.window.document.querySelectorAll('#primary a')].map(a => a.href);
  dom.window.close();
}
console.log(JSON.stringify(out));
