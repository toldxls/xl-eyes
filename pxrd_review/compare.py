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
    reach = min(4, max(2, k))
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
    rare = common[0]
    a0 = _mul(OA, atoms_a[mt.by_el[rare][0]][1])
    cart_b = [_mul(OB, p) for _el, p, _o, _l in atoms_b]
    best = None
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
            d_a = _volume(cell_a) / area_a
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
                    seen = {}                                     # the anchor may lie at the layer's edge: its side above and its side below are looked at apart
                    for side in (1, -1):
                        part = [k for k, t in enumerate(todo) if t[0][2] * side >= 0][:PROBE]
                        for k in part:
                            if k not in seen:
                                seen[k] = near_of(todo[k][0], todo[k][2])
                        if sum(1 for k in part if seen[k]) >= min(SLAB_MIN, len(part)):
                            break
                    else:
                        continue                                  # the atoms nearest the one laid on its like miss on both sides: not this way round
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


def _vector(v, axes='abc'):
    """(1, 0, 1) -> 'a + c'; (0, -2, 0) -> '−2b'."""
    parts = []
    for coef, ax in zip(v, axes):
        if not coef:
            continue
        mag = '' if abs(coef) == 1 else '%d' % abs(coef)
        parts.append(('− ' if coef < 0 else '+ ') + mag + ax)
    s = ' '.join(parts)
    return ('−' + s[2:]) if s.startswith('− ') else s[2:]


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
        """How many of `pts` (+ shift) have an atom of `el` within tol — stops once `need` cannot be reached."""
        idx = self.by_el.get(el, []); n = 0; left = len(pts)
        for p in pts:
            q = [p[0] + shift[0], p[1] + shift[1], p[2] + shift[2]]
            if any(self.dist(q, self.b[i][1])[0] is not None and self.dist(q, self.b[i][1])[0] <= self.tol for i in idx):
                n += 1
            left -= 1
            if n + left < need:
                break
        return n

    def pair(self, atoms_a, shift, blind=False, taken_a=(), taken_b=()):
        """Greedy pairs, nearest first: [(index in A, index in B, distance, displacement)]. `blind`: any element."""
        cand = []
        for ia, (el, p, _o, _l) in enumerate(atoms_a):
            if ia in taken_a:
                continue
            q = [p[0] + shift[0], p[1] + shift[1], p[2] + shift[2]]
            for ib in (range(len(self.b)) if blind else self.by_el.get(el, [])):
                if ib in taken_b:
                    continue
                d, vec = self.dist(self.b[ib][1], q)
                if d is not None and d <= self.tol:
                    cand.append((d, ia, ib, vec))
        cand.sort(key=lambda t: t[0])
        used_a, used_b, out = set(), set(), []
        for d, ia, ib, vec in cand:
            if ia in used_a or ib in used_b:
                continue
            used_a.add(ia); used_b.add(ib); out.append((ia, ib, d, vec))
        return out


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


def best_origin(moved, atoms_b, mt):
    """The origin that puts most of `moved` (atoms already on B's axes) on the atoms of B -> {'shift', 'pairs', 'rms',
    'whole'} or None when no origin puts any there. An atom of the rarest element is laid on each of its like in
    turn; a shift is followed up only when most of that element, and of the next rarest, land; the shift is then
    refined on every pair."""
    tol = mt.tol
    count_b = {el: len(ix) for el, ix in mt.by_el.items()}
    count_a = {}
    for el, _p, _o, _l in moved:
        count_a[el] = count_a.get(el, 0) + 1
    common = sorted((el for el in count_a if el in count_b), key=lambda el: (min(count_a[el], count_b[el]), el))
    if not common:
        return None
    rare = common[0]; second = common[1] if len(common) > 1 else None
    pts = [p for el, p, _o, _l in moved if el == rare]
    pts2 = [p for el, p, _o, _l in moved if el == second][:24] if second else []
    need = max(1, int(math.ceil(0.75 * min(len(pts), count_b[rare]))))
    need2 = max(1, int(math.ceil(0.6 * min(len(pts2), count_b.get(second, 0))))) if pts2 else 0
    best = None
    for ib in mt.by_el[rare]:
        q = mt.b[ib][1]
        shift = [q[0] - pts[0][0], q[1] - pts[0][1], q[2] - pts[0][2]]
        if mt.hits(pts, rare, shift, need) < need or (pts2 and mt.hits(pts2, second, shift, need2) < need2):
            continue
        pairs = mt.pair(moved, shift)
        if pairs:                                                 # the origin was set on one atom: refine it on every pair
            n = float(len(pairs))
            mean = [sum(p[3][c] for p in pairs) / n for c in range(3)]
            shift = [shift[c] + mean[c] for c in range(3)]
            pairs = mt.pair(moved, shift)
        if not pairs:
            continue
        rms = math.sqrt(sum(p[2] ** 2 for p in pairs) / len(pairs))
        whole = len(pairs) == len(moved) == len(mt.b) and rms <= 0.3 * tol
        if best is None or (len(pairs), -rms) > (len(best['pairs']), -best['rms']):
            best = {'shift': shift, 'pairs': pairs, 'rms': rms, 'whole': whole}
        if whole:
            break
    return best


def match(st_a, st_b, tol=SITE_TOL):
    """The best superposition of two structures -> a dict: 'relation' ('lattice' when a setting was found and atoms
    compared, 'volumes' / 'cells' when the cells are no multiple / not one lattice), and for 'lattice' the setting
    (M, hand, shift), the pairs, the substitutions and what is left in each model. A is the model with the smaller cell
    ('swapped' says the arguments were turned round to make it so)."""
    cell_a, cell_b = tuple(st_a.cell), tuple(st_b.cell)
    swapped = _volume(cell_a) > _volume(cell_b) * (1 + VOL_TOL)
    if swapped:
        st_a, st_b = st_b, st_a; cell_a, cell_b = cell_b, cell_a
    ratio = _volume(cell_b) / _volume(cell_a); k = int(round(ratio))
    res = {'swapped': swapped, 'a': st_a, 'b': st_b, 'ratio': ratio, 'k': k, 'tol': tol}
    atoms_a, atoms_b = atoms_of(st_a), atoms_of(st_b)
    res['atoms_a'], res['atoms_b'] = atoms_a, atoms_b
    maps = [] if (k < 1 or k > MAX_MULTIPLE or abs(ratio - k) > VOL_TOL * k) else lattice_maps(cell_a, cell_b, k)
    if not maps:
        res['relation'] = 'cells' if (1 <= k <= MAX_MULTIPLE and abs(ratio - k) <= VOL_TOL * k) else 'volumes'
        res['mesh'] = shared_mesh(cell_a, cell_b, ang_tol=MESH_ANG_TOL)
        res['layer'] = common_layer(cell_a, cell_b, atoms_a, atoms_b, res['mesh'], tol) if res['mesh'] else None
        return res
    res['relation'] = 'lattice'; res['maps'] = len(maps)
    mt = _Matcher(cell_b, atoms_b, tol)
    best = None
    for misfit, M in maps:
        P = _inverse_transpose(M)
        cos = _cosets(P, k)
        moved = [(el, [x % 1.0 for x in _mul(P, (p[0] + t[0], p[1] + t[1], p[2] + t[2]))], o, lab) for el, p, o, lab in atoms_a for t in cos]
        got = best_origin(moved, atoms_b, mt)
        if got is None:
            continue
        key = (len(got['pairs']), -round(got['rms'], 2))          # a hundredth of an ångström decides nothing: among equals the plainer setting, tried first, stays
        if best is None or key > best['key']:
            best = dict(got, key=key, M=M, misfit=misfit, moved=moved)
        if got['whole']:
            break                                                 # every atom on an atom: no better setting to look for
    if best is None or len(best['pairs']) < PART * max(len(best['moved']), len(atoms_b)):
        res['mesh'] = shared_mesh(cell_a, cell_b, ang_tol=MESH_ANG_TOL)                 # one lattice within the tolerances, another arrangement: a layer stacked another way can be that too
        res['layer'] = common_layer(cell_a, cell_b, atoms_a, atoms_b, res['mesh'], tol) if res['mesh'] else None
    if best is None:
        res['pairs'] = []; res['subs'] = []; res['moved'] = [(el, p, o, lab) for el, p, o, lab in atoms_a for _t in range(k)]
        res['only_a'] = list(range(len(res['moved']))); res['only_b'] = list(range(len(atoms_b)))
        res['M'] = maps[0][1]; res['shift'] = None; res['rms'] = None
        return res
    used_a = {p[0] for p in best['pairs']}; used_b = {p[1] for p in best['pairs']}
    subs = mt.pair(best['moved'], best['shift'], blind=True, taken_a=used_a, taken_b=used_b)
    used_a |= {p[0] for p in subs}; used_b |= {p[1] for p in subs}
    res.update(M=best['M'], shift=[x % 1.0 for x in best['shift']], pairs=best['pairs'], subs=subs, moved=best['moved'], rms=best['rms'],
               only_a=[i for i in range(len(best['moved'])) if i not in used_a], only_b=[i for i in range(len(atoms_b)) if i not in used_b])
    return res


def _contents(atoms):
    n = {}
    for el, _p, _o, _l in atoms:
        n[el] = n.get(el, 0) + 1
    return ' '.join('%s%d' % (el, n[el]) for el in sorted(n))


def _model(tag, st, atoms):
    c = st.cell
    return ['  %s  %s — %s, a %.4f b %.4f c %.4f Å, α %.2f β %.2f γ %.2f°, V %.1f Å³' % (tag, os.path.basename(st.path), st.sg, c[0], c[1], c[2], c[3], c[4], c[5], _volume(c)),
            '     %d atoms in the cell without hydrogen: %s' % (len(atoms), _contents(atoms))]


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
        how = 'laid on that mesh%s' % (', turned over' if lay['up'] < 0 else '')
        if lay['per_cell'] >= LAYER_SHARE * lay['cell_b']:
            normal = 'abc'[3 - lay['mesh'][0] - lay['mesh'][1]]
            out.append('  a mesh in common: ' + mesh_words(*lay['mesh']))
            out.append("  a layer in common: %s, a slab of B %.1f Å thick lies on A — %s; it holds %d of the %d atoms of B's cell" % (how, lay['thick'], found, lay['per_cell'], lay['cell_b']))
            out.append("  the layers are stacked along B's %s and repeat every %.2f Å in A and %.2f Å in B along the normal to the mesh; %s" % (
                normal, lay['d_a'], lay['d_b'], 'the slab runs over the whole of the stretch looked at (one repeat either way)' if lay['thick'] >= 1.8 * lay['d_b'] else
                'outside the slab the atoms of B meet none of A: one layer, stacked two ways'))
        elif not only_a_layer:
            out.append('  a mesh in common: ' + mesh_words(*lay['mesh']))
            out.append("  no layer in common was found: %s, the thickest slab of B that lies on A is %.1f Å — %s; that is %d of the %d atoms of B's cell, against a layer repeat of %.2f Å. "
                       'That is the best of the meshes tried (%s) at this tolerance (--tol widens it): a layer on another plane, or one more distorted, is not ruled out'
                       % (how, lay['thick'], found, lay['per_cell'], lay['cell_b'], lay['d_b'], tried))
    elif not only_a_layer:
        for i, j, pairs in res.get('mesh') or []:
            out.append('  a mesh in common: %s — no slab of B was found lying on A along it' % mesh_words(i, j, *pairs[0]))
        if not res.get('mesh'):
            out.append('  no mesh in common either: no two lattice vectors of A have the lengths (within %g %%) and nearly the angle (within %g°) of two of B\'s axes' % (LEN_TOL * 100, MESH_ANG_TOL))
    return out


def lines(res, show_all=False):
    """The comparison as text."""
    A, B = res['a'], res['b']
    out = ['Structure comparison — %s | %s' % (os.path.basename(A.path), os.path.basename(B.path))]
    if res['swapped']:
        out.append('  (the model with the smaller cell is taken first)')
    out += _model('A', A, res['atoms_a']) + _model('B', B, res['atoms_b'])
    if res['relation'] in ('volumes', 'cells'):
        if res['relation'] == 'volumes':
            out.append('  lattice: the cell volumes stand as %.3f : 1 — no whole multiple, so the two are not one lattice' % res['ratio'])
        else:
            out.append('  lattice: no three lattice vectors of A have the lengths and angles of B\'s axes (within %g %% and %g°) — the two are not one lattice' % (LEN_TOL * 100, ANG_TOL))
        out += _layer_lines(res)
        out.append('  hydrogen is left out of the comparison; information only')
        return out
    M = res['M']; hand = _det(M)
    setting = "a′ = %s, b′ = %s, c′ = %s" % tuple(_vector(r) for r in M)
    out.append("  lattice: B's axes on A's — %s%s%s" % (setting, ' (%d cells of A)' % res['k'] if res['k'] > 1 else '',
                                                         '; the hand is reversed: B is set as the inverse of A' if hand < 0 else ''))
    n_a, n_b = len(res['moved']), len(res['atoms_b'])
    n_pair, n_sub = len(res['pairs']), len(res['subs'])
    if res['shift'] is None or not n_pair:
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
    except (ValueError, OSError) as e:
        raise SystemExit('pxrd compare: %s' % e)
    text = lines(res, a.all)
    print('\n'.join(text[:-1] + data_lines(res) + text[-1:]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
