xl-eyes @VERSION@ — Windows (installed)
======================================

Start it from the Start menu: xl-eyes. A black window opens (the tool's log) and then your browser, on
the review window. Choose the folder that holds the entry .docx and the paper .pdf files.
To stop: close the browser tab — the tool closes itself a little later — or close the black window.

Your files are never changed. Everything the tool writes goes into a "review_out" folder next to the
entries, as copies. Its settings and caches live in  %USERPROFILE%\.pxrd_review  — not in this folder —
so a newer version, or removing this one, loses nothing.

A newer version: the chip at the top right of the review window turns amber and links the download (the
installer). Close the tool, run the new installer: it replaces this copy. Windows asks about it once
more, as it did for this one ("Windows protected your PC" -> More info -> Run anyway).

To remove it: Settings > Apps > Installed apps > xl-eyes > Uninstall.

The command line still works, for those who use it — in this folder:
     xl-eyes.exe gui "C:\path\to\entries"      xl-eyes.exe review "C:\path\to\entries"
     xl-eyes.exe --version                     xl-eyes.exe selftest      (is this copy complete?)

A paper is read on this machine only: nothing of it is sent anywhere.
Source, licences and issues: https://github.com/toldxls/xl-eyes   (THIRD-PARTY.txt and licenses\ in _internal)
