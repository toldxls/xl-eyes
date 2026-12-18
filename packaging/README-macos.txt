xl-eyes @VERSION@ — macOS
============================

  1. Drag  xl-eyes  onto  Applications  (both are in this window), then eject the disk image.
  2. Open xl-eyes from Applications. Your browser opens on the review window: choose the
     folder that holds the entry .docx and the paper .pdf files.
  3. To stop: close the browser tab — the tool closes itself a little later.

The FIRST time, macOS will refuse — a message that Apple could not verify xl-eyes, with the buttons
Done and Move to Trash. Choose DONE (not the Trash). The tool is not signed with a paid Apple
certificate. Then, within the hour:
     System Settings -> Privacy & Security -> scroll down -> "xl-eyes was blocked" -> Open Anyway
     (it asks for the password of an administrator of this Mac).
On macOS 12 and older the same button is under System Preferences -> Security & Privacy -> General.
This is asked once for each version: a newer download is a new program to macOS.
If the Mac is managed and there is no Open Anyway, this download cannot be used there; the tool
can still be installed the other way, with Python and pip:
     https://github.com/toldxls/xl-eyes/blob/main/INSTALL.md
To be sure the download is the one that was published, compare its SHA-256 with the one on the
release page:
     shasum -a 256 ~/Downloads/xl-eyes-@VERSION@-macos-*.dmg

macOS may also ask, once per place, whether xl-eyes may access files in your Desktop,
Documents or Downloads folder: that is the folder of entries being opened — choose Allow.

Your files are never changed. Everything the tool writes goes into a "review_out" folder next
to the entries, as copies. Its settings, caches and the log of the last launch (pxrd.log) live in
~/.pxrd_review — not in the app — so replacing the app with a newer version loses nothing.

A Mindat API key (optional — the tool works without one, on the Mindat data it ships with): the gear
at the top right of the review window, then "Mindat key". Paste the key from the mindat.org account
page and press Save; the tool then keeps its Mindat data fresh by itself.

A newer version: the chip at the top right of the review window turns amber. Click it, then
Update now: the tool downloads the newer version, checks and tests it, puts it in place of this
one and opens again. Settings and reviews are kept. (Not from the disk image itself: drag xl-eyes
into Applications first.) Should that not go through, the same panel links the download: drag the
new app onto Applications and let it replace the old one.

The command line still works, for those who use it:
     /Applications/xl-eyes.app/Contents/MacOS/xl-eyes gui "/path/to/entries"
     /Applications/xl-eyes.app/Contents/MacOS/xl-eyes selftest      (is this copy complete?)

A paper is read on this machine only: nothing of it is sent anywhere.
Source, licences and issues: https://github.com/toldxls/xl-eyes
(THIRD-PARTY.txt and the licence texts are inside the app: xl-eyes.app/Contents/Resources)
