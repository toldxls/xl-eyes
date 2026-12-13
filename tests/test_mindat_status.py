"""pxrd_review.mindat — the console banner and the status line judge the snapshot by one bar.

    python3 -m unittest tests.test_mindat_status -v

No cache file and no network: the age, the source and the contents are stand-ins."""
import io, unittest

from pxrd_review import mindat as M


class Staleness(unittest.TestCase):
    def _fake(self, age, seed):
        saved = {n: getattr(M, n) for n in ('cache_age_days', '_struct_age_days', 'available', 'struct_available', '_db',
                                             '_using_seed', 'api_key')}
        self.addCleanup(lambda: [setattr(M, n, f) for n, f in saved.items()])
        M.cache_age_days = lambda: age
        M._struct_age_days = lambda: age
        M.available = lambda: True
        M.struct_available = lambda: True
        M._db = lambda: {'minerals': {'testite': {'name': 'Testite'}}, 'fetched': '2026-01-01'}
        M._using_seed = lambda: seed
        M.api_key = lambda: None

    def _banner(self):
        buf = io.StringIO()
        return M.print_cache_banner(file=buf), buf.getvalue()

    def test_bundled_snapshot_is_judged_at_the_long_bar(self):
        self.assertGreater(M.SEED_STALE_DAYS, M.STALE_DAYS)
        self._fake(age=30, seed=True)                       # a month after a release: older than the refresh bar, far inside the snapshot's
        self.assertEqual(M.stale_after_days(), M.SEED_STALE_DAYS)
        self.assertEqual(M.cache_status()[0], 'ok')
        state, line = self._banner()
        self.assertEqual(state, 'ok')
        self.assertNotIn('STALE', line); self.assertNotIn('!!', line); self.assertIn('bundled with this release', line)

    def test_bundled_snapshot_past_its_bar_is_stale_in_both(self):
        self._fake(age=M.SEED_STALE_DAYS + 1, seed=True)
        self.assertEqual(M.cache_status()[0], 'stale')
        state, line = self._banner()
        self.assertEqual(state, 'stale'); self.assertIn('STALE', line)

    def test_a_local_pull_keeps_the_refresh_bar(self):
        self._fake(age=30, seed=False)
        self.assertEqual(M.stale_after_days(), M.STALE_DAYS)
        self.assertEqual(M.cache_status()[0], 'stale')
        self.assertEqual(self._banner()[0], 'stale')
        self._fake(age=3, seed=False)
        self.assertEqual(self._banner()[0], 'ok')

    def test_an_explicit_bar_is_still_honoured(self):
        self._fake(age=30, seed=True)
        buf = io.StringIO()
        self.assertEqual(M.print_cache_banner(14, file=buf), 'stale')


if __name__ == '__main__':
    unittest.main()
