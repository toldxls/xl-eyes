"""Entry checks 13–37 on synthetic entries: what each may say as a flag, and the look-alikes it must leave to a
note or to silence — another mineral's indices or density in a paper on two species, a setting of the cell or of
the space group that is not a slip, intensities estimated by eye that are not the powder pattern's, and the one
written fix (the reference title), which may lower the leading capital of an ordinary word and nothing else."""
import unittest
from unittest import mock

from pxrd_review import extra_checks as X


def E(name='Bite', cell=None, sg=None, system=None, instr=None, comments=None, refl=(), rows=()):
    return X.Entry(name, '', [], {}, system, sg, dict(cell or {}), dict(instr or {}), dict(comments or {}), list(refl), list(rows))


def ref_entry(ref):
    return E(rows=[['References'], ['Primary Reference', ref]])


AUTHORS = ' Author, A., Writer, B. Can. Mineral. 55 (2017) 1-10.'


class Temperature(unittest.TestCase):
    """check13: a non-ambient Temperature is a slip only when the paper does not state it."""

    def _f(self, temp, text):
        return X.check13_temperature(E(comments={'Temperature': temp}), text)

    def test_a_stated_temperature_outside_the_usual_range_is_confirmed(self):
        self.assertEqual(self._f('673 K', 'The pattern of the high-temperature phase was collected at 673 K on a heating stage.'), [])
        self.assertEqual(self._f('673 K', 'Powder data were collected at room temperature. The polymorph was measured in situ at 673 K.'), [])
        self.assertEqual(self._f('400 °C', 'The pattern of the dehydrated phase was collected at 400 °C in a chamber.'), [])
        self.assertEqual(self._f('20 K', 'Neutron powder diffraction data were collected at 20 K.'), [])
        self.assertEqual(self._f('10 K', 'Synchrotron powder data were collected at 10(1) K in a cryostat.'), [])
        self.assertEqual(self._f('1073 K', 'Powder data were collected in situ at 1073 K.'), [])
        self.assertEqual(self._f('-100 °C', 'Powder data were collected at −100 °C.'), [])
        self.assertEqual(self._f('400 °C', 'The sample was heated over 25–400 °C during the collection.'), [])

    def test_an_unstated_temperature_is_still_a_flag_and_says_only_what_was_looked_for(self):
        f = self._f('673 K', 'Powder data were collected on a diffractometer with CuKα radiation.')
        self.assertEqual([x.sev for x in f], ['flag'])
        self.assertNotIn('gives no collection temperature', f[0].msg)
        self.assertIn('does not state', f[0].msg)
        f = self._f('100 K', 'Powder data were collected at room temperature.')
        self.assertEqual([x.sev for x in f], ['flag']); self.assertIn('293 K', f[0].msg)
        self.assertEqual([x.sev for x in self._f('673 K', 'The crystal was measured at 637 K.')], ['flag'])


class DxBlank(unittest.TestCase):
    """check33: the calculated density offered for a blank Dx is the entry mineral's own."""
    BOTH = 'Aite and bite are new minerals. The calculated density is 3.20 g/cm3 for aite and 3.31 g/cm3 for bite. Both are brittle.'

    def _f(self, name, xtl, text):
        return X.check33_dx_blank(E(name, rows=[['Physical'], ['Dx :', '', 'Dm :', '', 'Xtl Dx :', xtl]]), text)

    def test_a_value_per_species_in_one_sentence(self):
        f = self._f('Bite', '3.300', self.BOTH)
        self.assertEqual([x.sev for x in f], ['flag'])
        self.assertIn('3.31', f[0].msg); self.assertNotIn('3.2 ', f[0].msg); self.assertIn('enter it', f[0].msg)
        f = self._f('Aite', '3.210', self.BOTH)
        self.assertIn('of 3.2 g', f[0].msg); self.assertNotIn('3.31', f[0].msg)
        f = self._f('Cite', '3.300', self.BOTH)                       # neither label is the entry's: both, never one as definite
        self.assertIn('3.2 and 3.31', f[0].msg); self.assertIn('the one that applies', f[0].msg)
        f = self._f('Bite', '', self.BOTH)                            # nothing to hold it against: a note, but the entry's own
        self.assertEqual([x.sev for x in f], ['note']); self.assertIn('3.31', f[0].msg)

    def test_one_species_and_a_measured_value_beside_it(self):
        f = self._f('Bite', '3.300', 'Bite is a new mineral. The calculated density is 3.31 g/cm3.')
        self.assertEqual([x.sev for x in f], ['flag']); self.assertIn('a calculated density of 3.31', f[0].msg)
        f = self._f('Bite', '3.300', 'The density measured by flotation is 3.25(2) g/cm3 for the holotype; the calculated '
                                     'density is 3.31 g/cm3 for the empirical formula.')
        self.assertIn('a calculated density of 3.31', f[0].msg); self.assertNotIn('3.25', f[0].msg)


class VisualEstimate(unittest.TestCase):
    """check19: 'visually estimated' intensities are the powder pattern's unless the passage says otherwise."""
    INS = {'spacing_instr': 'Diffractometer', 'intensity_instr': 'Diffractometer', 'intensity_type': 'Integrated'}
    REFL = [('%.3f' % (9 - k * 0.5), str(i), '1', '0', '0') for k, i in enumerate([100, 37, 12, 55, 8, 23, 61, 4, 17, 9])]
    POWDER = 'Powder X-ray diffraction data were collected on a diffractometer with CuKα radiation. '

    def _f(self, tail):
        return [x for x in X.check19_intensity_detector(E(instr=self.INS, refl=self.REFL), self.POWDER + tail) if 'visual' in x.msg.lower()]

    def test_the_powder_pattern_s_own(self):
        f = self._f('Observed intensities were visually estimated. Note that vs denotes very strong.')
        self.assertEqual(sorted((x.sev, x.anchor) for x in f), [('flag', 'intensity_instr'), ('flag', 'intensity_type')])
        self.assertTrue(all((x.evidence or '').lower().startswith('visual') for x in f))
        f = self._f('Single-crystal data were collected first. The intensities of the powder pattern were visually estimated.')
        self.assertEqual([x.sev for x in f], ['flag', 'flag'])

    def test_single_crystal_films_a_spectrum_and_a_cited_pattern_are_a_note(self):
        for tail in ('Single-crystal Weissenberg photographs were taken for the structure determination. The intensities were '
                     'visually estimated from multiple-film packs and corrected for Lorentz and polarization factors.',
                     'In the Raman spectrum the relative intensities of the bands were visually estimated as strong, medium or weak.',
                     'The pattern agrees with that of Author (1952), whose intensities were visually estimated from a Debye-Scherrer film.',
                     'Precession photographs were taken of a second crystal. Intensities were visually estimated.'):
            f = self._f(tail)
            self.assertEqual([x.sev for x in f], ['note'], tail)

    def test_no_such_phrase(self):
        self.assertEqual(self._f('The mineral is brittle.'), [])


class CellAcrossSources(unittest.TestCase):
    """check22: an axis order the space-group symbols explain, and Mindat's way of writing a cubic cell."""

    def _run(self, e, cif, M=None):
        with mock.patch.object(X, 'mindat_struct', lambda *a, **k: M):
            return X.check22_cross_sources(e, cif, {})

    def test_another_setting_is_not_a_transcription_swap(self):
        ortho = {'a': '4.756(1)', 'b': '10.207(2)', 'c': '5.980(2)', 'α': '90', 'β': '90', 'γ': '90'}
        cif = {'cell': {'a': '10.207(2)', 'b': '5.980(2)', 'c': '4.756(1)', 'α': '90', 'β': '90', 'γ': '90'}, 'SG': 'P n m a'}
        f = [x for x in self._run(E('Testite', ortho, 'Pbnm'), cif) if x.code == 'cell_swap']
        self.assertEqual([x.sev for x in f], ['note']); self.assertIn('Pbnm', f[0].msg); self.assertIn('P n m a', f[0].msg)
        mono = {'a': '5.123(1)', 'b': '7.456(2)', 'c': '9.789(2)', 'α': '90', 'β': '101.2(1)', 'γ': '90'}
        cif2 = {'cell': {'a': '9.789(2)', 'b': '7.456(2)', 'c': '5.123(1)', 'α': '90', 'β': '101.2(1)', 'γ': '90'}, 'SG': 'P 21/a'}
        self.assertEqual([x.sev for x in self._run(E('Testite', mono, 'P21/c'), cif2) if x.code == 'cell_swap'], ['note'])

    def test_one_symbol_and_reordered_axes_is_still_the_flag(self):
        swapped = {'a': '5.980(2)', 'b': '10.207(2)', 'c': '4.756(1)', 'α': '90', 'β': '90', 'γ': '90'}
        cell = {'a': '10.207(2)', 'b': '5.980(2)', 'c': '4.756(1)', 'α': '90', 'β': '90', 'γ': '90'}
        for cif in ({'cell': cell, 'SG': 'P n m a'}, {'cell': cell}):          # the same symbol however spaced; no symbol in the .cif
            self.assertEqual([x.sev for x in self._run(E('Testite', swapped, 'Pnma'), cif) if x.code == 'cell_swap'], ['flag'])

    def test_symbols_as_written(self):
        self.assertEqual(X._sg_key('P 1 21/c 1'), X._sg_key('P21/c'))
        self.assertEqual(X._sg_key('P2(1)/c'), X._sg_key('P 21/c'))
        self.assertEqual(X._sg_key('P n m a'), X._sg_key('Pnma'))
        self.assertNotEqual(X._sg_key('Pbnm'), X._sg_key('Pnma'))
        self.assertEqual(X._sg_key(None), '')

    def test_a_cubic_cell_against_mindat(self):
        M = {'a': 12.0, 'b': 0.0, 'c': 0.0, 'al': 0.0, 'be': 0.0, 'ga': 0.0, 'formula': ''}
        cub = {'a': '10.000(1)', 'b': '10.000(1)', 'c': '10.000(1)', 'α': '90', 'β': '90', 'γ': '90'}
        cif = {'cell': {'a': '10.001(1)', 'b': '10.001(1)', 'c': '10.001(1)', 'α': '90', 'β': '90', 'γ': '90'}}
        f = [x for x in self._run(E('Testite', cub, 'Fm-3m'), cif, M) if x.code == 'mindat_fix']
        self.assertEqual([x.sev for x in f], ['note']); self.assertIn('12.000/12.000/12.000', f[0].msg)
        f = [x for x in self._run(E('Testite', {'a': '10.000(1)'}, 'Fm-3m', system='Cubic'), cif, M) if x.code == 'mindat_fix']
        self.assertEqual([x.sev for x in f], ['note'])                             # the entry gives a alone
        agree = dict(M, a=10.0)
        self.assertEqual([x for x in self._run(E('Testite', cub, 'Fm-3m'), cif, agree) if x.code == 'mindat_fix'], [])

    def test_an_a_only_mindat_record_is_cubic_only_for_a_cubic_entry(self):
        M = {'a': 12.0, 'b': 0.0, 'c': 0.0, 'al': 0.0, 'be': 0.0, 'ga': 0.0, 'formula': ''}
        tet = {'a': '10.000(1)', 'b': '10.000(1)', 'c': '6.000(1)', 'α': '90', 'β': '90', 'γ': '90'}
        out = self._run(E('Testite', tet, 'P4/nmm'), {'cell': dict(tet)}, M)
        self.assertEqual([x for x in out if x.code in ('mindat_fix', 'cell_cif')], [])
        out = self._run(E('Testite', {'a': '10.000(1)'}, 'P4/nmm', system='Tetragonal'), {'cell': dict(tet)}, M)
        self.assertEqual([x for x in out if x.code in ('mindat_fix', 'cell_cif')], [])


class ReferenceTitle(unittest.TestCase):
    """check26, the one check that writes: the fix lowers the leading capital of ordinary words only."""
    BODY = ('The new mineral occurs in the pegmatite. Solid solution in the testite-(Y)–otherite-(Y) series is common here. '
            'We describe the testite-(Y)–otherite-(Y) series in detail and the rocks of the Testberg pegmatite in Norway.\n'
            'Members of the series occur at Testberg and in Norway too. The mineral is new and the series is known.\n'
            'The pH of the fluid was low and the pH stayed low. Samples with As and Sb were found; those with As are common.\n'
            'Crystals of testite-(Ce)-type structure and of testite-(Ce)-type habit were found in new mineral veins.\n'
            'It is the As analogue of yite and the As analogue differs. The structure was solved from single-crystal data\n'
            'and the single-crystal study was repeated. It formed at depth and formed slowly.\n')

    def _fix(self, title, body=None):
        f = X.check26_reference_title_case(ref_entry(title + AUTHORS), self.BODY if body is None else body)
        self.assertEqual([x.code for x in f], ['ref_title_case'])
        return f[0].fix

    def test_a_bracketed_suffix_is_never_lowered(self):
        fix = self._fix('Crystal Chemistry of the Testite-(Y)–Otherite-(Y) Series From the Testberg Pegmatite, Norway.')
        self.assertIn('Testite-(Y)–Otherite-(Y) series from', fix); self.assertNotIn('(y)', fix)
        fix = self._fix('Xite, a New Mineral With the Testite-(Ce)-Type Structure From Norway.')
        self.assertIn('Testite-(Ce)-Type structure', fix); self.assertNotIn('(ce)', fix)
        fix = self._fix('Xite-(Ce), a New Mineral Related to Otherite-(Y) From the Testberg Pegmatite, Norway.')
        self.assertIn('Xite-(Ce), a new mineral related to otherite-(Y) from', fix)          # the plain species: its stem only
        self.assertIn('-(Nd)', X._title_sentence_case('Two Minerals: Åtestite-(Nd) and a New Mineral Here')[1])

    def test_an_element_symbol_and_a_capital_inside_a_word_stay(self):
        self.assertIn('containing As and Sb from', self._fix('Xite, a New Mineral Containing As and Sb From the Testberg Pegmatite, Norway.'))
        self.assertIn('the As analogue of', self._fix('Xite, the As Analogue of Yite, a New Mineral From Norway.'))
        fix = self._fix('Xite, a New Mineral Formed at Low pH From the Testberg Pegmatite, Norway.')
        self.assertIn('low pH from', fix)
        self.assertIn('As and Sb', X._title_sentence_case('Xite, a New Mineral Containing As and Sb Here', 'unrelated text. more text.')[1])

    def test_ordinary_words_are_still_lowered(self):
        self.assertEqual(X._title_lowered('Mineral'), 'mineral')
        self.assertEqual(X._title_lowered('Single-Crystal'), 'single-crystal')
        self.assertEqual(X._title_lowered('In', 'the'), 'in'); self.assertEqual(X._title_lowered('As', 'a'), 'as')
        self.assertEqual(X._title_lowered('In', 'Sulfides'), 'In'); self.assertEqual(X._title_lowered('As'), 'As')
        for w in ('pH', 'REE', 'McX', 'LaTe'):
            self.assertEqual(X._title_lowered(w), w)
        s = X._title_sentence_case('Xite, a New Mineral Found In the Pegmatite and Its Single-Crystal Study', self.BODY)[1]
        self.assertIn('in the pegmatite and its single-crystal study', s)

    def test_what_a_written_fix_may_not_do(self):
        self.assertFalse(X._title_fix_beyond_case('Xite, a New Mineral', 'Xite, a new mineral'))
        self.assertFalse(X._title_fix_beyond_case('From Colorado, Usa', 'from Colorado, USA'))       # the paper's acronym restored
        self.assertTrue(X._title_fix_beyond_case('at Low PH', 'at low Ph'))
        self.assertTrue(X._title_fix_beyond_case('Xite-(Ce) Here', 'xite-(ce) here'))

    def test_a_possible_two_word_name_is_suggested_not_written(self):
        title = 'Xite, a New Mineral From the Old Shaft Mine, Valmy, New Caledonia.'
        once = 'The new mineral occurs in the Old Shaft mine, Valmy, New Caledonia. It is a new mineral from the mine.'
        f = X.check26_reference_title_case(ref_entry(title + AUTHORS), once)
        self.assertEqual([x.sev for x in f], ['flag']); self.assertIsNone(f[0].fix)
        self.assertIsNone(self._fix(title, 'The new mineral occurs in the mine. It is a new mineral.'))
        twice = 'The new mineral occurs in the Old Shaft mine, Valmy, New Caledonia. It is a new mineral found in New Caledonia only.'
        self.assertIn('Valmy, New Caledonia.', self._fix(title, twice))
        # an unattested word after an ordinary one inside the phrase is no name: the rest is still written
        self.assertIn('a new mineral Formed at low pH', self._fix('Xite, a New Mineral Formed at Low pH From the Testberg Pegmatite, Norway.',
                                                                    self.BODY.replace('It formed at depth and formed slowly.', '')))


class Extinctions(unittest.TestCase):
    """check30: a forbidden line is a flag only when no setting a typed symbol can confuse allows the whole list."""
    HKL = [(1, 1, 0), (0, 1, 1), (1, 0, 1), (1, 1, 1), (0, 2, 0), (2, 0, 0), (1, 2, 0), (2, 1, 0), (0, 0, 2), (1, 2, 1), (2, 1, 1),
           (0, 2, 2), (2, 2, 0), (1, 1, 2), (1, 3, 0), (3, 1, 0), (2, 2, 1), (-1, 0, 1), (1, 3, 1), (0, 4, 0), (2, 0, 2), (1, 2, 2)]

    def _e(self, sg, hkls, cell=None):
        refl = [('%.3f' % (9 - 0.3 * n), '10', str(h), str(k), str(l)) for n, (h, k, l) in enumerate(hkls)]
        return E(sg=sg, cell=dict(cell or {}, SG=sg), refl=refl, instr={'spacing_instr': 'Diffractometer'})

    def test_a_list_indexed_in_another_cell_choice_of_the_group(self):
        self.assertEqual(X.check30_extinctions(self._e('P21/n', self.HKL)), [])        # h0l: h + l = 2n holds throughout
        f = X.check30_extinctions(self._e('P21/c', self.HKL))
        self.assertEqual([x.sev for x in f], ['note']); self.assertIn('another setting', f[0].msg); self.assertIn('1 0 1', f[0].msg)

    def test_a_list_indexed_in_another_axis_order(self):
        both = [(1, 1, 1), (1, 1, 2), (2, 1, 1), (1, 2, 1), (1, 3, 1), (2, 2, 1), (1, 2, 2), (0, 2, 0), (0, 0, 2), (2, 0, 0), (0, 2, 2), (2, 0, 2), (2, 2, 0)]
        pbnm = both + [(1, 1, 0), (0, 2, 1)]                                          # allowed in Pbnm, forbidden in Pnma
        self.assertEqual(X.check30_extinctions(self._e('Pbnm', pbnm)), [])
        f = X.check30_extinctions(self._e('Pnma', pbnm))
        self.assertEqual([x.sev for x in f], ['note']); self.assertIn('another setting', f[0].msg)

    def test_a_mis_index_no_setting_explains_is_the_flag(self):
        f = X.check30_extinctions(self._e('Pnma', [(1, 1, 1), (0, 1, 1), (2, 1, 0), (0, 1, 3), (2, 3, 0), (1, 0, 1), (1, 2, 1), (2, 0, 0), (1, 0, 0)]))
        self.assertEqual([x.sev for x in f], ['flag']); self.assertIn('1 0 0', f[0].msg); self.assertNotIn('under every setting', f[0].msg)
        tet = [(1, 1, 0), (2, 0, 0), (1, 0, 1), (2, 1, 1), (2, 2, 0), (1, 1, 2), (3, 1, 0), (1, 0, 0)]      # I lattice: h + k + l odd
        f = X.check30_extinctions(self._e('I4/mmm', tet))
        self.assertEqual([x.sev for x in f], ['flag']); self.assertIn('under every setting of it', f[0].msg)
        mono = [(1, 1, 0), (0, 0, 2), (2, 0, 0), (1, 1, 2), (0, 2, 0), (1, 0, 2), (0, 1, 0), (1, 0, 1)]
        self.assertEqual([x.sev for x in X.check30_extinctions(self._e('P21/c', mono))], ['flag'])
        self.assertEqual([x.sev for x in X.check30_extinctions(self._e('P21/c', mono, {'α': '90', 'β': '101.2(1)', 'γ': '90'}))], ['flag'])

    def test_a_monoclinic_symbol_whose_unique_axis_is_not_the_cell_s_is_a_note(self):
        mono = [(1, 1, 0), (0, 0, 2), (2, 0, 0), (1, 1, 2), (0, 2, 0), (1, 0, 2), (0, 1, 0), (1, 0, 1)]
        f = X.check30_extinctions(self._e('P21/c', mono, {'α': '90', 'β': '90', 'γ': '101.2(1)'}))
        self.assertEqual([x.sev for x in f], ['note']); self.assertIn('unique axis', f[0].msg)


class EntryIndices(unittest.TestCase):
    """check31: the entry's indices against the paper's — never against another mineral's set."""
    OD = 'A=1.702(2), B=1.715(2), Q=1.722(2), Sign=-, 2V=70(2)'

    def _flags(self, text, od=None, ri=None):
        c = {'Optical Data': od or self.OD} if not ri else {'Refraction Index': ri}
        return [x for x in X.check31_gd_entry(E(comments=c), text) if x.sev == 'flag']

    def test_two_minerals_in_other_notations(self):
        for a, b in (('nα = 1.612(2), nβ = 1.620(2), nγ = 1.635(2)', 'nα = 1.702(2), nβ = 1.715(2), nγ = 1.722(2)'),
                     ('α 1.612(2), β 1.620(2), γ 1.635(2)', 'α 1.702(2), β 1.715(2), γ 1.722(2)'),
                     ('α(589 nm) = 1.612(2), β(589 nm) = 1.620(2), γ(589 nm) = 1.635(2)', 'α(589 nm) = 1.702(2), β(589 nm) = 1.715(2), γ(589 nm) = 1.722(2)')):
            text = 'Aite is biaxial (+), with %s (white light). The crystals are small. Bite is biaxial (–), with %s. Both are new minerals.' % (a, b)
            self.assertEqual(self._flags(text), [], a)
        text = 'Aite is isotropic, with n = 1.852(3) (589 nm). The crystals are small. Bite is isotropic, with n = 1.921(3) (589 nm).'
        self.assertEqual(self._flags(text, ri='n=1.921(3) (589nm).'), [])

    def test_one_mineral_and_an_index_off_is_still_the_flag(self):
        text = 'Bite is biaxial (–), with nα = 1.702(2), nβ = 1.715(2), nγ = 1.722(2) (white light).'
        self.assertEqual(self._flags(text), [])
        f = self._flags(text, od='A=1.702(2), B=1.775(2), Q=1.722(2), Sign=-')
        self.assertEqual(len(f), 1); self.assertIn('mistranscribed', f[0].msg)
        f = self._flags('Bite is isotropic, with n = 1.852(3) (589 nm). The abstract repeats n = 1.852(3).', ri='n=1.921(3) (589nm).')
        self.assertEqual(len(f), 1)

    def test_the_entry_s_own_indices_printed_together(self):
        text = 'Np = 1.612(2), Nm = 1.620(2), Ng = 1.635(2) for aite; for bite the indices are 1.702(2), 1.715(2) and 1.722(2).'
        self.assertTrue(X._indices_printed(['1.702', '1.715', '1.722'], text))
        self.assertFalse(X._indices_printed(['1.702', '1.775', '1.722'], text))
        self.assertTrue(X._indices_printed(['1.921'], 'It is isotropic, n = 1.921(3).'))
        self.assertFalse(X._indices_printed(['1.921'], 'The line at d = 1.921 Å is strong.'))      # one number alone: a d-spacing as likely
        self.assertFalse(X._indices_printed([], text)); self.assertFalse(X._indices_printed(['1.702'], None))


if __name__ == '__main__':
    unittest.main()
