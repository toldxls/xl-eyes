"""The download page (docs/index.html, served as the project's site): one button for the visitor's system.

It names the builds as a release carries them — `packaging/release.py` is the authority — and is run in jsdom
(skipped without node, as tests.test_gui_js) for each kind of visitor."""
import importlib.util, json, os, re, shutil, subprocess, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, 'docs', 'index.html')
JS = os.path.join(ROOT, 'tests', 'js')
_spec = importlib.util.spec_from_file_location('release_for_page', os.path.join(ROOT, 'packaging', 'release.py'))
R = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(R)
D = 'https://github.com/toldxls/xl-eyes/releases/download/v9.0.0/xl-eyes-9.0.0'


class ThePage(unittest.TestCase):
    def setUp(self):
        with open(PAGE, encoding='utf-8') as f:
            self.html = f.read()

    def test_it_names_the_files_a_release_carries(self):
        ends = re.findall(r"\{ end: '([^']+)',[^}]*row: '([^']+)'", self.html)
        self.assertEqual(sorted(e for e, _ in ends), sorted(R.BUILDS))               # the four builds, by the names release.py insists on
        for end, row in ends:
            self.assertEqual(row, R.label_for('xl-eyes-9.0.0' + end))                # and called what the release page calls them
        self.assertIn("const REPO = '%s';" % R.REPO, self.html)

    def test_it_loads_nothing_but_the_question_to_github(self):
        # no script, style, font or picture from anywhere else: the page is two files of this repository
        self.assertEqual(re.findall(r'<script[^>]+src=|<link[^>]+href="(?!icon\.png")|@import|url\(', self.html), [])
        self.assertEqual(re.findall(r'<img[^>]+src="([^"]+)"', self.html), ['icon.png'])
        self.assertEqual(set(re.findall(r"fetch\('([^']+)'", self.html)), {'https://api.github.com/repos/'})
        self.assertTrue(os.path.isfile(os.path.join(ROOT, 'docs', '.nojekyll')))
        with open(os.path.join(ROOT, 'docs', 'icon.png'), 'rb') as a, open(os.path.join(ROOT, 'packaging', 'icons', 'xl-eyes.png'), 'rb') as b:
            self.assertEqual(a.read(), b.read())                                     # the page shows the app's icon, not an earlier one
        for href in re.findall(r'href="(https?://[^"]+)"', self.html):               # every fixed link is the project's own
            self.assertTrue(href.startswith('https://github.com/%s' % R.REPO), href)


@unittest.skipUnless(shutil.which('node') and os.path.isdir(os.path.join(JS, 'node_modules', 'jsdom')), 'node / jsdom not installed (cd tests/js && npm install)')
class EachVisitor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run([shutil.which('node'), os.path.join(JS, 'download_page.mjs'), PAGE], capture_output=True, text=True, timeout=120, cwd=JS)
        if p.returncode:
            raise AssertionError(p.stderr[-3000:])
        cls.got = json.loads(p.stdout.strip().splitlines()[-1])

    def test_windows_is_offered_the_installer_then_the_zip(self):
        w = self.got['windows']
        self.assertTrue(w['ok']); self.assertEqual(w['title'], 'Download for Windows')
        self.assertEqual([(b['href'], b['second']) for b in w['buttons']], [(D + '-windows-x64-setup.exe', False), (D + '-windows-x64.zip', True)])
        self.assertIn('91 MB', w['buttons'][0]['text']); self.assertIn('installer', w['hint']); self.assertFalse(w['whichMac'])
        self.assertIn('version 9.0.0', w['version']); self.assertIn('what changed', w['version'])

    def test_a_mac_whose_chip_is_known_is_offered_its_own_first(self):
        arm, intel = self.got['mac_arm'], self.got['mac_intel']
        self.assertEqual([(b['href'], b['second']) for b in arm['buttons']], [(D + '-macos-arm64.dmg', False), (D + '-macos-x86_64.dmg', True)])
        self.assertEqual([(b['href'], b['second']) for b in intel['buttons']], [(D + '-macos-x86_64.dmg', False), (D + '-macos-arm64.dmg', True)])
        self.assertFalse(arm['whichMac']); self.assertEqual(arm['title'], 'Download for Mac')

    def test_a_mac_that_does_not_say_is_shown_both_and_how_to_tell(self):
        m = self.got['mac_unknown']                                                  # Safari and Firefox: an Apple-silicon Mac calls itself Intel
        self.assertEqual([(b['href'], b['second']) for b in m['buttons']], [(D + '-macos-arm64.dmg', False), (D + '-macos-x86_64.dmg', False)])
        self.assertTrue(m['whichMac']); self.assertIn('Apple silicon', m['buttons'][0]['text']); self.assertIn('Intel', m['buttons'][1]['text'])

    def test_linux_and_a_phone_are_told_and_not_handed_a_file(self):
        for who, word in (('linux', 'pip'), ('phone', 'Windows or Mac')):
            g = self.got[who]
            self.assertEqual(g['buttons'], [], who); self.assertIn(word, g['hint'])
            self.assertEqual(len(g['all']), 4)                                       # the list is there for whoever is fetching for another computer

    def test_every_visitor_gets_the_four_by_name(self):
        for who in ('windows', 'mac_arm', 'mac_unknown', 'linux'):
            g = self.got[who]
            self.assertEqual([h for _, h in g['all']], [D + e for e in ('-windows-x64-setup.exe', '-windows-x64.zip', '-macos-arm64.dmg', '-macos-x86_64.dmg')])
            self.assertEqual(g['all'][0][0], 'Windows — installer (recommended)'); self.assertEqual(g['allTitle'], 'All downloads — version 9.0.0')
            self.assertEqual(g['asked'], 0)

    def test_a_release_it_cannot_vouch_for_leaves_the_plain_links(self):
        for who in ('short', 'elsewhere'):                                           # a build missing; download addresses that are not the project's
            g = self.got[who]
            self.assertFalse(g['ok'], who); self.assertTrue(g['unchanged'])
            self.assertEqual([b['href'] for b in g['buttons']], ['https://github.com/toldxls/xl-eyes/releases/latest'])
        self.assertEqual(self.got['asks'], 'https://api.github.com/repos/toldxls/xl-eyes/releases/latest')
        self.assertEqual(self.got['offline'], ['https://github.com/toldxls/xl-eyes/releases/latest'])   # GitHub not reached


if __name__ == '__main__':
    unittest.main()
