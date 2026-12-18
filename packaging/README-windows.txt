xl-eyes @VERSION@ — Windows
==============================

This folder IS the tool. Nothing to install, no Python needed.

  1. Unzip the WHOLE folder somewhere you can find it (Desktop, Documents). Do not run it from
     inside the zip preview — xl-eyes.exe needs the "_internal" folder beside it.
  2. Double-click  xl-eyes.exe .  A black window opens (the tool's log) and then your browser, on the
     review window. Choose the folder that holds the entry .docx and the paper .pdf files.
     You can also drag that folder onto xl-eyes.exe.
  3. To stop: close the browser tab — the tool closes itself a little later — or close the
     black window.

The first time, Windows may say "Windows protected your PC" (SmartScreen): the tool is not
signed with a paid certificate. Click  More info  ->  Run anyway.  To be sure the download is the
one that was published, compare its SHA-256 with the one on the release page:
     certutil -hashfile xl-eyes-@VERSION@-windows-x64.zip SHA256
If there is NO "Run anyway" — a work computer whose rules block unsigned programs, or Windows 11
with Smart App Control on — this download cannot be used there, and an antivirus may set it aside
for the same reason. The tool can still be installed the other way, with Python and pip:
     https://github.com/toldxls/xl-eyes/blob/main/INSTALL.md

Your files are never changed. Everything the tool writes goes into a "review_out" folder next
to the entries, as copies. Its settings and caches live in  %USERPROFILE%\.pxrd_review  — not in
this folder — so replacing this folder with a newer version loses nothing.

A Mindat API key (optional — the tool works without one, on the Mindat data it ships with): the gear
at the top right of the review window, then "Mindat key". Paste the key from the mindat.org account
page and press Save; the tool then keeps its Mindat data fresh by itself.

A newer version: the chip at the top right of the review window turns amber. Click it, then
Update now: the tool downloads the newer version, checks and tests it, puts it in place of this one
(in this same folder) and opens again. Settings and reviews are kept. Should that not go through,
the same panel links the download: unzip the new folder and use it in place of this one.

The command line still works, for those who use it:
     xl-eyes.exe gui "C:\path\to\entries"      xl-eyes.exe review "C:\path\to\entries"
     xl-eyes.exe --version                     xl-eyes.exe selftest      (is this copy complete?)

A paper is read on this machine only: nothing of it is sent anywhere.
Source, licences and issues: https://github.com/toldxls/xl-eyes   (THIRD-PARTY.txt and licenses\ in _internal)
