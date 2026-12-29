"""The line numbers a review copy prints in its margin, as the place of a finding
(`pxrd lines <manuscript.pdf> ["words to find" …]`).

A journal's review .pdf numbers its lines down the margin — every line, or every fifth — and a reviewer's
comment cites them ('line 212'). `Lines(path)` reads that column page by page and answers one question for
the other checks: on which page and line do these words stand? Nothing is judged here; a finding only
gains its place.

How the column is told from the text. On a page, the whole numbers that stand clear of the body (left of
its left edge, or right of its right edge), share one edge, and rise down the page by a constant step are
the margin's. A document carries line numbers when such a column is on at least two pages and on four in
ten of its pages of text: one page with a numbered table column does not make a numbered manuscript. A
published paper has none, and for it every answer is a page alone.

A word's line is the margin number level with it; where only every fifth line is numbered the lines between
are counted from the spacing. A word on a line the margin does not number (a table row, a figure's lettering)
is said to be 'near' the closest number. The file is read through `paper_extract`'s page text, so it is
laid out once however many checks ask.
"""
import re, sys, argparse, unicodedata

MIN_NUMBERS = 6          # a margin column on a page: at least this many numbers, one under another
MIN_SPARSE = 4           # … or this many where only every fifth or tenth line is numbered and no step is missed
EDGE_SPREAD = 9.0        # pt: the numbers of a column share their right (or left) edge within this
CLEAR = 1.5              # pt: a margin number stands at least this far outside the body
REGULAR = 0.8            # the share of successive numbers that rise by the column's own step
PAGE_SHARE = 0.4         # the share of a document's pages of text that must carry a column
TEXT_WORDS = 40          # a page of text: at least this many words
ON_LINE = 0.75           # a word within this many line spacings of a margin number is on that line
_INT = re.compile(r'\d{1,4}\Z')
_DASH = dict.fromkeys(map(ord, '‐‑‒–—−'), '-')
_QUOTE = {ord('‘'): "'", ord('’'): "'", ord('“'): '"', ord('”'): '"'}
_REFS_HEAD = re.compile(r'\s*(References(?:\s+cited)?|Literature\s+cited|Bibliography)\s*\Z', re.I)


def _fold(s):
    """A text as the search compares it: ligatures opened, one dash, one quote."""
    return unicodedata.normalize('NFKC', s).translate(_DASH).translate(_QUOTE)


def _percentile(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))]


def margin_column(words):
    """The margin line numbers of one page: [(y centre, number)] down the page with the words' indices, or
    ([], set()) when the page has no such column. `words` are PyMuPDF's (x0, y0, x1, y1, text, block, line, n)."""
    body = [w for w in words if not _INT.match(w[4])]
    if len(body) < 5:
        return [], set()
    left = _percentile([w[0] for w in body], 0.02); right = _percentile([w[2] for w in body], 0.98)
    best = ([], set())
    for side in ('left', 'right'):
        cand = [(i, w) for i, w in enumerate(words) if _INT.match(w[4]) and
                (w[2] <= left - CLEAR if side == 'left' else w[0] >= right + CLEAR)]
        if len(cand) < MIN_SPARSE:
            continue
        edge = 2 if side == 'left' else 0                         # numbers in a left margin are set flush right, in a right margin flush left
        for e in (edge, 2 - edge):
            ref = _percentile([w[e] for _i, w in cand], 0.5)
            col = sorted(((i, w) for i, w in cand if abs(w[e] - ref) <= EDGE_SPREAD), key=lambda t: (t[1][1] + t[1][3]) / 2.0)
            if len(col) < MIN_SPARSE:
                continue
            nums = [int(w[4]) for _i, w in col]
            steps = [b - a for a, b in zip(nums, nums[1:])]
            if not steps or min(steps) <= 0:
                continue                                          # the numbers of a margin rise down the page, each once
            step = max(set(steps), key=steps.count)
            if steps.count(step) < REGULAR * len(steps):
                continue
            if len(col) < MIN_NUMBERS and not (step in (5, 10) and len(set(steps)) == 1):
                continue
            if len(col) > len(best[0]):
                best = ([((w[1] + w[3]) / 2.0, int(w[4])) for _i, w in col], {i for i, _w in col})
            break
    return best


class Page:
    """One page: its body text (the words in reading order, one space between them, the margin numbers left
    out) and the line each character stands on."""

    def __init__(self, number, words, column, skip):
        self.number = number
        self.column = column                                      # [(y, n)] or []
        ys = [y for y, _n in column]; ns = [n for _y, n in column]
        pitches = sorted((y2 - y1) / (n2 - n1) for y1, y2, n1, n2 in zip(ys, ys[1:], ns, ns[1:]) if n2 > n1 and y2 > y1)
        self.pitch = pitches[len(pitches) // 2] if pitches else None
        self.every = max(set(b - a for a, b in zip(ns, ns[1:])), key=[b - a for a, b in zip(ns, ns[1:])].count) if len(ns) > 1 else 1
        body = sorted((w for i, w in enumerate(words) if i not in skip), key=lambda w: (w[5], w[6], w[7]))
        parts = []; self._y = []; self.breaks = set(); self.refs_at = None
        pos = 0; prev = None; line_start = 0; line_words = []
        for w in body:
            key = (w[5], w[6])
            if prev is not None and key != prev:
                self._line_done(line_words, line_start)
                self.breaks.add(pos)                              # a new line starts at this character
                line_words = []; line_start = pos + 1
            if parts:
                self._y.append(None); pos += 1
            parts.append(w[4]); self._y += [(w[1] + w[3]) / 2.0] * len(w[4]); pos += len(w[4])
            line_words.append(w[4]); prev = key
        self._line_done(line_words, line_start)
        self.text = ' '.join(parts)

    def _line_done(self, line_words, start):
        if self.refs_at is None and line_words and _REFS_HEAD.match(' '.join(line_words)):
            self.refs_at = start                                  # the reference list's heading: a line of its own

    def line_at(self, index):
        """(line number, on that line?) for the character at `index`, or (None, False) on a page with no margin
        numbers. Where the margin numbers every line, a word level with none is 'near' the closest."""
        if not self.column or not (0 <= index < len(self._y)):
            return None, False
        y = self._y[index]
        if y is None:                                             # the space before a word: the word's own line
            y = self._y[index + 1] if index + 1 < len(self._y) else self._y[index - 1]
        yi, ni = min(self.column, key=lambda t: abs(t[0] - y))
        if not self.pitch:
            return ni, abs(yi - y) <= 8.0
        off = (y - yi) / self.pitch
        if self.every > 1:
            n = ni + int(round(off))
            lo, hi = self.column[0][1], self.column[-1][1]
            return max(lo - self.every + 1, min(hi + self.every - 1, n)), abs(off - round(off)) <= 0.5 and abs(off) < self.every
        return ni, abs(off) <= ON_LINE


class Lines:
    """A .pdf's pages with the line each word stands on. `numbered` says whether the document prints line numbers."""

    def __init__(self, path):
        from pxrd_review import paper_extract as PE
        raw = []
        for pt in PE._page_texts(path):
            words = list(pt.words)
            raw.append((words, margin_column(words)))
        with_text = sum(1 for words, _c in raw if len(words) >= TEXT_WORDS)
        with_col = sum(1 for _w, (col, _s) in raw if col)
        self.numbered = with_col >= 1 and (with_col >= max(2, PAGE_SHARE * with_text) or with_text <= 2)
        self.pages = [Page(i + 1, words, col if self.numbered else [], skip if self.numbered else set())
                      for i, (words, (col, skip)) in enumerate(raw)]
        self._flat = None

    def span(self):
        """(first, last) line number printed, or None."""
        ns = [n for p in self.pages for _y, n in p.column]
        return (min(ns), max(ns)) if ns else None

    def _search_forms(self):
        """Per page, the text three ways with the character each letter came from: no spaces; a hyphen at a line's
        end closed up as well; no hyphens at all."""
        if self._flat is None:
            self._flat = []
            for p in self.pages:
                forms = []
                for mode in (0, 1, 2):
                    chars = []; index = []
                    for i, ch in enumerate(p.text):
                        if ch == ' ':
                            continue
                        for c in _fold(ch):
                            if c.isspace():
                                continue
                            if c == '-' and (mode == 2 or (mode == 1 and (i + 1) in p.breaks)):
                                continue
                            chars.append(c); index.append(i)
                    forms.append((''.join(chars), index))
                self._flat.append(forms)
        return self._flat

    def find(self, words, limit=8):
        """Where `words` stand: [(page, line or None, on the line?)], first to last, at most `limit`. Spacing, a
        word broken at a line's end and the kind of dash are not held against the match."""
        key = re.sub(r'\s+', '', _fold(words or ''))
        if len(key) < 2:
            return []
        out = []
        for mode in (0, 1, 2):
            k = key.replace('-', '') if mode == 2 else key
            if len(k) < 2:
                continue
            for p, forms in zip(self.pages, self._search_forms()):
                flat, index = forms[mode]
                at = flat.find(k)
                while at >= 0 and len(out) < limit:
                    n, on = p.line_at(index[at])
                    out.append((p.number, n, on))
                    at = flat.find(k, at + len(k))
            if out:
                break
        return out


def where(lines, anchors, most=3):
    """The place of a finding from its anchors, as a phrase ('' when none is found): the first anchor that stands in
    the document. A bare number ('1999', '3.25') is taken only where it stands ONCE — a band's position is also a
    year in the reference list, and a number met several times places nothing. Words met more than `most` times
    give the first place 'and elsewhere'."""
    for a in anchors:
        if not a or len(a) < 3:
            continue
        bare = re.fullmatch(r'[\d.,]+', a.strip()) is not None
        got = lines.find(a, limit=2 if bare else max(most + 2, 5))
        if got and not (bare and len(got) > 1):
            return places(got, most) if len(got) <= most else place(got[0]) + ' and elsewhere'      # words met all through the text: where they first stand
    return ''


def place(found):
    """'p. 6, line 142' / 'p. 6, near line 142' / 'p. 6' for one answer of `Lines.find` or `Page.line_at`."""
    page, n, on = found
    return 'p. %d' % page if n is None else 'p. %d, %sline %d' % (page, '' if on else 'near ', n)


def places(found, most=4):
    """Several places as one phrase: 'p. 3, line 41; p. 7, line 12; and 2 more'."""
    seen = list(dict.fromkeys(place(f) for f in found))
    return '; '.join(seen[:most]) + ('; and %d more' % (len(seen) - most) if len(seen) > most else '')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('manuscript', help='a .pdf')
    ap.add_argument('words', nargs='*', help='words to find; with none, the line numbers found are described')
    a = ap.parse_args(argv)
    if not a.manuscript.lower().endswith('.pdf'):
        raise SystemExit('pxrd lines: a .pdf is read — a .docx prints no line numbers in its text')
    L = Lines(a.manuscript)
    pages = [p for p in L.pages if p.column]
    if not L.numbered:
        print('no margin line numbers found in %d pages — places are given by page' % len(L.pages))
    else:
        lo, hi = L.span()
        print('line numbers %d–%d on %d of %d pages%s' % (lo, hi, len(pages), len(L.pages),
              ' (every %s line numbered)' % {5: 'fifth', 10: 'tenth'}.get(pages[0].every, '%dth' % pages[0].every) if pages[0].every > 1 else ''))
    for w in a.words:
        got = L.find(w, limit=20)
        print('  ‘%s’: %s' % (w, places(got, most=20) if got else 'not found'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
