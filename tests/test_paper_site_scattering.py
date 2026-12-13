"""Unit tests for the paper checks that follow the composition: the site-scattering table (which column is the
calculated one, and what the .cif is compared with), the electron-count sentences, 2V, the parameter set behind
printed bond valences for U6+, a bond-valence grid beside a table of sums, and a check that fails on its own.

    python3 -m unittest tests.test_paper_site_scattering -v
"""
import math, os, shutil, tempfile, time, unittest
from unittest import mock

from pxrd_review import paper_extract as PE, proposal as PR, bv_check as B

CAPTION = 'Table 7. Refined site-scattering values (epfu) and assigned site populations for testite.'

CIF_HEAD = """data_t
_cell_length_a %(a)s
_cell_length_b %(a)s
_cell_length_c %(a)s
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_cell_formula_units_z 1
_space_group_name_H-M_alt 'P 1'
loop_
_space_group_symop_operation_xyz
'x, y, z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
_atom_site_U_iso_or_equiv
"""


def _page(path, lines, size=9):
    """A one-page pdf: lines = [[(text, x), …] per baseline]; an empty list leaves a gap."""
    import pymupdf
    doc = pymupdf.open(); page = doc.new_page(width=595, height=842)
    y = 60
    for cells in lines:
        for t, x in cells:
            page.insert_text((x, y), t, fontsize=size)
        y += 14
    doc.save(path); doc.close()
    return path


def _flags(lines):
    return [x for x in lines if PR.is_flag(x.strip())]


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.d, name)


class CalculatedColumn(_Tmp):
    ROWS = (('M1', '24.3(2)', 'Fe0.80Mg0.20', '2.150'), ('M2', '13.2(1)', 'Mg0.60Al0.40', '2.080'),
            ('M3', '21.5(2)', 'Mn0.70Mg0.30', '2.073'), ('T', '14.0', 'Si', '1.620'))

    def _pdf(self, name, head, rows, xs=(40, 90, 160, 400)):
        return _page(self.path(name), [[(CAPTION, 40)], list(zip(head, xs))] + [list(zip(r, xs)) for r in rows])

    def test_a_table_of_refined_scattering_alone_has_no_calculated_column(self):
        # 24.3(2) is within a few per cent of Fe0.80Mg0.20 = 23.2 e — as a refined value is; it is not a calculated one in error
        pdf = self._pdf('r.pdf', ('Site', 'Refined', 'Assigned site population', '<M-O>'), self.ROWS)
        self.assertEqual(PE.site_scattering_tables(pdf)[0]['hx_calc'], [])
        self.assertEqual(PE.site_scattering_check(pdf, {}), [])

    def test_a_value_with_an_esd_is_not_calculated_whatever_the_header_says(self):
        pdf = self._pdf('s.pdf', ('Site', 'Scattering', 'Assigned site population', '<M-O>'), self.ROWS)
        L = PE.site_scattering_check(pdf, {})
        self.assertEqual(_flags(L), [], L)
        self.assertFalse(any('calculated site scattering' in x for x in L[1:]), L)

    def test_the_same_in_a_manuscript_docx(self):
        from docx import Document
        path = self.path('m.docx')
        doc = Document()
        doc.add_paragraph(CAPTION)
        t = doc.add_table(rows=1, cols=4)
        for c, h in zip(t.rows[0].cells, ('Site', 'Refined', 'Assigned site population', '<M-O>')):
            c.text = h
        for row in self.ROWS:
            for c, v in zip(t.add_row().cells, row):
                c.text = v
        doc.save(path)
        self.assertEqual(PE.site_scattering_check(path, {}), [])

    def test_under_a_calculated_header_the_arithmetic_is_still_held(self):
        rows = (('M1', '24.3(2)', 'Fe0.80Mg0.20', '23.2'), ('M2', '13.2(1)', 'Mg0.60Al0.40', '13.1'),      # 12.4 is right
                ('M3', '21.5(2)', 'Mn0.70Mg0.30', '21.1'), ('T', '14.0', 'Si', '14.0'))
        pdf = self._pdf('c.pdf', ('Site', 'Refined', 'Assigned site population', 'Calculated'), rows, xs=(40, 90, 160, 330))
        L = PE.site_scattering_check(pdf, {})
        self.assertTrue(L[0].startswith('site scattering: 3 of 4 assigned populations give the calculated scattering printed'), L)
        self.assertEqual([x[:57] for x in _flags(L)], ['M2: calculated site scattering 13.1 printed vs 12.40 from'], L)

    def test_refined_and_calculated_side_by_side_are_told_apart_by_their_headers(self):
        # the refined column stands within reach of the 'Calculated' header: it is the nearer header that owns a value
        rows = (('M1', 'Fe0.80Mg0.20', '24.6', '23.2'), ('M2', 'Mg0.60Al0.40', '13.3', '12.4'), ('T', 'Si', '14.0', '14.0'))
        pdf = self._pdf('n.pdf', ('Site', 'Assigned site population', 'Refined', 'Calculated'), rows, xs=(40, 90, 300, 345))
        L = PE.site_scattering_check(pdf, {})
        self.assertTrue(L and L[0].startswith('site scattering: 3 of 3'), L)
        self.assertEqual(_flags(L), [], L)


class AgainstTheCif(_Tmp):
    HEAD = ('Site', 'Refined', 'Assigned site population', 'Calculated')

    def _run(self, sites, row):
        cif = self.path('s.cif')
        with open(cif, 'w') as f:
            f.write(CIF_HEAD % {'a': 8} + sites + 'M2 Mg 0.5 0.5 0.5 1.0 0.010\nT Si 0.25 0.25 0.25 1.0 0.010\nO1 O 0.25 0 0 1.0 0.015\n')
        xs = (40, 90, 160, 330)
        rows = (row, ('M2', '12.1(1)', 'Mg1.00', '12.0'), ('T', '14.0', 'Si1.00', '14.0'))
        pdf = _page(self.path('t.pdf'), [[(CAPTION, 40)], list(zip(self.HEAD, xs))] + [list(zip(r, xs)) for r in rows])
        return PE.site_scattering_check(pdf, {}, cif)

    def test_a_partly_occupied_site_whose_vacancy_is_not_written(self):
        # 0.30 Na + 0.10 K = 5.2 e on the site, in the table and in the .cif alike: nothing to say
        L = self._run('A Na 0 0 0 0.30 0.010\nAK K 0 0 0 0.10 0.010\n', ('A', '5.2(1)', 'Na0.30K0.10', '5.2'))
        self.assertEqual(len(L), 1, L)

    def test_refined_per_site_beside_calculated_per_formula(self):
        L = self._run('M1 Mn 0 0 0 0.82 0.010\nM1B Fe 0 0 0 0.18 0.010\n', ('M1', '25.1(2)', 'Mn1.64Fe0.36', '50.4'))
        self.assertEqual(len(L), 1, L)
        L = self._run('M1 Mn 0 0 0 0.82 0.010\nM1B Fe 0 0 0 0.18 0.010\n', ('M1', '50.2(4)', 'Mn1.64Fe0.36', '50.4'))   # both per formula
        self.assertEqual(len(L), 1, L)

    def test_a_site_of_half_the_formula_unit(self):
        L = self._run('A Na 0 0 0 1.0 0.010\n', ('A', '5.5(1)', 'Na0.50', '5.5'))          # 11 e on the site, half a site per formula
        self.assertEqual(len(L), 1, L)

    def test_a_cif_that_holds_another_scattering_under_every_reading(self):
        L = self._run('M1 Zn 0 0 0 1.0 0.010\n', ('M1', '25.1(2)', 'Mn1.64Fe0.36', '50.4'))  # 30 e in the .cif; 25.1 or 12.6 printed
        self.assertTrue(any(x.startswith('M1: refined site scattering 25.1(2) (25.1 e per atom) vs 30.0 e per atom in the .cif') for x in _flags(L)), L)


class ElectronCountSentences(unittest.TestCase):
    FORMULA = 'The empirical formula, calculated on the basis of 7 O apfu, is Ca1.00Mg2.01Si2.99O7(OH)0.98. '

    def test_the_sentences_are_the_ones_the_pattern_gives(self):
        for t in ('No count. Counts of 86.0 and 88.5 epfu agree. Next.', 'x 3.5 epfu 272.0', 'epfu. eps. A 2.5 electrons per site here. tail',
                  'a.b epfu 1.5 c. d', 'no keyword at all. none', 'epfu and no end', '1.5 2.5 epfu 3.5 4.5', ''):
            self.assertEqual(list(PE._epfu_sentences(t)), [m.group(0) for m in PE._EPFU_SENT.finditer(t)], t)

    def test_pages_of_table_numbers_cost_no_more_than_prose(self):
        rows = ' '.join('O%d 0.%04d 0.%04d 0.%04d 0.0%03d' % (i, 1234 + i, 4321 - i, 2500 + i, 100 + i) for i in range(1500))   # ~50 k characters, a decimal point in every number and no sentence end
        t0 = time.time()
        self.assertEqual(PE.epfu_lines(self.FORMULA + rows, {'name': 'testite'}), [])
        text = self.FORMULA + rows + '. The refinement gave 86.0 epfu for the cations.'
        L = PE.epfu_lines(text, {'name': 'testite'})
        self.assertLess(time.time() - t0, 2.0)
        self.assertTrue(any(x.startswith('86 electrons per formula unit stated: the empirical formula gives 86.0 (cations)') for x in L), L)


class TwoVCalculated(unittest.TestCase):
    def test_the_span_the_printed_indices_allow(self):
        lo, hi = PE._2v_span('1.600', '1.610', '1.625')
        self.assertAlmostEqual(lo, 74.5, delta=0.2); self.assertAlmostEqual(hi, 83.7, delta=0.2)
        lo, hi = PE._2v_span('1.55', '1.60', '1.68')                                   # two decimals: half a unit is 0.005
        self.assertTrue(lo < 72 and hi > 88, (lo, hi))
        self.assertEqual(PE._2v_span('1.620', '1.621', '1.628')[1], 90.0)              # 2Vz passes 90°: the acute angle tops out
        self.assertEqual(PE._2v_span('1.6200', '1.6200', '1.6280'), (0.0, 90.0))       # β on α: any angle

    def test_a_calculated_2v_inside_the_rounding_of_the_indices_follows_from_them(self):
        # 75.8° is exact for 1.6004 / 1.6097 / 1.6254, which print as 1.600 / 1.610 / 1.625 (79.1° as printed)
        L = PE.optics_2v_lines('Biaxial (+), α = 1.600(2), β = 1.610(2), γ = 1.625(2). 2V (meas.) = 75(3)°; 2V (calc.) = 75.8°.')
        self.assertEqual(_flags(L), [], L)
        L = PE.optics_2v_lines('Biaxial (+), α = 1.620(2), β = 1.622(2), γ = 1.628(2). 2V (meas.) = 55(5)°; 2V (calc.) = 54.7°.')
        self.assertEqual(_flags(L), [], L)

    def test_inside_it_the_two_values_are_still_set_side_by_side(self):
        # 54.7° against 60.0° from the indices as printed: the rounding covers it, and the reader is shown both
        L = PE.optics_2v_lines('Biaxial (+), α = 1.620(2), β = 1.622(2), γ = 1.628(2). 2V (meas.) = 55(5)°; 2V (calc.) = 54.7°.')
        own = [x for x in L if x.startswith('2V(calc) 54.7° stated vs ')]
        self.assertEqual(len(own), 1, L)
        self.assertTrue(own[0].endswith('(information)'), own)
        self.assertEqual(_flags(L), [], L)

    def test_outside_it_the_value_does_not_follow(self):
        L = PE.optics_2v_lines('Biaxial (−), α = 1.550(2), β = 1.600(2), γ = 1.680(2). 2V (calc.) = 70°.')    # 80.0°, ±0.9° by the rounding
        self.assertTrue(any(x.startswith('2V(calc) 70° stated vs 80.0° from the indices') for x in _flags(L)), L)
        L = PE.optics_2v_lines('Biaxial (+), α = 1.600(2), β = 1.610(2), γ = 1.625(2). 2V (calc.) = 60°.')    # 14° under the span's low end
        self.assertTrue(any('does not follow from the indices printed' in x for x in _flags(L)), L)

    def test_a_second_set_of_indices_can_be_the_one_the_value_was_calculated_from(self):
        L = PE.optics_2v_lines('At 589 nm α = 1.602, β = 1.610, γ = 1.626; at 470 nm α = 1.600, β = 1.610, γ = 1.625. 2V (calc.) = 79.1°.')
        self.assertEqual(_flags(L), [], L)


class TwoVLikeWithLike(unittest.TestCase):
    INDICES = 'Testite is a new mineral. Testite is biaxial (+), α = 1.620(2), β = 1.630(2), γ = 1.650(2) and 2V (meas.) = 70(2)°. '

    def assertNoPlaces(self, L):
        self.assertFalse(any('different places' in x for x in L), L)

    def test_two_measured_values_are_still_a_finding(self):
        L = PE.optics_2v_lines('Biaxial (+), 2V (meas.) = 70(2)°. In the abstract: 2V (meas.) = 40(2)°.')
        self.assertTrue(any(x == '2V is given as 40° vs 70° in different places' for x in L), L)
        self.assertEqual(PE.optics_2v_lines('2V (meas.) = 70(2)°. Optically biaxial (+) with 2V (meas.) = 70(2)°.'), [])

    def test_a_table_value_labelled_measured_is_not_the_calculated_one(self):
        self.assertNoPlaces(PE.optics_2v_lines('2V (calc.) = 60°.', table=[(75.0, 'meas', 'Table 3')]))
        L = PE.optics_2v_lines('2V (calc.) = 60°.', table=[(75.0, '', 'Table 3')])       # a bare table value beside a calculated one only: must be it
        self.assertTrue(any(x.startswith('2V is given as 60° vs 75° in different places') for x in L), L)
        L = PE.optics_2v_lines('2V (meas.) = 60°.', table=[(75.0, 'meas', 'Table 3')])   # measured twice, two values
        self.assertTrue(any(x.startswith('2V is given as 60° vs 75° in different places') for x in L), L)

    def test_an_estimate_and_a_range_are_not_second_measurements(self):
        self.assertNoPlaces(PE.optics_2v_lines('From the curvature of the isogyres 2V (est.) = 80°. On the spindle stage 2V (meas.) = 70(2)°.'))
        self.assertNoPlaces(PE.optics_2v_lines('Biaxial (+) with 2V = 20–35°, varying from grain to grain. The 2V (meas.) = 28(5)° was obtained on the spindle stage.'))
        self.assertNoPlaces(PE.optics_2v_lines('Biaxial (+) with 2V = 20 to 35°. The 2V (meas.) = 28(5)° is the mean.'))
        L = PE.optics_2v_lines('2V = 20–35°. 2V (meas.) = 28(5)°. 2V (meas.) = 60(2)°.')
        self.assertTrue(L[0].startswith('optics: 2V stated 20° (range to 35°), 28° (meas), 60° (meas)'), L)
        self.assertIn('2V is given as 28° vs 60° in different places', L)

    def test_another_minerals_2v_in_the_prose(self):
        self.assertNoPlaces(PE.optics_2v_lines(self.INDICES + 'It is distinguished from otherite, which has 2V = 40° and higher refractive indices.'))
        self.assertNoPlaces(PE.optics_2v_lines(self.INDICES + 'Otherite has 2V = 40°.', name='testite'))
        self.assertNoPlaces(PE.optics_2v_lines(self.INDICES + 'The related species is uniaxial or nearly so (2V = 10° for otherite).', name='testite'))
        L = PE.optics_2v_lines(self.INDICES + 'Otherite has 2V (calc.) = 40°.', name='testite')
        self.assertEqual(_flags(L), [], L)                                               # nor is its calculated 2V held to this mineral's indices
        L = PE.optics_2v_lines(self.INDICES + 'In the type description of testite 2V = 40°.', name='testite')
        self.assertTrue(any(x.startswith('2V is given as 40° vs 70° in different places') for x in L), L)   # the paper's own mineral, twice

    def test_a_misread_own_name_does_not_turn_the_paper_into_another_mineral(self):
        # the name reader took a relative off the title; the text is about testite, named more often than the 'own' name
        text = 'Testite, a new mineral of the otherite group. ' + self.INDICES + 'Testite has 2V (meas.) = 40(2)°.'
        L = PE.optics_2v_lines(text, name='otherite')
        self.assertIn('2V is given as 40° vs 70° in different places', L)
        # … and a description that opens with its species and reaches 2V after the indices is the paper's own
        L = PE.optics_2v_lines('Testite is biaxial (+), α = 1.600(2), β = 1.610(2), γ = 1.630(2), 2V (meas.) = 70.5°, while 2V (calc.) = 60°.')
        self.assertTrue(any('does not follow from the indices printed' in x for x in L), L)

    def test_a_2v_per_wavelength_is_information(self):
        L = PE.optics_2v_lines('2V (meas.) = 70(1)° at 589 nm and 2V (meas.) = 62(1)° at 470 nm.')
        self.assertIn('2V is given as 62° vs 70° in different places — the text gives 2V at more than one wavelength (information)', L)
        self.assertEqual(_flags(L), [], L)

    def test_two_minerals_in_one_paper_is_information_by_its_mark(self):
        L = PE.optics_2v_lines('Testite (IMA 2020-001) and otherite (IMA 2020-002) are new. 2V (meas.) = 70(2)°. 2V (meas.) = 40(2)°.')
        self.assertIn('2V is given as 40° vs 70° in different places — the paper describes more than one mineral (information)', L)
        self.assertEqual(_flags(L), [], L)


class UranylSetFit(_Tmp):
    RS = (1.78, 1.80, 2.30, 2.45, 2.50)

    def setUp(self):
        super().setUp()
        cif = self.path('u.cif')
        with open(cif, 'w') as f:
            f.write(CIF_HEAD % {'a': 12} + 'U1 U 0.5 0.5 0.5 1.0 0.01\nO1 O 0.6483 0.5 0.5 1.0 0.02\n')
        self.st = B.Structure(cif)
        self.rows = {rid: (r0, b) for r0, b, rid, det in B.Params().table[('U', 6, 'O', -2)]}

    def printed(self, rid):
        r0, b = self.rows[rid]
        return [('U1', 'O1', R, round(math.exp((r0 - R) / b), 2)) for R in self.RS]

    def test_u6_from_burns_is_what_a_paper_citing_any_set_may_use(self):
        for u6 in ('burns', None):                                        # said in so many words, or nothing said of U6+
            L = PE.set_fit_lines(self.printed('r'), self.st, cited='gh', u6=u6)
            self.assertEqual(len(L), 2, L); self.assertIn('Burns et al. (1997)', L[1]); self.assertEqual(_flags(L), [], (u6, L))
        L = PE.set_fit_lines(self.printed('bs'), self.st, cited='gh', u6=None)   # … and so is the set's own U6+ when nothing is said
        self.assertEqual(_flags(L), [], L)

    def test_a_u6_statement_the_numbers_do_not_follow_is_still_a_finding(self):
        L = PE.set_fit_lines(self.printed('r'), self.st, cited='gh', u6='params')
        self.assertIn(' vs the Gagné and Hawthorne (2015) the text cites', L[1])
        L = PE.set_fit_lines(self.printed('bs'), self.st, cited='gh', u6='burns')
        self.assertIn('follow Gagné and Hawthorne (2015)', L[1]); self.assertIn(' vs the Burns et al. (1997) the text cites', L[1])

    def test_the_statement_reaches_the_fit_from_the_paper_record(self):
        with mock.patch.object(PE, 'printed_bond_valences', lambda pdf, st: self.printed('r')):
            L = PE.bv_set_fit('x.pdf', self.path('u.cif'), {'bv': {'params': 'gh', 'u6': 'burns'}})
            self.assertEqual(_flags(L), [], L)
            L = PE.bv_set_fit('x.pdf', self.path('u.cif'), {'bv': {'params': 'gh', 'u6': 'params'}})
            self.assertEqual(len(_flags(L)), 1, L)


class GridBesideSums(_Tmp):
    RS = (1.780, 1.790, 2.250, 2.330, 2.380, 2.410, 2.470)
    DIRS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1), (0.6, 0.8, 0))

    def test_a_captioned_grid_and_a_captioned_table_of_sums_are_not_fed_to_one_checker(self):
        r0, b = next((r0, b) for r0, b, rid, det in B.Params().table[('U', 6, 'O', -2)] if rid == 'r')
        vs = [math.exp((r0 - R) / b) for R in self.RS]
        cif = self.path('u.cif')
        with open(cif, 'w') as f:
            f.write(CIF_HEAD % {'a': 12} + 'U1 U 0.5 0.5 0.5 1.0 0.01\n')
            for i, (R, d) in enumerate(zip(self.RS, self.DIRS), 1):
                f.write('O%d O %.5f %.5f %.5f 1.0 0.02\n' % (i, 0.5 + d[0] * R / 12, 0.5 + d[1] * R / 12, 0.5 + d[2] * R / 12))
        # one cation: the grid's header names no two of the structure's cations, so it is its caption that finds it
        lines = [[('Table 5. Bond-valence analysis (vu) for testite.', 40)], [('U1', 110), ('H bonds', 160), ('Sum', 230)]]
        for i, v in enumerate(vs, 1):
            h = 0.30 if i <= 2 else 0.20
            lines.append([('O%d' % i, 40), ('%.2f' % v, 110), ('%.2f' % h, 160), ('%.2f' % (v + h), 230)])
        lines += [[], [('Table 6. Bond-valence sums (vu) for the sites of testite.', 40)],
                  [('U1', 40), ('%.2f' % sum(vs), 80), ('O1', 130), ('%.2f' % vs[0], 170), ('O2', 220), ('%.2f' % vs[1], 260)],
                  [('O3', 40), ('%.2f' % vs[2], 80), ('O4', 130), ('%.2f' % vs[3], 170), ('O5', 220), ('%.2f' % vs[4], 260)]]
        pdf = _page(self.path('g.pdf'), lines)
        st = B.Structure(cif); st.aliases = {}
        self.assertEqual(sorted(t['kind'] for t in PE._find_bv_tables(pdf, st)), ['grid', 'sites'])   # the reader hands back both
        r = PE.bv_check_paper(pdf, cif, {'bv': {}, 'notes': []}, text='')
        self.assertEqual(r['status'], 'checked', r)
        self.assertEqual((r['compared'], r['disagree'], r['sums']), (7, 0, False), r)


class EachCheckOnItsOwn(_Tmp):
    def test_a_check_that_fails_is_named_in_the_lines_and_the_others_still_run(self):
        pdf = _page(self.path('p.pdf'), [[('Testite, a new mineral from a test locality.', 40)],
                                         [('Testite is biaxial (+), 2V (meas.) = 70(2)°.', 40)],
                                         [('In the abstract: optically biaxial (+) with 2V (meas.) = 40(2)°.', 40)]], size=8)
        def boom(*a, **k):
            raise ZeroDivisionError('a reader fell over')
        for name in ('ideal_wt_check', 'epma_table_lint', 'site_scattering_check'):
            with mock.patch.object(PE, name, boom):
                r = PE.check_paper(pdf, None, None)
            said = [x for x in r['lines'] if 'the check was not run' in x]
            self.assertEqual(len(said), 1, (name, r['lines']))
            self.assertTrue(said[0].endswith('(ZeroDivisionError: a reader fell over) (information)'), said)
            self.assertFalse(PR.is_flag(said[0]), said)
            self.assertTrue(any('2V is given as 40° vs 70° in different places' in x for x in r['lines']), (name, r['lines']))
            self.assertTrue(any('the check was not run' in n for n in r['extract']['notes']), r['extract']['notes'])
        r = PE.check_paper(pdf, None, None)
        self.assertFalse(any('not run' in x for x in r['lines']), r['lines'])


if __name__ == '__main__':
    unittest.main()
