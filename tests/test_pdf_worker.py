"""The .pdf pane's rectangles on rotated pages (issue #14): a word box and a search hit must sit on the word's ink in
the page as it is rendered, at /Rotate 0, 90, 180 and 270.

    python3 -m unittest tests.test_pdf_worker -v
"""
import os, shutil, tempfile, threading, time, unittest

import pymupdf

from pxrd_review.gui import _pdf_worker as W


def _ink(pix, rect):
    """Share of dark pixels inside rect (page points, the pixmap at 1x)."""
    x0, y0 = max(0, int(rect[0])), max(0, int(rect[1]))
    x1, y1 = min(pix.width, int(rect[2]) + 1), min(pix.height, int(rect[3]) + 1)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    dark = sum(pix.pixel(x, y)[0] < 128 for y in range(y0, y1) for x in range(x0, x1))
    return dark / ((x1 - x0) * (y1 - y0))


class RotatedPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.pdf = os.path.join(cls.tmp, 'rot.pdf')
        doc = pymupdf.open()
        for rot in (0, 90, 180, 270):
            pg = doc.new_page(width=595, height=842)
            pg.insert_text((80, 120), 'WOLFRAMITE', fontsize=28)      # one word, far from the centre: a wrong frame misses it
            pg.set_rotation(rot)
        doc.save(cls.pdf)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_word_boxes_and_search_hits_sit_on_the_ink(self):
        hits = W.search(self.pdf, 'WOLFRAMITE')
        self.assertEqual([p['page'] for p in hits['pages']], [0, 1, 2, 3])
        with pymupdf.open(self.pdf) as doc:
            for n in range(4):
                pix = doc[n].get_pixmap(matrix=pymupdf.Matrix(1, 1), colorspace=pymupdf.csGRAY)
                w = W.words(self.pdf, n)
                self.assertEqual((round(w['w']), round(w['h'])), (pix.width, pix.height), n)
                (box,) = [x for x in w['words'] if x[4] == 'WOLFRAMITE']
                self.assertGreater(_ink(pix, box[:4]), 0.08, 'rotation %d: the word box misses its word' % doc[n].rotation)
                (hit,) = [h['rect'] for h in hits['hits'] if h['page'] == n]
                self.assertGreater(_ink(pix, hit), 0.08, 'rotation %d: the search hit misses its word' % doc[n].rotation)


class PoolTeardown(unittest.TestCase):
    """The worker processes behind the pool: a call that hangs is killed with its worker, closing kills the idle ones,
    and a call that was running beside one that crashed still returns its own answer."""

    def tearDown(self):
        W.shutdown()

    @staticmethod
    def _workers():
        return list((getattr(W._pool, '_processes', None) or {}).values())

    @staticmethod
    def _alive(procs, wait=5.0):
        """The pids still running once `wait` seconds have been given to the reaping: the executor's own thread joins the
        same children, and while it holds a child's exit status `is_alive()` in this thread still answers yes."""
        end = time.time() + wait
        while time.time() < end and any(p.is_alive() for p in procs):
            time.sleep(0.05)
        return [p.pid for p in procs if p.is_alive()]

    def test_a_call_that_hangs_takes_its_worker_with_it(self):
        self.assertEqual(W.run(pow, 2, 3, default='DEFAULT'), 8)
        procs = self._workers()
        self.assertTrue(procs)
        self.assertEqual(W.run(time.sleep, 600, default='TIMEOUT', timeout=1), 'TIMEOUT')
        procs += [p for p in self._workers() if p not in procs]
        self.assertEqual(self._alive(procs), [])
        self.assertEqual(W.run(pow, 2, 4, default='DEFAULT'), 16)         # and the next call runs in a fresh pool

    def test_closing_kills_the_idle_workers(self):
        ts = [threading.Thread(target=W.run, args=(time.sleep, 0.3)) for _ in range(2)]
        [t.start() for t in ts]; [t.join() for t in ts]
        procs = self._workers()
        self.assertTrue(procs)
        W.shutdown()
        self.assertEqual(self._alive(procs), [])

    def test_a_crash_in_one_worker_is_not_the_other_calls_failure(self):
        ts = [threading.Thread(target=W.run, args=(time.sleep, 0.3)) for _ in range(2)]                 # both workers up, as in a session under way
        [t.start() for t in ts]; [t.join() for t in ts]
        got = {}
        t = threading.Thread(target=lambda: got.update(a=W.run(time.sleep, 1.5, default='DEFAULT')))      # sleep returns None
        t.start(); time.sleep(0.6)
        self.assertEqual(W.run(os._exit, 1, default='CRASH'), 'CRASH')    # a worker dying under its call, as a native fault does
        t.join()
        self.assertIsNone(got['a'])                                      # the call beside it: its own result, not the default
        self.assertEqual(W.run(pow, 2, 5, default='DEFAULT'), 32)


if __name__ == '__main__':
    unittest.main()
