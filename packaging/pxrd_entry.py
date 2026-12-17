"""The script PyInstaller freezes (packaging/pxrd.spec). All it does is hand over to pxrd_review.exe.

freeze_support() comes FIRST and under the __main__ guard: the pdf workers are started by multiprocessing ('spawn'),
which in a frozen build runs this same executable again with its own arguments — answered there, before the tool
reads the command line.
"""
import multiprocessing
import sys

if __name__ == '__main__':
    multiprocessing.freeze_support()
    from pxrd_review.exe import main
    sys.exit(main())
