"""Unit tests for pxrd_review.lints and pxrd_review.proposal — synthetic text and a synthetic manuscript.

    python3 -m unittest tests.test_proposal -v
"""
import os, shutil, tempfile, unittest

from pxrd_review import lints as LI, proposal as PR
from tests.test_bv_check import RUTILE, _write


class Lints(unittest.TestCase):
    def test_spectroscopy(self):
        t = ('Raman spectroscopy was conducted on a Horiba XploRA PLUS with a 100× objective. The spectrum was obtained using a 248 nm laser. '
             'The broad band from 3600 to 2800 cm-1, with shoulders at 3483, 2922 and 2848 cm-1, is the O–H stretching of hydrogen-bonded water. '
             'A weak band at 2349 cm-1 is also assigned to water.')
        f = [m for m, _a in LI.spectro(t)]
        self.assertTrue(any('2848 and 2922' in m and 'C–H' in m for m in f), f)
        self.assertTrue(any('248 nm laser on a Horiba XploRA' in m and '532/638/785' in m for m in f), f)
        self.assertTrue(any('2349' in m and 'CO2' in m for m in f), f)
        self.assertEqual(LI.spectro('A LabRAM HR with a 532 nm laser. Bands at 3400 and 1630 cm-1 are the water modes; the 2920 cm-1 band is C–H of the epoxy.'), [])

    def test_notation(self):
        paras = ['Cleavage is expected on [110] and [010] based on the structure.', 'Twinning by rotation about [110] is common.',
                 'Table 2. Powder data for the mineral.', 'Table 2. Powder data for Mg-arsenate.', 'Figure 1. Crystals.']
        codes = {0: {'caption': 5, 'codes': {'2': ([[-1, 0, 0], [0, 1, 0], [0, 0, -1]], [1, 0, 1], '-x+1, y, -z+1')}},
                 1: {'caption': 6, 'codes': {'2': ([[-1, 0, 0], [0, 1, 0], [0, 0, -1]], [0, 0, 0], '-x, y, -z')}}}
        codes[2] = {'caption': 7, 'codes': codes[1]['codes']}                       # inherited: not a second definition
        f = [m for m, _a in LI.notation(paras + ['Prisms are elongated along (100) and striated parallel to (001).'], codes)]
        self.assertEqual(sum('zone symbol [110]' in m for m in f), 1, f)             # the cleavage, not the twin axis
        self.assertEqual(sum('given as the plane' in m for m in f), 2, f)              # a direction written as (hkl)
        self.assertTrue(any('Table 2 has 2 captions' in m for m in f), f)
        self.assertEqual(sum('symmetry code (2)' in m for m in f), 1, f)


    def test_crossrefs(self):
        paras = ['Table 1. Analytical data.', 'Table 2. Powder data.', 'Figure 1. Crystals.', 'Figure 2. The structure.', 'Figure 3. Raman spectrum.',
                 'The composition (Table 1) and the powder data (Tables 2 and 3) are given; the structure is shown in Figs. 2–3, and Fig. 5a shows twinning.',
                 'Compare Table 4 in Smith (2020).', 'Table 2 (continued).', 'References', 'Jones, A. (2019) Table 9 of wonders. Journal, 1, 1–2.']
        f = LI.crossrefs(paras)
        flags = [m for m, _a, s in f if s == 'flag']; notes = [m for m, _a, s in f if s == 'note']
        self.assertEqual(len(flags), 2, flags)
        self.assertTrue(any(m.startswith('cross-reference: Table 3 is cited') and 'table captions are 1–2' in m for m in flags), flags)
        self.assertTrue(any(m.startswith('cross-reference: Figure 5 is cited') and 'figure captions are 1–3' in m for m in flags), flags)
        self.assertEqual(notes, ["cross-reference: Figure 1 (‘Figure 1. Crystals.’) is never cited in the text"])
        # no captions of a kind: nothing is judged; a supplementary set travelling separately is left alone
        self.assertEqual(LI.crossrefs(['See Table 3 and Fig. 2.']), [])
        self.assertEqual([s for _m, _a, s in LI.crossrefs(['Table 1. Data.', 'Table 1 and Table S2 hold the data.'])], [])
        # a docx lint carries the flag separately from the notes
        self.assertEqual(LI._numbers('3a, b'), ['3']); self.assertEqual(LI._numbers('2–4'), ['2', '3', '4']); self.assertEqual(LI._numbers('S1 and S3'), ['S1', 'S3'])

    def test_evidence(self):
        t = 'The empirical formula is Ca2Fe3+2(SO4)3(OH)2·2H2O. Fe is trivalent by bond-valence sums. Analyses were made by EPMA.'
        f = [m for m, _a in LI.evidence(t)]
        self.assertEqual(len(f), 2, f)
        self.assertTrue(any('assigns a valence to Fe (Fe3+)' in m and 'rests on bond-valence' in m for m in f), f)
        self.assertTrue(any('carries H2O or OH' in m for m in f), f)
        self.assertEqual(LI.evidence(t + ' Mössbauer spectroscopy confirms Fe3+. The Raman band at 3450 cm-1 is the O–H stretch.'), [])
        self.assertEqual(LI.evidence('The formula is CaSO4. No water.'), [])
        # the mineral's own formulas only: a data form's 'H2O: not analysed', a related mineral's water and a valence of an
        # element the mineral does not hold are not this formula's
        dry = ('Testite. Ideal formula: CaTi2O5 Crystal system: Tetragonal. H2O ANALYTICAL METHOD: not analysed. The empirical formula is '
               'Ca0.95Fe0.01Ti2.02O5. Testite is related to otherite, a mineral with simplified formula NaCa2(Si4O10)(OH)·4H2O. '
               'Hausmannite, Mn2+Mn3+2O4, occurs with it.')
        f = [m for m, _a in LI.evidence(dry)]
        self.assertFalse(any('carries H2O or OH' in m for m in f), f)
        self.assertFalse(any('Mn' in m for m in f), f)
        # an element of the mineral whose formula is written without its charge takes the state the text gives it
        f = [m for m, _a in LI.evidence(dry + ' Charge balance requires all iron as Fe2+.')]
        self.assertTrue(any('the text gives Fe (Fe2+) a valence the formula does not write' in m for m in f), f)      # said of the text: the formula writes no charge
        f = [m for m, _a in LI.evidence(dry + ' Charge balance requires Fe2+ with minor Fe3+.')]
        self.assertTrue(any('Fe (Fe2+ or Fe3+)' in m for m in f), f)
        # a charge in a sentence about another mineral, or a sum of sites that only looks like one, is not this mineral's
        f = [m for m, _a in LI.evidence(dry + ' It occurs with hematite, Fe3+2O3. The M1 site holds Fe2 + Ti in equal parts.')]
        self.assertFalse(any('valence' in m for m in f), f)
        # a hydrous mineral is still read as one: no formula heading at all (the whole text, as before), a sentence that
        # runs on after 'p.f.u.', a hydroxyl written '(OH,F)', and 'Like otherite, the new mineral has the ideal formula …'
        for wet in ('The formula of testite is CaFe2(SO4)2(OH)2·4H2O. It is monoclinic.',
                    'Testite. The empirical formula calculated on the basis of 12 O atoms p.f.u. is Ca0.98Fe2.01(SO4)2(OH)2·4H2O. It is monoclinic.',
                    'Testite. The ideal formula is Ca2Al3(SiO4)3(OH,F). It is monoclinic.',
                    'Like otherite, the new mineral testite has the ideal formula KAl3(SO4)2(OH)6. It is trigonal.'):
            self.assertTrue(any('carries H2O or OH' in m for m, _a in LI.evidence(wet)), wet)
        # … and an anhydrous one is not made hydrous by a relative's ideal formula
        f = [m for m, _a in LI.evidence('Testite. The empirical formula is Ca0.95Ti2.02O5. Testite is related to otherite, whose ideal formula is NaCa2(Si4O10)(OH)·4H2O.')]
        self.assertFalse(any('carries H2O or OH' in m for m in f), f)
        self.assertFalse(any('Mn' in f for f in LI._own_formulas(dry)))     # a stretch ends with its sentence


class Proposal(unittest.TestCase):
    def test_review_writes_report_and_copy(self):
        tmp = tempfile.mkdtemp(prefix='prop_')
        try:
            _write(tmp, 'testite.cif', RUTILE)
            from docx import Document
            doc = Document()
            doc.add_paragraph('Testite, ideal formula TiO2, is a new mineral (Smith et al., 2020). Cleavage on [110].')
            doc.add_paragraph('Density (calc.) = 4.250 g·cm–3 for the ideal formula.')
            doc.add_paragraph('The Ti2 site is octahedral.')
            doc.add_paragraph('References')
            doc.add_paragraph('Jones, A. (2019) Another paper. Journal, 1, 1–2.')
            path = os.path.join(tmp, 'testite manuscript.docx'); doc.save(path)
            docx, cif, cc = PR.find_files(tmp)
            self.assertEqual((os.path.basename(docx), os.path.basename(cif), cc), ('testite manuscript.docx', 'testite.cif', None))
            res = PR.review(tmp, quiet=True)
            text = open(res['report'], encoding='utf-8').read()
            self.assertIn('== references', text); self.assertIn('== .cif audit', text); self.assertIn('== lints', text)
            self.assertIn('site Ti2 is named in the text', text)
            self.assertIn('cleavage given as the zone symbol [110]', text)
            self.assertTrue(os.path.exists(res['copy']))
            self.assertGreaterEqual(res['comments'], 1)
            self.assertEqual(res['unplaced'], [])
            # the copy carries the comments; the source is untouched
            from docx import Document as D
            d2 = D(res['copy']); self.assertTrue(any('comments.xml' in str(p.partname) for p in d2.part.package.parts))
            self.assertEqual(len(Document(path).paragraphs), 5)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_anchors_are_what_the_manuscript_shows(self):
        # a number or a label is a whole token of the text
        self.assertEqual(PR._find_anchor('0.98', 'the related phase has a = 10.985(2) Å'), -1)
        self.assertEqual(PR._find_anchor('0.98', 'an O–H distance of 0.98 Å'), 19)
        self.assertEqual(PR._find_anchor('S2', 'H2S2O7 was used'), -1); self.assertEqual(PR._find_anchor('S2', 'the S2 site'), 4)
        self.assertEqual(PR._find_anchor('the S2 site', 'and the S2 site is'), 4)
        # a flag about the .cif alone offers no number of its own as a place in the manuscript
        riding = {'kind': 'riding', 'text': 'H1 rides on O2 in the .res (Uiso = 1.5 × its Ueq 0.0150), but it is bonded to O3 (0.98 Å; Ueq 0.0150): the H is listed after the wrong atom'}
        self.assertEqual(PR._cif_anchors(riding), [])
        num = {'kind': 'number', 'text': "R1 (I > nσ): the text, for the .cif's own 450 reflections gives 0.0420, the .cif 0.0396 (_refine_ls_r_factor_gt) — 'The final refinement gave R1 = 0.0420 for 450 reflections.'"}
        self.assertEqual(PR._cif_anchors(num), ['The final refinement gave R1 = 0.0420 for 450 reflections.', '0.0420'])
        dens = {'kind': 'density', 'text': "density: 2.950 stated, but CaSO4 (M = 136.14) with Z = 4 and V = 299.92 Å³ gives 3.015 g/cm³ — 'Dcalc = 2.95 g/cm3.'"}
        self.assertEqual(PR._cif_anchors(dens), ['Dcalc = 2.95 g/cm3.', '2.950', '2.95'])

    def test_a_flag_about_the_cif_alone_stays_in_the_report(self):
        from tests.test_cif_audit import CIF
        tmp = tempfile.mkdtemp(prefix='prop_cif_')
        try:
            _write(tmp, 'testite.cif', CIF)                                                     # its H1 rides on the wrong atom: '(0.96 Å; Ueq 0.0300)'
            from docx import Document
            doc = Document()
            doc.add_paragraph('Testite is a new mineral; the related otherite has a = 10.963(2) Å and a mean Ueq of 0.03001 Å2.')
            path = os.path.join(tmp, 'testite manuscript.docx'); doc.save(path)
            res = PR.review(tmp, quiet=True)
            riding = [m for m, _a in res['flags'] if 'rides on' in m]
            self.assertEqual(len(riding), 1, res['flags'])
            self.assertIn(riding[0], res['unplaced'])
            self.assertIn('flags with no place in the text', open(res['report'], encoding='utf-8').read())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_pdf_manuscript_gets_a_report_and_no_copy(self):
        import pymupdf
        tmp = tempfile.mkdtemp(prefix='prop_pdf_')
        try:
            _write(tmp, 'testite.cif', RUTILE)
            doc = pymupdf.open(); page = doc.new_page(width=595, height=842)
            y = 72
            for line in ('Testite, ideal formula TiO2, is a new mineral (Smith et al., 2020).', 'Density (calc.) = 4.250 g/cm3 for the ideal formula.',
                         'The Ti2 site is octahedral. See Table 3.', 'Table 1. Data.', 'References', 'Jones, A. (2019) Another paper. Journal, 1, 1-2.'):
                page.insert_text((72, y), line, fontsize=10); y += 16
            path = os.path.join(tmp, 'testite proposal.pdf'); doc.save(path); doc.close()
            docx, cif, cc = PR.find_files(tmp)
            self.assertEqual((os.path.basename(docx), os.path.basename(cif)), ('testite proposal.pdf', 'testite.cif'))
            res = PR.review(tmp, quiet=True)
            self.assertIsNone(res['copy'])
            text = open(res['report'], encoding='utf-8').read()
            self.assertIn('report only — a .pdf manuscript takes no comments', text)
            self.assertIn('== .cif audit', text); self.assertIn('== lints', text)
            self.assertIn('Table 3 is cited', text)                                          # the lints run on a .pdf; the docx-only label check does not
        finally:
            shutil.rmtree(tmp, ignore_errors=True)



class CoefficientLine(unittest.TestCase):
    """A coefficient the paper's own analysis does not give is a flag of the report, placed on the formula's coefficient."""
    LINE = "Al: paper 2.590, from the paper's own wt% 2.829 (+0.239)"

    def test_it_is_a_flag_and_its_doubt_is_not(self):
        from pxrd_review import proposal as PR
        self.assertTrue(PR.is_flag(self.LINE))
        self.assertFalse(PR.is_flag(self.LINE + ' [unverified]'))
        self.assertFalse(PR.is_flag("V: paper 1.000, from the paper's own wt% — (not in the wt% list) [unverified]"))

    def test_its_anchor_is_the_papers_side_only(self):
        from pxrd_review import proposal as PR
        self.assertEqual(PR._coefficient_anchors(self.LINE), ['Al2.590', 'Al2.59', '2.590', '2.59'])
        self.assertEqual(PR._coefficient_anchors("Fe3+: paper 0.48, from the paper's own wt% 0.41 (-0.07)"), ['Fe0.48', '0.48'])
        self.assertEqual(PR._coefficient_anchors('table 1: Σ for Ca1 2.13 vs 2.45'), [])

    def test_a_coefficient_is_found_inside_its_formula(self):
        from pxrd_review import proposal as PR
        f = 'The empirical formula is Ca1.98Al2.59Fe0.06Si3.01O12.5.'
        self.assertEqual(PR._find_anchor('Al2.59', f), f.index('Al2.59'))
        self.assertEqual(PR._find_anchor('Al2.5', f), -1)                               # no shorter number is the same coefficient
        self.assertEqual(PR._find_anchor('S2', 'pyrosulfate H2S2O7'), -1)               # a site label is still a whole token


if __name__ == '__main__':
    unittest.main()
