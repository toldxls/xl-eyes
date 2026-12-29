"""Unit tests for pxrd_review.hkl_tests — an invented structure and reflection lists computed from it here.

    python3 -m unittest tests.test_hkl_tests -v
"""
import os, shutil, tempfile, unittest

from pxrd_review import bv_check as B, hkl_tests as H, compare as C
from tests.test_compare import TESTITE

A_TWOFOLD = ((1, 0, 0), (0, -1, 0), (0, 0, -1))          # the two-fold along a, as it takes h k l to h −k −l


def with_list(cif_text, rows, hklf=4):
    """The .cif with a SHELX reflection list and the instruction that names its kind."""
    body = '\n'.join('%4d%4d%4d%8.2f%8.2f' % r for r in rows) + '\n   0   0   0    0.00    0.00\n'
    return cif_text + '_refine_ls_R_factor_gt 0.0200\n_diffrn_reflns_av_R_equivalents 0.0100\n_shelx_res_file\n;\nTITL test\nHKLF %d\nEND\n;\n_shelx_hkl_file\n;\n%s;\n' % (hklf, body)


def computed_rows(st, twin=None, fraction=0.0, hmax=(4, 5, 6)):
    """Every reflection to hmax with the intensity the model gives (scaled to 9000 at most), σ = 1 % + 0.5;
    `twin`: a second domain by that operation, of the given fraction."""
    hkls = [(h, k, l) for h in range(-hmax[0], hmax[0] + 1) for k in range(-hmax[1], hmax[1] + 1) for l in range(-hmax[2], hmax[2] + 1) if (h, k, l) != (0, 0, 0)]
    img = {q: tuple(twin[r][0] * q[0] + twin[r][1] * q[1] + twin[r][2] * q[2] for r in range(3)) for q in hkls} if twin else {}
    fc = H.fcalc2(st, set(hkls) | set(img.values()))
    val = {q: (1 - fraction) * fc[q] + (fraction * fc[img[q]] if twin else 0.0) for q in hkls}
    top = max(val.values())
    return [(q[0], q[1], q[2], 9000.0 * v / top, 0.01 * 9000.0 * v / top + 0.5) for q, v in val.items()]


class Reflections(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hkl_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def structure(self, text, name='t.cif'):
        path = os.path.join(self.tmp, name)
        with open(path, 'w') as f:
            f.write(text)
        return B.Structure(path)

    def test_the_list_is_read(self):
        st = self.structure(TESTITE)
        rows = computed_rows(st)
        got, note = H.read_reflections(self.structure(with_list(TESTITE, rows), 'a.cif'))
        self.assertEqual(len(got), len(rows)); self.assertEqual(note, '')
        self.assertEqual(got[0][:3], rows[0][:3]); self.assertAlmostEqual(got[0][3], rows[0][3], places=1)
        # numbers that run together in SHELX's fixed columns, and what follows the terminator is not data
        run = TESTITE + "_shelx_hkl_file\n;\n -10 -12   3 1234.56   12.30\n -10 -12   4123456.7 1234.50\n   0   0   0    0.00    0.00\n   1   1   1   99.00    1.00\n;\n"
        got, _ = H.read_reflections(self.structure(run, 'b.cif'))
        self.assertEqual(got, [(-10, -12, 3, 1234.56, 12.30), (-10, -12, 4, 123456.7, 1234.5)])
        got, why = H.read_reflections(self.structure(with_list(TESTITE, rows[:20], hklf=5), 'c.cif'))
        self.assertEqual(got, []); self.assertIn('HKLF 5', why)
        got, why = H.read_reflections(st)
        self.assertEqual(got, []); self.assertIn('embeds no reflection list', why)
        self.assertIn('embeds no reflection list', '\n'.join(H.lines(st, H.analyse(st))))

    def test_a_list_that_is_the_models(self):
        st0 = self.structure(TESTITE)
        st = self.structure(with_list(TESTITE, computed_rows(st0, hmax=(4, 9, 6))), 'a.cif')
        res = H.analyse(st)
        self.assertLess(res['rint'], 0.005); self.assertGreater(res['classes'], 100)
        own = [o for o in res['ops'] if o['own']]
        self.assertEqual([(o['order'], o['axis']) for o in own], [(2, (0, 1, 0))])
        self.assertLess(own[0]['r'], 0.005)
        cond = {c['label']: c for c in res['conditions']}
        for label in ('h0l, l odd', '0k0, k odd'):                                  # the c-glide and the screw axis of P 21/c
            self.assertTrue(cond[label]['required']); self.assertEqual(cond[label]['state'], 'absent')
        self.assertFalse(cond['h0l, h odd']['required']); self.assertEqual(cond['h0l, h odd']['state'], 'present')
        self.assertLess(res['model']['r1'], 0.01)
        text = '\n'.join(H.lines(st, res))
        self.assertIn('required by P 21/c and absent', text); self.assertIn("the model's", text)
        self.assertNotIn('OBSERVED', text); self.assertNotIn('a second domain fits', text); self.assertNotIn('does not reproduce', text)
        self.assertIn('(the .cif states 0.010)', text); self.assertIn('(the .cif states 0.020)', text)

    def test_a_lattice_with_more_symmetry_than_the_crystal(self):
        ortho = TESTITE.replace('_cell_angle_beta 98.52', '_cell_angle_beta 90')   # the cell of an orthorhombic crystal, the atoms of a monoclinic one
        st0 = self.structure(ortho)
        ops = H.lattice_operations(st0)
        self.assertEqual(sorted((o['axis'], o['own']) for o in ops), [((0, 0, 1), False), ((0, 1, 0), True), ((1, 0, 0), False)])
        st = self.structure(with_list(ortho, computed_rows(st0)), 'a.cif')
        res = H.analyse(st)
        along_a = next(o for o in res['ops'] if o['axis'] == (1, 0, 0))
        self.assertGreater(along_a['r'], 0.3); self.assertLess(along_a['atoms'][0], along_a['atoms'][1])
        self.assertTrue(all(t['fraction'] < 0.02 for t in res['model']['twins']))
        # a second domain by the two-fold along a, three parts in ten: found, with its fraction
        st = self.structure(with_list(ortho, computed_rows(st0, A_TWOFOLD, 0.30)), 'b.cif')
        res = H.analyse(st)
        t = next(t for t in res['model']['twins'] if t['op']['axis'] == (1, 0, 0))
        self.assertAlmostEqual(t['fraction'], 0.30, delta=0.02)
        self.assertGreater(t['r_before'], 0.10); self.assertLess(t['r_after'], 0.01)
        self.assertIn('a second domain fits: worth refining as a twin', '\n'.join(H.lines(st, res)))
        # half and half: the intensities obey the operation the model lacks
        st = self.structure(with_list(ortho, computed_rows(st0, A_TWOFOLD, 0.50)), 'c.cif')
        res = H.analyse(st)
        self.assertLess(next(o for o in res['ops'] if o['axis'] == (1, 0, 0))['r'], 0.01)
        self.assertIn('which the model does not use', '\n'.join(H.lines(st, res)))

    def test_a_list_of_another_model(self):
        st0 = self.structure(TESTITE)
        rows = computed_rows(st0)
        swapped = [(l, k, h, i, s) for h, k, l, i, s in rows]                         # indexed on other axes than the atoms
        st = self.structure(with_list(TESTITE, swapped), 'a.cif')
        text = '\n'.join(H.lines(st, H.analyse(st)))
        self.assertIn('the model does not reproduce this list', text)

    def test_operations_as_words_and_a_list_on_other_axes(self):
        self.assertEqual(H.describe(A_TWOFOLD), (2, (1, 0, 0)))
        self.assertEqual(H.describe(((-1, 0, 0), (0, 1, 0), (0, 0, 1))), (2, (1, 0, 0)))          # a mirror: with Friedel's law, the two-fold normal to it
        self.assertEqual(H.describe(((0, 1, 0), (-1, -1, 0), (0, 0, 1)))[0], 3)
        rows = [(1, 2, 3, 10.0, 1.0), (2, 1, 0, 5.0, 1.0)]
        M = ((1, 0, 0), (0, 2, 0), (0, 0, 1))                                        # a cell doubled along b
        self.assertEqual(H.reindex(rows, M), [(1, 4, 3, 10.0, 1.0), (2, 2, 0, 5.0, 1.0)])
        self.assertEqual(H.reindex(H.reindex(rows, M), M, inverse=True), rows)
        self.assertEqual(H.reindex(rows, M, inverse=True), [(1, 1, 3, 10.0, 1.0)])   # k odd on the doubled cell is no reflection of the small one
        self.assertEqual(H.friedel((-1, 2, 3)), (1, -2, -3)); self.assertEqual(H.friedel((0, -1, 5)), (0, 1, -5))

    def test_two_models_and_their_lists(self):
        st0 = self.structure(TESTITE)
        a = os.path.join(self.tmp, 'a.cif')
        with open(a, 'w') as f:
            f.write(with_list(TESTITE, computed_rows(st0)))
        text = '\n'.join(C.data_lines(C.compare(a, a)))
        self.assertIn('reflections of A:', text); self.assertIn("each model on the other's reflections", text)
        self.assertIn("B's atoms on A's list R1 0.00", text)
        plain = os.path.join(self.tmp, 'p.cif')
        with open(plain, 'w') as f:
            f.write(TESTITE)
        self.assertFalse(any('reflections' in ln for ln in C.data_lines(C.compare(plain, plain))))


if __name__ == '__main__':
    unittest.main()
