xl-eyes @VERSION@ — Windows (installed)
======================================

Start it from the Start menu: xl-eyes. A black window opens (the tool's log) and then your browser, on
the review window. Choose the folder that holds the entry .docx and the paper .pdf files.
To stop: close the browser tab — the tool closes itself a little later — or close the black window.

Your files are never changed. Everything the tool writes goes into a "review_out" folder next to the
entries, as copies. Its settings and caches live in  %USERPROFILE%\.pxrd_review  — not in this folder —
so a newer version, or removing this one, loses nothing.

A Mindat API key (optional — the tool works without one, on the Mindat data it ships with): the gear
at the top right of the review window, then "Mindat key". Paste the key from the mindat.org account
page and press Save; the tool then keeps its Mindat data fresh by itself.

A newer version: the chip at the top right of the review window turns amber. Click it, then Update now: the
tool downloads the newer version, checks and tests it, puts it in place of this one and opens again.
Settings and reviews are kept. Should that not go through, the same panel links the download (the
installer): close the tool and run it — it replaces this copy, and Windows asks about it once more
("Windows protected your PC" -> More info -> Run anyway).

To remove it: Settings > Apps > Installed apps > xl-eyes > Uninstall.

The command line still works, for those who use it — in this folder:
     xl-eyes.exe gui "C:\path\to\entries"      xl-eyes.exe review "C:\path\to\entries"
     xl-eyes.exe --version                     xl-eyes.exe selftest      (is this copy complete?)

A paper is read on this machine only: nothing of it is sent anywhere.
Source, licences and issues: https://github.com/toldxls/xl-eyes   (THIRD-PARTY.txt and licenses\ in _internal)
