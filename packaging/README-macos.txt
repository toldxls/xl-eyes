xl-eyes @VERSION@ — macOS
============================

  1. Drag  xl-eyes  onto  Applications  (both are in this window), then eject the disk image.
  2. Open xl-eyes from Applications. Your browser opens on the review window: choose the
     folder that holds the entry .docx and the paper .pdf files.
  3. To stop: close the browser tab — the tool closes itself a little later.

The FIRST time, macOS will refuse: "xl-eyes cannot be opened because Apple could not verify
it". The tool is not signed with a paid Apple certificate. Once only:
     System Settings -> Privacy & Security -> scroll down -> "xl-eyes was blocked" -> Open Anyway.
To be sure the download is the one that was published, compare its SHA-256 with the one on the
release page:
     shasum -a 256 ~/Downloads/xl-eyes-@VERSION@-macos-*.dmg

macOS may also ask, once per place, whether xl-eyes may access files in your Desktop,
Documents or Downloads folder: that is the folder of entries being opened — choose Allow.

Your files are never changed. Everything the tool writes goes into a "review_out" folder next
to the entries, as copies. Its settings, caches and the log of the last launch (pxrd.log) live in
~/.pxrd_review — not in the app — so replacing the app with a newer version loses nothing.

A newer version: the chip at the top right of the review window turns amber and links the
download. Drag the new app onto Applications and let it replace the old one.

The command line still works, for those who use it:
     /Applications/xl-eyes.app/Contents/MacOS/xl-eyes gui "/path/to/entries"
     /Applications/xl-eyes.app/Contents/MacOS/xl-eyes selftest      (is this copy complete?)

A paper is read on this machine only: nothing of it is sent anywhere.
Source, licence and issues: https://github.com/toldxls/xl-eyes   (THIRD-PARTY.txt is inside the app)
