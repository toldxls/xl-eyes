"""The unit suite.

It runs on a reviewer's or a developer's own machine, and it must leave that machine alone:

  state      the tool's state folder (the Mindat key and caches, the launcher's memory of folders, the RRUFF store,
             the window's caches) is a folder of this run's own. A checkout keeps its state at the repository root, so
             every test — and every tool a test starts — shared it with the real work done from that checkout.
  network    nothing leaves the machine: a connection to anything but this machine itself is refused. The tool's
             network calls (Mindat, GitHub, rruff.net) are answered by the tests' own stand-ins.
  folders    the tool looks through the Desktop, Documents, Downloads and home folders for a RRUFF library: not here.

Both are set here, before any test module (or the package) is imported; tests.test_gui_routes holds the suite to them.
What brought it about: the every-route test called the RRUFF fetch route with nothing redirected, and each run of the
suite began a rebuild of the machine's own store — and, without the kept zips, a download from rruff.net.
"""
import atexit, os, shutil, socket, tempfile

HOME = tempfile.mkdtemp(prefix='pxrd_tests_home_')
RRUFF_STORE = os.path.join(HOME, 'rruff_store')
USER = os.path.join(HOME, 'user')             # '~' for the run: the tool looks in the home folder too (~/RRUFF, ~/.pxrd_review, the folder chooser)
os.makedirs(USER)
os.environ['HOME'] = os.environ['USERPROFILE'] = USER
os.environ['PXRD_REVIEW_HOME'] = HOME
os.environ['PXRD_RRUFF_STORE'] = RRUFF_STORE
os.environ['PXRD_NO_UPDATE_CHECK'] = '1'
for _k in ('PXRD_RRUFF_DIR', 'PXRD_GUI_TOKEN', 'PXRD_GUI_PORT', 'PXRD_UPDATE_PRE', 'PXRD_GITHUB_TOKEN'):
    os.environ.pop(_k, None)
atexit.register(shutil.rmtree, HOME, True)

REFUSED = []                                 # what was asked for and refused: (host, port)


def _local(host):
    host = str(host or '').strip('[]').lower()
    return host in ('localhost', '', '0.0.0.0', '::', '::1') or host.startswith('127.')


def _this_machine_only():
    real_connect, real_connect_ex, real_getaddrinfo = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def check(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6) and isinstance(address, tuple) and not _local(address[0]):
            REFUSED.append((address[0], address[1]))
            raise OSError('the unit suite reaches no other machine: %s:%s' % (address[0], address[1]))

    def connect(self, address):
        check(self, address)
        return real_connect(self, address)

    def connect_ex(self, address):
        check(self, address)
        return real_connect_ex(self, address)

    def getaddrinfo(host, *a, **k):
        if host is not None and not _local(host):          # a name looked up is a name sent to a resolver
            REFUSED.append((host, a[0] if a else None))
            raise socket.gaierror('the unit suite reaches no other machine: %s' % host)
        return real_getaddrinfo(host, *a, **k)

    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = connect, connect_ex, getaddrinfo


_this_machine_only()


def _no_search_of_this_machine():
    # the RRUFF library a reviewer may keep as an OMNIC copy is LOOKED FOR — two levels down from the Desktop,
    # Documents, Downloads and home folders. In a test that is this machine's folders listed and its own library
    # opened: nothing is looked for here; a test that needs a library names its own (omnic_lib.SEARCH_ROOTS / REMEMBER).
    from pxrd_review import omnic_lib
    omnic_lib.SEARCH_ROOTS = ()


_no_search_of_this_machine()
