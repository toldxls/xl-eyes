"""The reflections a .cif carries, asked about the model's symmetry (`pxrd hkl <structure.cif> [--no-fcalc]`).

A SHELXL .cif embeds the intensities the structure was refined against (`_shelx_hkl_file`, HKLF 4), usually
unmerged, and they can say what the coordinates cannot: whether the symmetry the model was refined in is the
crystal's. Five tests, each from the data and the cell alone unless said otherwise:

  merging     Rint in the model's own Laue group, beside the value the .cif states;
  operations  every symmetry operation the LATTICE allows, exact or nearly so (a monoclinic cell with β near
              90° nearly allows the orthorhombic ones), tested on the intensities: R between each reflection and
              its image. An operation of the crystal gives an R like Rint; one that is not gives 0.5 or more. That
              names the unique axis, and shows a symmetry the model does not use. The lattice is searched on its
              PRIMITIVE cell, so a centred cell's operations with halves in them are found. For an operation the
              model lacks, the model's own atoms are asked too: how many of them obey it.
  conditions  the classes of reflections a lattice centring, a glide plane or a screw axis would forbid — are
              they absent? Set against what the model's space group requires (worked out from the group over the
              range of indices measured, whether or not the list still holds them): a required class that is
              observed speaks against the group, an absent class it does not require speaks for more symmetry.
              The hhl classes of trigonal, tetragonal and cubic groups and the d-glides are not among those tested.
  statistics  ⟨|E² − 1|⟩ (0.968 centrosymmetric, 0.736 non-centrosymmetric; twinning by merohedry lowers it).
  the model   structure factors computed from the atoms (no anomalous scattering, no extinction: on published
              structures this R1 is typically 1.4 times the refinement's), beside the .cif's own R1; and for each
              lattice operation that is not the model's — both senses of a three-, four- or six-fold — the twin
              fraction that fits best and what it does to R1.

The list is taken as the refinement took it: a matrix on the .res's HKLF line re-indexes it first.

Information, every line: a reviewer weighs it. Nothing is refined here, and a twin fraction fitted on fixed atoms
is a sign to follow up, not a result. What the twin test cannot see: a twin by inversion (Friedel mates are joined
here; the Flack parameter is its measure), and a twin whose law is not an operation of the lattice (reticular and
non-merohedral twins). HKLF 5 data (overlapping twin domains listed by batch) are described and not tested.
"""
import re, sys, math, argparse, os
from fractions import Fraction

ABSENT_SIGMA = 2.0       # a class is absent when its mean I/σ is at most this …
ABSENT_SHARE = 0.10      # … and at most this share of it stands above 3σ
PRESENT_SIGMA = 5.0      # a class is present when its mean I/σ is at least this, or …
PRESENT_SHARE = 0.30     # … this share of it stands above 3σ (a class of `SHARE_MIN` reflections or more: in a handful, two say nothing)
SHARE_MIN = 20
MIN_CLASS = 5            # reflections a class needs before anything is said of it
OP_LEN = 0.03            # a lattice operation: lengths kept within this (relative) …
OP_ANG = 8.0             # … and angles within this many degrees (the cell 4° from obeying it) — loose on purpose, to catch a near symmetry
EQUIVALENT = 0.15        # R between a reflection and its image at or under this: the operation is the crystal's
BROKEN = 2.5             # an operation of the model whose R is this many times Rint (and over 2 × EQUIVALENT) is not obeyed
MAX_FCALC = 6000         # reflections the structure factors are computed for (the lowest angles first)
TWIN_FRACTION = 0.05     # a second domain is said to fit from this fraction on, when R1 falls by …
TWIN_GAIN = 0.01         # … at least this much and …
TWIN_RATIO = 0.90        # … to at most this share of what it was
NOT_REPRODUCED = 3.0     # the model's R1 this many times the .cif's (and above 0.20) with no twin law explaining it: the list is not this model's
SHELLS = 20
BOX = 6                  # indices to ±BOX when a class is worked out from the group


# ----------------------------------------------------------------------------- reading
def _hklf(st):
    """(n, matrix or None) from the .res's HKLF line: 'HKLF 4 1 r11 … r33' re-indexes the list as it is read."""
    res = st.block['items'].get('_shelx_res_file') or ''
    m = re.search(r'^\s*HKLF\s+(-?\d+)([^\n]*)', res, re.M | re.I)
    if not m:
        return 4, None
    nums = []
    for tok in m.group(2).split():
        try:
            nums.append(float(tok))
        except ValueError:
            break
    M = None
    if len(nums) >= 10:
        M = tuple(tuple(nums[1 + 3 * i + j] for j in range(3)) for i in range(3))
        if all(abs(M[i][j] - (1 if i == j else 0)) < 1e-6 for i in range(3) for j in range(3)):
            M = None
    return int(m.group(1)), M


def apply_op(M, hkl):
    """h′ = M·h as whole numbers, or None when the image is no reflection (a matrix with halves on an index it does not fit)."""
    v = [M[r][0] * hkl[0] + M[r][1] * hkl[1] + M[r][2] * hkl[2] for r in range(3)]
    if any(abs(x - round(x)) > 1e-4 for x in v):
        return None
    return (int(round(v[0])), int(round(v[1])), int(round(v[2])))


def read_reflections(st):
    """([(h, k, l, I, σ)], note) — the intensities a .cif embeds: SHELX's HKLF 4 list (`_shelx_hkl_file`; fixed
    columns, read as such where numbers run together), re-indexed by the matrix of the HKLF line when it has one, or
    a `_refln_` loop of F² and its σ. ([], why) when there are none."""
    from pxrd_review import bv_check as B
    items = st.block['items']
    hklf, matrix = _hklf(st)
    text = items.get('_shelx_hkl_file')
    rows = []
    if text and text.strip() not in ('?', '.'):
        if abs(hklf) == 5:
            return [], 'the list is HKLF 5 (overlapping twin domains by batch number): its reflections are not single intensities'
        unread = 0
        for ln in text.split('\n'):
            if not ln.strip():
                continue
            got = None
            toks = ln.split()
            if len(toks) >= 5:
                try:
                    got = (int(toks[0]), int(toks[1]), int(toks[2]), float(toks[3]), float(toks[4]))
                except ValueError:
                    got = None
            if got is None:                                       # (3I4, 2F8.2) with numbers run together: '   3   4   5123456.7 1234.50'
                fix = ln.rstrip().rjust(28)                       # a reader that dropped the leading blanks: the columns count from the right
                try:
                    got = (int(fix[0:4]), int(fix[4:8]), int(fix[8:12]), float(fix[12:20]), float(fix[20:28]))
                except ValueError:
                    got = None
            if got is None:
                unread += 1                                       # counted and said: a line dropped in silence once hid everything after it
                continue
            if got[0] == got[1] == got[2] == 0:
                break                                             # the terminator: anything after it is not data
            rows.append(got)
        if not rows:
            return [], 'the embedded list holds no reflection that could be read'
        notes = []
        if abs(hklf) == 3:
            rows = [(h, k, l, f * f, 2 * abs(f) * s) for h, k, l, f, s in rows]
            notes.append('HKLF 3: the list holds F, not F² — squared here')
        if matrix:
            moved = [(apply_op(matrix, (h, k, l)), i, s) for h, k, l, i, s in rows]
            lost = sum(1 for q, _i, _s in moved if q is None)
            rows = [(q[0], q[1], q[2], i, s) for q, i, s in moved if q is not None]
            notes.append('re-indexed by the matrix of the HKLF line (%s)%s' % (' / '.join(' '.join('%g' % x for x in r) for r in matrix),
                                                                               ', %d reflections with no whole indices after it left out' % lost if lost else ''))
        if unread:
            notes.append('%d line%s of the list could not be read' % (unread, '' if unread == 1 else 's'))
        return rows, '; '.join(notes)
    tags, loop = B._loop(st.block, '_refln_index_h')
    if loop:
        col = lambda t: B._col(tags, loop, t, '')
        meas = '_refln_f_squared_meas' if '_refln_f_squared_meas' in tags else None
        sig = '_refln_f_squared_sigma' if '_refln_f_squared_sigma' in tags else None
        if meas and sig:
            for h, k, l, i, s in zip(col('_refln_index_h'), col('_refln_index_k'), col('_refln_index_l'), col(meas), col(sig)):
                try:
                    rows.append((int(h), int(k), int(l), float(i.split('(')[0]), float(s.split('(')[0])))
                except ValueError:
                    continue
            if rows:
                return rows, 'a _refln loop of merged F² (one value a reflection: no Rint from it)'
    return [], 'the .cif embeds no reflection list (_shelx_hkl_file)'


def friedel(hkl):
    """The reflection or its Friedel mate, whichever is the larger tuple: one key for both."""
    neg = (-hkl[0], -hkl[1], -hkl[2])
    return hkl if hkl >= neg else neg


def merge(rows):
    """{hkl: (mean I, σ of the mean, measurements)} with Friedel mates as one reflection."""
    acc = {}
    for h, k, l, i, s in rows:
        key = friedel((h, k, l))
        a = acc.setdefault(key, [0.0, 0.0, 0])
        a[0] += i; a[1] += s * s; a[2] += 1
    return {key: (a[0] / a[2], math.sqrt(a[1]) / a[2], a[2]) for key, a in acc.items()}


def _rots(st):
    out = []
    for rot, _tr in st.ops:
        r = tuple(tuple(int(round(rot[i][j])) for j in range(3)) for i in range(3))
        if r not in out:
            out.append(r)
    return out


def laue_merge(rows, rots):
    """{class representative: (mean I, σ of the mean, measurements)} over the classes of the Laue group."""
    from pxrd_review.powder_calc import _canon
    acc = {}
    for h, k, l, i, s in rows:
        a = acc.setdefault(_canon(rots, (h, k, l)), [0.0, 0.0, 0])
        a[0] += i; a[1] += s * s; a[2] += 1
    return {key: (a[0] / a[2], math.sqrt(a[1]) / a[2], a[2]) for key, a in acc.items()}


def rint(rows, rots):
    """(Rint, classes measured more than once, measurements in them) under a Laue group given by its rotations:
    Σ|I − ⟨I⟩| / Σ I over the classes of equivalents."""
    from pxrd_review.powder_calc import _canon
    cls = {}
    for h, k, l, i, _s in rows:
        cls.setdefault(_canon(rots, (h, k, l)), []).append(i)
    num = den = 0.0; n_cls = n_meas = 0
    for vals in cls.values():
        if len(vals) < 2:
            continue
        mean = sum(vals) / len(vals)
        num += sum(abs(v - mean) for v in vals); den += sum(vals); n_cls += 1; n_meas += len(vals)
    return (num / den if den > 0 else None), n_cls, n_meas


# ----------------------------------------------------------------------------- the lattice's operations
def _matmul(A, Bm):
    return tuple(tuple(sum(A[i][k] * Bm[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _tidy(M):
    """Whole numbers as whole numbers, halves and thirds as themselves: the arithmetic through a centred cell's
    primitive axes leaves 0.9999999 and 0.3333334."""
    def one(x):
        f = Fraction(x).limit_denominator(12)
        if abs(float(f) - x) > 1e-5:
            return x
        return int(f) if f.denominator == 1 else float(f)
    return tuple(tuple(one(x) for x in r) for r in M)


def _same(A, Bm, tol=1e-6):
    return all(abs(A[i][j] - Bm[i][j]) <= tol for i in range(3) for j in range(3))


_I3 = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def describe(M):
    """(order, axis [u, v, w]) of a lattice operation given as the new axes on the old (rows of M). An improper one
    is described by its proper part: on intensities, with Friedel's law, a mirror is the two-fold normal to it."""
    from pxrd_review.compare import _det
    P = M if _det(M) > 0 else tuple(tuple(-x for x in r) for r in M)
    order = 1; Q = P
    while not _same(Q, _I3) and order < 7:
        Q = _matmul(Q, P); order += 1
    C = tuple(tuple(P[j][i] for j in range(3)) for i in range(3))     # how coordinates turn: the transpose
    axis = None
    for size in (1, 2, 3):
        rng = range(-size, size + 1)
        for u in rng:
            for v in rng:
                for w in rng:
                    if (u, v, w) == (0, 0, 0) or max(abs(u), abs(v), abs(w)) != size:
                        continue
                    img = tuple(C[i][0] * u + C[i][1] * v + C[i][2] * w for i in range(3))
                    if all(abs(img[i] - (u, v, w)[i]) < 1e-6 for i in range(3)):
                        cand = (u, v, w) if (u, v, w) > (-u, -v, -w) else (-u, -v, -w)
                        if axis is None or (sum(map(abs, cand)), [-x for x in cand]) < (sum(map(abs, axis)), [-x for x in axis]):
                            axis = cand
        if axis:
            break
    return order, axis


def lattice_operations(st):
    """[{'M', 'order', 'axis', 'own', 'dlen', 'dang'}] — the operations the lattice allows within `OP_LEN` / `OP_ANG`,
    one for each axis and order, identity and inversion left out. Searched on the PRIMITIVE cell and carried back to
    the conventional axes (a centred lattice's operations may have halves in them: M then acts on the indices the
    centring allows). 'own': it is an operation of the model's Laue group. 'dlen' / 'dang': how far the cell is from
    obeying it (relative length, degrees between the cell and its image — twice the departure of one angle)."""
    from pxrd_review import compare as C, lattice as LT
    cell = tuple(st.cell)
    P = C.primitive_basis(st)
    Pinv = C._inverse(P)
    prim = LT._cell_of(LT._transform(LT._metric(cell), P))
    own = []
    for r in _rots(st):
        t = tuple(tuple(r[j][i] for j in range(3)) for i in range(3))
        own.append(t); own.append(tuple(tuple(-x for x in row) for row in t))
    out = {}
    for _misfit, Mp in C.lattice_maps(prim, prim, 1, OP_LEN, OP_ANG):
        M = _tidy(_matmul(_matmul(Pinv, Mp), P))                  # conventional axes: P⁻¹ · M′ · P
        order, axis = describe(M)
        if order == 1 or axis is None or order > 6:
            continue
        new = LT._cell_of(LT._transform(LT._metric(cell), M))
        dlen = max(abs(new[i] - cell[i]) / cell[i] for i in range(3)); dang = max(abs(new[i] - cell[i]) for i in (3, 4, 5))
        is_own = any(_same(M, o) for o in own)
        key = (order, axis)
        if key not in out or (is_own and not out[key]['own']):
            out[key] = {'M': M, 'order': order, 'axis': axis, 'own': is_own, 'dlen': dlen, 'dang': dang}
    return sorted(out.values(), key=lambda o: (not o['own'], o['dang'] + 100 * o['dlen'], o['order'], o['axis']))


def op_agreement(merged, M):
    """(R, pairs) — Σ|I(h) − I(h′)| / Σ ½(I(h) + I(h′)) over the reflections whose image h′ = M·h was measured too
    and is another reflection."""
    num = den = 0.0; n = 0
    for hkl, (i, _s, _n) in merged.items():
        img = apply_op(M, hkl)
        if img is None:
            continue
        img = friedel(img)
        if img <= hkl:                                            # itself, or the pair already counted from the other side
            continue
        other = merged.get(img)
        if other is None:
            continue
        num += abs(i - other[0]); den += 0.5 * (i + other[0]); n += 1
    return (num / den if den > 0 else None), n


def atoms_obey(st, M, tol=0.3):
    """(atoms that land on an atom of their element, atoms, rms Å) when the model is turned by the lattice operation M
    and laid back on itself with the best origin."""
    from pxrd_review import compare as C
    atoms = C.atoms_of(st)
    mt = C._Matcher(tuple(st.cell), atoms, tol)
    P = C._inverse_transpose(M)
    moved = [(el, [x % 1.0 for x in C._mul(P, p)], o, lab) for el, p, o, lab in atoms]
    best = C.best_origin(moved, atoms, mt)
    if not best:
        return 0, len(atoms), None
    return len(best['pairs']), len(atoms), best['rms']


# ----------------------------------------------------------------------------- reflection conditions
def _odd(n):
    return n % 2 != 0


# (label, the zone the condition belongs to, the class that would be absent, what forbids it)
CONDITIONS = [
    ('hkl, k+l odd', lambda h, k, l: True, lambda h, k, l: _odd(k + l), 'an A-centred lattice'),
    ('hkl, h+l odd', lambda h, k, l: True, lambda h, k, l: _odd(h + l), 'a B-centred lattice'),
    ('hkl, h+k odd', lambda h, k, l: True, lambda h, k, l: _odd(h + k), 'a C-centred lattice'),
    ('hkl, h+k+l odd', lambda h, k, l: True, lambda h, k, l: _odd(h + k + l), 'a body-centred lattice'),
    ('hkl, h k l of mixed parity', lambda h, k, l: True, lambda h, k, l: len({h % 2, k % 2, l % 2}) > 1, 'a face-centred lattice'),
    ('hkl, −h+k+l ≠ 3n', lambda h, k, l: True, lambda h, k, l: (-h + k + l) % 3 != 0, 'a rhombohedral lattice (obverse)'),
    ('0kl, k odd', lambda h, k, l: h == 0, lambda h, k, l: _odd(k), 'a b-glide normal to a'),
    ('0kl, l odd', lambda h, k, l: h == 0, lambda h, k, l: _odd(l), 'a c-glide normal to a'),
    ('0kl, k+l odd', lambda h, k, l: h == 0, lambda h, k, l: _odd(k + l), 'an n-glide normal to a'),
    ('h0l, h odd', lambda h, k, l: k == 0, lambda h, k, l: _odd(h), 'an a-glide normal to b'),
    ('h0l, l odd', lambda h, k, l: k == 0, lambda h, k, l: _odd(l), 'a c-glide normal to b'),
    ('h0l, h+l odd', lambda h, k, l: k == 0, lambda h, k, l: _odd(h + l), 'an n-glide normal to b'),
    ('hk0, h odd', lambda h, k, l: l == 0, lambda h, k, l: _odd(h), 'an a-glide normal to c'),
    ('hk0, k odd', lambda h, k, l: l == 0, lambda h, k, l: _odd(k), 'a b-glide normal to c'),
    ('hk0, h+k odd', lambda h, k, l: l == 0, lambda h, k, l: _odd(h + k), 'an n-glide normal to c'),
    ('h00, h odd', lambda h, k, l: k == 0 and l == 0, lambda h, k, l: _odd(h), 'a 2₁ axis along a'),
    ('0k0, k odd', lambda h, k, l: h == 0 and l == 0, lambda h, k, l: _odd(k), 'a 2₁ axis along b'),
    ('00l, l odd', lambda h, k, l: h == 0 and k == 0, lambda h, k, l: _odd(l), 'a 2₁, 4₂ or 6₃ axis along c'),
    ('00l, l ≠ 3n', lambda h, k, l: h == 0 and k == 0, lambda h, k, l: l % 3 != 0, 'a 3₁ or 6₂ axis along c'),
    ('00l, l ≠ 4n', lambda h, k, l: h == 0 and k == 0, lambda h, k, l: l % 4 != 0, 'a 4₁ axis along c'),
]


def _class_indices(zone, cls, reach):
    """The reflections of a class within ±reach on each index (Friedel mates once)."""
    rng = range(-reach, reach + 1)
    return [q for q in ((h, k, l) for h in rng for k in rng for l in rng) if q != (0, 0, 0) and q == friedel(q) and zone(*q) and cls(*q)]


def conditions(merged, ops, twin_law=None):
    """[{'label', 'means', 'n', 'mean', 'strong', 'state', 'required', 'implied', 'twin'}] — each class a symmetry
    element would forbid. 'required': the model's operators forbid the whole class — worked out from the GROUP over
    the indices to ±`BOX`, not from what the list still holds (absences are often removed at data reduction, and a
    list without them proves nothing). 'state' is 'absent' / 'present' / 'weak' from the measured reflections, or
    'not listed' when fewer than `MIN_CLASS` of the class were measured. 'implied': an absent class that only repeats
    a centring the data show (0kl, k odd under a C-centred lattice is no glide of its own). 'twin': the refined twin
    law puts allowed reflections on this class, so intensity there is the second domain's."""
    from pxrd_review import symops as SO
    reach = max(2, min(BOX, max((max(abs(x) for x in q) for q in merged), default=BOX)))
    out = []
    for label, zone, cls, means in CONDITIONS:
        box = _class_indices(zone, cls, reach)
        required = bool(box) and all(SO.absent(ops, q) for q in box)
        got = [(q, i / s) for q, (i, s, _n) in merged.items() if s > 0 and zone(*q) and cls(*q)]
        if len(got) < MIN_CLASS:
            if required:
                out.append({'label': label, 'means': means, 'n': len(got), 'mean': None, 'strong': None, 'state': 'not listed', 'required': True, 'implied': False, 'twin': False, 'box': box})
            continue
        mean = sum(x for _h, x in got) / len(got)
        strong = sum(1 for _h, x in got if x > 3.0) / float(len(got))
        state = ('absent' if mean <= ABSENT_SIGMA and strong <= ABSENT_SHARE else
                 'present' if mean >= PRESENT_SIGMA or (len(got) >= SHARE_MIN and strong >= PRESENT_SHARE) else 'weak')
        twin = False
        if twin_law is not None and required and state != 'absent':
            imgs = [apply_op(twin_law, q) for q, _x in got[:200]]
            twin = any(q is not None and not SO.absent(ops, q) for q in imgs)
        out.append({'label': label, 'means': means, 'n': len(got), 'mean': mean, 'strong': strong, 'state': state, 'required': required, 'implied': False, 'twin': twin, 'box': box})
    # an absent class the group does not require may only repeat a centring the data show: every reflection of it is one
    # the centring forbids. Only THAT part is no finding of its own — a glide beside the centring still is.
    lattice = [c for c in out if c['label'].startswith('hkl') and c['state'] == 'absent']
    for c in out:
        if c['label'].startswith('hkl') or c['state'] != 'absent' or c['required']:
            continue
        for L in lattice:
            cls_L = next(k for lab, _z, k, _m in CONDITIONS if lab == L['label'])
            if c['box'] and all(cls_L(*q) for q in c['box']):
                c['implied'] = True; break
    for c in out:
        c.pop('box', None)
    return out


# ----------------------------------------------------------------------------- statistics, structure factors
def _inv_d2(Gs, hkl):
    return sum(hkl[i] * Gs[i][j] * hkl[j] for i in range(3) for j in range(3))


def e_statistic(st, rows):
    """⟨|E² − 1|⟩ over the reflections the model's group allows, one value a class of its Laue group (copies of one
    reflection in a shell pull the statistic down), E² = I / ⟨I⟩ of its resolution shell; None with too few."""
    from pxrd_review import symops as SO, powder_calc as PC
    Gs = PC._inv3(st.G)
    data = sorted((_inv_d2(Gs, q), i) for q, (i, _s, _n) in laue_merge(rows, _rots(st)).items() if not SO.absent(st.ops, q))
    if len(data) < 200:
        return None
    size = max(10, len(data) // SHELLS); tot = 0.0; n = 0
    for a in range(0, len(data), size):
        shell = data[a:a + size]
        mean = sum(i for _d, i in shell) / len(shell)
        if mean <= 0 or len(shell) < 5:
            continue
        tot += sum(abs(i / mean - 1.0) for _d, i in shell); n += len(shell)
    return tot / n if n else None


def fcalc2(st, hkls):
    """{hkl: |F|² from the model} — the atoms of the cell with their occupancies and displacement factors, neutral-atom
    scattering, no anomalous term."""
    from pxrd_review import powder_calc as PC
    atoms, Gs = PC.atoms_of(st)
    coefs = {}
    for at in atoms:
        coefs.setdefault(id(at.coef), at.coef)
    out = {}
    two_pi = 2.0 * math.pi
    for hkl in hkls:
        h, k, l = hkl
        s2 = _inv_d2(Gs, hkl) / 4.0
        f = {key: PC.f_of(c, s2) for key, c in coefs.items()}
        re_ = im = 0.0
        for at in atoms:
            if at.beta is not None:
                b = at.beta
                T = math.exp(-(h * h * b[0][0] + k * k * b[1][1] + l * l * b[2][2] + 2 * (h * k * b[0][1] + h * l * b[0][2] + k * l * b[1][2])))
            elif at.biso:
                T = math.exp(-at.biso * s2)
            else:
                T = 1.0
            amp = at.occ * f[id(at.coef)] * T
            ph = two_pi * (h * at.frac[0] + k * at.frac[1] + l * at.frac[2])
            re_ += amp * math.cos(ph); im += amp * math.sin(ph)
        out[hkl] = re_ * re_ + im * im
    return out


def _r1(io, so, calc):
    num = dd = 0.0; n = 0
    for o, s, c in zip(io, so, calc):
        if o > 2.0 * s and o > 0:
            num += abs(math.sqrt(o) - math.sqrt(max(c, 0.0))); dd += math.sqrt(o); n += 1
    return (num / dd if dd > 0 else None), n


def twin_laws(st, ops_found, probes):
    """The twin laws to try: each lattice operation that is not the model's, and for a three-, four- or six-fold its
    other sense too — one of every set that differ only by an operation of the model (they are one law)."""
    from pxrd_review import powder_calc as PC
    rots = _rots(st)
    out = []; seen = set()
    for o in ops_found:
        if o['own']:
            continue
        variants = [(o['M'], '')]
        if o['order'] > 2:
            inv = o['M']
            for _ in range(o['order'] - 2):
                inv = _matmul(inv, o['M'])
            variants.append((_tidy(inv), ', the other sense'))
        for M, sense in variants:
            imgs = [apply_op(M, q) for q in probes]
            key = tuple(PC._canon(rots, q) if q is not None else None for q in imgs)
            if key in seen:
                continue
            seen.add(key)
            out.append({'op': o, 'M': M, 'sense': sense})
    return out


def model_tests(st, rows, ops_found, limit=MAX_FCALC):
    """Structure factors from the model -> {'n', 'r1', 'n_r1' (on the data merged in the model's Laue group: what a
    refinement's R1 is), 'capped', 'twins': [{'op', 'sense', 'fraction', 'r_before', 'r_after', 'fits'}]}. The twin
    fits are made on the data with only Friedel mates joined: merged in the model's Laue group first, a law that does
    not commute with that group has its two domains averaged together and its fraction comes out low."""
    from pxrd_review import powder_calc as PC, symops as SO
    rots = _rots(st); Gs = PC._inv3(st.G)
    lm = {q: v for q, v in laue_merge(rows, rots).items() if not SO.absent(st.ops, q)}
    keys = sorted(lm, key=lambda q: _inv_d2(Gs, q))
    capped = len(keys) > limit
    keys = keys[:limit]
    fm = {q: v for q, v in merge(rows).items() if not SO.absent(st.ops, q)}
    fkeys = sorted(fm, key=lambda q: _inv_d2(Gs, q))[:limit]
    laws = twin_laws(st, ops_found, [q for q in fkeys if sum(map(abs, q)) >= 3][:12])
    need = set(keys); images = {}
    for q in fkeys:
        need.add(PC._canon(rots, q))
    for li, law in enumerate(laws):
        for q in fkeys:
            img = apply_op(law['M'], q)
            c = PC._canon(rots, img) if img is not None else None
            images[(li, q)] = c
            if c is not None:
                need.add(c)
    fc = fcalc2(st, need)
    io = [lm[q][0] for q in keys]; so = [lm[q][1] for q in keys]; ic = [fc[q] for q in keys]
    den = sum(c * c for c in ic)
    if den <= 0:
        return None
    scale = sum(o * c for o, c in zip(io, ic)) / den              # least squares on F²
    base, n_r1 = _r1(io, so, [scale * c for c in ic])
    res = {'n': len(keys), 'r1': base, 'n_r1': n_r1, 'capped': capped, 'twins': []}
    fo = [fm[q][0] for q in fkeys]; fs = [fm[q][1] for q in fkeys]; f1 = [fc[PC._canon(rots, q)] for q in fkeys]
    a11 = sum(c * c for c in f1)
    if a11 <= 0:
        return res
    s0 = sum(o * c for o, c in zip(fo, f1)) / a11
    before, _n = _r1(fo, fs, [s0 * c for c in f1])
    for li, law in enumerate(laws):
        f2 = [fc[images[(li, q)]] if images[(li, q)] is not None else c for q, c in zip(fkeys, f1)]
        # I = p·Fc²(h) + q·Fc²(h′): two linear parameters; the twin fraction is q / (p + q)
        a12 = sum(c * t for c, t in zip(f1, f2)); a22 = sum(t * t for t in f2)
        b1 = sum(x * c for x, c in zip(fo, f1)); b2 = sum(x * t for x, t in zip(fo, f2))
        det = a11 * a22 - a12 * a12
        if det <= 1e-9 * a11 * a22:
            continue                                              # the image has the model's own intensities: the operation is the model's in effect
        p = (b1 * a22 - b2 * a12) / det; q_ = (a11 * b2 - a12 * b1) / det
        frac = q_ / (p + q_) if (p + q_) > 0 else 0.0
        if not (0.0 < frac <= 0.5):
            frac = 0.0 if frac <= 0 else 0.5
            p, q_ = (s0, 0.0) if frac == 0.0 else ((b1 + b2) / (a11 + 2 * a12 + a22),) * 2
        after, _n = _r1(fo, fs, [p * c + q_ * t for c, t in zip(f1, f2)])
        res['twins'].append({'op': law['op'], 'sense': law['sense'], 'fraction': frac, 'r_before': before, 'r_after': after, 'fits': False})
    good = [t for t in res['twins'] if t['r_after'] is not None and before is not None and t['fraction'] >= TWIN_FRACTION
            and before - t['r_after'] >= TWIN_GAIN and t['r_after'] <= TWIN_RATIO * before]
    if good:
        best = min(t['r_after'] for t in good)
        for t in good:
            t['fits'] = 'best' if t['r_after'] <= best + 1e-9 else ('as well' if t['r_after'] <= best + 0.003 else False)
    return res


def model_r1(st, rows, limit=MAX_FCALC):
    """(R1, reflections above 2σ) of a model against a list of (h, k, l, I, σ) on ITS axes, merged in its Laue group."""
    m = model_tests(st, rows, [], limit)
    return (m['r1'], m['n_r1']) if m else (None, 0)


def reindex(rows, M, inverse=False):
    """The rows on other axes: h′ = M·h for new axes = M·old; `inverse` goes back. Either way only the reflections
    whose indices come out whole are kept (all of them unless one cell is a multiple, or a centred form, of the other)."""
    if inverse:
        from pxrd_review.compare import _inverse
        M = _inverse(M)
    out = []
    for h, k, l, i, s in rows:
        q = apply_op(M, (h, k, l))
        if q is not None:
            out.append((q[0], q[1], q[2], i, s))
    return out


# ----------------------------------------------------------------------------- the report
def _op_name(o):
    return '%s along [%d %d %d]' % ({2: 'two-fold', 3: 'three-fold', 4: 'four-fold', 6: 'six-fold'}.get(o['order'], '%d-fold' % o['order']), *o['axis'])


def _cell_words(o):
    """How far the cell is from obeying the operation: half the angle between the cell and its image (β = 91° is 1° from
    the two-fold it nearly has, though its image has β = 89°)."""
    if o['dang'] < 0.05 and o['dlen'] < 0.0005:
        return 'the cell obeys it'
    return 'the cell is %s from it' % ' and '.join(x for x in (('%.2f°' % (o['dang'] / 2.0)) if o['dang'] >= 0.05 else '', ('%.1f %% in length' % (100 * o['dlen'])) if o['dlen'] >= 0.0005 else '') if x)


def _num(st, tag):
    from pxrd_review import bv_check as B
    v = st.block['items'].get(tag)
    return B._num(v) if v is not None else None


def analyse(st, fcalc=True):
    """Every test on one structure -> a dict (see `lines`), or {'why': …} when the .cif has no usable list."""
    rows, note = read_reflections(st)
    if not rows:
        return {'why': note or 'the .cif embeds no reflection list that could be read'}
    merged = merge(rows)
    rots = _rots(st)
    r, n_cls, n_meas = rint(rows, rots)
    ops = lattice_operations(st)
    for o in ops:
        o['r'], o['pairs'] = op_agreement(merged, o['M'])
        if not o['own']:
            try:
                o['atoms'] = atoms_obey(st, o['M'])
            except Exception:
                o['atoms'] = None
    refined = None
    try:
        from pxrd_review import cif_audit as CA
        rm = CA.res_model(st) or {}
        if rm.get('twin'):
            refined = (rm['twin'][0], [b for b in (rm.get('basf') or [])])
    except Exception:
        pass
    law = None
    if refined and not all(abs(refined[0][i][j] - (-1 if i == j else 0)) < 1e-6 for i in range(3) for j in range(3)):
        law = refined[0]                                          # an inversion twin moves no reflection onto another class: only another law can
    res = {'rows': len(rows), 'unique': len(merged), 'note': note, 'rint': r, 'classes': n_cls, 'in_classes': n_meas,
           'rint_cif': _num(st, '_diffrn_reflns_av_r_equivalents'), 'ops': ops, 'conditions': conditions(merged, st.ops, law),
           'e': e_statistic(st, rows), 'mean_isig': sum(i / s for i, s, _n in merged.values() if s > 0) / max(1, len(merged)),
           'r1_cif': _num(st, '_refine_ls_r_factor_gt'), 'model': None, 'refined_twin': refined}
    if fcalc:
        try:
            res['model'] = model_tests(st, rows, ops)
        except Exception as e:
            res['model_error'] = str(e)[:100]
    return res


def lines(st, res):
    out = ['Reflection tests — %s (%s)' % (os.path.basename(st.path), st.sg)]
    if res.get('why'):
        return out + ['  ' + res['why'], '  information only']
    out.append('  data: %d measurements, %d reflections once Friedel mates are joined, mean I/σ %.1f%s' % (
        res['rows'], res['unique'], res['mean_isig'], ' — ' + res['note'] if res['note'] else ''))
    if res['rint'] is not None:
        out.append("  merging in the model's Laue group: Rint %.3f over %d classes measured more than once%s" % (
            res['rint'], res['classes'], ' (the .cif states %.3f)' % res['rint_cif'] if res['rint_cif'] is not None else ''))
    else:
        out.append('  merging: no reflection is measured more than once — the list is merged already, and no Rint follows from it')
    out.append('  operations the lattice allows, each tested on the intensities (R between a reflection and its image: about Rint for an operation of the crystal, 0.5 or more for one that is not):')
    for o in res['ops']:
        r = '%.3f over %d pairs' % (o['r'], o['pairs']) if o.get('r') is not None and o['pairs'] >= MIN_CLASS else 'too few pairs measured'
        at = o.get('atoms')
        atoms = '' if o['own'] or not at else '; atoms: %d of %d obey it%s' % (at[0], at[1], ' (rms %.2f Å)' % at[2] if at[2] is not None and at[0] else '')
        out.append("    %-26s %-16s %-28s R %s%s" % (_op_name(o), "the model's" if o['own'] else "not the model's", _cell_words(o), r, atoms))
    if not res['ops']:
        out.append('    none but the identity')
    noise = max(2 * EQUIVALENT, BROKEN * (res['rint'] or 0.0))     # a noisy data set is noisy for the model's own operations too
    extra = [o for o in res['ops'] if not o['own'] and o.get('r') is not None and o['pairs'] >= 50 and o['r'] <= EQUIVALENT]
    broken = [o for o in res['ops'] if o['own'] and o.get('r') is not None and o['pairs'] >= 50 and o['r'] > noise]
    for o in extra:
        out.append("  the intensities obey the %s, which the model does not use: a higher symmetry, or twinning that mimics one" % _op_name(o))
    for o in broken:
        out.append("  the intensities do not obey the model's own %s (R %.3f against an Rint of %s): the symmetry may be lower than the model's" % (
            _op_name(o), o['r'], '%.3f' % res['rint'] if res['rint'] is not None else 'none'))
    cond = res['conditions']
    out.append('  reflection conditions (the class a symmetry element forbids — its reflections in the list, mean I/σ, share above 3σ; hhl classes and d-glides are not among those tested):')
    shown = 0
    for c in cond:
        if c['required']:
            if c['state'] == 'not listed':
                verdict = 'required by %s; %s in the list (absences are often removed when the data are reduced)' % (st.sg, 'none' if not c['n'] else 'only %d' % c['n'])
                out.append('    %-28s %5s   %5s   %5s   %s' % (c['label'], c['n'] or '—', '—', '—', verdict)); shown += 1
                continue
            seen = ("observed — the refined twin law puts allowed reflections of the second domain on this class" if c['twin'] else 'OBSERVED — against the group')
            verdict = 'required by %s and %s' % (st.sg, 'absent' if c['state'] == 'absent' else seen if c['state'] == 'present' else 'weak, not clearly absent')
        elif c['state'] == 'absent' and not c['implied']:
            verdict = 'absent, and not required by %s: %s?' % (st.sg, c['means'])
        else:
            continue
        out.append('    %-28s %5d   %5.1f   %3.0f %%   %s' % (c['label'], c['n'], c['mean'], 100 * c['strong'], verdict)); shown += 1
    if not any(c['required'] for c in cond):
        out.append('    %s requires none of the classes tested' % st.sg)
    rest = [c for c in cond if not c['required'] and c['state'] != 'absent']
    implied = [c for c in cond if not c['required'] and c['state'] == 'absent' and c['implied']]
    if rest:
        out.append('    %d other classes tested: observed, as %s allows' % (len(rest), st.sg))
    if implied:
        out.append('    %d more are absent only as part of a centring the list shows (said above)' % len(implied))
    if res['e'] is not None:
        out.append('  intensity statistics: ⟨|E² − 1|⟩ %.3f (0.968 for a centrosymmetric structure, 0.736 for a non-centrosymmetric one; twinning by merohedry lowers it)' % res['e'])
    m = res.get('model')
    if m and m.get('r1') is not None:
        tw = res.get('refined_twin')
        out.append('  structure factors from the model alone (no anomalous scattering, no extinction: typically 1.4 times a refinement\'s R1):')
        out.append('    R1 %.3f on %d reflections above 2σ%s%s%s' % (
            m['r1'], m['n_r1'], ' (the .cif states %.3f)' % res['r1_cif'] if res['r1_cif'] is not None else '', '; the %d of lowest angle' % m['n'] if m['capped'] else '',
            ' — the .cif was refined as a twin%s, which the model alone leaves out' % (' (fraction %.2f)' % tw[1][0] if tw[1] else '') if tw else ''))
        best = None
        for t in m['twins']:
            after = t['r_after'] if t['r_after'] is not None else t['r_before']
            if t['fits'] and (best is None or after < best):
                best = after
            out.append('    as a twin by the %s%s: fraction %.2f, R1 %.3f → %.3f%s' % (
                _op_name(t['op']), t['sense'], t['fraction'], t['r_before'], after,
                (' — a second domain fits%s' % ('' if tw else ': worth refining as a twin')) if t['fits'] == 'best' else ' — fits as well' if t['fits'] == 'as well' else ''))
        if m['twins']:
            out.append('    (the twin fits use the list with Friedel mates joined only; their R1 before is on that list)')
        else:
            out.append("    twin test: the lattice allows no operation outside the model's Laue group")
        stated = res['r1_cif']
        if stated and min(m['r1'], best if best is not None else m['r1']) > max(0.20, NOT_REPRODUCED * stated):
            out.append('    the model does not reproduce this list (R1 %.2f against %.3f stated) and no twin law tried explains it: the reflections may be indexed on other axes '
                       'than the model, or belong to another refinement — the tests above then say little' % (m['r1'], stated))
    elif m:
        out.append('  structure factors: no reflection of the list stands above 2σ — no R1 follows')
    elif res.get('model_error'):
        out.append('  structure factors: could not be computed (%s)' % res['model_error'])
    out.append('  information only: nothing is refined here')
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('cif', help='a .cif that embeds its reflections (SHELXL writes them)')
    ap.add_argument('--no-fcalc', action='store_true', help='leave out the tests that need structure factors from the model (the slow part)')
    a = ap.parse_args(argv)
    from pxrd_review import bv_check as B
    try:
        st = B.Structure(a.cif)
    except (ValueError, OSError, ArithmeticError) as e:
        raise SystemExit('pxrd hkl: %s' % e)
    print('\n'.join(lines(st, analyse(st, fcalc=not a.no_fcalc))))
    return 0


if __name__ == '__main__':
    sys.exit(main())
