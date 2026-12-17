"""The script PyInstaller freezes (packaging/pxrd.spec). All it does is hand over to pxrd_review.exe.

freeze_support() comes FIRST and under the __main__ guard: the pdf workers are started by multiprocessing ('spawn'),
which in a frozen build runs this same executable again with its own arguments — answered there, before the tool
reads the command line.

And BEFORE freeze_support(), the two commands multiprocessing sends are checked to be exactly those: PyInstaller's
freeze_support executes whatever follows `-c` when it merely STARTS like the resource tracker's line, so
`xl-eyes -c "from multiprocessing.resource_tracker import main; <anything>"` ran <anything>. Only the tracker's own
line, with its number, and a worker's `name=number` hand-over are let through; any other `-c` or
`--multiprocessing-fork` is refused before a line of it runs. (The executable is not a boundary — whoever can start it
can start anything — but it does not take commands it was not built to take.)
"""
import multiprocessing
import re
import sys

_TRACKER = re.compile(r'from multiprocessing\.resource_tracker import main; ?main\(\d+\)')
_HANDOVER = re.compile(r'[A-Za-z_]+=\d+')


def _foreign_command(argv):
    """The reason this is not one of multiprocessing's own two commands, or None."""
    if '-c' in argv:
        i = argv.index('-c')
        if i + 2 != len(argv) or not _TRACKER.fullmatch(argv[i + 1]) or any(not re.fullmatch(r'-[A-Za-z]+', a) for a in argv[:i]):
            return '-c'
    if '--multiprocessing-fork' in argv:
        i = argv.index('--multiprocessing-fork')
        if i != 0 or len(argv) < 2 or any(not _HANDOVER.fullmatch(a) for a in argv[1:]):
            return '--multiprocessing-fork'
    return None


if __name__ == '__main__':
    bad = _foreign_command(sys.argv[1:])
    if bad:
        sys.stderr.write('xl-eyes: this is the review tool, not a Python interpreter (%s is not a command)\n' % bad)
        sys.exit(2)
    multiprocessing.freeze_support()
    from pxrd_review.exe import main
    sys.exit(main())
