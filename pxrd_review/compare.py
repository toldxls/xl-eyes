"""Two structure models side by side (`pxrd compare <a.cif> <b.cif> [--tol Å] [--all]`): one atomic arrangement in two
settings, or two arrangements?

Two refinements of one mineral rarely share a setting — another choice of axes, another origin, a centred cell against
its primitive one, a cell doubled along an axis — and their coordinate lists then look unrelated. This reads both
.cif files, finds every way the axes of one can be laid on the lattice of the other, moves the origin, and counts
the atoms that land on an atom of the same element:

  lattice   B's axes as whole-number sums of A's (a′ = a + c, …), each as long as B's own within `LEN_TOL` and the
            angles between them B's within `ANG_TOL`; the cells may differ in volume by a whole factor (a multiple
            cell). Both hands are tried, so a model and its inverse are found too, and said to be that.
  origin    an atom of the rarest element of A is put on each atom of that element in B in turn; the shift is then
            refined on every pair found.
  atoms     each atom of A to the nearest free atom of its element in B within `SITE_TOL`; what is left is paired
            regardless of element (a site refined as another element), and the rest is listed for each model.

Hydrogen is left out: it is the least well placed atom of either model and often absent from one. Information, all
of it — nothing here is a finding, and 'not one arrangement' means only that no setting tried puts the atoms on
each other.

Where the two cells are NOT one lattice but share a mesh — two lattice vectors of A with the lengths of two of B's
axes and nearly their angle (`MESH_ANG_TOL`: the layer of one stacking may be the other's a little sheared) — the
models may be two stackings of one layer (polytypes, a stacking variant). Then the layer is looked for on EVERY such
mesh, since which plane the layers lie in is not known beforehand and a slab cut the wrong way mixes the units of two
real layers: B is laid on A along the mesh, an atom of the rarest element on its like, either way up, and the
thickest slab of B is found in which nine atoms in ten lie on an atom of A. Its thickness, the atoms in it and how far
they lie from A's are given beside the two models' layer repeats, and a mesh that differs between them is said to be
sheared. When no layer is found, that is said of the meshes tried and of the tolerance, never of the two structures.
"""
import os, sys, math, argparse
from fractions import Fraction

LEN_TOL = 0.04          # relative: an axis of one cell against the matching lattice vector of the other
ANG_TOL = 3.0           # degrees
MESH_ANG_TOL = 8.0      # degrees: a mesh two cells share, for the layer search — two stackings of one layer relax it (a
                        # rectangular mesh in one model, the same mesh sheared 5° in the other), and the layer is then
                        # compared in fractions of its own mesh, which takes the shear out
SITE_TOL = 0.5          # Å: two atoms within this are one place
VOL_TOL = 0.08          # relative: the cells' volumes against a whole ratio
MAX_MULTIPLE = 8        # the largest whole ratio of volumes looked at
MAX_MAPS = 400          # lattice settings tried, best fit first
ONE = 0.9               # 'one arrangement' with differences: this share of the atoms superimpose
PART = 0.5              # 'partly the same': at least this share
SLAB_SHARE = 0.9        # a slab in common: this share of its atoms lie on an atom of the other model
SLAB_MIN = 6            # … and it holds at least this many atoms
LAYER_SHARE = 0.3       # a slab is called a layer in common when it holds this share of the atoms of a cell
MESH_PAIRS = 12         # settings of a shared mesh tried, simplest first
PROBE = 12              # the atoms nearest the anchor, looked at before the rest of a slab is
EXACT = 0.02            # Å: an rms this small is the fit itself; the search for a better origin or setting ends there
ANCHORS = 6             # sites of the anchoring element the origin is tried from
ANCHOR_ELEMENTS = 3     # the rarest elements tried as the anchor, in turn


def _metric(cell):
    a, b, c, al, be, ga = cell
    ca, cb, cg = (math.cos(math.radians(x)) for x in (al, be, ga))
    return [[a * a, a * b * cg, a * c * cb], [a * b * cg, b * b, b * c * ca], [a * c * cb, b * c * ca, c * c]]


def _volume(cell):
    a, b, c, al, be, ga = cell
    ca, cb, cg = (math.cos(math.radians(x)) for x in (al, be, ga))
    return a * b * c * math.sqrt(max(0.0, 1 - ca * ca - cb * cb - cg * cg + 2 * ca * cb * cg))


def _widths(cell):
    a, b, c, al, be, ga = cell
    v = _volume(cell)
    sa, sb, sg = (math.sin(math.radians(x)) for x in (al, be, ga))
    return [v / (b * c * sa), v / (a * c * sb), v / (a * b * sg)]


def _det(M):
    return (M[0][0] * (M[1][1] * M[2][2] - M[1][2] * M[2][1]) - M[0][1] * (M[1][0] * M[2][2] - M[1][2] * M[2][0])
            + M[0][2] * (M[1][0] * M[2][1] - M[1][1] * M[2][0]))


def _inverse_transpose(M):
    """(Mᵀ)⁻¹ — the matrix that turns coordinates on the old axes into coordinates on the new (new axes = M · old)."""
    d = float(_det(M))
    c = [[(M[(i + 1) % 3][(j + 1) % 3] * M[(i + 2) % 3][(j + 2) % 3] - M[(i + 1) % 3][(j + 2) % 3] * M[(i + 2) % 3][(j + 1) % 3]) / d
          for j in range(3)] for i in range(3)]
    return c                                                      # the cofactor matrix over the determinant is the inverse transpose


def _mul(P, x):
    return [P[i][0] * x[0] + P[i][1] * x[1] + P[i][2] * x[2] for i in range(3)]


def primitive_basis(st):
    """Rows = three lattice vectors that span the PRIMITIVE cell, on the conventional axes (halves and thirds for a
    centred cell; the identity for a primitive one). From the operators themselves: the centring is the set of
    pure translations among them, whatever the space-group symbol says."""
    cent = []
    for rot, tr in st.ops:
        if all(abs(rot[i][j] - (1 if i == j else 0)) < 1e-6 for i in range(3) for j in range(3)):
            t = tuple(float(Fraction(float(x) % 1.0).limit_denominator(12)) % 1.0 for x in tr)     # 1/3 as a third, not as 0.333333
            if any(t) and t not in cent:
                cent.append(t)
    n = len(cent) + 1
    ident = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    if n == 1:
        return ident
    G = _metric(st.cell)
    norm = lambda v: sum(v[i] * G[i][j] * v[j] for i in range(3) for j in range(3))
    cand = set(ident)
    for t in cent:
        for sh in ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 0, 1), (0, 1, 1), (1, 1, 1)):
            cand.add(tuple(t[i] - sh[i] for i in range(3)))
    cand = sorted((v for v in cand if any(v)), key=lambda v: (round(norm(v), 6), v))
    for i in range(len(cand)):
        for j in range(i + 1, len(cand)):
            for k in range(j + 1, len(cand)):
                P = (cand[i], cand[j], cand[k])
                if abs(abs(_det(P)) - 1.0 / n) < 1e-6:
                    return P if _det(P) > 0 else (cand[i], cand[j], tuple(-x for x in cand[k]))
    return ident


def _matmul(A, Bm):
    return tuple(tuple(sum(A[i][k] * Bm[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def atoms_of(st):
    """[(element, [x, y, z] in the cell, occupancy, site label)] — every atom of the cell but hydrogen; a mixed site is
    its dominant element."""
    out = []
    for s in st.sites:
        el = max(s.species, key=lambda q: q.occ or 0.0).element if s.species else s.element
        el = 'N' if el == 'NH' else el
        if el in ('H', 'D'):
            continue
        for p in s.positions:
            out.append((el, [v % 1.0 for v in p], s.occ_total, s.label))
    return out


def lattice_maps(cell_a, cell_b, k=1, len_tol=LEN_TOL, ang_tol=ANG_TOL):
    """[(misfit, M)] — every set of three lattice vectors of A (rows of M, whole coefficients) that has the lengths and
    angles of B's axes and spans k cells of A, either hand, best fit first."""
    G = _metric(cell_a)
    reach = max(2, min(k, MAX_MULTIPLE))                       # a cell k times another's may have an axis k times as long
    dot = lambda u, v: sum(u[i] * G[i][j] * v[j] for i in range(3) for j in range(3))
    rng = range(-reach, reach + 1)
    vecs = [(i, j, l) for i in rng for j in rng for l in rng if (i, j, l) != (0, 0, 0)]
    cand = []
    for L in cell_b[:3]:
        cand.append([(v, n) for v, n in ((v, math.sqrt(max(dot(v, v), 0.0))) for v in vecs) if abs(n - L) <= len_tol * L])
    ang = lambda u, nu, v, nv: math.degrees(math.acos(max(-1.0, min(1.0, dot(u, v) / (nu * nv)))))
    out = []
    for u, nu in cand[0]:
        for v, nv in cand[1]:
            g = ang(u, nu, v, nv)
            if abs(g - cell_b[5]) > ang_tol:
                continue
            for w, nw in cand[2]:
                if abs(_det((u, v, w))) != k:
                    continue
                al = ang(v, nv, w, nw); be = ang(u, nu, w, nw)
                if abs(al - cell_b[3]) > ang_tol or abs(be - cell_b[4]) > ang_tol:
                    continue
                misfit = (abs(nu - cell_b[0]) / cell_b[0] + abs(nv - cell_b[1]) / cell_b[1] + abs(nw - cell_b[2]) / cell_b[2]
                          + (abs(al - cell_b[3]) + abs(be - cell_b[4]) + abs(g - cell_b[5])) / 90.0)
                out.append((misfit, (u, v, w)))
    # best fit first; among equals the plainest: few and small coefficients, the same hand, plus signs
    out.sort(key=lambda t: (round(t[0], 6), sum(abs(x) for r in t[1] for x in r), _det(t[1]) < 0, sum(1 for r in t[1] for x in r if x < 0),
                            [-x for r in t[1] for x in r]))
    return out[:MAX_MAPS]


def shared_mesh(cell_a, cell_b, len_tol=LEN_TOL, ang_tol=ANG_TOL):
    """[(i, j, [(u, v), …])] — pairs of B's axes (i, j) that two lattice vectors u, v of A reproduce in length and
    angle, with every such pair of vectors, simplest first: a mesh the two cells have in common."""
    G = _metric(cell_a)
    dot = lambda u, v: sum(u[i] * G[i][j] * v[j] for i in range(3) for j in range(3))
    vecs = [(i, j, l) for i in (-2, -1, 0, 1, 2) for j in (-2, -1, 0, 1, 2) for l in (-2, -1, 0, 1, 2) if (i, j, l) != (0, 0, 0)]
    cand = [[(v, n) for v, n in ((v, math.sqrt(max(dot(v, v), 0.0))) for v in vecs) if abs(n - L) <= len_tol * L] for L in cell_b[:3]]
    out = []
    for i, j, angle in ((0, 1, cell_b[5]), (0, 2, cell_b[4]), (1, 2, cell_b[3])):
        found = []
        for u, nu in cand[i]:
            for v, nv in cand[j]:
                a = math.degrees(math.acos(max(-1.0, min(1.0, dot(u, v) / (nu * nv)))))
                if abs(a - angle) <= ang_tol:
                    found.append((sum(abs(x) for x in u + v), u, v))
        found.sort(key=lambda t: (t[0], [-x for x in t[1] + t[2]]))
        if found:
            out.append((i, j, [(u, v) for _n, u, v in found[:MESH_PAIRS]]))
    return out


def _ortho(cell):
    """Rows of the matrix that turns fractional coordinates into Cartesian Å (a along x, b in the xy plane)."""
    a, b, c, al, be, ga = cell
    ca, cb, cg = (math.cos(math.radians(x)) for x in (al, be, ga)); sg = math.sin(math.radians(ga))
    v = math.sqrt(max(0.0, 1 - ca * ca - cb * cb - cg * cg + 2 * ca * cb * cg))
    return [[a, b * cg, c * cb], [0.0, b * sg, c * (ca - cb * cg) / sg], [0.0, 0.0, c * v / sg]]


def _inverse(M):
    T = _inverse_transpose(M)
    return [[T[j][i] for j in range(3)] for i in range(3)]


def _cross(u, v):
    return [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]


def _unit(u):
    n = math.sqrt(sum(x * x for x in u))
    return [x / n for x in u], n


def common_layer(cell_a, cell_b, atoms_a, atoms_b, meshes, tol=SITE_TOL):
    """The thickest slab of B that lies on A along a mesh the two cells share -> a dict, or None when no slab of
    `SLAB_MIN` atoms is found. In-plane positions are compared as fractions of the mesh (the two models' meshes
    differ by their cell parameters), heights in Å."""
    OA, OB = _ortho(cell_a), _ortho(cell_b); OA_inv = _inverse(OA)
    mt = _Matcher(cell_a, atoms_a, tol)
    count_a = {el: len(ix) for el, ix in mt.by_el.items()}
    count_b = {}
    for el, _p, _o, _l in atoms_b:
        count_b[el] = count_b.get(el, 0) + 1
    common = sorted((el for el in count_a if el in count_b), key=lambda el: (min(count_a[el], count_b[el]), el))
    if not common:
        return None
    cart_b = [_mul(OB, p) for _el, p, _o, _l in atoms_b]
    best = None
    # the atom of A that B's atoms are laid on: one of EVERY site of the anchoring element, and the next rarest element
    # when the rarest anchors no slab (the first atom listed may belong to the part the two models do not share)
    starts = []
    for n_el, rare in enumerate(common[:2]):
        sites = set()
        for ia in mt.by_el[rare]:
            if atoms_a[ia][3] not in sites and len(sites) < (3 if n_el == 0 else 2):      # three sites of the rarest element, two of the next: each is a whole search
                sites.add(atoms_a[ia][3]); starts.append((rare, _mul(OA, atoms_a[ia][1])))
    done = set()
    for rare, a0 in starts:
        if best is not None and rare not in done and done:
            break                                                 # an element that anchored a slab: the next is not needed
        done.add(rare)
        best = _layer_from(a0, rare, cell_a, atoms_a, atoms_b, meshes, tol, OA, OB, OA_inv, mt, cart_b, best)
    return best


def _layer_from(a0, rare, cell_a, atoms_a, atoms_b, meshes, tol, OA, OB, OA_inv, mt, cart_b, best):
    """`common_layer` from one anchoring atom of A (Cartesian `a0`, element `rare`): the best slab so far, or a better one."""
    for i, j, pairs in meshes:
        l = 3 - i - j
        UB, VB, WB = ([OB[r][c] for r in range(3)] for c in (i, j, l))
        nB, area_b = _unit(_cross(UB, VB))
        d_b = abs(sum(WB[c] * nB[c] for c in range(3)))
        F = _inverse([[UB[r], VB[r], nB[r]] for r in range(3)])   # Cartesian -> (fraction along the mesh's two axes, height)
        mesh_b = [_mul(F, r) for r in cart_b]
        step = _mul(F, WB)                                        # the stacking vector on the mesh
        for u, v in pairs:
            UA, VA = _mul(OA, u), _mul(OA, v)
            nA, area_a = _unit(_cross(UA, VA))
            # the repeat of A's lattice along the normal: its volume over the PRIMITIVE mesh of that plane — u × v on whole
            # coefficients is that plane's index times the number of primitive meshes u and v span (2a × b spans two)
            hk = [int(round(x)) for x in _cross(u, v)]
            d_a = _volume(cell_a) / area_a * max(1, math.gcd(math.gcd(abs(hk[0]), abs(hk[1])), abs(hk[2])))
            for up in (1, -1):
                for ib0, (el0, _p, _o, _l) in enumerate(atoms_b):
                    if el0 != rare:
                        continue
                    g = mesh_b[ib0]; todo = []
                    for ib, (el, _p, _o, _l) in enumerate(atoms_b):
                        for t in (-1, 0, 1):
                            f = [mesh_b[ib][c] + t * step[c] - g[c] for c in range(3)]
                            if abs(f[2]) <= d_b:
                                todo.append((f, ib, el))
                    def near_of(f, el):
                        r = [a0[c] + f[0] * UA[c] + f[1] * VA[c] + up * f[2] * nA[c] for c in range(3)]
                        q = _mul(OA_inv, r); near = None
                        for ia in mt.by_el.get(el, []):
                            d = mt.dist(atoms_a[ia][1], q)[0]
                            if d is not None and d <= tol and (near is None or d < near[0]):
                                near = (d, ia)
                        return near
                    todo.sort(key=lambda t: abs(t[0][2]))
                    seen = {}                                     # the anchor may lie at the layer's edge or in its middle: the nearest atoms above and below, counted together
                    for side in (1, -1):
                        for k in [k for k, t in enumerate(todo) if t[0][2] * side >= 0][:PROBE]:
                            if k not in seen:
                                seen[k] = near_of(todo[k][0], todo[k][2])
                    if sum(1 for v_ in seen.values() if v_) < min(SLAB_MIN, len(seen)):
                        continue                                  # too few of the atoms nearest the one laid on its like land: not this way round
                    rows = [(f[2], seen[k] if k in seen else near_of(f, el), ib) for k, (f, ib, el) in enumerate(todo)]
                    rows.sort(key=lambda t: t[0])
                    k0 = min(range(len(rows)), key=lambda k: abs(rows[k][0]))
                    ok = [0]
                    for _z, near, _ib in rows:
                        ok.append(ok[-1] + (1 if near else 0))
                    for lo in range(k0 + 1):
                        if not rows[lo][1]:
                            continue
                        for hi in range(len(rows) - 1, k0 - 1, -1):
                            n_ok = ok[hi + 1] - ok[lo]
                            if best is not None and n_ok < best['n']:
                                break                             # a narrower slab from this start holds fewer still
                            if rows[hi][1] and n_ok >= SLAB_SHARE * (hi - lo + 1):
                                thick = rows[hi][0] - rows[lo][0]
                                if n_ok >= SLAB_MIN and (best is None or (n_ok, thick) > (best['n'], best['thick'])):
                                    ds = [r[1][0] for r in rows[lo:hi + 1] if r[1]]
                                    worst = max((r for r in rows[lo:hi + 1] if r[1]), key=lambda r: r[1][0])
                                    best = {'n': n_ok, 'in_slab': hi - lo + 1, 'thick': thick, 'mesh': (i, j, u, v), 'up': up, 'd_a': d_a, 'd_b': d_b,
                                            'rms': math.sqrt(sum(d * d for d in ds) / len(ds)), 'max': worst[1][0],
                                            'worst': (atoms_b[worst[2]][3], atoms_a[worst[1][1]][3]),
                                            'per_cell': len({r[2] for r in rows[lo:hi + 1]}), 'cell_b': len(atoms_b),
                                            'off': [r for r in rows[lo:hi + 1] if not r[1]]}
                                break
    return best


_FRAC = {(1, 2): '½', (1, 3): '⅓', (2, 3): '⅔', (1, 4): '¼', (3, 4): '¾', (1, 6): '⅙', (5, 6): '⅚'}


def _vector(v, axes='abc'):
    """(1, 0, 1) -> 'a + c'; (0, -2, 0) -> '−2b'; (0.5, 0.5, 0) -> '½a + ½b' (a centred cell's axes on another's)."""
    parts = []
    for coef, ax in zip(v, axes):
        if abs(coef) < 1e-9:
            continue
        f = Fraction(abs(coef)).limit_denominator(12)
        mag = '' if f == 1 else (str(f.numerator) if f.denominator == 1 else _FRAC.get((f.numerator % f.denominator, f.denominator), '%d/%d' % (f.numerator % f.denominator, f.denominator))
                                 if f.numerator < f.denominator else '%d%s' % (f.numerator // f.denominator, _FRAC.get((f.numerator % f.denominator, f.denominator), '')))
        parts.append(('− ' if coef < 0 else '+ ') + mag + ax)
    s_ = ' '.join(parts)
    return ('−' + s_[2:]) if s_.startswith('− ') else s_[2:]


class _Matcher:
    """Atoms of A, already on B's axes, against the atoms of B."""

    def __init__(self, cell_b, atoms_b, tol):
        self.G = _metric(cell_b); self.w = _widths(cell_b); self.tol = tol
        self.b = atoms_b
        self.by_el = {}
        for i, (el, p, _o, _l) in enumerate(atoms_b):
            self.by_el.setdefault(el, []).append(i)

    def dist(self, p, q):
        d = [p[0] - q[0], p[1] - q[1], p[2] - q[2]]
        d = [x - round(x) for x in d]
        if abs(d[0]) * self.w[0] > self.tol or abs(d[1]) * self.w[1] > self.tol or abs(d[2]) * self.w[2] > self.tol:
            return None, d                                        # farther than tol along one axis' normal: not a pair
        G = self.G
        return math.sqrt(max(0.0, sum(d[i] * G[i][j] * d[j] for i in range(3) for j in range(3)))), d

    def hits(self, pts, el, shift, need):
        """(how many of `pts` (+ shift) have an atom of `el` within tol, the rms of those distances) — stops once `need`
        cannot be reached."""
        idx = self.by_el.get(el, []); n = 0; left = len(pts); ss = 0.0
        for p in pts:
            q = [p[0] + shift[0], p[1] + shift[1], p[2] + shift[2]]
            near = None
            for i in idx:
                d = self.dist(q, self.b[i][1])[0]
                if d is not None and d <= self.tol and (near is None or d < near):
                    near = d
            if near is not None:
                n += 1; ss += near * near
            left -= 1
            if n + left < need:
                break
        return n, (math.sqrt(ss / n) if n else None)

    def pair(self, atoms_a, shift, blind=False, taken_a=(), taken_b=()):
        """Pairs, nearest first: [(index in A, index in B, distance, displacement)]. `blind`: any element. An atom left
        without a partner because a nearer neighbour took it (two split positions half an ångström apart) is given one
        where its rival has another within reach."""
        cand = []; by_a = {}
        for ia, (el, p, _o, _l) in enumerate(atoms_a):
            if ia in taken_a:
                continue
            q = [p[0] + shift[0], p[1] + shift[1], p[2] + shift[2]]
            for ib in (range(len(self.b)) if blind else self.by_el.get(el, [])):
                if ib in taken_b:
                    continue
                d, vec = self.dist(self.b[ib][1], q)
                if d is not None and d <= self.tol:
                    cand.append((d, ia, ib, vec)); by_a.setdefault(ia, []).append((d, ib, vec))
        cand.sort(key=lambda t: t[0])
        of_a, of_b = {}, {}
        for d, ia, ib, vec in cand:
            if ia in of_a or ib in of_b:
                continue
            of_a[ia] = (ib, d, vec); of_b[ib] = ia
        for ia, opts in by_a.items():                             # one step of re-pairing: the rival moves to a free partner of its own
            if ia in of_a:
                continue
            for d, ib, vec in sorted(opts):
                rival = of_b.get(ib)
                free = next(((d2, ib2, v2) for d2, ib2, v2 in sorted(by_a.get(rival, [])) if ib2 not in of_b), None) if rival is not None else None
                if free:
                    of_a[rival] = (free[1], free[0], free[2]); of_b[free[1]] = rival
                    of_a[ia] = (ib, d, vec); of_b[ib] = ia
                    break
        return sorted(((ia, ib, d, vec) for ia, (ib, d, vec) in of_a.items()), key=lambda t: t[2])


def _cosets(P, k):
    """The k translations of A's lattice that fall inside one cell of B (whole vectors of A, distinct on B's axes)."""
    out = []; seen = []
    for i in range(k):
        for j in range(k):
            for l in range(k):
                t = [x % 1.0 for x in _mul(P, (i, j, l))]
                t = [0.0 if abs(x - 1.0) < 1e-6 else x for x in t]
                if not any(all(abs((t[c] - s[c]) - round(t[c] - s[c])) < 1e-6 for c in range(3)) for s in seen):
                    seen.append(t); out.append((i, j, l))
                if len(out) == k:
                    return out
    return out


def best_origin(moved, atoms_b, mt, beat=None):
    """The origin that puts most of `moved` (atoms already on B's axes) on the atoms of B -> {'shift', 'pairs', 'rms',
    'whole', 'exact'} or None when no origin puts any there. An atom of the rarest element is laid on each of its like
    in turn — one atom of EVERY site of that element (the first atom listed may be one the other model lacks, and the
    answer must not hang on the order of a file), and the next rarest element when the rarest gives nothing (its
    atoms may be the ones that differ). A shift is followed up only when most of that element, and of the next
    rarest, land; it is then refined on every pair. The search ends early only on an exact fit: a fit of every atom
    within 0.15 Å can be a pseudo-translation's, with the true origin still to come. `beat`: an rms already reached
    by another setting — a shift whose anchoring element alone does not beat it is not followed up."""
    tol = mt.tol
    count_b = {el: len(ix) for el, ix in mt.by_el.items()}
    count_a = {}
    for el, _p, _o, _l in moved:
        count_a[el] = count_a.get(el, 0) + 1
    common = sorted((el for el in count_a if el in count_b), key=lambda el: (min(count_a[el], count_b[el]), el))
    if not common:
        return None
    best = None
    for ei, rare in enumerate(common[:ANCHOR_ELEMENTS]):
        second = common[ei + 1] if ei + 1 < len(common) else None   # the next rarest AFTER it: an element that failed as the anchor may not veto the next
        pts = [p for el, p, _o, _l in moved if el == rare]
        pts2 = [p for el, p, _o, _l in moved if el == second][:24] if second else []
        need = max(1, int(math.ceil(0.6 * min(len(pts), count_b[rare]))))
        need2 = max(1, int(math.ceil(0.5 * min(len(pts2), count_b.get(second, 0))))) if pts2 else 0
        anchors = []; sites = set()
        for el, p, _o, lab in moved:
            if el == rare and lab not in sites:
                sites.add(lab); anchors.append(p)
        tried = set()
        for a0 in anchors[:ANCHORS]:
            for ib in mt.by_el[rare]:
                q = mt.b[ib][1]
                shift = [q[0] - a0[0], q[1] - a0[1], q[2] - a0[2]]
                key = tuple(round(x % 1.0, 3) % 1.0 for x in shift)
                if key in tried:
                    continue
                tried.add(key)
                n1, rms1 = mt.hits(pts, rare, shift, need)
                if n1 < need or (pts2 and mt.hits(pts2, second, shift, need2)[0] < need2):
                    continue
                floor = min(x for x in (beat, best['rms'] if (best and best['whole']) else None) if x is not None) if (beat is not None or (best and best['whole'])) else None
                if floor is not None and rms1 is not None and n1 == len(pts) and rms1 >= floor + 0.02:
                    continue                                      # the anchoring element alone fits worse than a whole fit already in hand
                pairs = mt.pair(moved, shift)
                if pairs:                                         # the origin was set on one atom: refine it on every pair
                    n = float(len(pairs))
                    mean = [sum(p[3][c] for p in pairs) / n for c in range(3)]
                    shift = [shift[c] + mean[c] for c in range(3)]
                    pairs = mt.pair(moved, shift)
                if not pairs:
                    continue
                rms = math.sqrt(sum(p[2] ** 2 for p in pairs) / len(pairs))
                whole = len(pairs) == len(moved) == len(mt.b)
                if best is None or (len(pairs), -round(rms, 3)) > (len(best['pairs']), -round(best['rms'], 3)):
                    best = {'shift': shift, 'pairs': pairs, 'rms': rms, 'whole': whole, 'exact': whole and rms <= EXACT}
                if best['exact']:
                    return best
        if best is not None and len(best['pairs']) >= PART * min(len(moved), len(mt.b)):
            break                                                 # this element anchored a fair fit: the next need not be tried
    return best


def _to_primitive(atoms, P):
    """The atoms of a conventional cell on its primitive axes (rows of P), each once."""
    T = _inverse_transpose(P)
    out = []
    for el, p, o, lab in atoms:
        x = [v % 1.0 for v in _mul(T, p)]
        x = [0.0 if abs(v - 1.0) < 1e-6 else v for v in x]
        if not any(e2 == el and l2 == lab and all(abs(((x[c] - y[c] + 0.5) % 1.0) - 0.5) < 2e-3 for c in range(3)) for e2, y, _o2, l2 in out):
            out.append((el, x, o, lab))                           # by distance, not by rounded coordinates: 0.12345 and 0.1234499 are one atom
    return out


def match(st_a, st_b, tol=SITE_TOL):
    """The best superposition of two structures -> a dict: 'relation' ('lattice' when a setting was found and atoms
    compared, 'volumes' / 'multiple' / 'cells' when the cells are no whole multiple / a multiple past `MAX_MULTIPLE` /
    not one lattice), and for 'lattice' the setting (M, hand, shift), the pairs, the substitutions and what is left in
    each model. The lattices are compared on their PRIMITIVE cells ('centred' says one of them is centred: an R cell on
    hexagonal axes and the same lattice as a C-centred monoclinic cell are one lattice, whatever their volumes), and M
    is given back on the conventional axes. A is the model with the smaller primitive cell ('swapped' says the
    arguments were turned round to make it so). The layer search works on the conventional cells."""
    from pxrd_review import lattice as LT
    def prim(st):
        P = primitive_basis(st)
        centred = any(abs(P[i][j] - (1 if i == j else 0)) > 1e-9 for i in range(3) for j in range(3))
        atoms = atoms_of(st)
        if not centred:
            return P, tuple(st.cell), atoms, atoms, False
        return P, LT._cell_of(LT._transform(_metric(st.cell), P)), _to_primitive(atoms, P), atoms, True
    da, db = prim(st_a), prim(st_b)
    swapped = _volume(da[1]) > _volume(db[1]) * (1 + VOL_TOL)
    if swapped:
        st_a, st_b = st_b, st_a; da, db = db, da
    (PA, cell_a, atoms_a, conv_a, cen_a), (PB, cell_b, atoms_b, conv_b, cen_b) = da, db
    ratio = _volume(cell_b) / _volume(cell_a); k = int(round(ratio))
    res = {'swapped': swapped, 'a': st_a, 'b': st_b, 'ratio': ratio, 'k': k, 'tol': tol, 'centred': cen_a or cen_b,
           'atoms_a': atoms_a, 'atoms_b': atoms_b}
    whole_ratio = k >= 1 and abs(ratio - k) <= VOL_TOL * k
    maps = lattice_maps(cell_a, cell_b, k) if (whole_ratio and k <= MAX_MULTIPLE) else []
    def layer():
        res['mesh'] = shared_mesh(tuple(st_a.cell), tuple(st_b.cell), ang_tol=MESH_ANG_TOL)
        res['layer'] = common_layer(tuple(st_a.cell), tuple(st_b.cell), conv_a, conv_b, res['mesh'], tol) if res['mesh'] else None
    if not maps:
        res['relation'] = 'multiple' if (whole_ratio and k > MAX_MULTIPLE) else 'cells' if whole_ratio else 'volumes'
        layer()
        return res
    res['relation'] = 'lattice'; res['maps'] = len(maps)
    mt = _Matcher(cell_b, atoms_b, tol)
    best = None
    for misfit, M in maps:
        P = _inverse_transpose(M)
        cos = _cosets(P, k)
        moved = [(el, [x % 1.0 for x in _mul(P, (p[0] + t[0], p[1] + t[1], p[2] + t[2]))], o, lab) for el, p, o, lab in atoms_a for t in cos]
        got = best_origin(moved, atoms_b, mt, beat=best['rms'] if (best and best['whole']) else None)
        if got is None:
            continue
        key = (len(got['pairs']), -round(got['rms'], 2))          # a hundredth of an ångström decides nothing: among equals the plainer setting, tried first, stays
        if best is None or key > best['key']:
            best = dict(got, key=key, M=M, misfit=misfit, moved=moved)
        if got['exact']:
            break                                                 # every atom on an atom, to the digit: no better setting to look for
    # the setting on the CONVENTIONAL axes: B = P_B⁻¹ · M · P_A · A
    conv = lambda M: tuple(tuple(_snap(x) for x in r) for r in _matmul(_matmul(_inverse(PB), M), PA))
    if best is None or len(best['pairs']) < PART * max(len(best['moved']), len(atoms_b)):
        layer()                                                   # one lattice within the tolerances, another arrangement: a layer stacked another way can be that too
    if best is None:
        res['pairs'] = []; res['subs'] = []; res['moved'] = [(el, p, o, lab) for el, p, o, lab in atoms_a for _t in range(k)]
        res['only_a'] = list(range(len(res['moved']))); res['only_b'] = list(range(len(atoms_b)))
        res['M'] = conv(maps[0][1]); res['hand'] = 1 if _det(maps[0][1]) > 0 else -1; res['shift'] = None; res['rms'] = None
        res['no_common'] = not (set(el for el, _p, _o, _l in atoms_a) & set(el for el, _p, _o, _l in atoms_b))
        return res
    used_a = {p[0] for p in best['pairs']}; used_b = {p[1] for p in best['pairs']}
    subs = mt.pair(best['moved'], best['shift'], blind=True, taken_a=used_a, taken_b=used_b)
    used_a |= {p[0] for p in subs}; used_b |= {p[1] for p in subs}
    shift = _mul([[PB[j][i] for j in range(3)] for i in range(3)], best['shift'])       # on B's conventional axes: x = P_Bᵀ · x′
    res.update(M=conv(best['M']), hand=1 if _det(best['M']) > 0 else -1, shift=[_wrap(x) for x in shift], pairs=best['pairs'], subs=subs, moved=best['moved'],
               rms=best['rms'], only_a=[i for i in range(len(best['moved'])) if i not in used_a], only_b=[i for i in range(len(atoms_b)) if i not in used_b])
    return res


def _snap(x):
    """A whole number as one; a half or a third as itself."""
    f = Fraction(x).limit_denominator(12)
    return (int(f) if f.denominator == 1 else float(f)) if abs(float(f) - x) < 1e-5 else x


def _wrap(x):
    """Into [0, 1): −1e-17 is 0, not 1.0000."""
    x = x % 1.0
    return 0.0 if (x > 1.0 - 5e-5 or x < 5e-5) else x


def _contents(atoms):
    n = {}
    for el, _p, _o, _l in atoms:
        n[el] = n.get(el, 0) + 1
    return ' '.join('%s%d' % (el, n[el]) for el in sorted(n))


def _model(tag, st, atoms, centred=False):
    c = st.cell
    return ['  %s  %s — %s, a %.4f b %.4f c %.4f Å, α %.2f β %.2f γ %.2f°, V %.1f Å³' % (tag, os.path.basename(st.path), st.sg, c[0], c[1], c[2], c[3], c[4], c[5], _volume(c)),
            '     %d atoms in the %scell without hydrogen: %s' % (len(atoms), 'primitive ' if centred else '', _contents(atoms))]


def _labels(atoms, idx, most=10):
    n = {}
    for i in idx:
        el, _p, occ, lab = atoms[i]
        key = lab + (' (occupancy %.2f)' % occ if occ is not None and occ < 0.995 else '')
        n[key] = n.get(key, 0) + 1
    items = ['%s%s' % (lab, ' ×%d' % c if c > 1 else '') for lab, c in sorted(n.items())]
    return ', '.join(items[:most]) + (' … and %d more sites' % (len(items) - most) if len(items) > most else '')


def _mesh_angle(cell, G, u, v):
    """The angle between two lattice vectors given by their whole coefficients, in degrees, and their lengths."""
    dot = lambda p, q: sum(p[i] * G[i][j] * q[j] for i in range(3) for j in range(3))
    nu, nv = math.sqrt(dot(u, u)), math.sqrt(dot(v, v))
    return math.degrees(math.acos(max(-1.0, min(1.0, dot(u, v) / (nu * nv))))), nu, nv


def _layer_lines(res, only_a_layer=False):
    """The shared mesh and the slab found along it, as lines. `only_a_layer`: say nothing unless a layer is found."""
    out = []; A, B = res['a'], res['b']
    lay = res.get('layer'); cb = B.cell; GA = _metric(A.cell)
    def mesh_words(i, j, u, v):
        ang_b = {(0, 1): cb[5], (0, 2): cb[4], (1, 2): cb[3]}[(i, j)]
        ang_a, la, lb_ = _mesh_angle(A.cell, GA, u, v)
        words = "B's %s × %s (%.3f × %.3f Å, %.1f°) is A's (%s) × (%s) (%.3f × %.3f Å, %.1f°)" % ('abc'[i], 'abc'[j], cb[i], cb[j], ang_b, _vector(u), _vector(v), la, lb_, ang_a)
        if abs(ang_a - ang_b) >= 1.0:
            words += ' — sheared by %.1f° between the two: the layers are compared in fractions of their own mesh' % abs(ang_a - ang_b)
        return words
    tried = '; '.join("B's %s × %s" % ('abc'[i], 'abc'[j]) for i, j, _p in res.get('mesh') or [])
    if lay:
        found = '%d of its %d atoms within %.2f Å of an atom of A of the same element, rms %.3f Å, largest %.3f Å (%s on %s)' % (
            lay['n'], lay['in_slab'], res['tol'], lay['rms'], lay['max'], lay['worst'][0], lay['worst'][1])
        how = 'laid on that mesh%s' % (', mirrored in the plane of the layer (its other hand)' if lay['up'] < 0 else '')
        if lay['per_cell'] >= LAYER_SHARE * lay['cell_b']:
            normal = 'abc'[3 - lay['mesh'][0] - lay['mesh'][1]]
            out.append('  a mesh in common: ' + mesh_words(*lay['mesh']))
            out.append("  a layer in common: %s, a slab of B %.1f Å thick lies on A — %s; it holds %d of the %d atoms of B's cell" % (how, lay['thick'], found, lay['per_cell'], lay['cell_b']))
            out.append("  the layers are stacked along B's %s and repeat every %.2f Å in A and %.2f Å in B along the normal to the mesh; %s" % (
                normal, lay['d_a'], lay['d_b'], 'the slab runs over the whole of the stretch looked at (one repeat either way)' if lay['thick'] >= 1.8 * lay['d_b'] else
                'beyond the slab fewer than nine in ten of B\'s atoms lie on an atom of A: one layer, stacked two ways'))
        elif not only_a_layer:
            out.append('  a mesh in common: ' + mesh_words(*lay['mesh']))
            out.append("  no layer in common was found: %s, the thickest slab of B that lies on A is %.1f Å — %s; that is %d of the %d atoms of B's cell, against a layer repeat of %.2f Å. "
                       'That is the best of the meshes tried (%s) at this tolerance (--tol widens it): a layer on another plane, or one more distorted, is not ruled out'
                       % (how, lay['thick'], found, lay['per_cell'], lay['cell_b'], lay['d_b'], tried))
    elif not only_a_layer:
        for i, j, pairs in res.get('mesh') or []:
            out.append('  a mesh in common: %s — no slab of B of %d atoms or more was found lying on A along it' % (mesh_words(i, j, *pairs[0]), SLAB_MIN))
        if not res.get('mesh'):
            out.append('  no mesh in common either: no two lattice vectors of A with coefficients up to 2 have the lengths (within %g %%) and nearly the angle (within %g°) of two of B\'s axes' % (LEN_TOL * 100, MESH_ANG_TOL))
    return out


def lines(res, show_all=False):
    """The comparison as text."""
    A, B = res['a'], res['b']
    out = ['Structure comparison — %s | %s' % (os.path.basename(A.path), os.path.basename(B.path))]
    if res['swapped']:
        out.append('  (the model with the smaller cell is taken first)')
    out += _model('A', A, res['atoms_a'], res.get('centred')) + _model('B', B, res['atoms_b'], res.get('centred'))
    if res.get('centred'):
        out.append('  (a centred cell: the two lattices are compared on their primitive cells, and atoms are counted there)')
    if res['relation'] in ('volumes', 'multiple', 'cells'):
        if res['relation'] == 'volumes':
            out.append('  lattice: the %scell volumes stand as %.3f : 1 — no whole multiple, so the two are not one lattice' % ('primitive ' if res.get('centred') else '', res['ratio']))
        elif res['relation'] == 'multiple':
            out.append('  lattice: the %scell volumes stand as %.3f : 1 — a multiple above %d, which is not tried' % ('primitive ' if res.get('centred') else '', res['ratio'], MAX_MULTIPLE))
        else:
            out.append('  lattice: no three lattice vectors of A with whole coefficients up to %d have the lengths and angles of B\'s axes (within %g %% and %g°) — '
                       'not one lattice as far as that reaches' % (max(2, min(res['k'], MAX_MULTIPLE)), LEN_TOL * 100, ANG_TOL))
        out += _layer_lines(res)
        out.append('  hydrogen is left out of the comparison; information only')
        return out
    M = res['M']; hand = res.get('hand', 1)
    setting = "a′ = %s, b′ = %s, c′ = %s" % tuple(_vector(r) for r in M)
    out.append("  lattice: B's axes on A's — %s%s%s" % (setting, ' (%d %scells of A)' % (res['k'], 'primitive ' if res.get('centred') else '') if res['k'] > 1 else '',
                                                         '; the hand is reversed: B is set as the inverse of A' if hand < 0 else ''))
    n_a, n_b = len(res['moved']), len(res['atoms_b'])
    n_pair, n_sub = len(res['pairs']), len(res['subs'])
    if res['shift'] is None or not n_pair:
        if res.get('no_common'):
            out.append('  atoms: the two models have no element in common, so no atom of one can be laid on its like in the other — the positions are not compared')
        else:
            out.append('  atoms: the cells are one lattice, but no origin puts the atoms of A on those of B within %.2f Å in any of the %d settings tried — not one arrangement' % (res['tol'], res['maps']))
        out += _layer_lines(res, only_a_layer=True)
        out.append('  hydrogen is left out of the comparison; information only')
        return out
    out.append("  origin: A's origin lies at (%.4f, %.4f, %.4f) on B's axes" % tuple(res['shift']))
    worst = max(res['pairs'], key=lambda p: p[2])
    share = (n_pair + n_sub) / float(max(n_a, n_b))
    whole = n_pair == n_a == n_b
    head = ('one arrangement: all %d atoms superimpose' % n_pair if whole else
            'one arrangement, with differences: %d of %d atoms superimpose' % (n_pair, max(n_a, n_b)) if share >= ONE else
            'partly the same: %d of %d atoms superimpose' % (n_pair, max(n_a, n_b)) if share >= PART else
            'not one arrangement in the best setting found: %d of %d atoms superimpose' % (n_pair, max(n_a, n_b)))
    out.append('  atoms: %s within %.2f Å — rms %.3f Å, largest %.3f Å (%s on %s)' % (
        head, res['tol'], res['rms'], worst[2], res['moved'][worst[0]][3], res['atoms_b'][worst[1]][3]))
    by_el = {}
    for ia, ib, d, _v in res['pairs']:
        by_el.setdefault(res['moved'][ia][0], []).append(d)
    out.append('  by element: ' + '; '.join('%s %d, rms %.3f, largest %.3f' % (el, len(ds), math.sqrt(sum(d * d for d in ds) / len(ds)), max(ds))
                                             for el, ds in sorted(by_el.items())))
    if res['subs']:
        n = {}
        for ia, ib, d, _v in res['subs']:
            key = (res['moved'][ia][3], res['moved'][ia][0], res['atoms_b'][ib][3], res['atoms_b'][ib][0])
            n[key] = n.get(key, 0) + 1
        out.append('  one place, another element: ' + '; '.join('%s (%s) in A = %s (%s) in B%s' % (la, ea, lb, eb, ' ×%d' % c if c > 1 else '')
                                                               for (la, ea, lb, eb), c in sorted(n.items())))
    if res['only_a']:
        out.append('  in A only: ' + _labels(res['moved'], res['only_a']))
    if res['only_b']:
        out.append('  in B only: ' + _labels(res['atoms_b'], res['only_b']))
    sites = {}
    for ia, ib, d, _v in res['pairs']:
        key = (res['moved'][ia][3], res['atoms_b'][ib][3])
        cur = sites.get(key, (0, 0.0)); sites[key] = (cur[0] + 1, max(cur[1], d))
    rows = sorted(sites.items(), key=lambda t: -t[1][1])
    shown = rows if show_all or len(rows) <= 30 else rows[:20]
    out.append('  site on site (A → B, atoms, largest distance in Å)%s:' % ('' if len(shown) == len(rows) else ' — the %d farthest of %d, --all for every one' % (len(shown), len(rows))))
    for (la, lb), (cnt, dmax) in shown:
        out.append('    %-8s → %-8s ×%-3d %.3f' % (la, lb, cnt, dmax))
    out += _layer_lines(res, only_a_layer=True)
    out.append('  hydrogen is left out of the comparison; information only')
    return out


def data_lines(res):
    """What the two models' own data say, in a few lines: the bond-valence fit of each, and — where the .cif files
    embed their reflections — Rint, the model's R1 on its own list and, when the two cells are one lattice, each
    model's R1 on the OTHER's list (the reflections re-indexed by the setting found). [] when there is nothing to say."""
    out = []
    A, B_ = res['a'], res['b']
    try:
        from pxrd_review import bv_check as BV, paper_bonds as PB
        g = []
        for st in (A, B_):
            result = BV.compute(st, BV.Params())[0]
            g.append(PB.gii(result))
        if all(x is not None for x in g):
            out.append('  bond valences: the cation sums miss their valences by %.2f vu (rms) in A and %.2f vu in B' % (g[0], g[1]))
    except Exception:
        pass
    try:
        from pxrd_review import hkl_tests as H
        rows = [H.read_reflections(st)[0] for st in (A, B_)]
        if not rows[0] and not rows[1]:
            return out
        for tag, st, rw in (('A', A, rows[0]), ('B', B_, rows[1])):
            if not rw:
                out.append('  reflections: %s embeds no usable list' % tag); continue
            r, _c, _m = H.rint(rw, H._rots(st)); r1, n = H.model_r1(st, rw)
            stated = H._num(st, '_refine_ls_r_factor_gt')
            out.append("  reflections of %s: %d measured, Rint %s; its model gives R1 %s on them%s (pxrd hkl for the symmetry and twin tests)" % (
                tag, len(rw), '%.3f' % r if r is not None else 'not to be had (merged)', '%.3f' % r1 if r1 is not None else '—', ' (stated %.3f)' % stated if stated is not None else ''))
        if res['relation'] == 'lattice' and res.get('shift') is not None and rows[0] and rows[1]:
            M = res['M']
            a_on_b = H.model_r1(B_, H.reindex(rows[0], M))        # A's reflections on B's axes, against B's atoms
            b_on_a = H.model_r1(A, H.reindex(rows[1], M, inverse=True))
            if a_on_b[0] is not None and b_on_a[0] is not None:
                out.append("  each model on the other's reflections (re-indexed by the setting above): B's atoms on A's list R1 %.3f, A's atoms on B's list R1 %.3f" % (a_on_b[0], b_on_a[0]))
        elif rows[0] and rows[1]:
            out.append("  the two lists are of two lattices: neither model can be tried on the other's reflections")
    except Exception as e:
        out.append('  reflections: could not be compared (%s)' % str(e)[:80])
    return out


def compare(path_a, path_b, tol=SITE_TOL):
    """Read two .cif files and match them -> the result dict of `match`."""
    from pxrd_review import bv_check as B
    return match(B.Structure(path_a), B.Structure(path_b), tol)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('a', help='a .cif'); ap.add_argument('b', help='another .cif')
    ap.add_argument('--tol', type=float, default=SITE_TOL, help='how far apart two atoms may lie and be one place, Å (default %g)' % SITE_TOL)
    ap.add_argument('--all', action='store_true', help='list every pair of sites, not only the farthest')
    a = ap.parse_args(argv)
    try:
        res = compare(a.a, a.b, a.tol)
    except (ValueError, OSError, ArithmeticError) as e:          # a cell angle of 0 divides by zero: a file's fault, said as one
        raise SystemExit('pxrd compare: %s' % (e or 'a cell that cannot be a cell (an axis or angle of zero)'))
    text = lines(res, a.all)
    print('\n'.join(text[:-1] + data_lines(res) + text[-1:]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
