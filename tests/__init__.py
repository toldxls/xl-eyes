"""The unit suite.

Nothing in it may reach THIS machine's RRUFF store, or rruff.net. The store is a download of hundreds of megabytes that
is fetched once and then left alone; the window's fetch route rebuilds it. The every-route test called that route with
nothing redirected (from the day the route was added): each run of the suite started a rebuild of the machine's own
store — and, on a machine without the kept zips, a download — that only the end of the run cut short.

So, before any test module is imported: the store is a folder of this run's own, and the RRUFF downloader refuses every
address that is not a file. A test that needs a store points PXRD_RRUFF_STORE at its own and serves it from file:// urls
(tests.test_rruff). tests.test_gui_routes holds both to it.
"""
import atexit, os, shutil, tempfile

RRUFF_STORE = tempfile.mkdtemp(prefix='pxrd_tests_rruff_store_')
os.environ['PXRD_RRUFF_STORE'] = RRUFF_STORE
atexit.register(shutil.rmtree, RRUFF_STORE, True)


def _files_only():
    from pxrd_review import rruff
    real = rruff._urlopen

    def urlopen(req, timeout=60):
        url = getattr(req, 'full_url', None) or str(req)
        if not url.lower().startswith('file:'):
            raise OSError('the unit suite downloads nothing: %s' % url)
        return real(req, timeout=timeout)
    rruff._urlopen = urlopen


_files_only()
