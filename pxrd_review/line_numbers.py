"""The line numbers a review copy prints in its margin, as the place of a finding
(`pxrd lines <manuscript.pdf> ["words to find" …]`).

A journal's review .pdf numbers its lines down the margin — every line, or every fifth — and a reviewer's
comment cites them ('line 212'). `Lines(path)` reads that column page by page and answers one question for
the other checks: on which page and line do these words stand? Nothing is judged here; a finding only
gains its place.

How a column is told from the text. On a page, the whole numbers that stand clear of the body (left of its
left edge, or right of its right edge), share one edge, and rise down the page by a constant step are a
margin's — one stray number in line with them (a page number) is set aside. A column that numbers every line
stands beside about as many lines of text as it has numbers; a reference list's own numbers do not. A two-column proof may carry a
column in each margin: both are kept, and a word takes the one on its side of the page. A page whose words
are mostly numbers is a table, and its row counter is no line numbering. A document carries line numbers
when such a column is on three pages, or on two and on four in ten of its pages of text. A published paper
has none, and for it every answer is a page alone.

A word's line is the margin number level with it. Where only every fifth line is numbered, the lines between
are COUNTED — the page's own lines of text from the numbered one to the word — not measured, so a wider gap
before a heading costs nothing. A word on a line the margin does not reach (a footnote under the last
numbered line, a table row, a figure's lettering) is said to be 'near' the closest number.

`paper_extract._page_texts` hands the other readers a numbered document's pages WITHOUT the margin numbers
(`strip`): woven into the text they break sentences and anchors ('Table 3,\\n231'). This module reads the
pages as MuPDF gives them (`_page_texts_raw`), so each is laid out once however many checks ask.
"""
import re, sys, argparse, unicodedata

MIN_NUMBERS = 6          # a margin column on a page: at least this many numbers, one under another
MIN_SPARSE = 4           # … or this many where only every fifth or tenth line is numbered and no step is missed
EDGE_SPREAD = 9.0        # pt: the numbers of a column share their right (or left) edge within this
CLEAR = 1.5              # pt: a margin number stands at least this far outside the body
REGULAR = 0.8            # the share of successive numbers that rise by the column's own step
PAGE_SHARE = 0.4         # the share of a document's pages of text that must carry a column, when only two do
PAGES_ENOUGH = 3         # a column on this many pages is line numbering whatever else the document holds
TEXT_WORDS = 40          # a page of text: at least this many words
NUMERIC = 0.5            # a page whose words are numbers to this share is a table: its row counter is not line numbering
RUN = 1.6                # lines of text follow on from one another when no gap is wider than this many line pitches
COVER = 0.5              # a column numbering every line has at least this many numbers per line of text beside it
SAME_LINE = 3.5          # pt: words whose centres lie this close in height stand on one line
_INT = re.compile(r'\d{1,4}\Z')
_NUMBER = re.compile(r'[-−–+]?\d+(?:[.,]\d+)?(?:\(\d+\))?%?\Z')
_DASH = dict.fromkeys(map(ord, '‐‑‒–—−'), '-')
_QUOTE = {ord('‘'): "'", ord('’'): "'", ord('“'): '"', ord('”'): '"'}
_REFS_HEAD = re.compile(r'\s*(References(?:\s+cited)?|Literature\s+cited|Bibliography)\s*\Z', re.I)
_RESUME = re.compile(r'\s*(?:Table|Figure|Fig\.|Appendix|Supplementary|Captions?\b|List of)\s*S?\d*', re.I)


def _fold(s):
    """A text as the search compares it: ligatures opened, accents dropped (a letter and its combining accent are one
    letter however the file stores them), one dash, one quote."""
    t = unicodedata.normalize('NFKD', s)
    return ''.join(c for c in t if not unicodedata.combining(c)).translate(_DASH).translate(_QUOTE)


def _percentile(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))]


def _rising(col):
    """The column with at most one stray number set aside (a page number in line with the margin), or None when its
    numbers do not rise by one regular step."""
    def regular(c):
        nums = [int(w[4]) for _i, w in c]
        steps = [b - a for a, b in zip(nums, nums[1:])]
        if not steps or min(steps) <= 0:
            return False
        step = max(set(steps), key=steps.count)
        if steps.count(step) < REGULAR * len(steps):
            return False
        return len(c) >= MIN_NUMBERS or (len(c) >= MIN_SPARSE and step in (5, 10) and len(set(steps)) == 1)
    if regular(col):
        return col
    for cut in (col[1:], col[:-1]):                               # the first or the last: where a page number stands
        if regular(cut):
            return cut
    return None


def _covers(col, body, side, mid):
    """Does a column that numbers every line stand beside about as many lines of text as it has numbers? The numbers of
    a reference list hang in the same place ('12', '13', '14' down the left edge), but each stands for an entry of
    two or three lines."""
    nums = [int(w[4]) for _i, w in col]
    if len(nums) < 2 or (nums[-1] - nums[0]) != len(nums) - 1:
        return True                                               # every fifth line, or a number missing: not judged this way
    top = min(w[1] for _i, w in col) - 2.0; bottom = max(w[3] for _i, w in col) + 2.0
    ys = sorted((w[1] + w[3]) / 2.0 for w in body if top <= (w[1] + w[3]) / 2.0 <= bottom and ((w[0] + w[2]) / 2.0 < mid) == (side == 'left'))
    rows = 0; last = None
    for y in ys:
        if last is None or y - last > SAME_LINE:
            rows += 1; last = y
    return len(nums) >= COVER * rows


def margin_columns(words):
    """The margin line numbers of one page: ([column, …], indices of their words). A column is {'side': 'left' |
    'right', 'lines': [(y centre, number)]} down the page; at most one each side. ([], set()) when the page has none.
    `words` are PyMuPDF's (x0, y0, x1, y1, text, block, line, n)."""
    body = [w for w in words if not _INT.match(w[4])]
    if len(body) < 5:
        return [], set()
    if sum(1 for w in words if _NUMBER.match(w[4])) >= NUMERIC * len(words):
        return [], set()                                          # a table of numbers: its first column counts rows, not lines
    left = _percentile([w[0] for w in body], 0.02); right = _percentile([w[2] for w in body], 0.98)
    cols = []; skip = set()
    for side in ('left', 'right'):
        cand = [(i, w) for i, w in enumerate(words) if _INT.match(w[4]) and
                (w[2] <= left - CLEAR if side == 'left' else w[0] >= right + CLEAR)]
        if len(cand) < MIN_SPARSE:
            continue
        edge = 2 if side == 'left' else 0                         # numbers in a left margin are set flush right, in a right margin flush left
        for e in (edge, 2 - edge):
            ref = _percentile([w[e] for _i, w in cand], 0.5)
            col = sorted(((i, w) for i, w in cand if abs(w[e] - ref) <= EDGE_SPREAD), key=lambda t: (t[1][1] + t[1][3]) / 2.0)
            col = _rising(col) if len(col) >= MIN_SPARSE else None
            if col and not _covers(col, body, side, (left + right) / 2.0):
                col = None
            if col:
                cols.append({'side': side, 'lines': [((w[1] + w[3]) / 2.0, int(w[4])) for _i, w in col]})
                skip |= {i for i, _w in col}
                break
    return cols, skip


def margin_column(words):
    """One page's margin numbers as a single list [(y, n)] (the left column where there are two) and their words."""
    cols, skip = margin_columns(words)
    return (cols[0]['lines'] if cols else []), skip


def is_numbered(pages_words, pages_cols):
    """Does the document carry line numbers? `pages_cols` = `margin_columns` of each page."""
    with_text = sum(1 for words in pages_words if len(words) >= TEXT_WORDS)
    with_col = sum(1 for cols, _s in pages_cols if cols)
    return with_col >= PAGES_ENOUGH or (with_col >= 2 and with_col >= PAGE_SHARE * with_text) or (with_col >= 1 and with_text <= 2)


def text_from_words(words):
    """A page's text from its words: a line a line, one space between words."""
    out = []; cur = []; prev = None
    for w in sorted(words, key=lambda w: (w[5], w[6], w[7])):
        key = (w[5], w[6])
        if prev is not None and key != prev:
            out.append(' '.join(cur)); cur = []
        cur.append(w[4]); prev = key
    if cur:
        out.append(' '.join(cur))
    return '\n'.join(out) + ('\n' if out else '')


def strip(page_texts):
    """The pages of a document without its margin line numbers — the same objects when it has none. For the readers
    that take a page's text and words (`paper_extract.PageText`)."""
    cols = [margin_columns(list(pt.words)) for pt in page_texts]
    if not is_numbered([pt.words for pt in page_texts], cols):
        return page_texts
    out = []
    for pt, (_c, skip) in zip(page_texts, cols):
        if not skip:
            out.append(pt); continue
        words = [w for i, w in enumerate(pt.words) if i not in skip]
        out.append(pt._replace(text=text_from_words(words), words=words))
    return out


class Page:
    """One page: its body text (the words in reading order, one space between them, the margin numbers left
    out), where each line starts, and the line each character stands on."""

    def __init__(self, number, words, cols, skip, width):
        self.number = number
        self.columns = cols                                       # [{'side', 'lines': [(y, n)]}]
        self.column = cols[0]['lines'] if cols else []
        ns = [n for _y, n in self.column]
        steps = [b - a for a, b in zip(ns, ns[1:])]
        self.every = max(set(steps), key=steps.count) if steps else 1
        self._mid = width / 2.0
        self._mk = {}; self.first = None; self.last = None        # set by `Lines`: the line numbers this page can hold, from its neighbours
        body = sorted((w for i, w in enumerate(words) if i not in skip), key=lambda w: (w[5], w[6], w[7]))
        parts = []; self._y = []; self._x = []; self.breaks = set(); self.lines = []
        pos = 0; prev = None; line_start = 0; line_words = []
        for w in body:
            key = (w[5], w[6])
            if prev is not None and key != prev:
                self.lines.append((line_start, ' '.join(line_words)))
                self.breaks.add(pos)                              # a new line starts at this character
                line_words = []; line_start = pos + 1
            if parts:
                self._y.append(None); self._x.append(None); pos += 1
            parts.append(w[4]); self._y += [(w[1] + w[3]) / 2.0] * len(w[4]); self._x += [(w[0] + w[2]) / 2.0] * len(w[4]); pos += len(w[4])
            line_words.append(w[4]); prev = key
        if line_words:
            self.lines.append((line_start, ' '.join(line_words)))
        self.text = ' '.join(parts)
        self.lined = '\n'.join(t for _s, t in self.lines)
        # the page's own lines of text, by height, for each side: what the lines between two margin numbers are counted on
        self._rows = {}
        for side in ('left', 'right', 'all'):
            ys = sorted(y for y, x in zip(self._y, self._x) if y is not None and (side == 'all' or (x < self._mid) == (side == 'left')))
            rows = []
            for y in ys:
                if not rows or y - rows[-1] > SAME_LINE:
                    rows.append(y)
            self._rows[side] = rows

    def refs_heads(self):
        """Where a line of the page reads 'References' and nothing else: [character index]."""
        return [s for s, t in self.lines if _REFS_HEAD.match(t)]

    @property
    def refs_at(self):
        """The first such line of this page, or None (the document's reference list is `Lines.reference_list`)."""
        heads = self.refs_heads()
        return heads[0] if heads else None

    def _column_for(self, x):
        if len(self.columns) == 2 and x is not None:
            side = 'left' if x < self._mid else 'right'
            return next(c for c in self.columns if c['side'] == side), side
        return (self.columns[0], 'all') if self.columns else (None, 'all')

    def line_at(self, index):
        """(line number, on that line?) for the character at `index`, or (None, False) on a page with no margin
        numbers. The number is the margin's own when the word is level with one; between two numbered lines of a
        sparse margin it is counted on the page's lines of text; anywhere else it is the closest number, 'near'."""
        if not self.columns or not (0 <= index < len(self._y)):
            return None, False
        y, x = self._y[index], self._x[index]
        if y is None:                                             # the space before a word: the word's own line
            j = index + 1 if index + 1 < len(self._y) else index - 1
            y, x = self._y[j], self._x[j]
        col, side = self._column_for(x)
        rows, marks = self._marks(col, side)
        k = min(range(len(rows)), key=lambda r: abs(rows[r] - y)) if rows else None
        if k is not None and k in marks:
            return marks[k], True
        near = min(col['lines'], key=lambda t: abs(t[0] - y))[1]
        if k is None or not marks:
            return near, False
        lo = max((r for r in marks if r < k), default=None); hi = min((r for r in marks if r > k), default=None)
        gaps = sorted(b - a for a, b in zip(rows, rows[1:]))
        pitch = gaps[len(gaps) // 2] if gaps else 0.0
        run = lambda a, b: all(rows[i + 1] - rows[i] <= RUN * pitch for i in range(a, b))      # one unbroken run of lines of text
        if lo is not None and hi is not None and marks[hi] - marks[lo] == hi - lo:
            return marks[lo] + (k - lo), True                     # between two numbered lines with as many lines of text as the numbers say: counted
        ns = [n for _y, n in col['lines']]
        steps = [b - a for a, b in zip(ns, ns[1:])]
        every = max(set(steps), key=steps.count) if steps else 1
        # otherwise (a figure or blank lines between the two numbers, or past the margin's first or last number where
        # only every fifth is printed): counted from a numbered line the word's line follows on from without a break
        if lo is not None and run(lo, k) and (hi is not None or (every > 1 and k - lo < every)):
            n = marks[lo] + (k - lo)
            if (hi is None or n < marks[hi]) and (hi is not None or self.last is None or n <= self.last):
                return n, True
        if hi is not None and run(k, hi) and (lo is not None or (every > 1 and hi - k < every)):
            n = marks[hi] - (hi - k)
            if (lo is None or n > marks[lo]) and n >= max(1, (self.first or 1) if lo is None else 1):
                return n, True
        return near, False                                        # a footnote under the last numbered line, a running head, a page number

    def _marks(self, col, side):
        """(the lines of text on that side by height, {line of text: the margin number level with it})."""
        key = (id(col), side)
        if key not in self._mk:
            rows = self._rows[side]; best = {}
            for my, n in col['lines']:
                if not rows:
                    break
                r = min(range(len(rows)), key=lambda q: abs(rows[q] - my))
                d = abs(rows[r] - my)
                if d <= 2 * SAME_LINE and (r not in best or d < best[r][0]):
                    best[r] = (d, n)
            self._mk[key] = (rows, {r: n for r, (_d, n) in best.items()})
        return self._mk[key]

    def edge_lines(self):
        """(the number of the page's first line of text, of its last) as the margin gives or implies them — None where
        the page has two columns of numbers or none."""
        if len(self.columns) != 1:
            return None, None
        rows, marks = self._marks(self.columns[0], 'all')
        if not marks:
            return None, None
        lo, hi = min(marks), max(marks)
        return marks[lo] - lo, marks[hi] + (len(rows) - 1 - hi)


class Lines:
    """A .pdf's pages with the line each word stands on. `numbered` says whether the document prints line numbers."""

    def __init__(self, path):
        from pxrd_review import paper_extract as PE
        pts = PE._page_texts_raw(path)
        raw = [(list(pt.words), margin_columns(list(pt.words)), float(getattr(pt, 'w', 0) or 0)) for pt in pts]
        self.numbered = is_numbered([w for w, _c, _x in raw], [c for _w, c, _x in raw])
        self.pages = [Page(i + 1, words, cols if self.numbered else [], skip if self.numbered else set(),
                           width or max((w[2] for w in words), default=600.0))
                      for i, (words, (cols, skip), width) in enumerate(raw)]
        self._flat = None
        # a page's lines run from the page before's last number to the page after's first: what stands under the last
        # numbered line of a sparse margin is a line of text only while the next page has not already counted it
        nums = [[n for c in p.columns for _y, n in c['lines']] for p in self.pages]
        for i, p in enumerate(self.pages):
            before = next((max(nums[j]) for j in range(i - 1, -1, -1) if nums[j]), None)
            after = next((min(nums[j]) for j in range(i + 1, len(nums)) if nums[j]), None)
            if nums[i] and before is not None and before < min(nums[i]):
                p.first = before + 1
            if nums[i] and after is not None and after > max(nums[i]):
                nxt = next(self.pages[j] for j in range(i + 1, len(nums)) if nums[j])
                head = nxt.edge_lines()[0]                        # the next page's first line of text, counted back from its first number
                p.last = head - 1 if head is not None and max(nums[i]) <= head - 1 < after else after - 1

    def span(self):
        """(first, last) line number printed, or None."""
        ns = [n for p in self.pages for c in p.columns for _y, n in c['lines']]
        return (min(ns), max(ns)) if ns else None

    def reference_list(self):
        """(page index, character index) where the reference list starts — the LAST line of the document that reads
        'References' alone (a table's column of that name comes earlier) — or None."""
        last = None
        for i, p in enumerate(self.pages):
            for s in p.refs_heads():
                last = (i, s)
        return last

    def body_units(self):
        """[(page, text, start)] — the text outside the reference list: everything before its heading, and what follows
        the list again from the first caption or heading after it (a manuscript's tables and captions stand there)."""
        ref = self.reference_list()
        out = []; inside = False
        for i, p in enumerate(self.pages):
            if ref is None or i < ref[0]:
                out.append((p, p.text, 0)); continue
            a = ref[1] if i == ref[0] else -1
            if i == ref[0]:
                if a > 0:
                    out.append((p, p.text[:a], 0))
                inside = True
            if inside:
                nxt = next((s for s, t in p.lines if s > a and _RESUME.match(t) and not _REFS_HEAD.match(t)), None)
                if nxt is None:
                    continue
                inside = False
                out.append((p, p.text[nxt:], nxt))
            else:
                out.append((p, p.text, 0))
        return out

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
        word broken at a line's end, the kind of dash and accents are not held against the match. A bare number is
        found as a whole number only: '2.356' is not in '12.3567'."""
        key = re.sub(r'\s+', '', _fold(words or ''))
        if len(key) < 2:
            return []
        out = []
        if re.fullmatch(r'[\d.,]+', key):
            rx = re.compile(r'(?<![\d.,])%s(?![\d]|[.,]\d)' % re.escape(key))
            for p in self.pages:
                for m in rx.finditer(p.text):
                    if len(out) < limit:
                        out.append((p.number,) + p.line_at(m.start()))
            return out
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
    try:
        L = Lines(a.manuscript)
    except Exception as e:                                        # a file that is no .pdf, or one MuPDF cannot open
        raise SystemExit('pxrd lines: %s could not be read as a .pdf (%s)' % (a.manuscript, str(e)[:120]))
    pages = [p for p in L.pages if p.columns]
    if not L.numbered:
        print('no margin line numbers found in %d pages — places are given by page' % len(L.pages))
    else:
        lo, hi = L.span()
        both = any(len(p.columns) == 2 for p in pages)
        print('line numbers %d–%d on %d of %d pages%s%s' % (lo, hi, len(pages), len(L.pages),
              ' (every %s line numbered)' % {5: 'fifth', 10: 'tenth'}.get(pages[0].every, '%dth' % pages[0].every) if pages[0].every > 1 else '',
              ' — a column in each margin: a word takes the one on its side of the page' if both else ''))
    for w in a.words:
        got = L.find(w, limit=20)
        print('  ‘%s’: %s' % (w, places(got, most=20) if got else 'not found'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
