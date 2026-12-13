"""pxrd_review.paper_extract — the basis sentence, the optics and density readers, the powder table's
header path and the cell check, on synthetic sentences and typeset lines.

    python3 -m unittest tests.test_paper_powder_optics -v
"""
import math, unittest

from pxrd_review import paper_extract as PE
from pxrd_review.extra_checks import _dstar2


def _line(y, *cells):
    """One typeset line in the shape `paper_extract._pages` returns."""
    return {'y': y, 'top': y - 8.0, 'bot': y + 2.0,
            'w': [(x, y - 8.0, x + 7.0 * len(t), y + 2.0, t) for x, t in cells if t]}


def _rows(y0, *rows):
    return [_line(y0 + 12 * k, *r) for k, r in enumerate(rows)]


class Basis(unittest.TestCase):
    def test_a_lower_case_word_is_no_element(self):
        for t in ('Results were normalized to 100 wt%. The empirical formula is Ca0.98Fe0.02Si1.00O3.',
                  'The empirical formula, based on 4 or 5 point analyses per grain, is Ca0.98Fe0.02Si1.00O3.',
                  'The formula was calculated on the basis of 2 M cations.',
                  'The formula was calculated on the basis of n = 11 analyses.',
                  'H2O in the formula was estimated based on OH = 1.00.'):
            self.assertIsNone(PE.basis_statement(t)[0], t)

    def test_the_real_basis_behind_a_normalisation_sentence(self):
        b, _ = PE.basis_statement('Results were normalized to 100 wt%. The empirical formula calculated on the basis of 3 O atoms per formula unit is Ca0.98Fe0.02Si1.00O3.')
        self.assertEqual(b, ('O', 3.0))

    def test_element_bases_still_read(self):
        self.assertEqual(PE.basis_statement('The empirical formula is based on 8 Si atoms per formula unit.')[0], ('element', 'Si', 8.0))
        self.assertEqual(PE.basis_statement('The empirical formula, on the basis of Si + Al = 4 apfu, is X.')[0], ('element', 'Si+Al', 4.0))
        self.assertEqual(PE.basis_statement('The empirical formula (on the basis of O + F = 2 apfu) is X.')[0], ('O', 2.0))
        self.assertEqual(PE.basis_statement('The empirical formula on the basis of 16 Me atoms is X.')[0], ('element', 'Me', 16.0))   # the metals of a sulfosalt: stated, though the table has no row for it


class BareIndex(unittest.TestCase):
    def test_a_water_count_is_not_the_index(self):
        o = PE.optics('Testite, ideally Na2Al2Si3O10·nH2O (n = 2.25), is a new zeolite described from the type locality. '
                      'It occurs as cubes. Testite is isotropic with n = 1.482(2) in white light.')
        self.assertEqual(o['n'], 1.482); self.assertFalse(o['n_calc'])

    def test_an_exponent_or_a_fraction_is_not_the_index(self):
        self.assertEqual(PE.optics('The valences follow s = (R/R0)^-N where n = 5.50. The mineral is isotropic, n = 1.732(2).')['n'], 1.732)
        self.assertEqual(PE.optics('The solid solution has x = 0.25 and n = 0.25. The mineral is isotropic, n = 1.732(2).')['n'], 1.732)

    def test_a_bare_n_outside_an_optics_sentence_reads_nothing(self):
        self.assertIsNone(PE.optics('The chains contain n = 2.25 tetrahedra per repeat. The crystals are black and opaque.')['n'])

    def test_the_symbol_cluster_reads_when_the_bare_n_is_no_index(self):
        o = PE.optics('The crystals contain nH2O, n = 3.75. Optically biaxial (+), α = 1.601(2) and γ = 1.629(2) (β could not be measured).')
        self.assertEqual(o['n'], 1.615); self.assertIn('only', o['n_from'])

    def test_the_immersion_oil_is_not_the_mineral(self):
        self.assertIsNone(PE.optics('The reflectance was measured in air and in oil (n = 1.52) with a WTiC standard.')['n'])
        self.assertIsNone(PE.optics('The refractive index was compared with a mixture of immersion liquids (n = 1.80). It exceeded that of the liquids.')['n'])

    def test_of_two_the_one_beside_the_optics_word(self):
        o = PE.optics('OPTICAL PROPERTIES: Isotropic, n = 1.690(3) (white light) For the pure end member, n = 1.712.')
        self.assertEqual(o['n'], 1.69)

    def test_forms_that_were_read_are_still_read(self):
        for t, v in (('Testite is optically isotropic, with the refractive index n = 1.582(2).', 1.582),
                     ('Optically, testite is isotropic, n = 1.574(3) (λ = 589 nm).', 1.574),
                     ('The value of n = 1.87 calculated from the Gladstone-Dale relationship is given.', 1.87),
                     ('Testite shows an index of refraction of n = 1.6952.', 1.6952)):
            self.assertEqual(PE.optics(t)['n'], v, t)

    def test_a_calc_label_says_the_index_was_not_measured(self):
        o = PE.optics('Uniaxial (+): n is higher than the available liquids (> 1.8), ncalc = 1.88; birefringence high.')
        self.assertEqual(o['n'], 1.88); self.assertTrue(o['n_calc'])


class DensityPairs(unittest.TestCase):
    def test_words_between_densities_and_the_values(self):
        for s in ('The measured and calculated densities are 3.21(2) and 3.25 g/cm3, respectively.',
                  'The measured and calculated densities of testite are 3.21(2) and 3.25 g/cm3, respectively.',
                  'The measured and calculated densities for the holotype are 3.21(2) and 3.25 g/cm3, respectively.',
                  'Measured and calculated densities (g/cm3) are 3.21(2) and 3.25, respectively.',
                  'The measured and calculated density values are 3.21(2) and 3.25 g/cm3.',
                  'The measured (by flotation) and calculated densities are 3.21(2) and 3.25 g/cm3, respectively.',
                  'The observed and calculated densities are 3.21(2) and 3.25 g/cm3, respectively.',
                  'The calculated and measured densities of testite are 3.25 and 3.21(2) g/cm3, respectively.'):
            o = PE.optics(s)
            self.assertEqual((o['D_meas'], o['D_calc']), (3.21, 3.25), s)

    def test_the_second_word_of_a_pair_does_not_take_the_first_number(self):
        # too many words for the pair reader: neither density is read, rather than the measured one as calculated
        o = PE.optics('The measured and calculated densities, the latter from the empirical formula and the unit cell of the holotype crystal, are 3.21(2) and 3.25 g/cm3.')
        self.assertIsNone(o['D_calc']); self.assertIsNone(o['D_meas'])

    def test_a_pair_from_the_literature_is_not_the_paper_s(self):
        o = PE.optics('The measured and calculated densities reported by Smith (1960) are 5.62 and 5.74 g/cm3.')
        self.assertIsNone(o['D_calc']); self.assertIsNone(o['D_meas'])


class CalculatedIsNotMeasured(unittest.TestCase):
    def test_an_esd_does_not_make_a_calculated_density_measured(self):
        for s in ('The density could not be measured because of the small grain size. The calculated density is 3.215(3) g/cm3 based on the empirical formula.',
                  'The calculated density of 3.215(3) g/cm3 was obtained from the empirical formula.',
                  'Density (calc.) = 3.215(3) g/cm3.'):
            o = PE.optics(s)
            self.assertIsNone(o['D_meas'], s); self.assertEqual(o['D_calc'], 3.215, s)
        self.assertIsNone(PE.optics('The X-ray density is 3.215(3) g/cm3.')['D_meas'])

    def test_a_measurement_that_was_not_made(self):
        o = PE.optics('The density could not be measured due to the lack of suitable material, but was calculated as 3.215 g cm–3 using the empirical formula.')
        self.assertIsNone(o['D_meas']); self.assertEqual(o['D_calc'], 3.215)
        o = PE.optics('The calculated density is 3.51(1) g/cm3. Although the density of testite was not measured because of the small size of the grains, the density was calculated to be 3.51(1) g/cm3.')
        self.assertIsNone(o['D_meas']); self.assertEqual(o['D_calc'], 3.51)

    def test_calculated_from_measured_parameters(self):
        o = PE.optics('The calculated density obtained from the empirical formula and unit-cell parameters measured during the single-crystal study is 3.215 g/cm3.')
        self.assertIsNone(o['D_meas']); self.assertEqual(o['D_calc'], 3.215)

    def test_a_measured_density_is_still_measured(self):
        self.assertEqual(PE.optics('The density is 3.05(2) g/cm3.')['D_meas'], 3.05)
        o = PE.optics('This gives a calculated density of 3.25, which is in good agreement with the measured value of 3.21 g/cm3.')
        self.assertEqual((o['D_meas'], o['D_calc']), (3.21, 3.25))
        o = PE.optics('Calculated density from the empirical formula is Dcalc = 3.250 g/cm3 and the measured density is Dmeas = 3.211(1) g/cm3.')
        self.assertEqual((o['D_meas'], o['D_calc']), (3.211, 3.25))

    def test_one_number_is_not_both_densities(self):
        o = PE.optics('The density measured by hydrostatic weighing is close to the density calculated from the empirical formula: their values are 3.21(2) and 3.25 g cm–3, respectively.')
        self.assertEqual(o['D_meas'], 3.21); self.assertIsNone(o['D_calc'])


class _Pages(unittest.TestCase):
    def pages(self, *pages):
        saved = PE._pages
        PE._pages = lambda _pdf, **kw: list(pages)
        self.addCleanup(lambda: setattr(PE, '_pages', saved))

    CAPTION = _line(30, (44, 'Table'), (80, '2.'), (100, 'X-ray'), (150, 'powder'), (200, 'diffraction'), (280, 'data.'))


class FourIndices(_Pages):
    CELL = (5.0, 5.0, 13.0, 90, 90, 120)

    def d(self, h, k, l):
        return 1 / math.sqrt(_dstar2(*self.CELL, h, k, l))

    def test_rows_under_an_h_k_i_l_header_whose_overbars_are_lost(self):
        # '2 1̄ 1̄ 3' arrives as '2 1 1 3': |h + k| is not |i| by magnitude, and the row is h k i l all the same
        hkl = [(0, 0, 3), (1, 0, 1), (1, 0, 2), (1, 1, 0), (2, 0, 2), (2, -1, 3), (3, -1, 2), (3, -2, 5)]
        page = [self.CAPTION, _line(42, (60, 'Iobs'), (120, 'dobs'), (190, 'dcalc'), (260, 'h'), (280, 'k'), (300, 'i'), (320, 'l'))] + \
            _rows(54, *[((60, str(100 - 7 * n)), (120, '%.3f' % self.d(h, k, l)), (190, '%.4f' % self.d(h, k, l)),
                         (260, str(abs(h))), (280, str(abs(k))), (300, str(abs(h + k))), (320, str(l))) for n, (h, k, l) in enumerate(hkl)])
        self.pages(page)
        t = PE.pxrd_table('x.pdf', with_pages=True)
        self.assertEqual([c[2] for c in t[1]], [(abs(h), abs(k), l) for h, k, l in hkl])
        saved = PE._paper_cells; PE._paper_cells = lambda text: [('powder', dict(zip(('a', 'b', 'c', 'α', 'β', 'γ'), map(float, self.CELL))))]
        self.addCleanup(lambda: setattr(PE, '_paper_cells', saved))
        cc = PE.cell_check('x.pdf', None, text='x', table=t)
        self.assertEqual(cc['agree'], len(hkl)); self.assertEqual(cc['bad'], []); self.assertEqual(cc['lines'], [])

    def test_a_fourth_token_under_a_three_letter_header_is_still_the_next_column_s(self):
        self.assertEqual(PE._hkl_of(['4', '2', '2', '1']), (4, 2, 2))
        self.assertEqual(PE._hkl_of(['2', '1', '1', '3']), (2, 1, 1))
        self.assertEqual(PE._hkl_of(['2', '1', '1', '3'], four=True), (2, 1, 3))
        self.assertEqual(PE._hkl_of(['1', '1', '-2', '3']), (1, 1, 3))


class DashForMinus(_Pages):
    CELL = (9.815, 6.206, 7.407, 90, 104.3, 90)
    HKL = [(1, 0, 0), (0, 0, 1), (-1, 0, 1), (1, 1, 0), (0, 1, 1), (-1, 1, 1), (1, 0, 1), (2, 0, 0), (-2, 0, 1), (1, 1, 1), (-2, 1, 1), (0, 2, 0)]

    def table(self, minus):
        d = lambda h: 1 / math.sqrt(_dstar2(*self.CELL, *h))
        f = lambda v: (minus + '%d' % -v) if v < 0 else str(v)
        page = [self.CAPTION, _line(42, (60, 'Iobs'), (120, 'dobs'), (190, 'dcalc'), (260, 'h'), (290, 'k'), (320, 'l'))] + \
            _rows(54, *[((60, str(100 - 5 * n)), (120, '%.3f' % d(h)), (190, '%.4f' % d(h)), (260, f(h[0])), (290, f(h[1])), (320, f(h[2]))) for n, h in enumerate(self.HKL)])
        self.pages(page)
        return PE.pxrd_table('x.pdf')

    def test_an_en_dash_or_an_em_dash_is_the_minus_of_an_index(self):
        for minus in ('-', '−', '–', '—'):
            o, c = self.table(minus)
            self.assertEqual(len(o), len(self.HKL), minus)
            self.assertEqual([x[2] for x in c], self.HKL, minus)

    def test_a_range_of_d_is_not_a_negative_number(self):
        page = [self.CAPTION, _line(42, (60, 'Iobs'), (120, 'dobs'), (190, 'dcalc'), (260, 'h'), (290, 'k'), (320, 'l'))] + \
            _rows(54, ((60, '100'), (120, '7.512'), (190, '7.5120'), (260, '1'), (290, '0'), (320, '0')),
                      ((60, '5–10'), (110, '3.21–3.25'), (190, '3.2300'), (260, '2'), (290, '0'), (320, '1')),
                      ((60, '40'), (120, '2.801'), (190, '2.8010'), (260, '2'), (290, '1'), (320, '1')))
        self.pages(page)
        o, c = PE.pxrd_table('x.pdf')
        self.assertEqual(o, [(7.512, 100.0), (2.801, 40.0)]); self.assertEqual(len(c), 3)


class ContinuationPage(_Pages):
    P1 = [_line(30, (44, 'Table'), (80, '2.'), (100, 'Powder'), (150, 'X-ray'), (190, 'data'), (220, 'for'), (250, 'testite.')),
          _line(42, (60, 'Iobs'), (130, 'dobs'), (200, 'dcalc'), (270, 'h'), (290, 'k'), (310, 'l'))] + \
        _rows(54, *[((60, str(100 - 9 * k)), (130, '%.3f' % (7.67 - 0.5 * k)), (200, '%.4f' % (7.675 - 0.5 * k)), (270, '1'), (290, '0'), (310, str(k))) for k in range(8)])
    CHEM = [('SiO2', '35.21', '34.80–35.60', '0.25'), ('Al2O3', '12.07', '11.90–12.30', '0.14'), ('CaO', '21.55', '21.10–21.80', '0.22'),
            ('Na2O', '3.18', '3.02–3.31', '0.09'), ('H2O', '9.90', '', ''), ('Total', '81.91', '', '')]

    def read(self, *pages):
        self.pages(*pages)
        return PE.pxrd_table('x.pdf', with_pages=True)

    def chem_rows(self, y0, xm):
        return _rows(y0, *[((44, c), (xm, m), (xm + 60, r), (xm + 160, s)) for c, m, r, s in self.CHEM])

    def test_another_table_on_the_next_page_is_not_a_continuation(self):
        for xm in (110, 130, 160):
            page = [_line(30, (44, 'Table'), (80, '3.'), (100, 'Chemical'), (160, 'composition'), (240, '(wt%)'), (290, 'of'), (310, 'testite.')),
                    _line(42, (44, 'Constituent'), (xm, 'Mean'), (xm + 70, 'Range'), (xm + 160, 'SD'))] + self.chem_rows(54, xm)
            o, c, pages = self.read(self.P1, page)
            self.assertEqual(pages, [1], xm); self.assertEqual(len(o), 8, xm)

    def test_a_table_of_valences_under_its_own_caption(self):
        bv = [_line(30, (44, 'Table'), (80, '5.'), (100, 'Bond-valence'), (190, 'analysis'), (250, '(vu).')),
              _line(42, (100, 'Ca1'), (160, 'Si1'), (220, 'Al1'), (290, 'Sum'))] + \
            _rows(54, *[((44, 'O%d' % (k + 1)), (100, '0.%d' % (31 + k)), (160, '1.0%d' % k), (220, '0.5%d' % k), (290, '1.9%d' % k)) for k in range(6)])
        self.assertEqual(self.read(self.P1, bv)[2], [1])

    def test_numbers_larger_than_the_table_s_d_with_no_caption_read(self):
        # the caption lost to the text layer: the 'd' values do not go on downwards from the page before
        o, c, pages = self.read(self.P1, self.chem_rows(30, 130))
        self.assertEqual(pages, [1])

    def cont(self, y0, n=6):
        return _rows(y0, *[((60, str(20 - 2 * k)), (130, '%.3f' % (3.47 - 0.2 * k)), (200, '%.4f' % (3.475 - 0.2 * k)), (270, '2'), (290, '0'), (310, str(k))) for k in range(n)])

    def test_a_true_continuation_is_still_read(self):
        o, c, pages = self.read(self.P1, self.cont(30))
        self.assertEqual(pages, [1, 2]); self.assertEqual(len(o), 14); self.assertEqual(len(c), 14)

    def test_under_a_continued_caption_or_the_same_table_s_caption(self):
        for cap in (_line(30, (44, 'Table'), (80, '2'), (100, '(continued)')), _line(30, (44, 'Table'), (80, '2.'), (100, 'Cont.')),
                    _line(30, (44, 'Table'), (80, '2.'), (100, 'Powder'), (150, 'X-ray'), (190, 'data'), (220, 'for'), (250, 'testite.'))):
            o, c, pages = self.read(self.P1, [cap] + self.cont(42))
            self.assertEqual(len(o), 14, cap['w'][2][4])

    def test_the_rows_above_the_next_table_s_caption_and_not_those_below(self):
        page = self.cont(30) + [_line(110, (44, 'Table'), (80, '3.'), (100, 'Chemical'), (160, 'composition'), (240, '(wt%).'))] + self.chem_rows(122, 130)
        o, c, pages = self.read(self.P1, page)
        self.assertEqual(pages, [1, 2]); self.assertEqual(len(o), 14)
        self.assertNotIn(35.21, [d for d, _ in o])

    def test_a_last_row_above_the_next_table_s_caption(self):
        page = self.cont(30, n=1) + [_line(50, (44, 'Table'), (80, '3.'), (100, 'Chemical'), (160, 'composition'), (240, '(wt%).'))] + self.chem_rows(62, 130)
        o, c, pages = self.read(self.P1, page)
        self.assertEqual([d for d, _ in o][8:], [3.47]); self.assertEqual(c[-1], (3.475, None, (2, 0, 0)))

    def test_a_sentence_that_begins_with_a_table_number_is_no_caption(self):
        page = [_line(30, (44, 'Table'), (80, '4'), (100, 'lists'), (140, 'the'), (165, 'atom'), (200, 'coordinates.'))] + self.cont(42)
        self.assertEqual(len(self.read(self.P1, page)[0]), 14)


class WeldedTwoTheta(_Pages):
    D = [7.512, 6.203, 4.871, 3.756, 3.102, 2.801, 2.204, 1.987, 1.752]

    def test_the_unit_welded_to_the_label_still_owns_its_column(self):
        for lab in ('2θ', '°2θ', '2θ(°)', '2θ,°', '2θ/°'):
            x2, pitch = 140, 38
            xd, xi, xc = x2 + pitch, x2 + 2 * pitch, x2 + 3 * pitch
            head = _line(42, (60, 'h'), (80, 'k'), (100, 'l'), (x2, lab), (xd, 'dobs'), (xi, 'Iobs'), (xc, 'dcalc'))
            page = [self.CAPTION, head] + [_line(54 + 12 * i, (60, '1'), (80, '0'), (100, str(i)), (x2 - 4, '%.2f' % (2 * math.degrees(math.asin(1.5406 / 2 / d)))),
                                                 (xd, '%.3f' % d), (xi, str(100 - 9 * i)), (xc, '%.4f' % d)) for i, d in enumerate(self.D)]
            self.assertIn('skip', [c[1] for c in PE._powder_columns(head['w'])], lab)
            self.pages(page)
            self.assertEqual([x[0] for x in PE.pxrd_table('x.pdf')[0]], self.D, lab)


class TwoTablesOnAPage(_Pages):
    def test_a_table_below_a_two_block_table_is_read(self):
        hdr2 = _line(40, (44, 'h'), (63, 'k'), (89, 'l'), (120, 'Icalc'), (157, 'Iobs'), (193, 'dcalc'), (230, 'dobs'),
                     (276, 'h'), (290, 'k'), (304, 'l'), (330, 'Icalc'), (367, 'Iobs'), (403, 'dcalc'), (440, 'dobs'))
        two = lambda k: ((44, '1'), (63, '0'), (89, str(k)), (120, '14.5'), (157, '11.6'), (193, '%.3f' % (7.675 - 0.3 * k)), (230, '%.2f' % (7.67 - 0.3 * k)),
                         (276, '2'), (290, '1'), (304, str(k)), (330, '2.3'), (367, '2.2'), (403, '%.3f' % (2.326 - 0.05 * k)), (440, '%.3f' % (2.325 - 0.05 * k)))
        for gap in (0, 2, 4, 8):
            y = 52 + 12 * 6
            filler = [_line(y + 12 * (g + 1), (44, 'Note:'), (90, 'intensities'), (170, 'from'), (200, 'the'), (225, 'structure')) for g in range(gap)]
            y2 = y + 12 * (gap + 1)
            second = [_line(y2, (44, 'Table'), (80, '3.'), (100, 'Powder'), (150, 'data'), (190, 'for'), (220, 'otherite')),
                      _line(y2 + 12, (44, 'h'), (63, 'k'), (89, 'l'), (120, 'Icalc'), (157, 'Iobs'), (193, 'dcalc'), (230, 'dobs'))] + \
                _rows(y2 + 24, *[((44, '0'), (63, '1'), (89, str(k)), (120, '50.5'), (157, '48'), (193, '%.3f' % (9.111 - 0.4 * k)), (230, '%.2f' % (9.11 - 0.4 * k))) for k in range(6)])
            self.pages([hdr2] + _rows(52, *[two(k) for k in range(6)]) + filler + second)
            o, c = PE.pxrd_table('x.pdf')
            self.assertEqual((len(o), len(c)), (18, 18), gap)
            self.assertIn((9.111, 50.5, (0, 1, 0)), c, gap)


class ReferenceCell(unittest.TestCase):
    OWN = (5.000, 6.000, 7.280)
    HKL = [(0, 0, 1), (0, 1, 0), (1, 0, 0), (0, 1, 1), (1, 0, 1), (1, 1, 0), (0, 0, 2), (1, 1, 1), (0, 1, 2), (1, 0, 2), (0, 2, 0), (1, 1, 2),
           (0, 2, 1), (2, 0, 0), (1, 2, 0), (0, 0, 3), (2, 0, 1), (1, 2, 1), (0, 1, 3), (2, 1, 0), (0, 2, 2), (1, 0, 3), (2, 1, 1), (1, 1, 3), (1, 2, 2)]

    def check(self, rel_c):
        calc = [(round(1 / math.sqrt(_dstar2(*self.OWN, 90, 90, 90, *h)), 4), 10.0, h) for h in self.HKL]
        text = ('Introduction. Testite is the Se analogue of otherite, which is orthorhombic with a = 5.010(1), b = 6.015(1), c = %.3f(2) Å (A. Reviewer 1990). '
                'Crystal structure. Testite is orthorhombic, a = 5.000(1), b = 6.000(1), c = 7.280(1) Å, V = 218.4 Å3.' % rel_c)
        return PE.cell_check('x.pdf', None, text=text, table=([], calc, [1]))

    def test_the_cell_every_line_follows_and_not_the_first_that_fits_four_in_five(self):
        for rel_c in (7.06, 7.14, 7.20):
            cc = self.check(rel_c)
            self.assertEqual(cc['cell']['c'], 7.28, rel_c); self.assertEqual(cc['agree'], len(self.HKL), rel_c)
            self.assertEqual(cc['lines'], [], rel_c)                     # no shifted table, no second phase

    def test_the_first_of_two_cells_that_both_fit_every_line(self):
        self.assertEqual(self.check(7.275)['cell']['c'], 7.275)


if __name__ == '__main__':
    unittest.main()
