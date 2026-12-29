import unittest
"""Unit tests for the paper checks around the ideal formula, the charge balance, site dominance, the stated
Gladstone–Dale index and the cell's own volume and density: the precision a value is printed to, the formulas
that cannot be charged, and the readings that must not turn into a doubt about the paper.

    python3 -m unittest tests.test_paper_ideal_density -v
"""
import math, os, shutil, tempfile, unittest
from collections import OrderedDict

from pxrd_review import paper_extract as PE, proposal as PR, gd as GD

flags = lambda L: [x for x in L if PR.is_flag(x)]


class IdealWtPrecision(unittest.TestCase):
    FORMULAS = ('Cu4(SO4)(OH)6', 'KFe3+3(SO4)2(OH)6', 'Ca(UO2)2(PO4)2·11H2O', 'CaAl2Si2O7(OH)2·H2O', 'NaCa2Si3O8(OH)', 'Zn4Si2O7(OH)2·H2O')

    def test_a_one_decimal_list_adds_to_its_total_within_its_rounding(self):
        # every value the correct rounding of the formula's own wt%: the list may add to 99.9 or 100.1
        sums = set()
        for f in self.FORMULAS:
            idf = PE.ideal_formula('The ideal formula is %s.' % f); wt = PE.ideal_wt(idf[1], idf[0])
            lst = ', '.join('%s %.1f' % kv for kv in wt.items())
            sums.add(round(sum(round(v, 1) for v in wt.values()), 1))
            self.assertEqual(PE.ideal_wt_check('The ideal formula is %s, which requires %s, total 100.0 wt%%.' % (f, lst), {}), [], f)
        self.assertTrue(sums - {100.0}, sums)                               # the fixture does hold lists that miss 100.0 by a rounding

    def test_a_list_far_from_its_total_is_still_a_finding_at_the_decimals_printed(self):
        L = PE.ideal_wt_check('The ideal formula is Cu4(SO4)(OH)6, which requires CuO 70.4, SO3 17.7, H2O 11.0, total 100.0 wt%.', {})
        self.assertIn('the ideal wt% listed in the text add to 99.1 vs the total printed, 100.0', L)
        self.assertTrue(flags(L), L)
        # two decimals: the tolerance is what it was
        L = PE.ideal_wt_check('The ideal formula is Cu4(SO4)(OH)6, which requires CuO 70.35, SO3 17.70, H2O 11.95, total 100.05 wt%.', {})
        self.assertIn('the ideal wt% listed in the text add to 100.00 vs the total printed, 100.05', L)

    def _table(self, ideal):
        rows = [('K2O', 9.30), ('Fe2O3', 47.90), ('SO3', 31.90), ('H2O', 10.80)]
        return {'epma': {'head_cells': [('Constituent', 72.0), ('Mean', 150.0), ('SD', 330.0), ('Ideal', 390.0)],
                         'rows_all': [{'constituent': c, 'mean': m, 'all': [m, 0.2, i], 'xs': [150.0, 330.0, 390.0]} for (c, m), i in zip(rows, ideal)]}}

    def test_an_ideal_column_printed_to_one_decimal_is_held_to_one_decimal(self):
        t = 'The end-member formula is KFe3+3(SO4)2(OH)6.'                 # K2O 9.40, Fe2O3 47.83, SO3 31.97, H2O 10.79
        self.assertEqual(PE.ideal_wt_check(t, self._table([9.4, 47.8, 32.0, 10.8])), [])
        self.assertEqual(PE.ideal_wt_check(t, self._table([9.40, 47.83, 31.97, 10.79])), [])
        # one cell of a two-decimal column to one decimal ('47.8' beside '31.97'): its own rounding, not a slip
        self.assertEqual(PE.ideal_wt_check(t, self._table([9.40, 47.8, 31.97, 10.79])), [])

    def test_a_slip_in_the_ideal_column_is_still_found(self):
        t = 'The end-member formula is KFe3+3(SO4)2(OH)6.'
        L = PE.ideal_wt_check(t, self._table([9.4, 47.3, 32.0, 10.8]))
        self.assertIn("Fe2O3 47.3 in the table's Ideal column vs 47.83 from the ideal formula", L)
        L = PE.ideal_wt_check(t, self._table([9.40, 47.38, 31.97, 10.79]))
        self.assertIn("Fe2O3 47.38 in the table's Ideal column vs 47.83 from the ideal formula", L)
        L = PE.ideal_wt_check(t, self._table([9.40, 47.83, 31.92, 10.79]))    # 0.05 off at two decimals
        self.assertEqual(len(flags(L)), 1, L)


class ChargeBalanceStates(unittest.TestCase):
    def _run(self, f):
        return PE.charge_balance_check('Testite is a new mineral. The empirical formula (based on O apfu) is %s. It is green.' % f, {'name': 'testite'})

    def test_a_superscript_beside_a_group_of_another_valence_is_not_summed(self):
        # balanced as written (U5+ and two uranyl U6+; As3+ and an arsenate), and out by a whole O if every atom takes the superscript
        for f, el in (('Ca1.00U5+1.00(UO2)2.00(CO3)1.00O4.00(OH)1.00·7H2O', 'U'), ('Fe3+2.00As3+1.00O3.00(AsO4)1.00', 'As')):
            L = self._run(f)
            self.assertEqual(len(L), 1, L)
            self.assertTrue(L[0].startswith('charge balance: not summed — %s is printed in one valence state by its superscript' % el), L)
            self.assertEqual(flags(L), [], L)

    def test_a_superscript_and_a_group_of_the_same_valence_are_summed(self):
        self.assertEqual(self._run('Ca1.00U6+1.00(UO2)2.00O5.00(OH)2.00'), [])            # balanced: silent
        L = self._run('Ca1.00U6+1.00(UO2)2.00O4.00(OH)2.00')                              # an O short
        self.assertTrue(any('O10.00 printed vs O11.00 from the charges' in x for x in L), L)

    def test_a_neutral_molecule_after_the_dot_is_not_charged(self):
        # a clathrate's methane: C and H are no ions of the framework, and charging them calls for two O the formula has no use for
        L = self._run('Na0.01(Si0.98Al0.02)Σ1.00O2·0.50CH4')
        self.assertEqual(len(L), 1, L)
        self.assertTrue(L[0].startswith('charge balance: not summed — the formula carries a neutral molecule after the dot (CH4)'), L)
        self.assertEqual(flags(L), [], L)


class DominanceWithValences(unittest.TestCase):
    ROWS = [{'constituent': 'CaO', 'mean': 10.0, 'sd': 0.5, 'range': (9.2, 10.9)}, {'constituent': 'Na2O', 'mean': 5.2, 'sd': 0.4, 'range': (4.6, 5.9)},
            {'constituent': 'Fe2O3', 'mean': 12.0, 'sd': 0.8, 'range': (11.0, 13.1)}, {'constituent': 'Al2O3', 'mean': 7.4, 'sd': 0.6, 'range': (6.5, 8.2)},
            {'constituent': 'SiO2', 'mean': 40.0, 'sd': 0.5}]

    def _run(self, f, rows=None):
        return PE.dominance_check('Testite is a new mineral. The empirical formula (based on 6 O apfu) is %s. It is green.' % f, {'name': 'testite', 'epma': {'rows': rows or self.ROWS}})

    def test_a_site_whose_cation_carries_a_valence_is_read(self):
        plain = self._run('(Ca0.80Na0.20)(Fe0.52Al0.48)Si2.00O6')
        self.assertTrue(any(x.startswith('(Fe0.52Al0.48): Fe leads Al by 0.040 apfu vs the analytical scatter') for x in plain), plain)
        for f, head in (('(Ca0.80Na0.20)(Fe3+0.52Al0.48)Si2.00O6', '(Fe3+0.52Al0.48): Fe3+ leads Al by 0.040 apfu vs the analytical scatter'),
                        ('(Ca0.80Na0.20)(Al0.52Fe3+0.48)Si2.00O6', '(Al0.52Fe3+0.48): Al leads Fe3+ by 0.040 apfu vs the analytical scatter')):
            L = self._run(f)
            self.assertTrue(any(x.startswith(head) and 'not established' in x for x in L), L)
        self.assertEqual(self._run('(Ca0.80Na0.20)(Fe3+0.90Al0.10)Si2.00O6'), [])           # a clear leader: nothing

    def test_a_site_of_two_valences_is_information(self):
        # Ti4+ ahead of Al within the scatter, on a site that also holds Fe3+: the trivalent group may still be the larger one
        rows = self.ROWS + [{'constituent': 'TiO2', 'mean': 9.0, 'sd': 0.8, 'range': (8.0, 10.1)}]
        L = self._run('(Ca0.80Na0.20)(Ti4+0.52Al0.48)Si2.00O6', rows)
        self.assertTrue(any(x.startswith('(Ti4+0.52Al0.48): Ti4+ leads Al') and 'more than one valence state' in x for x in L), L)
        self.assertEqual(flags(L), [], L)

    def test_two_states_off_one_row_are_information(self):
        # Fe2+ and Fe3+ both printed, one iron row analysed: the division is a calculation
        L = self._run('(Fe2+0.52Mg0.48)(Fe3+0.52Al0.48)Si2.00O6', self.ROWS + [{'constituent': 'MgO', 'mean': 5.0, 'sd': 0.5, 'range': (4.4, 5.6)}])
        self.assertEqual(len([x for x in L if 'divided between two valence states by calculation' in x]), 2, L)
        self.assertEqual(flags(L), [], L)

    def test_two_rows_of_one_element_each_serve_their_own_state(self):
        rows = [{'constituent': 'FeO', 'mean': 9.0, 'sd': 2.0}, {'constituent': 'Fe2O3', 'mean': 12.0, 'sd': 0.1}, {'constituent': 'Al2O3', 'mean': 7.4, 'sd': 0.05},
                {'constituent': 'MgO', 'mean': 5.0, 'sd': 0.03}]
        L = self._run('(Fe2+0.52Mg0.48)(Fe3+0.52Al0.48)Si2.00O6', rows)
        self.assertTrue(any(x.startswith('(Fe2+0.52Mg0.48): Fe2+ leads Mg') and 'not established' in x for x in L), L)   # FeO's wide scatter
        self.assertFalse(any(x.startswith('(Fe3+0.52Al0.48)') for x in L), L)                                           # Fe2O3's narrow one


class StatedIndex(unittest.TestCase):
    def test_the_next_sentence_is_not_the_statement(self):
        for t in ('The Gladstone-Dale compatibility is superior. A crystal 0.12 x 0.08 x 0.05 mm was mounted on the diffractometer.',
                  'The Gladstone-Dale compatibility index is superior.\nCHEMICAL COMPOSITION\nAnalyses were made with a 0.02 mm defocused beam.',
                  'The Gladstone-Dale compatibility index is superior. X-ray powder data were collected on a 0.05 mm fragment.',
                  'The Gladstone-Dale compatibility index is superior. TGA showed a mass loss of 0.25 mg.'):
            g = PE.gd_statement(t)
            self.assertIsNone(g['ci'], t); self.assertEqual(g['category'], 'superior'); self.assertEqual(g['all'], [])

    def test_the_constants_printed_beside_the_index_are_not_the_index(self):
        g = PE.gd_statement('The Gladstone-Dale compatibility index, 1 - (KP/KC), where KP = 0.198 and KC = 0.200, is 0.010 (superior). The mineral is new.')
        self.assertEqual(g['ci'], 0.010); self.assertEqual([x['ci'] for x in g['all']], [0.010])
        g = PE.gd_statement('The compatibility index 1 - KP/KC = 0.021 (excellent). The mineral is new.')    # the ratio's own value stays
        self.assertEqual(g['ci'], 0.021)
        g = PE.gd_statement('The Gladstone-Dale compatibility index 1 - (KP/KC) is 0.012 (superior) using k(UO3) = 0.134 as recommended. A crystal 0.12 mm across was used.')
        self.assertEqual(g['ci'], 0.012); self.assertEqual([x['ci'] for x in g['all']], [0.012])

    def test_a_symbol_after_an_abbreviation_does_not_end_the_sentence(self):
        g = PE.gd_statement('The Gladstone-Dale compatibility index with the calc. D is 0.021 (excellent). The mineral is new.')
        self.assertEqual(g['ci'], 0.021)


class GridAndAnalysis(unittest.TestCase):
    TEXT = 'The Gladstone-Dale compatibility index 1 - (KP/KC) is %s (superior). The mineral is new.'

    def _ex(self, rows, n, D, text, total=100.0):
        return {'optics': {'n': n, 'D_calc': D, 'n_from': 'mean'}, 'epma': {'rows': [{'constituent': c, 'mean': v} for c, v in rows], 'total': total}, '_text': text}

    def test_an_analysis_read_short_is_not_a_statement_reproduced_by_nothing(self):
        wt = OrderedDict([('MgO', 16.35), ('SO3', 32.48), ('H2O', 51.17)])
        KC, _ = GD.kc(wt); D = 1.68; n = 1 + KC * D * (1 - 0.010)
        text = self.TEXT % '0.010'; stmt = PE.gd_statement(text)
        full = PE.gd_grid(self._ex(list(wt.items()), n, D, text), None, stmt)
        self.assertTrue(full[-1].endswith('— reproduced'), full)
        short = self._ex(list(wt.items())[:2], n, D, text)                  # the H2O row not read: 49 % of 100 printed
        self.assertEqual(PE.gd_check(short, None, stmt)['status']['optics.n'], 'nooracle')
        self.assertEqual(PE.gd_grid(short, None, stmt), [])
        # with an ideal formula to form a K_C from, the grid speaks — and says why the analysis is not in it
        text2 = text + ' The ideal formula is Mg(SO4)·7H2O.'
        L = PE.gd_grid(dict(short, _text=text2), None, PE.gd_statement(text2))
        self.assertIn('none from the analysis — the analysis as read totals 49 %', L[0])
        self.assertFalse(any('reproduced by no combination' in x for x in L), L)
        self.assertEqual(flags(L), [], L)

    def test_the_class_constant_the_check_accepted_is_the_grids(self):
        wt = OrderedDict([('UO3', 70.0), ('CaO', 6.9), ('SO3', 9.8), ('H2O', 13.3)])
        KC, _ = GD.kc(wt, {'UO3': 0.134}); D = 3.60; n = 1 + KC * D * (1 - 0.012)
        text = self.TEXT % '0.012'; stmt = PE.gd_statement(text); ex = self._ex(list(wt.items()), n, D, text)
        g = PE.gd_check(ex, None, stmt)
        self.assertEqual(g['status']['optics.n'], 'agrees'); self.assertIn('UO3 at 0.134', g['detail'])
        for L in (PE.gd_grid(ex, None, stmt), PE.gd_grid(ex, None, stmt, gd=g)):
            self.assertIn('from the analysis (UO3 at 0.134)', L[0])
            self.assertTrue(L[-1].endswith('— reproduced'), L)


HEX_CIF = """data_testite
_cell_length_a 9.215
_cell_length_b 9.215
_cell_length_c 9.192
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma %s
_cell_formula_units_Z 2
"""


class CellGamma(unittest.TestCase):
    COUNTS = {'Be': 3.0, 'Al': 2.0, 'Si': 6.0, 'O': 18.0}
    M = 3 * 9.0122 + 2 * 26.9815 + 6 * 28.0855 + 18 * 15.9994

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _cif(self, gamma):
        p = os.path.join(self.tmp, 'g%s.cif' % gamma)
        with open(p, 'w') as fh:
            fh.write(HEX_CIF % gamma)
        return p

    def test_the_cif_chooses_the_angle_the_paper_left_out(self):
        text = 'Testite has unit-cell parameters a = 9.215(1), c = 9.192(1) Å, and Z = 2.'
        V120 = 9.215 * 9.215 * 9.192 * math.sin(math.radians(120))
        cc = PE.cell_consistency(text, self.COUNTS, self._cif(120))
        self.assertEqual(cc['cell']['γ'], 120.0)
        self.assertAlmostEqual(cc['D_formula']['computed'], 1.66054 * 2 * self.M / V120, places=3)
        cc = PE.cell_consistency(text, self.COUNTS, self._cif(90))
        self.assertEqual(cc['cell']['γ'], 90.0)
        self.assertAlmostEqual(cc['D_formula']['computed'], 1.66054 * 2 * self.M / (9.215 * 9.215 * 9.192), places=3)

    def test_the_stand_in_density_is_the_one_of_the_cell_that_stands(self):
        # the printed volume says γ = 120: the γ = 90 variant, tried first, is not where the density comes from
        V120 = 9.215 * 9.215 * 9.192 * math.sin(math.radians(120))
        text = 'Testite has unit-cell parameters a = 9.215(1), c = 9.192(1) Å, V = %.2f(4) Å3 and Z = 2.' % V120
        for cif in (None, self._cif(120)):
            cc = PE.cell_consistency(text, self.COUNTS, cif)
            self.assertEqual(cc['status'], 'agrees'); self.assertEqual(cc['cell']['γ'], 120.0)
            self.assertAlmostEqual(cc['D_formula']['computed'], 1.66054 * 2 * self.M / V120, places=3)

    def test_a_hexagonal_cell_with_its_angle_stated_and_b_left_out_is_checked(self):
        counts = {'Si': 1.0, 'O': 2.0}
        ok = PE.cell_consistency('The mineral is trigonal, a = 4.913(1), c = 5.405(1) Å, γ = 120°, V = 112.98(4) Å3, Z = 3.', counts, None, 2.649)
        self.assertEqual(ok['status'], 'agrees'); self.assertEqual((ok['cell']['b'], ok['cell']['γ']), (4.913, 120.0))
        bad = PE.cell_consistency('The mineral is trigonal, a = 4.913(1), c = 5.405(1) Å, γ = 120°, V = 121.98(4) Å3, Z = 3.', counts, None, 2.649)
        self.assertEqual(bad['cell_status'], 'unverified')
        self.assertTrue(any(x.startswith('the volume printed (122.0)') and x.endswith('[unverified]') for x in bad['lines']), bad['lines'])
        # an oblique angle with b missing is a cell the reader lost an axis of: left alone
        self.assertEqual(PE.cell_consistency('The mineral has a = 4.913(1), c = 5.405(1) Å, γ = 101.5°, V = 121.98(4) Å3, Z = 3.', counts, None, 2.649)['status'], 'none')



class MindatCellBesideThePapers(unittest.TestCase):
    """Where nothing in the paper checks its cell, Mindat's cell for the species is set beside it — a comparison: the
    cell's status does not move, and the line is information whatever it says."""
    def _run(self, rec):
        import os, shutil, tempfile, docx
        from pxrd_review import extra_checks as X
        tmp = tempfile.mkdtemp(prefix='mindat_cell_'); self.addCleanup(shutil.rmtree, tmp, True)
        d = docx.Document()
        for t in ('Testite, a new mineral from Somewhere', 'Abstract. Testite is a new mineral. Testite forms colourless prisms.',
                  'X-ray crystallography. Testite is hexagonal, space group P6322, with a = 4.913(1) and c = 5.405(1) Å.'):
            d.add_paragraph(t)
        p = os.path.join(tmp, 'testite.docx'); d.save(p)
        keep = X.mindat_struct; self.addCleanup(setattr, X, 'mindat_struct', keep)
        X.mindat_struct = lambda name, exact=False: rec
        c = PE.check_paper(p, None, out_dir=None)
        return c['fields']['cell']['status'], [ln for ln in c['lines'] if 'Mindat lists' in ln]

    def test_agreement_vouches_for_nothing(self):
        status, L = self._run({'a': 4.9133, 'b': 0.0, 'c': 5.4053})              # a uniaxial cell as Mindat stores it
        self.assertEqual(status, 'nooracle')
        self.assertEqual(len(L), 1, L); self.assertIn('within 0.0 % of it on every axis', L[0])
        self.assertTrue(L[0].endswith('(information)')); self.assertEqual(flags(L), [], L)

    def test_a_multiple_and_a_difference_are_said_as_such(self):
        status, L = self._run({'a': 4.9133, 'b': 0.0, 'c': 10.81})
        self.assertEqual(status, 'nooracle'); self.assertIn('a simple multiple of it', L[0]); self.assertEqual(flags(L), [], L)
        status, L = self._run({'a': 4.9133, 'b': 0.0, 'c': 7.0})
        self.assertEqual(status, 'nooracle'); self.assertIn('23 % from it on an axis', L[0]); self.assertEqual(flags(L), [], L)

    def test_a_species_mindat_does_not_hold(self):
        self.assertEqual(self._run(None)[1], [])



class PowderCellAgainstTheCif(unittest.TestCase):
    """'.cif axes agree' was the reader's anchor (within 3 %), and read as a verdict it stood beside powder and
    single-crystal volumes several per cent apart. The anchor says what it
    is, and a powder cell's volume is printed against the .cif's when they differ beyond rounding."""
    CIF = ("data_t\n_cell_length_a %s\n_cell_length_b %s\n_cell_length_c 6.1040\n_cell_angle_alpha 90\n_cell_angle_beta 90\n"
           "_cell_angle_gamma 90\n_cell_volume 319.16\n_cell_formula_units_Z 4\n_space_group_name_H-M_alt 'P 1'\nloop_\n"
           "_space_group_symop_operation_xyz\n'x, y, z'\nloop_\n_atom_site_label\n_atom_site_type_symbol\n_atom_site_fract_x\n"
           "_atom_site_fract_y\n_atom_site_fract_z\nZn1 Zn 0 0 0\n")

    def run_it(self, text, a='7.2310'):
        import os, tempfile, shutil
        from pxrd_review import paper_extract as PE
        tmp = tempfile.mkdtemp(prefix='pcell_')
        try:
            path = os.path.join(tmp, 'c.cif')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(self.CIF % (a, a))
            return PE.cell_consistency(text, cif=path)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_the_difference_is_printed(self):
        r = self.run_it('Unit-cell parameters refined from the powder data are: a = 7.2215(8) Å, c = 6.1062(6) Å, V = 318.4(1) Å3, Z = 4. Tetragonal.')
        self.assertEqual(r['cell_status'], 'agrees')
        self.assertIn('.cif: the same cell (axes within 3 %)', r['detail'])
        self.assertIn("the powder cell's V 318.4 against the .cif's 319.2 (-0.23 %)", r['detail'])
        self.assertNotIn('axes agree', r['detail'])

    def test_within_rounding_nothing_is_added(self):
        r = self.run_it('Unit-cell parameters refined from the powder data are: a = 7.2308(8) Å, c = 6.1043(6) Å, V = 319.2(1) Å3, Z = 4. Tetragonal.')
        self.assertIn('.cif: the same cell', r['detail']); self.assertNotIn('against', r['detail'])

if __name__ == '__main__':
    unittest.main()
