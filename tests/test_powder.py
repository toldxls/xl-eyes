"""Unit tests for pxrd_review.powder_calc and pxrd_review.pxrd_audit — rutile's pattern is known (PDF 21-1276:
110 = 100, 101 ≈ 50, 111 ≈ 20, 211 ≈ 60, 220 ≈ 20; h00 with h odd absent in P4₂/mnm).

    python3 -m unittest tests.test_powder -v
"""
import os, math, shutil, tempfile, unittest

from pxrd_review import powder_calc as PC, pxrd_audit as PA, bv_check as B
from tests.test_bv_check import RUTILE, _write


def _line(pat, st, hkl):
    for x in pat:
        if hkl in PC.equivalents(st, x['hkl']):
            return x
    return None


class Pattern(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pc_')
        self.cif = _write(self.tmp, 'rutile.cif', RUTILE)
        self.st = B.Structure(self.cif)
        self.pat = PC.pattern(self.cif, 1.5406, 1.3, structure=self.st)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_rutile(self):
        l110 = _line(self.pat, self.st, (1, 1, 0)); l101 = _line(self.pat, self.st, (1, 0, 1)); l211 = _line(self.pat, self.st, (2, 1, 1))
        self.assertAlmostEqual(l110['d'], 3.248, places=3); self.assertEqual(l110['I'], 100.0); self.assertEqual(l110['m'], 4)
        self.assertTrue(40 <= l101['I'] <= 60, l101); self.assertTrue(45 <= l211['I'] <= 70, l211)
        self.assertEqual(l211['m'], 16)
        self.assertIsNone(_line(self.pat, self.st, (1, 0, 0)))                     # the 4₂ screw / n glide: h00, h odd, absent
        self.assertEqual([x for x in self.pat if x['hkl'] == (1, 1, 0)][0]['tth'], self.pat[0]['tth'])
        self.assertAlmostEqual(self.pat[0]['tth'], 27.44, places=1)

    def test_equivalents_and_form_factors(self):
        self.assertEqual(len(PC.equivalents(self.st, (2, 1, 1))), 16)
        self.assertEqual(len(PC.equivalents(self.st, (1, 1, 0))), 4)
        self.assertAlmostEqual(PC.f_of(PC.form_factor('O'), 0.0), 8.0, places=1)    # f(0) = Z
        self.assertAlmostEqual(PC.f_of(PC.form_factor('Ti', 4, ions=True), 0.0), 18.0, places=1)
        self.assertEqual(PC.wavelength('Mo'), 0.71073); self.assertEqual(PC.wavelength('1.54'), 1.54)

    def test_wavelength_moves_lp_not_the_lines(self):
        mo = PC.pattern(self.cif, 0.71073, 1.3, structure=self.st)
        self.assertEqual([x['hkl'] for x in mo], [x['hkl'] for x in self.pat])
        self.assertGreater(_line(mo, self.st, (2, 1, 1))['I'], _line(self.pat, self.st, (2, 1, 1))['I'])   # Lp falls off less steeply at short λ: the high-angle line gains


def _docx_table(path, rows, groups):
    """A proposal-style powder table: Iobs dobs dcalc Icalc hkl, the Iobs/dobs cells merged down each group."""
    from docx import Document
    doc = Document()
    t = doc.add_table(rows=1, cols=5)
    for i, h in enumerate(('Iobs', 'dobs', 'dcalc', 'Icalc', 'hkl')):
        t.rows[0].cells[i].text = h
    for r in rows:
        c = t.add_row().cells
        c[0].text, c[1].text, c[2].text, c[3].text, c[4].text = r
    for a, b in groups:                                                    # (first row, last row) of a merged group, 1-based data rows
        t.cell(a, 0).merge(t.cell(b, 0)); t.cell(a, 1).merge(t.cell(b, 1))
    doc.add_paragraph('Unit-cell parameters refined from powder data: a = 4.594(2), c = 2.959(1) Å')
    doc.save(path)
    return path


class Audit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pa_')
        self.cif = _write(self.tmp, 'rutile.cif', RUTILE)
        self.st = B.Structure(self.cif)
        self.pat = [x for x in PC.pattern(self.cif, 1.5406, 1.35, structure=self.st) if x['I'] >= 1]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def table_from(self, pat, cell=None, drop=()):
        """Rows and merged groups from a pattern: each line its own observed line, dcalc from `cell` when given."""
        rows = []
        for x in pat:
            if x['hkl'] in drop:
                continue
            d = PA.d_of(cell, x['hkl']) if cell else x['d']
            rows.append(('%.0f' % max(x['I'], 1), '%.3f' % d, '%.3f' % d, '%.0f' % max(x['I'], 1), ' '.join(str(v) for v in x['hkl'])))
        return rows

    def test_clean_table_reproduces(self):
        path = _docx_table(os.path.join(self.tmp, 'm.docx'), self.table_from(self.pat), [])
        rows, dec = PA.read_docx_powder(path)
        self.assertEqual(len(rows), len(self.pat)); self.assertEqual(dec, 3); self.assertTrue(all(r['group'] for r in rows))
        out = PA.audit(path, self.cif)
        self.assertEqual([r['kind'] for r in out['records']], [], out['lines'])
        self.assertTrue(any('follows from the .cif' in ln for ln in out['lines']), out['lines'])
        self.assertTrue(any('rms 0.' in ln and 'Icalc' in ln for ln in out['lines']), out['lines'])

    def test_fit_cell(self):
        rows = [{'hkl': x['hkl'], 'dcalc': round(x['d'], 4)} for x in self.pat]
        cell, rms, sig = PA.fit_cell(rows, 'tetragonal')
        self.assertAlmostEqual(cell[0], 4.5937, places=3); self.assertAlmostEqual(cell[2], 2.9587, places=3)
        self.assertLess(rms, 0.0002)
        self.assertEqual(PA._system(self.st.cell, 'P 42/m n m'), 'tetragonal')
        self.assertEqual(PA._system((10.0, 10.0, 12.0, 90, 90, 90), 'P b c a'), 'orthorhombic')      # a = b by chance
        self.assertEqual(PA._system((10.0, 15.0, 5.0, 90, 106.9, 90), 'C 2/m'), 'monoclinic-b')
        self.assertEqual(PA._system((5.0, 5.0, 5.0, 90, 90, 90), 'F m -3 m'), 'cubic')

    def test_a_cubic_cell_is_stated_by_its_a_alone(self):
        cells = PA.manuscript_cells(['Unit cell: a = 10.123(2) Å, V = 1037.4 Å3'], 'cubic')
        self.assertEqual([c[1][:3] for c in cells], [(10.123, 10.123, 10.123)])
        self.assertEqual(PA.manuscript_cells(['Unit cell: a = 10.123(2) Å'], 'tetragonal'), [])   # needs its c

    def test_dcalc_from_another_cell_is_a_flag(self):
        other = (4.6100, 4.6100, 2.9587, 90, 90, 90)                                   # a 0.35 % longer
        path = _docx_table(os.path.join(self.tmp, 'm.docx'), self.table_from(self.pat, cell=other), [])
        out = PA.audit(path, self.cif)
        cell = [r for r in out['records'] if r['kind'] == 'cell']
        self.assertEqual(len(cell), 1, out['lines']); self.assertEqual(cell[0]['severity'], 'flag')
        self.assertIn('a = 4.61', cell[0]['text']); self.assertIn('the .cif', cell[0]['text']); self.assertIn('is off by 0.3', cell[0]['text'])

    def test_a_strong_line_left_out_is_a_flag(self):
        # 211 (I ≈ 60) dropped but its observed line kept, explained by a weak line: the table must have it
        rows = self.table_from(self.pat, drop=((2, 1, 1),))
        l211 = [x for x in self.pat if x['hkl'] in PC.equivalents(self.st, (2, 1, 1))][0]
        rows.append(('60', '%.3f' % l211['d'], '%.3f' % (l211['d'] + 0.002), '1', '5 5 5'))
        path = _docx_table(os.path.join(self.tmp, 'm.docx'), rows, [])
        out = PA.audit(path, self.cif)
        om = [r for r in out['records'] if r['kind'] == 'omitted']
        self.assertEqual(len(om), 1, out['lines']); self.assertEqual(om[0]['severity'], 'flag'); self.assertIn('2 1 1', om[0]['text'])

    def test_a_weak_line_left_out_is_a_note(self):
        weak = min(self.pat, key=lambda x: x['I'])                                     # the weakest line ≥ 1 of 100
        rows = self.table_from(self.pat, drop=(weak['hkl'],))
        rows.append(('9', '%.3f' % weak['d'], '%.3f' % weak['d'], '8', '5 5 5'))          # a stronger line listed there: the weak one is information
        out = PA.audit(_docx_table(os.path.join(self.tmp, 'm.docx'), rows, []), self.cif)
        om = [r for r in out['records'] if r['kind'] == 'omitted']
        self.assertTrue(not om or om[0]['severity'] == 'note', out['lines'])

# a monoclinic cell (P 1 21/c 1, β = 101.2°): h k l and −h k l are different lines
MONO = """data_mono
_chemical_formula_sum 'Ca S O4'
_cell_length_a 6.993
_cell_length_b 7.001
_cell_length_c 6.245
_cell_angle_alpha 90
_cell_angle_beta 101.20
_cell_angle_gamma 90
_cell_formula_units_Z 4
_space_group_name_H-M_alt 'P 1 21/c 1'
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
_atom_site_U_iso_or_equiv
Ca1 Ca 0.2500 0.1200 0.0800 0.010
S1 S 0.7400 0.3500 0.2100 0.010
O1 O 0.6100 0.2200 0.0700 0.015
O2 O 0.9300 0.2700 0.2900 0.015
O3 O 0.6500 0.4200 0.3900 0.015
O4 O 0.7800 0.5100 0.0800 0.015
"""

# a 6c site (x, 2x, z) of P 63 m c whose constrained pair is printed rounded, each to its own last digit
HEX = """data_hex
_chemical_formula_sum 'S Zn'
_cell_length_a 3.8230
_cell_length_b 3.8230
_cell_length_c 6.2610
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 120
_cell_formula_units_Z 2
_space_group_name_H-M_alt 'P 63 m c'
loop_
_space_group_symop_operation_xyz
'x, y, z'
'-y, x-y, z'
'-x+y, -x, z'
'-x, -y, z+1/2'
'y, -x+y, z+1/2'
'x-y, x, z+1/2'
'-y, -x, z'
'-x+y, y, z'
'x, x-y, z'
'y, x, z+1/2'
'x-y, -y, z+1/2'
'-x, -x+y, z+1/2'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_U_iso_or_equiv
Zn1 Zn 0.3333 0.6667 0.0000 0.010
S1 S 0.1536 0.3073 0.3750 0.010
"""


class Indices(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pi_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_an_overbar_belongs_to_its_digit(self):
        for t, hkl in (('2 1 -1', (2, 1, -1)), ('2 1 1\u0305', (2, 1, -1)), ('2\u0305 1 1', (-2, 1, 1)), ('1\u03051 2', (-1, 1, 2)), ('2 1 1\u0304', (2, 1, -1)),
                       ('\u22122 1 1', (-2, 1, 1)), ('2 1 \u00af1', (2, 1, -1)), ('2 1 \u203e1', (2, 1, -1)), ('2 \u03051 1', (2, -1, 1)),
                       ('211', (2, 1, 1)), ('2\u030511', (-2, 1, 1)), ('-211', (-2, 1, 1)), ('10 0 2', (10, 0, 2))):
            self.assertEqual(PA._hkl(t), hkl, repr(t))
        self.assertIsNone(PA._hkl('1002')); self.assertIsNone(PA._hkl('10 2'))                      # not three indices by any one reading

    def test_headers_with_units_and_the_4_3_axis(self):
        self.assertEqual([PA._hdr(h) for h in ('dcalc (Å)', 'dobs (Å)', 'dcalc, Å', 'dcalc/Å', 'd(calc) [Å]', 'dcalc', 'h k l', 'Iobs')],
                         ['dcalc', 'dobs', 'dcalc', 'dcalc', 'dcalc', 'dcalc', 'hkl', 'iobs'])
        tet = (7.456, 7.456, 8.604, 90, 90, 90)
        for sg in ('P 43 21 2', 'P 43', 'P 43 2 2', 'P4322', 'P4(3)2(1)2', 'P 41 21 2'):
            self.assertEqual(PA._system(tet, sg), 'tetragonal', sg)
        for sg in ('P 43 3 2', 'I -4 3 d', 'P 21 3', 'P a -3', 'F d -3 m', 'F 4 3 2'):
            self.assertEqual(PA._system((7.456, 7.456, 7.456, 90, 90, 90), sg), 'cubic', sg)

    def _mono_table(self, name, fmt, scale, units=' (Å)', drop=None):
        """Every line of the monoclinic pattern in a table whose dcalc column comes from a cell `scale` times the .cif's;
        `drop(pattern)` names one line to leave out, its observed line kept under a weak line of no index of the cell."""
        from docx import Document
        cif = _write(self.tmp, 'mono.cif', MONO); st = B.Structure(cif)
        pat = [x for x in PC.pattern(cif, 1.5406, 1.6, structure=st) if x['I'] >= 2.0]
        self.assertGreater(sum(1 for x in pat if min(x['hkl']) < 0), 5)
        doc = Document()
        doc.add_paragraph('Powder X-ray data were collected with Cu Kα radiation. Unit-cell parameters refined from the powder data: a = %.4f(10), b = %.4f(10), c = %.4f(10) Å, β = 101.20(1)°.'
                          % (6.993 * scale, 7.001 * scale, 6.245 * scale))
        t = doc.add_table(rows=1, cols=5)
        for c, h in zip(t.rows[0].cells, ('Iobs', 'dobs' + units, 'dcalc' + units, 'Icalc', 'hkl')):
            c.text = h
        gone = drop(pat) if drop else None
        for x in pat:
            r = t.add_row().cells
            r[0].text = '%d' % round(x['I']); r[1].text = '%.3f' % (x['d'] * scale); r[2].text = '%.3f' % (x['d'] * scale)
            r[3].text, r[4].text = ('1', '9 9 9') if x is gone else ('%d' % round(x['I']), fmt(x['hkl']))
        path = os.path.join(self.tmp, name); doc.save(path)
        return (path, cif, len(pat)) if not drop else (path, cif, gone)

    def test_a_table_with_combining_overbars_is_read_as_typed(self):
        bar = lambda h: ' '.join(('%d\u0305' % -v) if v < 0 else '%d' % v for v in h)
        for scale in (1.0, 1.003):
            path, cif, n = self._mono_table('bar.docx', bar, scale)
            out = PA.audit(path, cif)
            self.assertEqual(len(out['rows']), n)
            self.assertEqual([r for r in out['records'] if r['kind'] in ('omitted', 'cell')], [], out['lines'])
            self.assertTrue(any('dcalc: the column follows from' in ln for ln in out['lines']), out['lines'])

    def test_a_row_whose_signs_are_lost_hides_none_of_its_family(self):
        # the overbars gone (drawn objects, a font's glyph) and the column computed from the powder cell: every reflection is
        # in the table under an index with the wrong sign — none of them is omitted
        lost = lambda h: ' '.join('%d' % abs(v) for v in h)
        for scale in (1.0018, 1.003):
            path, cif, n = self._mono_table('lost.docx', lost, scale, units='')
            out = PA.audit(path, cif)
            self.assertEqual(len(out['rows']), n)
            self.assertEqual([r['text'] for r in out['records'] if r['kind'] == 'omitted'], [], out['lines'])
        # with its signs as typed, a column that runs off the .cif's cell still shows a strong line left out
        signed = lambda h: ' '.join(str(v) for v in h)
        strongest_negative = lambda pat: max((x for x in pat if min(x['hkl']) < 0), key=lambda x: x['I'])
        path, cif, gone = self._mono_table('gone.docx', signed, 1.0018, units='', drop=strongest_negative)
        om = [r for r in PA.audit(path, cif)['records'] if r['kind'] == 'omitted']
        self.assertEqual([r['severity'] for r in om], ['flag'], om); self.assertIn(' '.join(str(v) for v in gone['hkl']) + ' ', om[0]['text'])

    def test_images_of_a_special_position_are_one_atom(self):
        cif = _write(self.tmp, 'hex.cif', HEX); st = B.Structure(cif)
        self.assertEqual([s.mult for s in st.sites], [2, 6])
        atoms, _gs = PC.atoms_of(st)
        self.assertEqual(len(atoms), 8)                                                         # 2 Zn + 6 S, as the multiplicities say
        exact = _write(self.tmp, 'hex2.cif', HEX.replace('0.3073', '0.3072')); st2 = B.Structure(exact)
        a, b = PC.pattern(cif, 1.5406, 1.2, structure=st), PC.pattern(exact, 1.5406, 1.2, structure=st2)
        self.assertEqual([x['hkl'] for x in a], [x['hkl'] for x in b])
        self.assertLess(max(abs(x['I'] - y['I']) for x, y in zip(a, b)), 1.0)                   # one digit of rounding moves no line by a point



class PreferredOrientation(unittest.TestCase):
    """The March–Dollase fit of observed intensities to the computed pattern — an invented structure, intensities
    computed from it and then given a preferred orientation here."""
    @classmethod
    def setUpClass(cls):
        import os, tempfile
        from pxrd_review import bv_check as B, powder_calc as PC
        from tests.test_compare import TESTITE
        cls.tmp = tempfile.mkdtemp(prefix='po_')
        path = os.path.join(cls.tmp, 't.cif')
        with open(path, 'w') as f:
            f.write(TESTITE)
        cls.st = B.Structure(path)
        pat = sorted(PC.pattern(path, 1.5406, 1.1, structure=cls.st), key=lambda x: -x['d'])
        cls.pat = pat
        # observed lines: runs of computed lines 0.3 % wide at most, with 0.8 % of clear space either side
        runs = [[pat[0]]]
        for x in pat[1:]:
            if abs(runs[-1][-1]['d'] - x['d']) <= 0.002 * x['d']:
                runs[-1].append(x)
            else:
                runs.append([x])
        cls.alone = []
        for i, run in enumerate(runs):
            hi, lo = run[0]['d'], run[-1]['d']
            clear = (i == 0 or runs[i - 1][-1]['d'] - hi >= 0.008 * hi) and (i == len(runs) - 1 or lo - runs[i + 1][0]['d'] >= 0.008 * lo)
            if clear and hi - lo <= 0.003 * hi and sum(x['I'] for x in run) > 0.1:
                cls.alone.append(run)

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def observed(self, r, H):
        from pxrd_review import powder_calc as PC, pxrd_audit as PA
        Gs = PC._inv3(self.st.G)
        dot = lambda u, v: sum(u[i] * Gs[i][j] * v[j] for i in range(3) for j in range(3))
        out = []
        for run in self.alone:
            tot = 0.0
            for x in run:
                eq = PC.equivalents(self.st, x['hkl'])
                tot += x['I'] * sum(PA._march(r, min(1.0, dot(H, e) ** 2 / (dot(H, H) * dot(e, e)))) for e in eq) / len(eq)
            out.append((0.5 * (run[0]['d'] + run[-1]['d']), tot))
        return out

    def test_plates_on_a_plane_are_found_with_their_r(self):
        from pxrd_review import pxrd_audit as PA
        self.assertGreaterEqual(len(self.alone), 15)
        po = PA.preferred_orientation(self.st, self.pat, self.observed(0.6, (0, 0, 1)))
        self.assertEqual(tuple(po['plane']), (0, 0, 1)); self.assertAlmostEqual(po['r'], 0.6, delta=0.03)
        self.assertGreater(po['r0'], 0.2); self.assertLess(po['r1'], 0.02)
        ln = PA.po_line(po, self.st, 'The crystals are platy. Cleavage is perfect on {001}.')
        self.assertIn('preferred orientation on (0 0 1)', ln); self.assertIn('plates lying on that plane', ln)
        self.assertIn('which is the plane the text gives (‘Cleavage is perfect on {001}’)', ln)
        self.assertNotIn('which is', PA.po_line(po, self.st, 'Cleavage is perfect on {010}.'))
        self.assertIn('the text names a Gandolfi measurement', PA.po_line(po, self.st, 'Powder data were collected with a Gandolfi camera.'))

    def test_a_random_powder_and_a_slight_one_say_nothing(self):
        from pxrd_review import pxrd_audit as PA
        po = PA.preferred_orientation(self.st, self.pat, self.observed(1.0, (0, 0, 1)))
        self.assertLess(po['r0'], 0.01); self.assertIsNone(PA.po_line(po, self.st, 'Cleavage is perfect on {001}.'))
        po = PA.preferred_orientation(self.st, self.pat, self.observed(0.9, (0, 0, 1)))
        self.assertIsNone(PA.po_line(po, self.st, 'Cleavage is perfect on {001}.'))       # r inside 0.8–1.25
        self.assertIsNone(PA.preferred_orientation(self.st, self.pat, self.observed(0.6, (0, 0, 1))[:6]))   # too few lines to fit

    def test_needles_and_the_elongation_the_text_gives(self):
        from pxrd_review import pxrd_audit as PA
        po = PA.preferred_orientation(self.st, self.pat, self.observed(1.9, (1, 0, 0)))
        self.assertEqual(tuple(po['plane']), (1, 0, 0)); self.assertAlmostEqual(po['r'], 1.9, delta=0.1)
        ln = PA.po_line(po, self.st, 'It forms acicular crystals elongated along [100], up to 2 mm long.')
        self.assertIn('needles or laths lying along its normal', ln); self.assertIn('which is the elongation the text gives', ln)

    def test_every_resolved_line_of_a_random_powder(self):
        # two observed lines 0.4 % apart must not each take the other's computed line: a random powder then has no misfit
        from pxrd_review import pxrd_audit as PA
        seen = []
        for x in self.pat:
            if x['I'] > 0.3 and not any(abs(d - x['d']) <= 0.002 * d for d, _i in seen):
                seen.append((x['d'], sum(y['I'] for y in self.pat if abs(y['d'] - x['d']) <= 0.002 * x['d'])))
        self.assertGreater(len(seen), 40)
        po = PA.preferred_orientation(self.st, self.pat, seen)
        self.assertLess(po['r0'], 0.06)
        self.assertIsNone(PA.po_line(po, self.st, 'Cleavage is perfect on {001}.'))

    def test_an_r_past_the_range_looked_at_is_a_bound(self):
        from pxrd_review import pxrd_audit as PA
        po = PA.preferred_orientation(self.st, self.pat, self.observed(0.12, (0, 0, 1)))
        ln = PA.po_line(po, self.st, '')
        self.assertIn('r ≤ 0.20', ln); self.assertIn('the best of the low-index planes tried', ln)
        self.assertIn('give in a flat specimen', ln)
        self.assertNotIn('flat specimen', PA.po_line(po, self.st, 'Powder data were collected in a glass capillary.'))   # the sense of r is the flat specimen's

    def test_what_is_not_the_habit(self):
        from pxrd_review import pxrd_audit as PA
        h = lambda t: [(k, i) for k, i, _w in PA.stated_habit(t)]
        self.assertEqual(h('Crystals are flattened on {001} and the observed forms are {001} and {110}.'), [('plane', (0, 0, 1))])
        self.assertEqual(h('No cleavage was observed, and the dominant forms are {100} and {011}.'), [])
        self.assertEqual(h('Cleavage is perfect on {001}; twinning on {110} is common.'), [('plane', (0, 0, 1))])
        self.assertEqual(h('The crystal was glued to a glass fibre, so that [001] was along the rotation axis.'), [])
        self.assertEqual(h('The mineral shows perfect {010} cleavage and a good cleavage {100}.'), [('plane', (0, 1, 0)), ('plane', (1, 0, 0))])
        self.assertEqual(PA.powder_randomised('Powder data were collected with the sample in a glass capillary.'), 'capillary')
        self.assertIsNone(PA.powder_randomised('The powder was not randomised.'))
        self.assertIsNone(PA.powder_randomised('For the powder pattern a Gandolfi camera was not available.'))

    def test_the_habit_a_text_states(self):
        from pxrd_review import pxrd_audit as PA
        got = PA.stated_habit('Crystals are tabular on {100} and elongated along [0 0 1]. Perfect cleavage on (0–10). The space group is P21/c. '
                              'Twinning on (101) was not seen.')
        self.assertEqual([(k, i) for k, i, _w in got], [('plane', (1, 0, 0)), ('axis', (0, 0, 1)), ('plane', (0, -1, 0))])
        self.assertEqual(PA.powder_randomised('Single-crystal data: a capillary. Powder data were recorded in Debye–Scherrer geometry.'), 'Debye–Scherrer')
        self.assertIsNone(PA.powder_randomised('Powder data were collected on a flat plate. The Gandolfi camera was not used for the crystal.'))


class PdfTableOrder(unittest.TestCase):
    def test_two_observed_lines_at_one_d_one_without_an_intensity(self):
        """The observed lines are sorted by d; two at the same d, one with no intensity read, compared None with a
        float and the whole powder section did not run."""
        from unittest import mock
        from pxrd_review import pxrd_audit as PA, paper_extract as PE
        obs = [(3.25, 100.0), (2.10, None), (2.10, 40.0), (1.50, None)]
        calc = [(3.25, 100.0, '1 1 0'), (2.10, 35.0, '2 0 0')]
        with mock.patch.object(PE, 'pxrd_table', return_value=(obs, calc)):
            rows, _dec = PA.read_pdf_powder('x.pdf')
        self.assertEqual([r['dcalc'] for r in rows], [3.25, 2.10])
        self.assertEqual(rows[1]['dobs'], 2.10)

if __name__ == '__main__':
    unittest.main()


class PowderRadiation(unittest.TestCase):
    def test_the_powder_sentence_names_the_anode(self):
        t = ('The Fe oxidation state was measured with the flank method, avoiding the ninth-order Fe Kα X-ray line of the microprobe. '
             'Single-crystal data were collected with a Mo Kα tube. Powder X-ray diffraction data were collected with CoKα radiation '
             'on a Rigaku R-AXIS Rapid II with an image plate.')
        self.assertEqual(PA.powder_radiation(t), 'Co')
        self.assertEqual(PA.powder_radiation('Data were collected with Cu Kα radiation.'), 'Cu')
        self.assertIsNone(PA.powder_radiation('no radiation named'))
        # the next sentence does not vouch for a mention: its powder words belong to its own Kα
        self.assertEqual(PA.powder_radiation('The single-crystal study used Mo Kα radiation for the structure refinement. '
                                             'Powder data were collected with Cu Kα radiation (λ = 1.5406 Å).'), 'Cu')
        self.assertEqual(PA.powder_radiation('Powder data were collected with Cu-Kα radiation. The single-crystal study used MoKα.'), 'Cu')
        self.assertEqual(PA.powder_radiation('Powder X-ray diffraction data were obtained with a Rigaku R-Axis Rapid II. '
                                             'Data were collected with MoKα radiation (λ = 0.71075 Å).'), 'Mo')

    def test_a_barred_index(self):
        from pxrd_review import paper_extract as PE
        self.assertEqual([PE._barred(t) for t in ('\u03051', '1\u0304', '\u00af2', '12', '1')], ['-1', '-1', '-2', '12', '1'])
        self.assertEqual(PE._hkl_of(['\u03051', '2', '3']), (-1, 2, 3))
