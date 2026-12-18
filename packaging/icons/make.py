#!/usr/bin/env python3
"""The app's icon, in the forms the builds and the window take, from ONE drawing (xl-eyes.svg):

    python packaging/icons/make.py        ->  xl-eyes.icns (macOS app), xl-eyes.ico (Windows exe + installer),
                                              ../../pxrd_review/gui/static/favicon.png (the browser tab)

The drawing is rendered by PyMuPDF (already one of the tool's libraries); the two containers are written here, PNG
inside, so that no other tool is needed and the same input gives the same files. To change the icon: replace
xl-eyes.svg, run this, commit the four files.
"""
import os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def render(svg, size):
    import pymupdf
    doc = pymupdf.open(svg)
    page = doc[0]
    scale = size / max(page.rect.width, page.rect.height)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True)
    if (pix.width, pix.height) != (size, size):
        raise SystemExit('the drawing is not square: %dx%d at %d' % (pix.width, pix.height, size))
    return pix.tobytes('png')


def icns(pngs):
    """An .icns of PNG entries: the type says the size (and which are the @2x of a smaller one)."""
    kinds = (('icp4', 16), ('icp5', 32), ('ic07', 128), ('ic08', 256), ('ic09', 512), ('ic10', 1024),
             ('ic11', 32), ('ic12', 64), ('ic13', 256), ('ic14', 512))
    body = b''.join(k.encode() + struct.pack('>I', len(pngs[s]) + 8) + pngs[s] for k, s in kinds)
    return b'icns' + struct.pack('>I', len(body) + 8) + body


def ico(pngs, sizes=(16, 24, 32, 48, 64, 128, 256)):
    """An .ico whose images are PNGs (Windows Vista and later read them)."""
    head = struct.pack('<HHH', 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries, data = b'', b''
    for s in sizes:
        p = pngs[s]
        entries += struct.pack('<BBBBHHII', s % 256, s % 256, 0, 0, 1, 32, len(p), offset + len(data))
        data += p
    return head + entries + data


def main():
    svg = os.path.join(HERE, 'xl-eyes.svg')
    pngs = {s: render(svg, s) for s in (16, 24, 32, 48, 64, 128, 256, 512, 1024)}
    out = {os.path.join(HERE, 'xl-eyes.icns'): icns(pngs), os.path.join(HERE, 'xl-eyes.ico'): ico(pngs),
           os.path.join(HERE, 'xl-eyes.png'): pngs[512],
           os.path.join(ROOT, 'pxrd_review', 'gui', 'static', 'favicon.png'): pngs[64]}
    for path, data in out.items():
        with open(path, 'wb') as f:
            f.write(data)
        print('%8d bytes  %s' % (len(data), os.path.relpath(path, ROOT)))


if __name__ == '__main__':
    sys.exit(main())
