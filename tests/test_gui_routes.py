"""The route gauntlet: EVERY route of the GUI, in the states a reviewer can put it in — no folder open, a foreign host —
answers, and answers the right thing. A new route is covered the day it is added (the 0.11.0 review found two routes that
failed with no folder open and one guard that answered before the localhost gate, each by reading the code)."""
import json, os, unittest, urllib.request
from unittest import mock


class RouteGauntlet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pxrd_review.gui import review_gui as G
        cls.G = G; G._ALLOWED_HOSTS = set(); cls.c = G.app.test_client()

    def _urls(self):
        fill = {'key': 'I000001', 'fkey': 'x', 'tab': 'gd', 'name': 'x.pdf', 'page': '1', 'n': '1', 'filename': 'x', 'eid': 'I000001', 'path': 'x'}
        for rule in self.G.app.url_map.iter_rules():
            if rule.endpoint == 'static':
                continue
            url = rule.rule
            for a in rule.arguments:
                url = url.replace('<%s>' % a, fill.get(a, 'x')).replace('<int:%s>' % a, '1').replace('<path:%s>' % a, 'x')
            for m in sorted(rule.methods - {'HEAD', 'OPTIONS'}):
                yield m, url

    def test_no_route_fails_with_no_folder_open(self):
        from pxrd_review import rruff
        G = self.G
        keep = {k: G.STATE.get(k) for k in ('folder', 'out_dir', 'order', 'choose')}; keep_ms = {k: G.MS.get(k) for k in ('folder', 'out_dir')}
        G.STATE.update(folder=None, out_dir=None, order=[], choose={'reason': 'nothing to open', 'folder': None}); G.MS.update(folder=None, out_dir=None)
        bad = []
        try:
            with mock.patch.object(G.subprocess, 'Popen', side_effect=AssertionError('a route launched a process with no folder open')), \
                    mock.patch.object(G.subprocess, 'run', side_effect=OSError('no dialogs in a test')), \
                    mock.patch.object(G.UPD, 'start'), mock.patch.object(G.os, '_exit'), \
                    mock.patch.object(rruff, 'fetch_in_background', return_value=True) as fetch:
                for m, url in self._urls():
                    if 'pick-folder' in url or 'update' in url or 'quit' in url or 'shutdown' in url:
                        continue                                                 # an OS dialog, the updater, the exit: not folder state
                    try:
                        r = self.c.open(url, method=m, json={} if m != 'GET' else None)
                        if r.status_code >= 500:
                            bad.append('%s %s -> %d %s' % (m, url, r.status_code, r.data[:80]))
                    except Exception as e:
                        bad.append('%s %s raised %s: %s' % (m, url, type(e).__name__, str(e)[:80]))
        finally:
            G.STATE.update(keep); G.MS.update(keep_ms)
        self.assertEqual(bad, [], '\n'.join(bad))
        # the RRUFF fetch route was asked, as every route is — and what it starts (a download from rruff.net and a rebuild
        # of the machine's store) was not started: with nothing held, every run of the suite began one
        fetch.assert_called_once()

    def test_the_suite_leaves_this_machine_alone(self):
        # tests/__init__.py: the tool's state is a folder of this run's own, and nothing leaves the machine
        import socket, tests
        from pxrd_review import cli, paths as P, rruff as R
        home = os.path.realpath(tests.HOME)
        inside = lambda p: (os.path.realpath(p) + os.sep).startswith(home + os.sep)
        self.assertEqual(os.path.realpath(P.data_home()), home)
        self.assertNotEqual(home, os.path.realpath(P.repo_root()))                     # a checkout keeps its state at its root: not here
        for where in (P.cache_dir(), P.keyfile(), cli.MEM, R.store_dir()):
            self.assertTrue(inside(where), where)                                      # the caches, the Mindat key, the launcher's memory, the RRUFF store
        self.assertFalse(os.path.exists(P.keyfile()))                                  # no key of the machine's is in reach
        # … and no folder of the machine's is looked through: the OMNIC copy of the RRUFF library is searched for under
        # the Desktop, Documents, Downloads and home folders — here nothing is, and nothing is found
        from pxrd_review import omnic_lib as OL
        self.assertEqual(OL.SEARCH_ROOTS, ()); self.assertTrue(inside(OL._remember_file()))
        self.assertTrue(inside(os.path.expanduser('~')), os.path.expanduser('~'))      # '~' itself is the run's own: ~/RRUFF, ~/.pxrd_review are not the machine's
        with mock.patch.object(OL.os, 'listdir', side_effect=AssertionError('a folder of this machine was listed')), \
                mock.patch.object(OL.os, 'scandir', side_effect=AssertionError('a folder of this machine was listed')):
            OL._SEARCHED[0] = None
            self.assertIsNone(OL.find_library())
        # a connection to another machine, and a name looked up, are refused — and this machine still answers
        for refused in (lambda: socket.create_connection(('192.0.2.1', 9), timeout=2), lambda: socket.getaddrinfo('rruff.net', 443),
                        lambda: urllib.request.urlopen('https://api.github.com/', timeout=2)):
            with self.assertRaisesRegex(OSError, 'reaches no other machine'):
                refused()
        srv = socket.socket(); srv.bind(('127.0.0.1', 0)); srv.listen(1)
        try:
            socket.create_connection(srv.getsockname(), timeout=5).close()
        finally:
            srv.close()
        self.assertTrue(R.SOURCE.startswith('https://'))                               # the real RRUFF address is in place here …
        with self.assertRaisesRegex(ValueError, 'could not be downloaded'):
            R.fetch(sets=['excellent_unoriented'], log=None)                           # … and the whole fetch, with nothing redirected, gets nowhere
        self.assertFalse(any(n.endswith(('.f32', '.zip')) for _, _, names in os.walk(R.store_dir()) for n in names))   # nothing was built

    def test_a_foreign_host_gets_403_from_every_route(self):
        G = self.G; G._ALLOWED_HOSTS = {'127.0.0.1:8000'}; wrong = []
        try:
            for m, url in self._urls():
                r = self.c.open(url, method=m, json={} if m != 'GET' else None, headers={'Host': 'evil.example'})
                if r.status_code != 403:
                    wrong.append('%s %s -> %d' % (m, url, r.status_code))
        finally:
            G._ALLOWED_HOSTS = set()
        self.assertEqual(wrong, [], '\n'.join(wrong))


if __name__ == '__main__':
    unittest.main()
