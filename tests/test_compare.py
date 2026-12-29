"""Unit tests for pxrd_review.compare — an invented structure, set and stacked other ways here.

    python3 -m unittest tests.test_compare -v
"""
import math, os, shutil, tempfile, unittest

from pxrd_review import bv_check as B, compare as C, lattice as LT

# an invented monoclinic structure: six sites on general positions, 24 atoms in the cell
TESTITE = """data_testite
_symmetry_space_group_name_H-M 'P 21/c'
_cell_length_a 7.104
_cell_length_b 9.312
_cell_length_c 11.218
_cell_angle_alpha 90
_cell_angle_beta 98.52
_cell_angle_gamma 90
loop_
_space_group_symop_operation_xyz
'x, y, z'
'-x, y+1/2, -z+1/2'
'-x, -y, -z'
'x, -y+1/2, z+1/2'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
Ca1 Ca 0.2134 0.1178 0.3391 1
S1 S 0.7012 0.3456 0.1234 1
O1 O 0.6020 0.2310 0.0480 1
O2 O 0.8930 0.3020 0.1810 1
O3 O 0.5890 0.4010 0.2130 1
O4 O 0.7200 0.4580 0.0390 1
"""
OTHER = TESTITE.replace('data_testite', 'data_otherite').replace('0.2134 0.1178 0.3391', '0.4410 0.3020 0.0720').replace('0.7012 0.3456 0.1234', '0.1020 0.0410 0.3890') \
    .replace('0.6020 0.2310 0.0480', '0.0310 0.4520 0.2760').replace('0.8930 0.3020 0.1810', '0.3350 0.0620 0.4410')

P1_HEAD = ("data_x\n_symmetry_space_group_name_H-M 'P 1'\n_cell_length_a %.5f\n_cell_length_b %.5f\n_cell_length_c %.5f\n_cell_angle_alpha %.4f\n"
           "_cell_angle_beta %.4f\n_cell_angle_gamma %.4f\nloop_\n_space_group_symop_operation_xyz\n'x, y, z'\nloop_\n_atom_site_label\n_atom_site_type_symbol\n"
           "_atom_site_fract_x\n_atom_site_fract_y\n_atom_site_fract_z\n_atom_site_occupancy\n%s\n")


def reset(st, M, shift, path, drop=None, swap=None):
    """`st` written on the axes M (rows: the new axes on the old) with the origin moved, as a P1 .cif. `drop`: a site
    left out; `swap`: (site, element) — a site given another element."""
    cell = LT._cell_of(LT._transform(LT._metric(st.cell), M))
    P = C._inverse_transpose(M); cos = C._cosets(P, abs(C._det(M)))
    rows = []; n = 0
    for s in st.sites:
        for p in s.positions:
            for t in cos:
                x = [(v + shift[i]) % 1.0 for i, v in enumerate(C._mul(P, [p[i] + t[i] for i in range(3)]))]
                n += 1
                if s.label == drop:
                    continue
                el = swap[1] if swap and s.label == swap[0] else s.element
                rows.append('%s%d %s %.5f %.5f %.5f 1' % (el, n, el, x[0], x[1], x[2]))
    with open(path, 'w') as f:
        f.write(P1_HEAD % (*cell, '\n'.join(rows)))


def restack(st, along_a, path):
    """One cell-thick layer of `st` stacked another way — the third axis c + along_a·a — as a P1 .cif on (a, b, c′)."""
    OA = C._ortho(st.cell)
    a, b, c = ([OA[r][k] for r in range(3)] for k in range(3))
    c2 = [c[i] + along_a * a[i] for i in range(3)]
    dot = lambda u, v: sum(x * y for x, y in zip(u, v)); norm = lambda u: math.sqrt(dot(u, u))
    ang = lambda u, v: math.degrees(math.acos(dot(u, v) / (norm(u) * norm(v))))
    cell = (norm(a), norm(b), norm(c2), ang(b, c2), ang(a, c2), ang(a, b))
    back = C._inverse(C._ortho(cell)); rows = []; n = 0
    for s in st.sites:
        for p in s.positions:
            x = C._mul(back, C._mul(OA, [v % 1.0 for v in p])); n += 1
            rows.append('%s%d %s %.5f %.5f %.5f 1' % (s.element, n, s.element, x[0] % 1.0, x[1] % 1.0, x[2] % 1.0))
    with open(path, 'w') as f:
        f.write(P1_HEAD % (*cell, '\n'.join(rows)))


def restack_sheared(st, along_a, shear, path):
    """As `restack`, with the layer's own mesh sheared: b′ = b + shear·a, every atom keeping its fractions of the mesh
    and its height — one layer, relaxed, stacked another way."""
    OA = C._ortho(st.cell)
    a, b, c = ([OA[r][k] for r in range(3)] for k in range(3))
    n, _ = C._unit(C._cross(a, b))
    b2 = [b[i] + shear * a[i] for i in range(3)]
    c2 = [c[i] + along_a * a[i] for i in range(3)]
    dot = lambda u, v: sum(x * y for x, y in zip(u, v)); norm = lambda u: math.sqrt(dot(u, u))
    ang = lambda u, v: math.degrees(math.acos(dot(u, v) / (norm(u) * norm(v))))
    cell = (norm(a), norm(b2), norm(c2), ang(b2, c2), ang(a, c2), ang(a, b2))
    to_mesh = C._inverse([[a[r], b[r], n[r]] for r in range(3)])                # Cartesian -> (fraction of a, fraction of b, height)
    back = C._inverse(C._ortho(cell))
    # B's own Cartesian frame has a along x and b′ in the xy plane, as A's has a and b: the plane and its normal are shared
    rows = []; k = 0
    for s in st.sites:
        for p in s.positions:
            f1, f2, h = C._mul(to_mesh, C._mul(OA, [v % 1.0 for v in p]))
            r = [f1 * a[i] + f2 * b2[i] + h * n[i] for i in range(3)]
            x = C._mul(back, r); k += 1
            rows.append('%s%d %s %.5f %.5f %.5f 1' % (s.element, k, s.element, x[0] % 1.0, x[1] % 1.0, x[2] % 1.0))
    with open(path, 'w') as f:
        f.write(P1_HEAD % (*cell, '\n'.join(rows)))


class Compare(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cmp_')
        self.a = os.path.join(self.tmp, 'testite.cif')
        with open(self.a, 'w') as f:
            f.write(TESTITE)
        self.st = B.Structure(self.a)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def other(self, name='b.cif', **kw):
        path = os.path.join(self.tmp, name)
        reset(self.st, kw.pop('M', ((1, 0, 1), (0, -1, 0), (-1, 0, 0))), kw.pop('shift', (0.31, 0.12, 0.77)), path, **kw)
        return path

    def test_one_arrangement_on_other_axes_and_another_origin(self):
        res = C.compare(self.a, self.other())
        self.assertEqual(res['relation'], 'lattice'); self.assertEqual(res['k'], 1)
        self.assertEqual((len(res['pairs']), len(res['subs']), res['only_a'], res['only_b']), (24, 0, [], []))
        self.assertLess(res['rms'], 0.002)
        text = '\n'.join(C.lines(res))
        self.assertIn('one arrangement: all 24 atoms superimpose', text)
        self.assertIn("B's axes on A's", text); self.assertIn('hydrogen is left out', text)
        # every site of A lands on atoms of its own element
        self.assertTrue(all(res['moved'][ia][0] == res['atoms_b'][ib][0] for ia, ib, _d, _v in res['pairs']))

    def test_the_same_file_and_a_plain_axis_swap(self):
        self.assertEqual(len(C.compare(self.a, self.a)['pairs']), 24)
        res = C.compare(self.a, self.other(M=((0, 0, 1), (0, 1, 0), (-1, 0, 0)), shift=(0, 0, 0)))
        self.assertEqual(len(res['pairs']), 24); self.assertLess(res['rms'], 0.002)

    def test_a_doubled_cell(self):
        res = C.compare(self.a, self.other(M=((1, 0, 0), (0, 2, 0), (0, 0, 1))))
        self.assertEqual((res['k'], res['swapped'], len(res['pairs'])), (2, False, 48))
        self.assertIn('(2 cells of A)', '\n'.join(C.lines(res)))
        back = C.compare(self.other(M=((1, 0, 0), (0, 2, 0), (0, 0, 1))), self.a)      # the larger cell given first: taken second
        self.assertTrue(back['swapped']); self.assertEqual(len(back['pairs']), 48)

    def test_a_site_of_another_element_and_a_site_left_out(self):
        res = C.compare(self.a, self.other(swap=('Ca1', 'Sr')))
        self.assertEqual((len(res['pairs']), len(res['subs'])), (20, 4))
        text = '\n'.join(C.lines(res))
        self.assertIn('one arrangement, with differences: 20 of 24 atoms superimpose', text)
        self.assertIn('Ca1 (Ca) in A', text); self.assertIn('(Sr) in B', text)
        res = C.compare(self.a, self.other(drop='O4'))
        self.assertEqual((len(res['pairs']), len(res['only_a']), res['only_b']), (20, 4, []))
        self.assertIn('in A only: O4 ×4', '\n'.join(C.lines(res)))

    def test_two_arrangements_on_one_lattice(self):
        b = os.path.join(self.tmp, 'otherite.cif')
        with open(b, 'w') as f:
            f.write(OTHER)
        res = C.compare(self.a, b)
        self.assertEqual(res['relation'], 'lattice')
        self.assertLess(len(res['pairs']) + len(res['subs']), 0.9 * 24)
        self.assertNotIn('one arrangement:', '\n'.join(C.lines(res)).replace('not one arrangement', ''))

    def test_two_lattices(self):
        b = os.path.join(self.tmp, 'far.cif')
        with open(b, 'w') as f:
            f.write(TESTITE.replace('7.104', '8.950').replace('9.312', '12.400').replace('11.218', '15.300'))
        res = C.compare(self.a, b)
        self.assertEqual(res['relation'], 'volumes'); self.assertIsNone(res['layer'])
        self.assertIn('not one lattice', '\n'.join(C.lines(res)))

    def test_one_layer_stacked_another_way(self):
        b = os.path.join(self.tmp, 'stack.cif'); restack(self.st, 0.37, b)
        res = C.compare(self.a, b)
        self.assertEqual(res['relation'], 'cells')                                  # the volumes agree, the lattices do not
        lay = res['layer']
        self.assertEqual((lay['per_cell'], lay['cell_b']), (24, 24)); self.assertLess(lay['rms'], 0.01)
        self.assertEqual(lay['mesh'][:2], (0, 1))                                   # the a × b mesh is the one in common
        text = '\n'.join(C.lines(res))
        self.assertIn('a layer in common', text); self.assertIn('one layer, stacked two ways', text)

    def test_a_layer_whose_mesh_is_sheared_in_the_other_model(self):
        # two stackings of one layer relax it: the mesh a × b is rectangular here and 5° off in the other model
        b = os.path.join(self.tmp, 'shear.cif'); restack_sheared(self.st, 0.37, 0.115, b)
        other = B.Structure(b)
        self.assertGreater(abs(other.cell[5] - 90.0), 4.0)                          # past the tolerance two cells of ONE lattice are held to
        res = C.compare(self.a, b)
        self.assertNotEqual(res['relation'], 'lattice')
        lay = res['layer']
        self.assertIsNotNone(lay); self.assertEqual(lay['mesh'][:2], (0, 1))
        self.assertEqual((lay['per_cell'], lay['cell_b']), (24, 24)); self.assertLess(lay['rms'], 0.02)
        text = '\n'.join(C.lines(res))
        self.assertIn('a layer in common', text); self.assertIn('sheared by', text); self.assertIn("stacked along B's c", text)

    def test_no_layer_is_said_of_the_meshes_tried(self):
        b = os.path.join(self.tmp, 'otherite.cif')
        with open(b, 'w') as f:
            f.write(OTHER.replace('_cell_length_c 11.218', '_cell_length_c 13.9'))     # shares a × b, the atoms are others
        res = C.compare(self.a, b)
        text = '\n'.join(C.lines(res))
        self.assertNotIn('a layer in common:', text)
        self.assertNotIn('not one layer', text)                                     # a miss is the search's, never a statement about the structures
        self.assertTrue('no slab of B was found' in text or 'is not ruled out' in text, text)

    def test_a_setting_and_a_vector_as_words(self):
        self.assertEqual(C._vector((1, 0, 1)), 'a + c'); self.assertEqual(C._vector((0, -2, 0)), '−2b'); self.assertEqual(C._vector((-1, 1, 0)), '−a + b')
        maps = C.lattice_maps(self.st.cell, self.st.cell)
        self.assertEqual(maps[0][1], ((1, 0, 0), (0, 1, 0), (0, 0, 1)))             # the simplest setting first
        self.assertTrue(all(abs(C._det(M)) == 1 for _m, M in maps))


if __name__ == '__main__':
    unittest.main()
