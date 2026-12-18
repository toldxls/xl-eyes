"""The entry parser and the checks that read the entry against its paper: the Primary rows (IMA symbol and
chemical name), the IMA number, the analysis count and wt% list, the calculated-pattern statement, the
monoclinic setting, the optic sign and 2V. Synthetic entries and paper texts; each case is a form a real
entry or paper takes, with the clean forms the rules must leave alone."""
import os
import tempfile
import unittest
import zipfile

from pxrd_review import extra_checks as X

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def docx(rows):
    """A minimal entry .docx: one table, one row per list, read by parse_entry."""
    def tc(t):
        return ('<w:tc><w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p></w:tc>'
                % t.replace('&', '&amp;').replace('<', '&lt;'))
    body = '<w:tbl>%s</w:tbl>' % ''.join('<w:tr>%s</w:tr>' % ''.join(tc(c) for c in r) for r in rows)
    fd, path = tempfile.mkstemp(suffix='.docx')
    os.close(fd)
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('word/document.xml', '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="%s">'
                                        '<w:body>%s</w:body></w:document>' % (W, body))
    return path


def parsed(name, primaries, empirical='', extra=()):
    rows = ([['Compound Names'], ['Desc.', 'Name'], ['Mineral', name]] + [['Primary', p] for p in primaries]
            + [['Also Called', 'Add New Name Here.'], ['Chemical Formulas'], ['Empirical', empirical, 'Yes'],
               ['SubFiles'], ['', 'Chemical Class', 'Subclass'], ['', 'Mineral', 'Mineral'], ['', 'Natural', 'Natural']]
            + list(extra))
    path = docx(rows)
    try:
        return X.parse_entry(path)
    finally:
        os.remove(path)


def E(name='Testite', comments=None, cs='M', sg='P121/c1', cell=None, instr=None):
    cell = dict(cell or {})
    cell.setdefault('SG', sg)
    return X.Entry(name, None, [('Mineral', 'Mineral'), ('Natural', 'Natural')], {}, cs, sg, cell,
                   dict(instr or {'spacing_instr': 'Diffractometer', 'intensity_instr': 'Diffractometer'}),
                   dict(comments or {}), [], [])


def flags(fs, code=None):
    return [f.msg for f in fs if f.sev == 'flag' and (code is None or f.code == code)]


def notes(fs, code=None):
    return [f.msg for f in fs if f.sev == 'note' and (code is None or f.code == code)]


class PrimaryRows(unittest.TestCase):
    def test_symbol_row_first_is_not_the_primary_name(self):
        e = parsed('Testite-(Ce)', ['Tst-Ce', 'Aqua Cerium Phosphate'])
        self.assertEqual((e.primary, e.symbol), ('Aqua Cerium Phosphate', 'Tst-Ce'))

    def test_either_order(self):
        e = parsed('Testite-(Ce)', ['Calcium Iron Silicate Hydroxide', 'Tst-Fe2+'])
        self.assertEqual((e.primary, e.symbol), ('Calcium Iron Silicate Hydroxide', 'Tst-Fe2+'))

    def test_one_row_is_the_name_as_before(self):
        self.assertEqual(parsed('Testite', ['Cerium Phosphate'])[1], 'Cerium Phosphate')
        e = parsed('Testite', ['Tst'])
        self.assertEqual((e.primary, e.symbol), ('Tst', None))

    def test_native_element_and_an_unfilled_row(self):
        e = parsed('Testite', ['Cu', 'Copper'])
        self.assertEqual((e.primary, e.symbol), ('Copper', 'Cu'))
        e = parsed('Testite', ['Tst', 'Add New Name Here.'])
        self.assertEqual(e.primary, 'Tst')

    def test_the_reference_row_is_not_a_name(self):
        e = parsed('Testite', ['Tst', 'Cerium Phosphate'],
                   extra=[['References'], ['Primary', 'A. Reviewer, Journal of Tests 1, 1 (2020)']])
        self.assertEqual(e.primary, 'Cerium Phosphate')

    def test_the_name_check_reads_the_chemical_name(self):
        e = parsed('Testite-(Ce)', ['Tst-Ce', 'Aqua Cerium Phosphate'])
        f = X.check21_primary_name(e, '')
        self.assertEqual([x.sev for x in f], ['note'], f)                 # beside a symbol row: read, and a note
        self.assertIn("suggest 'Cerium Phosphate Hydrate'", f[0].msg)     # the water stays in the name
        f = X.check21_primary_name(parsed('Testite-(Ce)', ['Aqua Cerium Phosphate']), '')
        self.assertEqual([x.sev for x in f], ['flag'], f)                 # the one-row names block, as before
        self.assertIn("suggest 'Cerium Phosphate'", f[0].msg)

    def test_the_names_of_the_current_template(self):
        cur = lambda name: [x.msg for x in X.check21_primary_name(parsed('Testite', ['Tst', name]), '')]
        for name, want in (('Potassium Aqua Manganese Phosphate Oxide Hydrate', 'Potassium Manganese Phosphate Oxide Hydrate'),
                           ('Sodium Aqua Copper Molybdenum Iron Oxide Hydroxide', 'Sodium Copper Molybdenum Iron Oxide Hydroxide Hydrate'),
                           ('Silver Lead Bismuth Sulfide', 'Silver Lead Bismuthide Sulfide'),
                           ('Lead Arsenic Antimony Sulfide', 'Lead Arsenide Antimonide Sulfide'),
                           ('Copper Cadmium Antimony Selenide', 'Copper Cadmium Antimonide Selenide')):
            with self.subTest(name=name):
                m = cur(name)
                self.assertEqual(len(m), 1, m); self.assertIn('suggest %r' % want, m[0])
        # what the reviewers of these entries leave as it is: no hyphen, no reordering, a telluride of bismuth, an
        # arsenic that is no anion (an oxide or an oxysalt beside it), and what only the formula can settle
        for name in ('Manganese Hydrogen Phosphate Hydrate', 'Copper Aluminum Hydroxide Carbonate Hydrate', 'Bismuth Telluride',
                     'Sodium Molybdenum Arsenic Iron Oxide Hydroxide', 'Lead Arsenic Sulfide Chloride Hydrate',
                     'Sodium Aluminum Silicate Borate Hydroxide', 'Sodium Magnesium Vanadium Oxide Hydrate'):
            with self.subTest(name=name):
                self.assertEqual(cur(name), [])

    def test_a_symbol_is_not_read_as_synthetic(self):
        e = parsed('Testite-(Ce)', ['Syn-Ce', 'Calcium Cerium Carbonate Fluoride'])
        self.assertEqual(X.check7_synthetic(e, ''), [])


NEW = ('Newite (IMA 2020-701), ideally MnAl2(PO4)2(OH)2, is a new mineral from the Foo mine, Bar district. '
       'The new mineral is the Mn analogue of oldite and occurs with quartz. Powder X-ray data were collected '
       'for both minerals.')


class ImaNumberBlank(unittest.TestCase):
    def test_a_known_relative_is_not_the_new_mineral(self):
        self.assertEqual(X.check11_ima(E('Oldite'), NEW), [])

    def test_the_new_mineral_is_flagged_with_its_number(self):
        m = flags(X.check11_ima(E('Newite'), NEW))
        self.assertEqual(len(m), 1, m)
        self.assertIn('IMA 2020-701', m[0])

    def test_an_earlier_description_with_its_source(self):
        for t in ('Oldite was first described as a new mineral from the Foo mine [5]. Its structure is refined here.',
                  'Oldite was described as a new mineral from the Foo mine [5, 6]. Its structure is refined here.',
                  'Oldite was reported as a new mineral from the Foo mine (Smith 1950). Its structure is refined here.',
                  'Oldite was reported as a new mineral from the Foo mine (Smith and Jones, 1950). It is refined here.'):
            with self.subTest(t=t):
                self.assertEqual(X.check11_ima(E('Oldite'), t), [])

    def test_a_bracketed_number_that_is_no_source(self):
        t = 'Newite is a new mineral with [6]Al and crystals elongated along [001]. It is monoclinic.'
        self.assertEqual(len(flags(X.check11_ima(E('Newite'), t))), 1)

    def test_a_mineral_the_cue_is_not_said_of(self):
        for t in ('The oldite is host to crystals of the new mineral, grown on fissures in the fresh rock.',
                  'Newite, isostructural with oldite, is a new mineral from the Foo mine.',
                  'Newite, a member of the oldite group, is a new mineral from the Foo mine.',
                  'Oldite and the new mineral newite occur together at the Foo mine.',
                  'Keywords: newite; oldite; new mineral; crystal structure; Foo mine',
                  'Keywords: newite, new mineral, oldite group, Foo mine'):
            with self.subTest(t=t):
                self.assertEqual(X.check11_ima(E('Oldite'), t), [])

    def test_forms_that_say_it_of_the_entry(self):
        for t in ('Newite, Cu2ZnS4, a new mineral with a layered structure from the Foo mine.',
                  'The new mineral described herein, newite, occurs as subhedral grains.',
                  'It was approved as a new mineral species with the name newite by the commission.',
                  'In this paper we describe the new mineral newite from the Foo mine.',
                  'Newite and its name have been approved by the IMA commission.',
                  'Keywords: new mineral; newite; Foo mine. Newite (IMA 2020-701) occurs with quartz.'):
            with self.subTest(t=t):
                self.assertEqual(len(flags(X.check11_ima(E('Newite'), t))), 1)

    def test_the_cue_with_the_mineral_s_class_inside_it(self):
        for t in ('The new oldite-group mineral newite, ideally Na15Ca3Mn3Zr3Si26O72(OH)3·H2O, was found at the Foo mine.',
                  'Newite, ideally BaCa[Be4P4O16]·6H2O, is a new beryllophosphate mineral from the Foo pegmatite.',
                  'Newite, SrCaFe2(Cr4Ti2)Ti12O38, a new oldite-group mineral. A. Reviewer. The mineral is black.',
                  'Newite, Zn5.5(AsO4)2(AsO3OH)(OH)3·3H2O, a new zinc arsenate mineral from the Foo mine.',
                  'A new mineral species of the oldite supergroup, newite, ideally WO3, was found at the Foo mine.'):
            with self.subTest(t=t):
                self.assertEqual(len(flags(X.check11_ima(E('Newite'), t))), 1)
                self.assertEqual(X.check11_ima(E('Oldite'), t), [])
        # words that are no class of mineral do not make a cue
        self.assertEqual(X.check11_ima(E('Newite'), 'Newite gave new data on mineral formation at the Foo mine.'), [])

    def test_the_keyword_list_names_its_new_mineral_first(self):
        for t in ('Keywords: newite, Cu2S, new mineral, copper sulfide, Foo mine. Introduction The Foo mine is old.',
                  'Keywords: new mineral, newite, oldite group, crystal structure. Introduction The Foo mine is old.',
                  'Keywords newite . new mineral species . zinc arsenate . crystal structure . Foo mine Introduction Newite is rare.'):
            with self.subTest(t=t):
                self.assertEqual(len(flags(X.check11_ima(E('Newite'), t))), 1)
        for t in ('Keywords: newite, oldite, tellurate, Foo mine, new mineral. Introduction The Foo mine is old.',
                  'Keywords: n¨ewite, oldite, tellurate, Foo mine, new mineral. Introduction The Foo mine is old.'):   # a glyph the text layer broke
            with self.subTest(t=t):
                self.assertEqual(X.check11_ima(E('Oldite'), t), [])

    def test_a_polytype_is_new_with_its_species(self):
        t = 'Abstract: A new mineral, newite, CaCu4Cl6(OH)4·4H2O, represented by two polytypes, was found at the Foo mine.'
        self.assertEqual(len(flags(X.check11_ima(E('Newite-2O'), t))), 1)

    def test_a_denied_approval_is_no_approval(self):
        t = ('At the time of that study the name of oldite had not yet been approved by the Commission on New Minerals, '
             'Nomenclature and Classification, and is therefore not mentioned in its text.')
        self.assertEqual(X.check11_ima(E('Oldite-2T'), t), [])
        self.assertEqual(X.check11_ima(E('Oldite'), t), [])

    def test_a_lettered_year_marks_a_reference(self):
        t = ('References Smith A.B. and Jones C.D. (2013a) Oldite, (Ca,Na)2Ta2O6F, a new newite-group mineral from the Foo '
             'pegmatite. Journal of Tests, 77, 2989–2996.')
        self.assertEqual(X.check11_ima(E('Oldite'), t), [])

    def test_no_hint_from_a_number_written_beside_another_mineral(self):
        t = ('Newite, Cu2ZnS4, is a new mineral from the Foo mine. Otherite, IMA 2019-799, was described '
             'from the same deposit in an earlier study of its ores.')
        m = flags(X.check11_ima(E('Newite'), t))
        self.assertEqual(len(m), 1, m)
        self.assertNotIn('2019-799', m[0])


class ImaNumberBesideTheName(unittest.TestCase):
    def test_a_number_that_closes_another_minerals_name(self):
        t = ('Together with firstite (IMA 2024-710), secondite forms crusts on quartz. The new mineral and its name '
             'were approved by the IMA CNMNC (IMA 2024-715, Smith et al. 2024).')
        self.assertEqual(X._ima_numbers_for('secondite', t), [])
        self.assertEqual(X._ima_numbers_for('firstite', t), ['2024-710'])
        self.assertEqual(X.check11_ima(E('Secondite', {'IMA Number': '2024-715'}), t), [])

    def test_number_then_name_lists_still_pair(self):
        t = 'Both were approved by the commission (IMA 2023-713, firstite; IMA 2023-719, secondite).'
        self.assertEqual(X._ima_numbers_for('secondite', t), ['2023-719'])
        t = 'Approved minerals: IMA 2023-713, firstite, IMA 2023-719, secondite.'
        self.assertEqual(X._ima_numbers_for('secondite', t), ['2023-719'])

    def test_a_suffixed_sibling_is_another_species(self):
        t = 'Otherite-NH4 (IMA 2017-799) is a new zeolite. Otherite (IMA 1998-712) is its parent.'
        self.assertEqual(X._ima_numbers_for('otherite', t), ['1998-712'])
        self.assertEqual(X._ima_numbers_for('otherite-nh4', t), ['2017-799'])

    def test_ordinary_words_are_not_minerals(self):
        t = ('The new mineral and its name were approved by the IMA CNMNC (IMA 2024-715) and the holotype was '
             'deposited at the type site, as cited in the literature.')
        self.assertEqual(X._ima_numbers_for('secondite', t), ['2024-715'])
        self.assertEqual(X._ima_numbers_for('secondite', t, approval=False), [])

    def test_a_known_relative_keeps_its_own_number(self):
        t = NEW + ' The new mineral and its name were approved by the IMA CNMNC (IMA 2020-701).'
        self.assertEqual(X.check11_ima(E('Oldite', {'IMA Number': '1987-712'}), t), [])
        m = flags(X.check11_ima(E('Newite', {'IMA Number': '2020-710'}), t))
        self.assertEqual(len(m), 1, m)
        self.assertIn('2020-701', m[0])


AN12 = 'Microprobe analysis, average of 12 (wt.%): K2O 5.10, CaO 10.20, SiO2 50.30, Total 99.60: K1.0 Ca1.7 Si7.8 O18'


class AnalysisCount(unittest.TestCase):
    def test_a_table_number_is_not_a_count(self):
        for t in ('Chemical data are given in Table 2.\nTable 2 Electron microprobe analyses (wt%) of testite\nK2O 5.10\n',
                  'TABLE 3\nELECTRON MICROPROBE ANALYSES OF TESTITE', 'See Fig. 4 EPMA analyses of the zoned grain.'):
            with self.subTest(t=t):
                self.assertEqual(flags(X.check12_analysis(E(comments={'Analysis': AN12}), t)), [])

    def test_a_density_average_is_not_the_analysis(self):
        t = ('The density measured by flotation, 3.21(2) g/cm3, is the average of 3 measurements. Chemical analyses '
             'were carried out with an electron microprobe.')
        self.assertEqual(flags(X.check12_analysis(E(comments={'Analysis': AN12}), t)), [])
        t = 'The density of testite, 3.21(2) g/cm3, is the average of 3 measurements.'
        self.assertEqual(flags(X.check12_analysis(E(comments={'Analysis': AN12}), t)), [])

    def test_a_real_count_still_flags(self):
        for t in ('The average of 10 analyses is given in Table 2.',
                  'The chemical composition (wt%) is the average of 10 points on three grains.',
                  'Table 2. Results of 10 electron microprobe analyses of testite.'):
            with self.subTest(t=t):
                m = flags(X.check12_analysis(E(comments={'Analysis': AN12}), t))
                self.assertEqual(m, ['Analysis count mismatch: docx=12, .pdf=10'])


class AnalysisList(unittest.TestCase):
    PAPER = 'H2O was calculated by stoichiometry from the crystal structure. The average of 12 analyses is given.'

    def test_a_list_that_opens_on_a_two_letter_element_is_read(self):
        an = ('Microprobe analysis, average of 12 (wt.%): Na2O 5.10, CaO 10.20, SiO2 50.30, H2O 12.00, Total 77.60: '
              'Na1.0 Ca1.1 Si5.1 O12 (H2O)4')
        fs = X.check12_analysis(E(comments={'Analysis': an}), self.PAPER)
        self.assertEqual(flags(fs), [])                      # not measured yet: a note, not a comment in the docx
        n = notes(fs)
        self.assertTrue(any('H2O is calculated' in x for x in n), n)
        self.assertTrue(any('total = 77.6%' in x for x in n), n)

    def test_a_marked_constituent_and_a_sound_total_are_silent(self):
        an = ('Microprobe analysis, average of 12 (wt.%): Na2O 5.10, CaO 10.20, SiO2 72.30, H2O (calc) 12.00, '
              'Total 99.60: Na1.0 Ca1.1 Si5.1 O12 (H2O)4')
        self.assertEqual(X.check12_analysis(E(comments={'Analysis': an}), self.PAPER), [])

    def test_the_formula_after_the_list_is_not_the_list(self):
        an = 'Microprobe analysis, average of 12 (wt.%): Na2O 5.10, SiO2 94.30: Na1.0 Si5.1 O12 ( H2 O )4 F'
        self.assertEqual(X.check12_analysis(E(comments={'Analysis': an}), 'F was calculated by difference. ' + self.PAPER), [])


class CalculatedPattern(unittest.TestCase):
    def test_a_measured_pattern_indexed_with_the_calculated_one(self):
        for t in ('Powder X-ray diffraction was carried out on a diffractometer using CuKα radiation. The pattern was '
                  'indexed with the help of the powder pattern calculated from the crystal structure.',
                  'A powder X-ray diffraction study of testite was performed using a diffractometer. The reflections '
                  'were indexed using the powder pattern calculated from the crystal structure.',
                  'Indices were assigned on the basis of the powder pattern calculated from the structure model.'):
            with self.subTest(t=t):
                self.assertEqual(X.check4_calculated(E(), t), [])

    def test_a_calculated_only_pattern_flags(self):
        for t in ('The X-ray powder diffraction pattern was calculated from the single-crystal structure data.',
                  'The powder pattern was calculated from the crystal structure and indexed on the basis of the '
                  'single-crystal cell.'):
            with self.subTest(t=t):
                self.assertEqual(len(flags(X.check4_calculated(E(), t))), 1)

    def test_a_denied_measurement_is_not_a_measurement(self):
        for t in ('No powder pattern was recorded for testite; the powder diffraction pattern was calculated from '
                  'the structure.',
                  'No powder X-ray diffraction data were collected because of the paucity of material. The powder '
                  'diffraction pattern was calculated from the crystal structure.'):
            with self.subTest(t=t):
                self.assertEqual(len(flags(X.check4_calculated(E(), t))), 1)

    def test_a_statement_past_the_first_calculated_sentences_is_a_note(self):
        t = ('The empirical formula was calculated on the basis of 12 O. The density was calculated from the empirical '
             'formula. The compatibility index was calculated from the indices. The X-ray powder diffraction pattern '
             'was calculated from the single-crystal structure data.')
        fs = X.check4_calculated(E(), t)
        self.assertEqual(flags(fs), [])
        self.assertEqual(len(notes(fs, 'calculated')), 1)


def mono(sg, free='γ', cs='M'):
    cell = {'a': '8.123(2)', 'b': '9.456(2)', 'c': '5.321(1)', 'α': '90', 'β': '90', 'γ': '90', 'Z': '4'}
    cell[free] = '101.52(3)'
    return E(cs=cs, sg=sg, cell=cell)


class MonoclinicSetting(unittest.TestCase):
    def test_the_full_symbol_names_the_unique_axis(self):
        for sg, free in (('P1121/a', 'γ'), ('P 1 1 21/a', 'γ'), ('P21/b11', 'α'), ('P121/c1', 'β'), ('C1c1', 'β'),
                         ('P1211', 'β'), ('A12/m1', 'β')):
            with self.subTest(sg=sg):
                self.assertEqual(X.check8_precision_symmetry(mono(sg, free), None), [])
        self.assertEqual(X._mono_unique('P1121/a', {}), ('c', True))
        self.assertEqual(X._mono_unique('P21/b11', {}), ('a', True))
        self.assertEqual(X._mono_unique('P1211', {}), ('b', True))

    def test_a_short_symbol_that_rules_b_out(self):
        self.assertEqual(X.check8_precision_symmetry(mono('B2/b'), None), [])

    def test_a_short_symbol_that_leaves_it_open_is_a_note(self):
        fs = X.check8_precision_symmetry(mono('P21/n'), None)
        self.assertEqual(flags(fs), [])
        self.assertEqual(len(notes(fs, 'symmetry')), 1)

    def test_a_cell_the_symbol_contradicts_still_flags(self):
        for sg in ('P21/c', 'C2/c', 'P121/c1'):               # no c glide, no C lattice on a c-unique cell
            with self.subTest(sg=sg):
                m = flags(X.check8_precision_symmetry(mono(sg), None), 'symmetry')
                self.assertEqual(len(m), 2, m)
        m = flags(X.check8_precision_symmetry(E(sg='P121/c1', cell={'a': '8.123(2)', 'α': '90(1)', 'β': '101.5(1)', 'γ': '90'}), None))
        self.assertEqual(len(m), 1, m)


class OpticSign(unittest.TestCase):
    def test_indices_that_round_either_way_give_no_verdict(self):
        for od in ('A=1.74, B=1.75, Q=1.77, Sign=-, 2V=80', 'A=1.60, B=1.62, Q=1.63, Sign=+, 2V=70'):
            with self.subTest(od=od):
                self.assertEqual(X.check24_optical_2v(E(comments={'Optical Data': od})), [])

    def test_2v_about_the_other_bisectrix(self):
        for od in ('A=1.600, B=1.620, Q=1.630, Sign=-, 2Vz=110', 'A=1.600, B=1.620, Q=1.630, Sign=-, 2Vx=70',
                   'A=1.600, B=1.620, Q=1.630, Sign=-, 2V=70'):
            with self.subTest(od=od):
                self.assertEqual(X.check24_optical_2v(E(comments={'Optical Data': od})), [])

    def test_a_contradiction_the_precision_supports_still_flags(self):
        m = flags(X.check24_optical_2v(E(comments={'Optical Data': 'A=1.600, B=1.620, Q=1.630, Sign=+, 2V=70'})))
        self.assertEqual(len(m), 1, m)
        self.assertIn('optically negative', m[0])
        m = flags(X.check24_optical_2v(E(comments={'Optical Data': 'A=1.600, B=1.620, Q=1.630, Sign=-, 2V=25'})))
        self.assertEqual(len(m), 1, m)
        self.assertIn('2V=25', m[0])

    def test_an_unreadable_glyph_is_an_unknown_sign(self):
        e = E(comments={'Optical Data': 'A=1.600, B=1.620, Q=1.630, Sign=-, 2V=70'})
        for t in ('Testite is optically biaxial (\x02), with α = 1.600. Optical class biaxial (\x02) biaxial (+).',
                  'Testite is optically biaxial (\x02). It is the analogue of otherite, which is biaxial (+).',
                  'Testite is optically biaxial (), with α = 1.600. Otherite is biaxial (+).'):
            with self.subTest(t=t):
                self.assertEqual(X.check10_optical(e, t), [])

    def test_a_clean_sign_still_flags(self):
        e = E(comments={'Optical Data': 'A=1.600, B=1.620, Q=1.630, Sign=-, 2V=70'})
        self.assertEqual(len(flags(X.check10_optical(e, 'Testite is optically biaxial (+), with α = 1.600.'))), 1)
        self.assertEqual(X.check10_optical(e, 'Testite is optically biaxial (–), with α = 1.600.'), [])


if __name__ == '__main__':
    unittest.main()
