"""Where the tool's writable state lives — the Mindat caches (.cache/) and the
API key (.mindat_key). Historically these sat at the repo root (one level above the
code). After packaging the code into pxrd_review/, this single resolver keeps them
findable in every install mode, so an existing .mindat_key / .cache keeps working:

  1. $PXRD_REVIEW_HOME, if set (explicit override).
  2. The repo root (parent of this package) when it is an actual checkout (has
     pyproject.toml) and writable — the dev / editable (`pip install -e .`) case:
     preserves the user's current .cache/ + .mindat_key.
  3. ~/.pxrd_review/ — for a wheel install into site-packages. (Checked by marker,
     not writability: per-user Pythons have a WRITABLE site-packages, and state
     scattered there would silently vanish on upgrade/reinstall.)

A frozen build (xl-eyes.exe / xl-eyes.app, `pxrd_review.exe`) has no checkout and no site-packages:
its code sits read-only inside the bundle, so it always lands on 1 or 3.
"""
import os, sys

def frozen():
    """True inside the frozen bundle (xl-eyes.exe): there `sys.executable` is the tool itself, not a Python."""
    return bool(getattr(sys, 'frozen', False))

# How the tool starts one of its own modules in a fresh process. NOT `python -m <module>`: that puts the folder the
# command was typed in at the head of sys.path, and the folder is a batch someone sent — a `json.py` or `docx.py` lying
# in it was imported in place of the library. The module is run by name from a one-line start that first drops that
# entry ('' is what `-c` puts there); everything else about it is `-m` (it runs as __main__, its exit code is its own,
# a worker process re-imports it by name).
# The path is cleaned BEFORE anything but `sys` (a built-in) is imported: `import sys, runpy` on one line imported a
# runpy.py lying in the batch folder on Python 3.9 and 3.10 (later versions keep runpy frozen inside the interpreter).
_START = ("import sys; sys.path[:] = [p for p in sys.path if p]; import runpy; m = sys.argv[1]; del sys.argv[0]; "
          "runpy.run_module(m, run_name='__main__', alter_sys=True)")

def module_argv(module):
    """The argv that starts `module` as a program: [python, …, module] — the caller appends the module's arguments.
    A packaged build has no Python beside it and answers `-m` itself, for the launcher's modules only (pxrd_review.exe)."""
    if frozen():
        return [sys.executable, '-m', module]
    return [sys.executable, '-c', _START, module]

def clean_pythonpath(first=None):
    """PYTHONPATH for a child: `first` (the folder that holds this package) and then whatever was set — WITHOUT empty
    entries, each of which Python reads as 'the current folder'."""
    parts = ([first] if first else []) + [p for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p.strip()]
    return os.pathsep.join(parts)

def repo_root():
    """The directory that contains the pxrd_review package."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def data_home():
    env = os.environ.get('PXRD_REVIEW_HOME')
    if env:
        return os.path.abspath(os.path.expanduser(env))
    root = repo_root()
    if os.path.isfile(os.path.join(root, 'pyproject.toml')) and os.access(root, os.W_OK):
        return root
    return os.path.join(os.path.expanduser('~'), '.pxrd_review')

def cache_dir():
    return os.path.join(data_home(), '.cache')

def keyfile():
    return os.path.join(data_home(), '.mindat_key')
