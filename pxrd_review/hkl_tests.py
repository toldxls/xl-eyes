"""The reflections a .cif carries, asked about the model's symmetry (`pxrd hkl <structure.cif> [--no-fcalc]`).

A SHELXL .cif embeds the intensities the structure was refined against (`_shelx_hkl_file`), usually unmerged.
They can say what the coordinates cannot: whether the symmetry the model was refined in is the crystal's. Five
tests, each from the data and the cell alone unless said otherwise:

  merging     Rint in the model's own Laue group, beside the value the .cif states;
  operations  every symmetry operation the LATTICE allows, exact or nearly so (a monoclinic cell with β near
              90° nearly allows the orthorhombic ones), tested on the intensities: R between each reflection and
              its image. An operation of the crystal gives an R like Rint; one that is not gives 0.5 or more. That
              names the unique axis, and shows a higher symmetry the model does not use. For an operation the
              model lacks, the model's own atoms are asked too: how many of them obey it.
  conditions  the classes of reflections a lattice centring, a glide plane or a screw axis would forbid — are
              they absent? Set against what the model's space group requires: a required class that is observed
              speaks against the group, an absent class it does not require speaks for more symmetry.
  statistics  ⟨|E² − 1|⟩ (0.968 centrosymmetric, 0.736 non-centrosymmetric; twinning by merohedry lowers it).
  the model   structure factors computed from the atoms (no anomalous scattering, no extinction: on published
              structures this R1 is typically 1.4 times the refinement's), beside the .cif's own R1; and for each
              lattice operation that is not the model's, the twin fraction that fits best and what it does to R1.

Information, every line: a reviewer weighs it. Nothing is refined here, and a twin fraction fitted on fixed atoms
is a sign to follow up, not a result. What the twin test cannot see: a twin by inversion (Friedel mates are joined
here; the Flack parameter is its measure), and a twin whose law is not a whole-number operation of the lattice
(reticular and non-merohedral twins). HKLF 5 data (overlapping twin domains listed by batch) are described and
not tested.

Measured on the 129 corpus structures that embed a usable list: Rint agrees with the stated value within 0.01
on 117 of 128; of the 12 refined as twins by a whole-number law, the 10 with a second domain above 1 % are all
found, with the published fraction; of 96 refined without a twin law, one is flagged — a list its own model does
not reproduce.
"""
import re, sys, math, argparse, os

ABSENT_SIGMA = 2.0       # a class is absent when its mean I/σ is at most this …
ABSENT_SHARE = 0.10      # … and at most this share of it stands above 3σ
PRESENT_SIGMA = 5.0      # a class is present when its mean I/σ is at least this, or …
PRESENT_SHARE = 0.30     # … this share of it stands above 3σ (a class of `SHARE_MIN` reflections or more: in a handful, two say nothing)
SHARE_MIN = 20
NOT_REPRODUCED = 3.0     # the model's R1 this many times the .cif's (and above 0.20) with no twin law explaining it: the list is not this model's
MIN_CLASS = 5            # reflections a class needs before anything is said of it
OP_LEN = 0.03            # a lattice operation: lengths kept within this (relative) …
OP_ANG = 8.0             # … and angles within this many degrees (an obliquity of 4°) — loose on purpose, to catch a near symmetry
EQUIVALENT = 0.15        # R between a reflection and its image at or under this: the operation is the crystal's
MAX_FCALC = 6000         # reflections the structure factors are computed for (the lowest angles first)
SHELLS = 20


# ----------------------------------------------------------------------------- reading
def read_reflections(st):
    """([(h, k, l, I, σ)], note) — the intensities a .cif embeds: SHELX's HKLF 4 list (`_shelx_hkl_file`; fixed
    columns, read as such where numbers run together) or a `_refln_` loop of F² and its σ. ([], why) when there are none."""
    from pxrd_review import bv_check as B
    items = st.block['items']
    res = items.get('_shelx_res_file') or ''
    m = re.search(r'^\s*HKLF\s+(-?\d+)', res, re.M | re.I)
    hklf = int(m.group(1)) if m else 4
    text = items.get('_shelx_hkl_file')
    rows = []
    if text:
        if abs(hklf) == 5:
            return [], 'the list is HKLF 5 (overlapping twin domains by batch number): its reflections are not single intensities'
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
                if rows:
                    break                                         # what follows the list (a checksum line, another program's footer)
                continue
            if got[0] == got[1] == got[2] == 0:
                break                                             # the terminator: anything after it is not data
            rows.append(got)
        note = 'HKLF 3: the list holds F, not F² — squared here' if abs(hklf) == 3 else ''
        if abs(hklf) == 3:
            rows = [(h, k, l, f * f, 2 * abs(f) * s) for h, k, l, f, s in rows]
        return rows, note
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


_I3 = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def describe(M):
    """(order, axis [u, v, w]) of a lattice operation given as the new axes on the old (rows of M). An improper one
    is described by its proper part: on intensities, with Friedel's law, a mirror is the two-fold normal to it."""
    from pxrd_review.compare import _det
    P = M if _det(M) > 0 else tuple(tuple(-x for x in r) for r in M)
    order = 1; Q = P
    while Q != _I3 and order < 7:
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
                    if tuple(C[i][0] * u + C[i][1] * v + C[i][2] * w for i in range(3)) == (u, v, w):
                        cand = (u, v, w) if (u, v, w) > (-u, -v, -w) else (-u, -v, -w)
                        if axis is None or (sum(map(abs, cand)), [-x for x in cand]) < (sum(map(abs, axis)), [-x for x in axis]):
                            axis = cand
        if axis:
            break
    return order, axis


def lattice_operations(st):
    """[{'M', 'order', 'axis', 'own', 'dlen', 'dang'}] — the operations the lattice allows within `OP_LEN` / `OP_ANG`,
    one for each axis and order, identity and inversion left out. 'own': it is an operation of the model's Laue group.
    'dlen' / 'dang': how far the cell is from obeying it (relative length, degrees)."""
    from pxrd_review import compare as C, lattice as LT
    cell = tuple(st.cell)
    own = set()
    for r in _rots(st):
        t = tuple(tuple(r[j][i] for j in range(3)) for i in range(3))
        own.add(t); own.add(tuple(tuple(-x for x in row) for row in t))
    out = {}
    for _misfit, M in C.lattice_maps(cell, cell, 1, OP_LEN, OP_ANG):
        order, axis = describe(M)
        if order == 1 or axis is None or order > 6:
            continue
        new = LT._cell_of(LT._transform(LT._metric(cell), M))
        dlen = max(abs(new[i] - cell[i]) / cell[i] for i in range(3)); dang = max(abs(new[i] - cell[i]) for i in (3, 4, 5))
        key = (order, axis)
        if key not in out or (M in own and not out[key]['own']):
            out[key] = {'M': M, 'order': order, 'axis': axis, 'own': M in own, 'dlen': dlen, 'dang': dang}
    return sorted(out.values(), key=lambda o: (not o['own'], o['dang'] + 100 * o['dlen'], o['order'], o['axis']))


def op_agreement(merged, M):
    """(R, pairs) — Σ|I(h) − I(h′)| / Σ ½(I(h) + I(h′)) over the reflections whose image h′ = M·h was measured too
    and is another reflection."""
    num = den = 0.0; n = 0
    for hkl, (i, _s, _n) in merged.items():
        img = friedel(tuple(M[r][0] * hkl[0] + M[r][1] * hkl[1] + M[r][2] * hkl[2] for r in range(3)))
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


def conditions(merged, ops):
    """[{'label', 'means', 'n', 'mean', 'strong', 'state', 'required'}] — each class a symmetry element would forbid,
    with at least `MIN_CLASS` reflections measured: their mean I/σ, the share above 3σ, 'absent' / 'present' /
    'weak', and whether the model's operators forbid the whole class."""
    from pxrd_review import symops as SO
    out = []
    for label, zone, cls, means in CONDITIONS:
        got = [(hkl, i / s) for hkl, (i, s, _n) in merged.items() if s > 0 and zone(*hkl) and cls(*hkl)]
        if len(got) < MIN_CLASS:
            continue
        mean = sum(x for _h, x in got) / len(got)
        strong = sum(1 for _h, x in got if x > 3.0) / float(len(got))
        state = ('absent' if mean <= ABSENT_SIGMA and strong <= ABSENT_SHARE else
                 'present' if mean >= PRESENT_SIGMA or (len(got) >= SHARE_MIN and strong >= PRESENT_SHARE) else 'weak')
        required = all(SO.absent(ops, hkl) for hkl, _x in got)
        out.append({'label': label, 'means': means, 'n': len(got), 'mean': mean, 'strong': strong, 'state': state, 'required': required})
    lattice = [c for c in out if c['label'].startswith('hkl') and c['state'] == 'absent']
    if lattice:                                                   # a centred lattice empties the zone classes it contains: those say nothing of their own
        for c in out:
            if not c['label'].startswith('hkl') and c['state'] == 'absent' and not c['required']:
                c['under_lattice'] = True
    return out


# ----------------------------------------------------------------------------- statistics, structure factors
def _inv_d2(Gs, hkl):
    return sum(hkl[i] * Gs[i][j] * hkl[j] for i in range(3) for j in range(3))


def e_statistic(st, merged):
    """⟨|E² − 1|⟩ over the reflections the model's group allows, E² = I / ⟨I⟩ of its resolution shell; None with
    too few reflections."""
    from pxrd_review import symops as SO, powder_calc as PC
    Gs = PC._inv3(st.G)
    data = sorted((_inv_d2(Gs, hkl), i) for hkl, (i, _s, _n) in merged.items() if not SO.absent(st.ops, hkl))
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


def model_tests(st, rows, ops_found, limit=MAX_FCALC):
    """Structure factors from the model against the data merged in the model's Laue group -> a dict: 'n', 'r1',
    'n_r1', 'twins' [{op, fraction, r_before, r_after}] for the lattice operations that are not the model's, 'capped'.
    (Tried and left out on measurement: how much stronger than calculated the reflections calculated weakest are
    observed — on 129 published structures the ratio's median is 2 and its 90th percentile 20, twinned or not.)"""
    from pxrd_review import powder_calc as PC, symops as SO
    rots = _rots(st); Gs = PC._inv3(st.G)
    cls = {}
    for h, k, l, i, s in rows:
        key = PC._canon(rots, (h, k, l))
        a = cls.setdefault(key, [0.0, 0.0, 0]); a[0] += i; a[1] += s * s; a[2] += 1
    obs = {key: (a[0] / a[2], math.sqrt(a[1]) / a[2]) for key, a in cls.items() if not SO.absent(st.ops, key)}
    keys = sorted(obs, key=lambda q: _inv_d2(Gs, q))
    capped = len(keys) > limit
    keys = keys[:limit]
    twins = [o for o in ops_found if not o['own']]
    need = set(keys)
    image = {}
    for o in twins:
        M = o['M']
        for q in keys:
            img = PC._canon(rots, tuple(M[r][0] * q[0] + M[r][1] * q[1] + M[r][2] * q[2] for r in range(3)))
            image[(id(o), q)] = img; need.add(img)
    fc = fcalc2(st, need)
    io = [obs[q][0] for q in keys]; so = [obs[q][1] for q in keys]; ic = [fc[q] for q in keys]
    den = sum(c * c for c in ic)
    if den <= 0:
        return None
    scale = sum(o * c for o, c in zip(io, ic)) / den              # least squares on F²
    def r1(calc):
        num = dd = 0.0; n = 0
        for o, s, c in zip(io, so, calc):
            if o > 2.0 * s and o > 0:
                num += abs(math.sqrt(o) - math.sqrt(max(c, 0.0))); dd += math.sqrt(o); n += 1
        return (num / dd if dd > 0 else None), n
    base, n_r1 = r1([scale * c for c in ic])
    res = {'n': len(keys), 'r1': base, 'n_r1': n_r1, 'capped': capped, 'twins': []}
    for o in twins:
        it = [fc[image[(id(o), q)]] for q in keys]
        # I = p·Fc²(h) + q·Fc²(h′): two linear parameters; the twin fraction is q / (p + q)
        a11 = den; a12 = sum(c * t for c, t in zip(ic, it)); a22 = sum(t * t for t in it)
        b1 = sum(x * c for x, c in zip(io, ic)); b2 = sum(x * t for x, t in zip(io, it))
        det = a11 * a22 - a12 * a12
        if det <= 1e-12 * a11 * a22:
            continue                                              # the image has the model's own intensities: the operation is the model's in effect
        p = (b1 * a22 - b2 * a12) / det; q = (a11 * b2 - a12 * b1) / det
        frac = q / (p + q) if (p + q) > 0 else 0.0
        if not (0.0 < frac <= 0.5):
            frac = 0.0 if frac <= 0 else 0.5
            p, q = (scale, 0.0) if frac == 0.0 else ((b1 + b2) / (a11 + 2 * a12 + a22),) * 2
        after, _n = r1([p * c + q * t for c, t in zip(ic, it)])
        res['twins'].append({'op': o, 'fraction': frac, 'r_before': base, 'r_after': after})
    return res


def model_r1(st, rows, limit=MAX_FCALC):
    """(R1, reflections above 2σ) of a model against a list of (h, k, l, I, σ) on ITS axes, merged in its Laue group."""
    m = model_tests(st, rows, [], limit)
    return (m['r1'], m['n_r1']) if m else (None, 0)


def reindex(rows, M, inverse=False):
    """The rows on other axes: h′ = M·h for new axes = M·old; `inverse` goes back, keeping only the reflections whose
    indices on the old axes are whole numbers (all of them unless the new cell is a multiple one)."""
    if not inverse:
        return [(M[0][0] * h + M[0][1] * k + M[0][2] * l, M[1][0] * h + M[1][1] * k + M[1][2] * l, M[2][0] * h + M[2][1] * k + M[2][2] * l, i, s) for h, k, l, i, s in rows]
    from pxrd_review.compare import _inverse_transpose
    T = _inverse_transpose(M)                                     # (Mᵀ)⁻¹; the inverse of M is its transpose
    out = []
    for h, k, l, i, s in rows:
        v = [T[0][c] * h + T[1][c] * k + T[2][c] * l for c in range(3)]
        if all(abs(x - round(x)) < 1e-6 for x in v):
            out.append((int(round(v[0])), int(round(v[1])), int(round(v[2])), i, s))
    return out


# ----------------------------------------------------------------------------- the report
def _op_name(o):
    return '%s along [%d %d %d]' % ({2: 'two-fold', 3: 'three-fold', 4: 'four-fold', 6: 'six-fold'}.get(o['order'], '%d-fold' % o['order']), *o['axis'])


def _cell_words(o):
    if o['dang'] < 0.05 and o['dlen'] < 0.0005:
        return 'the cell obeys it'
    return 'the cell is %s off' % ' and '.join(x for x in (('%.2f°' % o['dang']) if o['dang'] >= 0.05 else '', ('%.1f %% in length' % (100 * o['dlen'])) if o['dlen'] >= 0.0005 else '') if x)


def _num(st, tag):
    from pxrd_review import bv_check as B
    v = st.block['items'].get(tag)
    return B._num(v) if v is not None else None


def analyse(st, fcalc=True):
    """Every test on one structure -> a dict (see `lines`), or {'why': …} when the .cif has no usable list."""
    rows, note = read_reflections(st)
    if not rows:
        return {'why': note}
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
    res = {'rows': len(rows), 'unique': len(merged), 'note': note, 'rint': r, 'classes': n_cls, 'in_classes': n_meas,
           'rint_cif': _num(st, '_diffrn_reflns_av_r_equivalents'), 'ops': ops, 'conditions': conditions(merged, st.ops),
           'e': e_statistic(st, merged), 'mean_isig': sum(i / s for i, s, _n in merged.values() if s > 0) / max(1, len(merged)),
           'r1_cif': _num(st, '_refine_ls_r_factor_gt'), 'model': None, 'refined_twin': None}
    try:
        from pxrd_review import cif_audit as CA
        rm = CA.res_model(st) or {}
        if rm.get('twin'):
            res['refined_twin'] = (rm['twin'], [b for b in (rm.get('basf') or [])])
    except Exception:
        pass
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
    extra = [o for o in res['ops'] if not o['own'] and o.get('r') is not None and o['pairs'] >= 50 and o['r'] <= EQUIVALENT]
    broken = [o for o in res['ops'] if o['own'] and o.get('r') is not None and o['pairs'] >= 50 and o['r'] > 2 * EQUIVALENT]
    for o in extra:
        out.append("  the intensities obey the %s, which the model does not use: a higher symmetry, or twinning that mimics one" % _op_name(o))
    for o in broken:
        out.append("  the intensities do not obey the model's own %s (R %.3f): the symmetry may be lower than the model's" % (_op_name(o), o['r']))
    cond = res['conditions']
    shown = [c for c in cond if c['required'] or (c['state'] == 'absent' and not c.get('under_lattice'))]
    out.append('  reflection conditions (the class a symmetry element forbids — its reflections, mean I/σ, share above 3σ):')
    for c in shown:
        seen = ('observed — the .cif was refined as a twin, and a second domain\'s reflections can fall in this class' if res.get('refined_twin')
                else 'OBSERVED — against the group')
        verdict = ('required by %s and %s' % (st.sg, 'absent' if c['state'] == 'absent' else seen if c['state'] == 'present' else 'weak, not clearly absent') if c['required']
                   else 'absent, and not required by %s: %s?' % (st.sg, c['means']))
        out.append('    %-28s %5d   %5.1f   %3.0f %%   %s' % (c['label'], c['n'], c['mean'], 100 * c['strong'], verdict))
    if not shown:
        out.append('    none required by %s, and none found absent' % st.sg)
    rest = len(cond) - len(shown)
    if rest:
        out.append('    %d other classes tested: observed, as %s allows' % (rest, st.sg))
    if res['e'] is not None:
        out.append('  intensity statistics: ⟨|E² − 1|⟩ %.3f (0.968 for a centrosymmetric structure, 0.736 for a non-centrosymmetric one; twinning by merohedry lowers it)' % res['e'])
    m = res.get('model')
    if m:
        tw = res.get('refined_twin')
        out.append('  structure factors from the model alone (no anomalous scattering, no extinction: typically 1.4 times a refinement\'s R1):')
        out.append('    R1 %.3f on %d reflections above 2σ%s%s%s' % (
            m['r1'], m['n_r1'], ' (the .cif states %.3f)' % res['r1_cif'] if res['r1_cif'] is not None else '', '; the %d of lowest angle' % m['n'] if m['capped'] else '',
            ' — the .cif was refined as a twin%s, which the model alone leaves out' % (' (fraction %.2f)' % tw[1][0] if tw[1] else '') if tw else ''))
        best = None
        for t in m['twins']:
            gain = t['r_before'] - t['r_after'] if t['r_after'] is not None else 0.0
            worth = t['fraction'] >= 0.05 and gain >= 0.01
            if worth and (best is None or t['r_after'] < best):
                best = t['r_after']
            out.append('    as a twin by the %s: fraction %.2f, R1 %.3f → %.3f%s' % (
                _op_name(t['op']), t['fraction'], t['r_before'], t['r_after'] if t['r_after'] is not None else t['r_before'],
                ' — a second domain fits%s' % ('' if tw else ': worth refining as a twin') if worth else ''))
        if not m['twins']:
            out.append("    twin test: the lattice allows no operation outside the model's Laue group")
        stated = res['r1_cif']
        if stated and min(m['r1'], best if best is not None else m['r1']) > max(0.20, NOT_REPRODUCED * stated):
            out.append('    the model does not reproduce this list (R1 %.2f against %.3f stated) and no twin law tried explains it: the reflections may be indexed on other axes '
                       'than the model, or belong to another refinement — the tests above then say little' % (m['r1'], stated))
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
    except (ValueError, OSError) as e:
        raise SystemExit('pxrd hkl: %s' % e)
    print('\n'.join(lines(st, analyse(st, fcalc=not a.no_fcalc))))
    return 0


if __name__ == '__main__':
    sys.exit(main())
