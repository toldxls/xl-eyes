"""cell_lambda_check and the cell / radiation verdict of annotate_review.analyze, on invented text: the radiation
token as papers write it, analytical lines of the microprobe paragraph that are not a diffraction source, a related
species' cell quoted beside the powder pattern, the Z that belongs to the matched cell, and a cell entered with its
axes exchanged."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from pxrd_review import annotate_review as A
from pxrd_review import cell_lambda_check as C
from pxrd_review import extra_checks as X
from tests.test_annotate_writer import CELL, _read_paper, make_entry, make_paper


def anodes(text):
    return [r[0] for r in C.find_radiation(C._norm_pdf(text))]


class RadiationToken(unittest.TestCase):
    def test_hyphen_dash_and_spelled_forms_are_read(self):
        for text, want in (('data were collected using Cu-Kα radiation', ['cu']),
                           ('data were collected using Cu–Kα radiation', ['cu']),
                           ('Mo-Kα radiation (λ = 0.71073 Å)', ['mo']),
                           ('using Cu-Ka1 radiation', ['cu']),
                           ('using Cu K-alpha radiation', ['cu']),
                           ('using Cu-K radiation', ['cu']),
                           ('using copper Kα radiation', ['cu']),
                           ('using Ni-filtered Cu radiation', ['cu']),
                           ('CuKα radiation', ['cu']), ('Cu Kα1 radiation', ['cu']), ('MoK radiation', ['mo'])):
            with self.subTest(text=text):
                self.assertEqual(anodes(text), want)

    def test_the_wavelength_follows_the_hyphenated_token(self):
        self.assertEqual(C.find_radiation('Mo-Kα radiation (λ = 0.71073 Å)')[0][1], '0.71073')

    def test_two_elements_joined_by_a_dash_are_not_a_radiation(self):
        # a bond or a join: its distance would otherwise be taken for the wavelength
        for text in ('The Cu-K distances of 2.953 Å are long.', 'Cu–K2 = 3.412(2) Å', 'the Fe-K feldspar join',
                     'Mo-K and Cu-K contacts', 'a Co-Kutnohorite solid solution'):
            with self.subTest(text=text):
                self.assertEqual(anodes(text), [])

    def test_a_token_reports_whether_the_text_names_it_a_source(self):
        named = {r[0]: r[4] for r in C.find_radiation('with MoKα radiation; iron was read on Fe Kα with care')}
        self.assertEqual(named, {'mo': True, 'fe': False})


class MicroprobeLines(unittest.TestCase):
    def test_analytical_line_lists_are_not_radiations(self):
        for text in ('The standards and lines used were albite for Na Ka, hematite for Fe Ka and apatite for P Ka.',
                     'The standards were albite (NaKa), hematite (FeKa) and apatite (PKa).',
                     'The standards were chalcopyrite (CuKa, FeKa, SKa) and albite (NaKa).',
                     'Analytical lines and standards: Na Ka (albite), Fe Ka (hematite), P Ka (apatite).',
                     'Lines measured: Fe Kα, Pb Mα and Ba Lα.',
                     'Analyses were made on chalcopyrite (CuKα, FeKα) at 20 nA.',
                     'The electron microprobe was calibrated on hematite for Fe Kα.',
                     'Standards: NaKα (albite, TAP); TiKα (TiO2, LLIF); FeKα (Fe2O3, LLIF).'):
            with self.subTest(text=text):
                self.assertEqual(anodes(text), [])

    def test_sources_are_still_read(self):
        for text, want in (('rotating anode (CoKα, 40 kV, 15 mA), imaging plate', ['co']),
                           ('an RKD-57.3 camera (USMU, FeKα + β radiation, acceleration of 30 kV)', ['fe']),
                           ('Rapid II diffractometer (curved image plate, r = 127.4 mm, CoKα, rotating anode with '
                            'microfocus optics, 40 kV, 15 mA)', ['co']),
                           ('PXRD data were collected with CuKα radiation, with silicon as an internal standard.', ['cu']),
                           ('The standards were albite (NaKα) and hematite. Powder data: CoKα radiation.', ['co']),
                           ('The mineral was studied by electron microprobe and by powder X-ray diffraction with CuKα.', ['cu']),
                           ('Powder data were collected with CuKα, with quartz and silicon as internal standards.', ['cu']),
                           ('CuKα radiation for the powder pattern and MoKα radiation for the single crystal', ['cu', 'mo'])):
            with self.subTest(text=text):
                self.assertEqual(anodes(text), want)


FILLER = ' '.join(['The crystals are colourless and transparent with a vitreous lustre and a white streak.'] * 12)
SINGLE = ('Single-crystal X-ray diffraction data were collected with MoKa radiation; the structure was refined to R1 = 0.03. '
          'The single-crystal unit cell is a = 9.123(2), b = 7.456(1), c = 12.345(3) A, beta = 101.23(1), V = 823.4(3) A3, '
          'Z = 4. ' + FILLER + ' Powder X-ray diffraction data were collected with CuKa radiation (Table 2). ')


class PowderConflict(unittest.TestCase):
    def source(self, tail, name='Testite'):
        cands = C.find_cells(SINGLE + tail)
        cd = C.best_match(list(CELL[:3]), cands, name)[0]
        self.assertEqual(cd.context, 'single')
        return C.cell_source_finding(list(CELL), cd, cands, name)

    def test_this_phases_own_powder_cell_flags(self):
        sev, msg, _ev = self.source('The unit-cell parameters refined from the powder data are a = 9.131(3), b = 7.461(2), '
                                    'c = 12.352(4) A, beta = 101.20(2).')
        self.assertEqual(sev, 'flag')
        self.assertIn('9.131(3)', msg)

    def test_a_related_species_cell_is_not_this_phases_powder_cell(self):
        for tail in ('The powder pattern closely resembles that of the isostructural mineral otherite, for which '
                     'a = 9.301(2), b = 7.512(2), c = 12.118(4) A and beta = 100.9(1) were reported by an earlier study.',
                     FILLER + ' Relation to other species. Testite is isostructural with otherite (a = 9.301(2), '
                     'b = 7.512(2), c = 12.118(4) A, beta = 100.9(1)).',
                     'The pattern is close to that calculated for otherite: a = 9.301(2), b = 7.512(2), c = 12.118(4) A.',
                     'For comparison, a = 9.301(2), b = 7.512(2), c = 12.118(4) A were reported by an earlier study.',
                     'The powder data of otherite gave a = 9.131(3), b = 7.461(2), c = 12.352(4) A.'):
            with self.subTest(tail=tail[:60]):
                self.assertEqual(self.source(tail)[0], 'note')

    def test_the_entrys_own_name_before_the_cell_still_flags(self):
        self.assertEqual(self.source('The powder data of testite gave a = 9.131(3), b = 7.461(2), c = 12.352(4) A.')[0], 'flag')

    def test_a_comparison_row_tagged_with_another_mineral_is_skipped(self):
        other = C.CellCand('9.301(2)', '7.512(2)', '12.118(4)', '90', '100.9(1)', '90', None, None, 'powder', 0,
                           'Otherite P21/c 9.301(2) 7.512(2) 12.118(4)', phase='Otherite')
        own = other._replace(phase='Testite')
        blank = other._replace(phase=None)
        self.assertIsNone(C.find_powder_conflict(list(CELL), None, [other], 'Testite'))
        self.assertIs(C.find_powder_conflict(list(CELL), None, [own], 'Testite'), own)
        self.assertIs(C.find_powder_conflict(list(CELL), None, [blank], 'Testite'), blank)
        self.assertIs(C.find_powder_conflict(list(CELL), None, [other]), other)        # no name given: as before


class Verdict(unittest.TestCase):
    """annotate_review.analyze on a synthetic entry and a text 'paper' (the checks stubbed out)."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='pxrd_cell_')
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(C.set_pdf_reader, C._pdf_reader)                 # whatever reader was installed (the GUI installs its own) goes back
        C.set_pdf_reader(_read_paper)
        p = mock.patch.object(X, 'run_all', lambda *a, **k: [])
        p.start(); self.addCleanup(p.stop)

    def analyze(self, paper, name='Testite', **kw):
        dp = make_entry(os.path.join(self.root, 'I999001(%s).docx' % name), name=name, **kw)
        return A.analyze(dp, make_paper(os.path.join(self.root, 'I999001.pdf'), paper))

    HEAD = 'Powder X-ray diffraction data were collected with CuKa radiation. '
    OWN = 'a = 9.123(2), b = 7.456(1), c = 12.345(3) A, beta = 101.23(1), V = 823.4(3) A3 and Z = %s.'

    def test_z_of_the_phase_before_is_not_this_cells(self):
        for lead in ('Testite-A is orthorhombic, Pnma, with a = 18.301(4), b = 7.502(2), c = 12.411(3) A, V = 1704.0(6) A3 '
                     'and Z = 4. Testite-B is monoclinic, P21/c, with ',
                     'The related mineral otherite has Z = 4. Testite-B is monoclinic, P21/c, with '):
            with self.subTest(lead=lead[:30]):
                res = self.analyze(self.HEAD + lead + self.OWN % 2, name='Testite-B', cell=CELL[:7] + ('2',))
                self.assertEqual(res['cell'][0], 'match')
                self.assertNotIn('Z', res['params'])

    def test_a_different_z_in_the_cells_own_sentence_flags(self):
        res = self.analyze(self.HEAD + 'The cell is ' + self.OWN % 3, cell=CELL[:7] + ('2',))
        self.assertEqual(res['params']['Z'], [('value', 'docx Z=2 but the .pdf states Z=3 — verify')])

    def test_z_is_compared_as_a_number(self):
        for typed in ('4', '4.00', ' 4 '):
            with self.subTest(typed=typed):
                self.assertNotIn('Z', self.analyze(self.HEAD + 'The cell is ' + self.OWN % 4, cell=CELL[:7] + (typed,))['params'])

    def test_exchanged_axes_are_one_finding_that_says_so(self):
        res = self.analyze(self.HEAD + 'The cell is ' + self.OWN % 4,
                           cell=('12.345(3)', '7.456(1)', '9.123(2)', '90', '101.23(1)', '90', 'P121/a1', '4'))
        self.assertEqual(res['cell'][0], 'match')
        self.assertEqual(list(res['params']), ['a'])
        (kind, note), = res['params']['a']
        self.assertEqual(kind, 'order')
        self.assertIn('a=9.123(2) b=7.456(1) c=12.345(3)', note)
        self.assertEqual(res['param_labels']['a'], 'a, b, c')
        rec = A.annotate(res['docx'] and os.path.join(self.root, 'I999001(Testite).docx'), res,
                         os.path.join(self.root, 'out', 'o.docx'))
        self.assertEqual(len(rec['comments']), 1)
        self.assertIn('AXES EXCHANGED', rec['comments'][0])
        self.assertNotIn('VALUE MISMATCH', rec['comments'][0])

    def test_exchanged_axes_still_compare_the_digits_of_each_matched_pair(self):
        res = self.analyze(self.HEAD + 'The cell is ' + self.OWN % 4,
                           cell=('12.345(3)', '7.46', '9.123(2)', '90', '101.23(1)', '90', 'P121/a1', '4'))
        self.assertEqual(res['params']['a'][0][0], 'order')
        self.assertEqual([k for k, _ in res['params']['b']], ['precision'])
        self.assertNotIn('c', res['params'])

    def test_a_cell_in_the_papers_order_is_compared_as_before(self):
        res = self.analyze(self.HEAD + 'The cell is ' + self.OWN % 4, cell=('9.12',) + CELL[1:])
        self.assertEqual([k for k, _ in res['params']['a']], ['precision'])
        self.assertEqual(res['param_labels']['a'], 'a')

    def test_a_hyphenated_radiation_confirms_the_anode(self):
        res = self.analyze('Powder X-ray diffraction data were collected using Cu-Ka radiation. The cell is ' + self.OWN % 4)
        self.assertEqual(res['lam'][0], 'ok')

    def test_no_radiation_read_is_a_verify_not_a_flag(self):
        res = self.analyze('Powder X-ray diffraction data were collected on a diffractometer. The cell is ' + self.OWN % 4)
        self.assertEqual(res['lam'][0], 'verify')
        self.assertIn('no radiation was read', res['lam'][1])

    def test_another_anode_named_as_the_powder_radiation_still_flags(self):
        res = self.analyze('Powder X-ray diffraction data were collected with CoKa radiation. The cell is ' + self.OWN % 4)
        self.assertEqual(res['lam'][0], 'flag')

    def test_an_emission_line_after_the_powder_section_does_not_contradict_the_anode(self):
        powder = ('X-ray powder diffraction data were obtained with a Gandolfi-like motion on the single-crystal '
                  'diffractometer described below. The unit-cell parameters refined from the powder data are ' + self.OWN % 4)
        single = ' Single-crystal X-ray diffraction data were collected using MoKa radiation from a microfocus source.'
        for chem in ('The standards and lines used were albite for Na Ka, hematite for Fe Ka and apatite for P Ka. ',
                     'Analytical lines and standards: Na Ka (albite), Fe Ka (hematite), P Ka (apatite). ',
                     'Iron was read on Fe Ka against hematite. '):
            with self.subTest(chem=chem[:30]):
                res = self.analyze(powder + ' ' + FILLER + ' Chemical composition. ' + chem + FILLER + single,
                                   anode='MoKa', lam='0.71073')
                self.assertNotEqual(res['lam'][0], 'flag', res['lam'])


if __name__ == '__main__':
    unittest.main()
