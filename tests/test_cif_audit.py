"""Unit tests for pxrd_review.cif_audit and pxrd_review.checkcif — synthetic .cif, .res, .docx and report text.

    python3 -m unittest tests.test_cif_audit -v
"""
import os, re, shutil, tempfile, unittest

from pxrd_review import cif_audit as CA, checkcif as CC, bv_check as B

# a P1 box: Mg1 at the origin, O1 2.0 Å along a, a water OW1 4.0 Å along b with H1 0.96 Å from it
CIF = """data_test
_chemical_name_mineral testite
_chemical_formula_sum 'Mg O2 H2'
_cell_length_a 8
_cell_length_b 8
_cell_length_c 8
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_cell_volume 512
_cell_formula_units_z 1
_space_group_name_H-M_alt 'P 1'
_exptl_crystal_density_diffrn 1.9
_exptl_absorpt_coefficient_mu 1.234
_exptl_crystal_F_000 40
_diffrn_reflns_number 1000
_diffrn_reflns_av_R_equivalents 0.0310
_diffrn_reflns_theta_max 27.50
_reflns_number_total 500
_reflns_number_gt 450
_refine_ls_number_reflns 500
_refine_ls_number_parameters 30
_refine_ls_number_restraints 2
_refine_ls_R_factor_all 0.0456
_refine_ls_R_factor_gt 0.0396
_refine_ls_wR_factor_ref 0.0666
_refine_ls_wR_factor_gt 0.0647
_refine_ls_goodness_of_fit_ref 1.130
loop_
_space_group_symop_operation_xyz
'x, y, z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_U_iso_or_equiv
Mg1 Mg 0 0 0 0.010
O1 O 0.25 0 0 0.015
OW1 O 0 0.5 0 0.030
H1 H 0 0.62 0 0.036
_shelx_res_file
;
TITL test
CELL 0.71073 8 8 8 90 90 90
ZERR 1 0 0 0 0 0 0
SFAC Mg O H
UNIT 1 2 2
MG1   1   0.000000  0.000000  0.000000  11.00000  0.01000
O1    2   0.250000  0.000000  0.000000  11.00000  0.01500
H1    3   0.000000  0.620000  0.000000  11.00000 -1.20000
OW1   2   0.000000  0.500000  0.000000  11.00000  0.03000
HKLF 4
END
;
"""


def _docx(path, items):
    """items: [('p', text)] or [('table', [cells])]"""
    from docx import Document
    doc = Document()
    for kind, x in items:
        if kind == 'p':
            doc.add_paragraph(x)
        else:
            t = doc.add_table(rows=0, cols=len(x))
            for i, c in enumerate(t.add_row().cells):
                c.text = x[i]
    doc.save(path)
    return path


class Audit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cifaudit_')
        self.cif = os.path.join(self.tmp, 't.cif')
        with open(self.cif, 'w', encoding='utf-8') as f:
            f.write(CIF)
        self.st = B.Structure(self.cif)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_riding_h_listed_after_the_wrong_atom(self):
        recs = CA.check_riding(self.st)
        self.assertEqual(len(recs), 1, recs)
        self.assertIn('H1 rides on O1', recs[0]['text']); self.assertIn('bonded to OW1 (0.96 Å', recs[0]['text'])
        self.assertIn('Ueq 0.0150', recs[0]['text']); self.assertIn('Ueq 0.0300', recs[0]['text'])
        self.assertEqual([a[0] for a in CA.res_atoms(self.st)], ['MG1', 'O1', 'H1', 'OW1'])

    def test_numbers_table_prose_anchor_history(self):
        d = _docx(os.path.join(self.tmp, 'm.docx'), [
            ('table', ['Final R indices [I > 2σI]', 'R1 = 0.0450, wR2 = 0.0647']),          # the table differs: flag
            ('table', ['R indices (all data)', 'R1 = 0.0456, wR2 = 0.0666']),              # agrees
            ('table', ['Reflections collected/unique', '1000/500; Rint = 0.0310']),
            ('table', ['Parameters/restraints', '30/2']),
            ('p', 'Crystal structure: R1 = 0.0420 for 450 unique reflections with I > 2σI.'),   # the .cif's own count: flag
            ('p', 'At this stage the refinement converged to R1 = 0.0410.'),                   # near, unanchored: note
            ('p', 'The related mineral otherite refined to R1 = 0.085.'),                       # far: ignored
            ('p', 'Unit-cell parameters refined from powder data:'),
            ('p', 'a = 8.05(2) Å'),                                                             # the powder cell: ignored
            ('table', ['Unit cell dimensions', 'a = 8.0000(5) Å']),
        ])
        recs = CA.check_numbers(self.st, CA.docx_lines(d))
        flags = [r for r in recs if r['severity'] == 'flag']; notes = [r for r in recs if r['severity'] == 'note']
        self.assertEqual(len(flags), 2, recs)
        self.assertTrue(any('the table gives 0.0450' in r['text'] for r in flags), recs)
        self.assertTrue(any("the .cif's own 450 reflections gives 0.0420" in r['text'] for r in flags), recs)
        self.assertEqual(len(notes), 1, recs); self.assertIn('0.0410', notes[0]['text'])
        self.assertIn('8 kinds read', recs[0]['text']); self.assertIn('Rint', recs[0]['text']); self.assertTrue(recs[0]['text'].rstrip('; 3 differ').endswith('a)'), recs[0]['text'])

    def test_a_prose_repeat_never_hides_the_table_flag(self):
        d = _docx(os.path.join(self.tmp, 'm.docx'), [('p', 'The structure refined to R1 = 0.0450 at an early stage.'),
                                                       ('table', ['Final R indices [I > 2σI]', 'R1 = 0.0450, wR2 = 0.0647'])])
        recs = [r for r in CA.check_numbers(self.st, CA.docx_lines(d)) if r['kind'] == 'number']
        self.assertEqual([r['severity'] for r in recs], ['flag'], recs)                      # the table's, judged first

    def test_density_from_the_ideal_formula(self):
        # Mg(OH)2 · … : the ideal formula's mass 58.32 with Z = 1 in 512 Å³ gives 0.189 g/cm³
        d = _docx(os.path.join(self.tmp, 'm.docx'), [
            ('p', 'Ideal formula: Mg(OH)2'),
            ('p', 'Density (calc.) = 0.189 g·cm–3 for the ideal formula.'),                    # right
            ('table', ['Density (for above formula)', '1.900 g cm–3']),                        # the .cif's own, H-less density
            ('p', 'Density (calc.) = 0.210 g·cm–3 for the empirical formula.'),                # not this check's
        ])
        recs = CA.check_density(self.st, CA.docx_lines(d))
        flags = [r for r in recs if 'stated, but' in r['text']]
        self.assertEqual(len(flags), 1, recs)
        self.assertIn('1.900 stated', flags[0]['text']); self.assertIn("the .cif's own _exptl_crystal_density_diffrn", flags[0]['text'])
        self.assertTrue(any('0.189 and 1.900 in different places' in r['text'] for r in recs), recs)

    def test_site_labels_named_in_the_prose(self):
        d = _docx(os.path.join(self.tmp, 'm.docx'), [
            ('p', 'The O1 site bridges Mg1 and Mg2, while OW1 is a water molecule.'),         # Mg2: no such site
            ('p', 'Compare hörnesite, Mg3(AsO4)2·8H2O, and the reaction 2Mg + O2 → 2MgO.'),   # formulas, not sites
            ('p', 'The structure was refined in space group P1 with Mg2+ at the origin.'),
            ('p', 'Sheldrick, G.M. (2015) Crystal structure refinement with SHELXL. Acta Crystallographica, C71, 3–8.'),
            ('p', 'The Ow1 site accepts a hydrogen bond from H1.'),                            # case: the .cif's OW1
        ])
        recs = CA.check_labels(self.st, CA.docx_lines(d))
        self.assertEqual([re.search(r'site (\w+)', r['text']).group(1) for r in recs], ['Mg2'], recs)

    def test_a_caption_number_is_not_a_site(self):
        path = os.path.join(self.tmp, 's.cif')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(CIF.replace('O1 O 0.25 0 0 0.015\n', 'O1 O 0.25 0 0 0.015\nS1 S 0.5 0.5 0.5 0.010\n'))
        st = B.Structure(path)
        lines = [('p', 'Bond-valence sums are given in Table S2 and the infrared spectrum in Fig. S3; see also Tables S4 and S5, '
                       'Figs. S6–S8, Figure S9, Scheme S10, Appendix S11 and Supplementary Data S12.'),
                 ('p', 'The S1 tetrahedron shares corners with the S13 tetrahedron (Fig. 3) and S14 is disordered.')]
        recs = CA.check_labels(st, lines)
        self.assertEqual([re.search(r'site (\w+)', r['text']).group(1) for r in recs], ['S13', 'S14'], recs)

    def test_the_anchor_of_a_prose_value_is_its_own_sentence(self):
        num = lambda lines: [r for r in CA.check_numbers(self.st, lines) if r['kind'] == 'number']
        # an earlier stage and the final value in one paragraph: the first is history (a note), the second the finding
        recs = num([('p', 'Refinement with isotropic displacement parameters converged at R1 = 0.0410. '
                          'The final anisotropic refinement gave R1 = 0.0420 for 450 observed reflections.')])
        self.assertEqual([(r['severity'], 'gives 0.0410' in r['text']) for r in recs], [('note', True), ('flag', False)], recs)
        self.assertIn("'The final anisotropic refinement", recs[1]['text'])                       # the sentence quoted is the value's own
        # a data form's 'Crystal structure:' item states the structure as it stands — unless it gives the quantity twice
        recs = num([('p', 'Crystal structure: solved by direct methods. All atoms were refined anisotropically. R1 = 0.0420.')])
        self.assertEqual([r['severity'] for r in recs], ['flag'], recs)
        recs = num([('p', 'Crystal structure: the isotropic model gave R1 = 0.0410. The anisotropic model gave R1 = 0.0396.')])
        self.assertEqual([r['severity'] for r in recs], ['note'], recs)

    def test_parameters_and_restraints_by_position(self):
        def run(*rows):
            d = _docx(os.path.join(self.tmp, 'm.docx'), list(rows))
            recs = CA.check_numbers(self.st, CA.docx_lines(d))
            return [r['text'] for r in recs if r['kind'] == 'number'], (recs[0]['text'] if recs else '')
        flags, summary = run(('table', ['Data / restraints / parameters', '500 / 2 / 30']))
        self.assertEqual(flags, []); self.assertIn('parameters, restraints', summary)             # both read, both right
        flags, _s = run(('table', ['Data / restraints / parameters', '500 / 3 / 31']))
        self.assertEqual(len(flags), 2, flags)
        self.assertTrue(any(t.startswith('parameters: the table gives 31,') for t in flags), flags)
        self.assertTrue(any(t.startswith('restraints: the table gives 3,') for t in flags), flags)
        for row in (['Reflections / parameters', '500 / 30'], ['Data / parameters / restraints', '500 / 30 / 2'], ['No. of parameters', '30'], ['Restraints', '2']):
            self.assertEqual(run(('table', row))[0], [], row)
        self.assertEqual(len(run(('table', ['No. of parameters', '31']))[0]), 1)
        # prose: 'parameters' followed by a number is not a count of them
        flags, _s = run(('p', 'The H atoms were refined with isotropic displacement parameters 1.5 times those of the donor O atoms, with O–H restraints 0.82(2) Å. The final R1 = 0.0396.'))
        self.assertEqual(flags, [])

    def test_theta_max_and_the_rounding_of_mu(self):
        def flags(row):
            d = _docx(os.path.join(self.tmp, 'm.docx'), [('table', row)])
            return [r['text'] for r in CA.check_numbers(self.st, CA.docx_lines(d)) if r['kind'] == 'number']
        self.assertEqual(flags(['2θ range for data collection', '4.90 to 55.00°']), [])           # a 2θ range is not θmax
        self.assertEqual(flags(['2θmax', '55.00°']), []); self.assertEqual(flags(['2-theta max', '55.00°']), [])
        self.assertEqual(flags(['θ range', '2.45° to 27.50°']), [])                               # the upper bound, whichever number carries the degree sign
        self.assertEqual(flags(['θ range for data collection', '2.45 to 27.50°']), [])
        f = flags(['θ range', '2.45° to 26.50°']); self.assertEqual(len(f), 1, f); self.assertIn('gives 26.50', f[0])
        self.assertEqual(flags(['μ', '1.2 mm−1']), [])                                            # 1.234 printed to one decimal
        self.assertEqual(len(flags(['μ', '1.3 mm−1'])), 1)
        self.assertEqual(len(flags(['μ', '1.25 mm−1'])), 1)

    def test_ideal_formula_typed_with_spaces(self):
        got = lambda t: CA.ideal_formula([('p', t)])
        for t in ('Ideal formula: CaSO4·2H2O', 'Ideal formula: CaSO4 · 2H2O', 'The ideal formula is CaSO4 • 2 H2O.', 'The ideal formula is CaSO4 . 2H2O',
                  'The ideal formula is Ca(SO4) (H2O)2.', 'The ideal formula is Ca(SO4)·2H2O (Z = 4).'):
            r = got(t)
            self.assertIsNotNone(r, t); self.assertEqual(r[1], {'Ca': 1.0, 'S': 1.0, 'O': 6.0, 'H': 4.0}, t)
        self.assertEqual(got('The ideal formula is Cu3(AsO4)(OH)3, which requires CuO 62.')[0], 'Cu3(AsO4)(OH)3')
        # a formula that is not one composition, or that was not read whole, is not read at all
        for t in ('The simplified formula is (Ca,Na)2Si4O10.', 'Ideal formula: CaSO4·nH2O', 'Ideal formula: Fe1–xS', 'Ideal formula: Mg3Si4 O10(OH)2',
                  'Ideal formula: Ca(UO2)2(PO4)2·10–12H2O'):
            self.assertIsNone(got(t), t)
        r = got('Ideal formula: MgSO4·7(H2O)')                                                      # every water counted, or not read
        self.assertTrue(r is None or r[1].get('H') == 14.0, r)

    def test_density_only_of_the_ideal_formula_read_whole(self):
        dens = lambda *paras: CA.check_density(self.st, [('p', t) for t in paras])
        # CaSO4·2H2O, M = 172.17, Z = 1 in 512 Å³: 0.558 g/cm³ — the waters after a spaced dot count
        self.assertEqual(dens('Its ideal formula is CaSO4 · 2H2O.', 'The calculated density is Dcalc = 0.558 g/cm3.'), [])
        recs = dens('Its ideal formula is CaSO4 · 2H2O.', 'The calculated density is Dcalc = 0.442 g/cm3.')     # CaSO4 alone would give this
        self.assertEqual([r['severity'] for r in recs], ['flag'], recs); self.assertIn('CaSO4·2H2O (M = 172.1', recs[0]['text'])
        # Mg(OH)2: 0.189 — a measured density and one calculated for the empirical formula are not this check's
        self.assertEqual(dens('Ideal formula: Mg(OH)2', 'The measured density = 0.25 g/cm3; Dcalc = 0.189 g/cm3 for the ideal formula.'), [])
        self.assertEqual(dens('Ideal formula: Mg(OH)2', 'The density 0.25 g/cm3 was determined by flotation in heavy liquids.'), [])
        self.assertEqual(dens('Ideal formula: Mg(OH)2', 'On the basis of the empirical formula and the single-crystal cell, Dcalc = 0.210 g/cm3.'), [])
        self.assertEqual(dens('Ideal formula: Mg(OH)2', 'Dcalc = 0.210 g/cm3 for the empirical formula and 0.189 g/cm3 for the ideal formula.'), [])
        self.assertEqual(len([r for r in dens('Ideal formula: Mg(OH)2', 'For the empirical formula Dcalc is lower; Dcalc = 0.210 g/cm3 for the ideal formula.') if 'stated, but' in r['text']]), 1)
        # a mixed site has no one formula mass; a formula not read whole gives no density to compare
        for f in ('Ideal formula: Ba3(Mg,Fe)Si2O8', 'The ideal formula is (Ca,Na)2Si4O10.'):
            recs = dens(f, 'Dcalc = 4.100 g/cm3.')
            self.assertEqual([r['severity'] for r in recs], ['note'], recs)

    def test_z_and_gof_only_of_this_structure(self):
        """Z was read from any 'Z = n' — an atomic number, a group's formula unit, a comparison row — and a bare 'S = 0.85'
        from a sulfur content. A Z counts beside a cell that is the .cif's;
        a bare S among the refinement's numbers."""
        st = B.Structure(self.cif)                                             # a = b = c = 8 Å, V = 512, Z = 1, GoF 1.130
        def z(*paras):
            return [r['text'] for r in CA.check_numbers(st, [('p', p) for p in paras]) if r['text'].startswith(('Z:', 'GoF:'))]
        own = z('a = 8.000(1) Å, b = 8.000(1) Å, c = 8.000(1) Å, V = 512.0(1) Å3, Z = 2')
        self.assertEqual(len(own), 1, own); self.assertIn('Z: the cell statement gives 2, the .cif 1 (_cell_formula_units_z)', own[0])
        self.assertEqual(z('V = 512.0(1) Å3', 'Z = 2')[0][:40], own[0][:40])    # the header's own line, the cell in the line before
        self.assertEqual(z('Iron (Z = 26), cobalt (Z = 27) and nickel (Z = 28) were looked for and not found.'), [])
        self.assertEqual(z('Otherite is monoclinic, a = 11.204(3), b = 5.117(3), c = 9.330(2) Å, V = 526.1 Å3 (Z = 4).'), [])
        self.assertEqual(z('The general formula of the group is AB2T3O10 (Z = 4).'), [])
        self.assertEqual(z('a = 8.000(1) Å, V = 512.0(1) Å3, Z = 1/3'), [])
        self.assertEqual(z('SO3 = 12.10 wt% and S = 0.85 wt% were allotted to the two sites.', 'A second grain with P:S = 0.55:0.45 is the same.'), [])
        g = z('The refinement converged to R1 = 0.0312 for 512 reflections, wR2 = 0.0701 and S = 1.37.')
        self.assertEqual(len(g), 1, g); self.assertIn('gives 1.37, the .cif 1.13', g[0])
        # the forms a refinement's numbers take; a table states its own; a site's contents and a formula basis are not it
        self.assertEqual(len(z('Final agreement factors: Robs = 0.0396, Rall = 0.0456, S = 1.05.')), 1)
        self.assertEqual(len([r for r in CA.check_numbers(st, [('table', 'GooF\tS = 1.05')]) if r['text'].startswith('GoF:')]), 1)
        for s_ in ('The X site refined to S = 0.52 and Se = 0.48.', 'The refinement gives a ratio P : S = 0.42 : 0.41.',
                   'The formula was calculated on the basis of S = 2.00; the structure was refined on F2.', 'Site-scattering refinement gave S = 1.94 atoms per formula unit.'):
            self.assertEqual(z(s_), [], s_)
        # Z in another sentence than the cell is not the cell's; Z before its cell, in one sentence, is
        self.assertEqual(z('a = 8.000(1) Å, V = 512.0(2) Å3. The heavy atom (Z = 92) dominates the scattering.'), [])
        self.assertEqual(len(z('The mineral is cubic, Z = 2, a = 8.000(1) Å, V = 512.0(1) Å3.')), 1)

    def test_audit_lines_and_checkcif(self):
        rep = os.path.join(self.tmp, 'r.txt')
        with open(rep, 'w', encoding='utf-8') as f:
            f.write('PLAT965_ALERT_2_G The Weighting Scheme has not converged\n'
                    'PLAT975_ALERT_2_C Check Calcd Resid. Dens.  0.91Ang From Ow1     .       0.43 eA-3\n'
                    'PLAT976_ALERT_2_C Check Calcd Resid. Dens.  0.88Ang From Ow1     .      -0.52 eA-3\n'
                    'PLAT975_ALERT_2_C Check Calcd Resid. Dens.  1.40Ang From Mg1     .       0.40 eA-3\n'
                    'PUBL005_ALERT_1_A _publ_section_abstract missing\n')
        res = CC.audit(CC.parse(CC.read_text(rep)))
        self.assertEqual(res['tally'], {'A': 1, 'B': 0, 'C': 3, 'G': 1})
        self.assertEqual([e[0] for e in res['elevated']], ['CRITICAL'])
        self.assertEqual([(d, a) for d, a, _ in res['h_peaks']], [(0.91, 'Ow1')])     # a peak at an O–H distance; not the hole, not the Mg
        self.assertEqual(res['demoted'], 1)
        out = CA.audit(self.cif, None, rep)
        self.assertTrue(any('H1 rides on O1' in ln for ln in out['lines']))
        self.assertTrue(any(ln.startswith('  CRITICAL PLAT965') for ln in out['lines']), out['lines'])

    def test_level_a_and_b_alerts_are_named(self):
        """A tally of 'A=14' beside '(no review-elevated alerts)' named none of them: each A and B alert is listed with its own words, up to four per code; the ones about an item the .cif leaves
        out are counted in one line."""
        text = ('PLAT971_ALERT_2_A Check Calcd Resid. Dens.  0.41Ang From Pb1     .       3.87 eA-3\n'
                'PLAT972_ALERT_2_A Check Calcd Resid. Dens.  0.36Ang From Pb1     .      -3.95 eA-3\n'
                + ''.join('PLAT971_ALERT_2_B Check Calcd Resid. Dens.  0.7%dAng From Te      .       2.1%d eA-3\n' % (k, k) for k in range(6)) +
                'PLAT183_ALERT_1_A Missing _cell_measurement_reflns_used Value ....     Please Do !\n'
                'PLAT881_ALERT_1_A No Datum for _diffrn_reflns_av_R_equivalents ...     Please Do !\n'
                'PLAT029_ALERT_3_A _diffrn_measured_fraction_theta_full value Low .      0.712 Why?\n'
                'PUBL005_ALERT_1_A _publ_section_abstract missing\n'
                'PLAT313_ALERT_2_C Oxygen with Three Covalent Bonds (rare) ........         O4 Check\n')
        res = CC.audit(CC.parse(text))
        self.assertEqual((len(res['serious']), len(res['missing']), res['demoted']), (9, 2, 1))
        L = CC.lines('r.pdf', res)
        self.assertFalse(any('no review-elevated alerts' in ln for ln in L), L)
        self.assertTrue(any(ln.startswith('  A        PLAT971   Check Calcd Resid. Dens. 0.41Ang From Pb1') and '3.87 eA-3' in ln for ln in L), L)
        self.assertTrue(any(ln.startswith('  A        PLAT029') and '0.712' in ln for ln in L), L)
        self.assertEqual(sum(1 for ln in L if ln.startswith('  B        PLAT971   Check')), 4, L)
        self.assertTrue(any('PLAT971   … and 2 more of this alert' in ln for ln in L), L)
        self.assertTrue(any(ln.startswith('  [missing items] 2 level-A/B alerts') and 'PLAT183, PLAT881' in ln for ln in L), L)
        self.assertFalse(any('PLAT313' in ln for ln in L), L)                       # level C stays in the tally
        self.assertIn('  (no review-elevated alerts)', CC.lines('r.pdf', CC.audit(CC.parse('PLAT313_ALERT_2_C Oxygen with Three Covalent Bonds\n'))))


# a P-1 cell (two operators): a shared Fe/Mg site fixed by hand at 0.31 + 0.225 (partial, not over-occupied), a split O5A/O5B pair
# 0.5 Å apart refined on two free variables, a Ca on an inversion centre (sof 10.5 is a full site), the refinement's
# transmission range wider than μ and the crystal allow, and a BASF the manuscript denies
CIF_OCC = CIF.replace("_space_group_name_H-M_alt 'P 1'", "_space_group_name_H-M_alt 'P -1'").replace("'x, y, z'\n", "'x, y, z'\n'-x, -y, -z'\n") \
    .replace("H1 H 0 0.62 0 0.036\n", "H1 H 0 0.62 0 0.036\nFe1 Fe 0.3 0.2 0.1 0.010\nMg2 Mg 0.3 0.2 0.1 0.010\nO5A O 0.30 0.30 0.30 0.020\nO5B O 0.34 0.34 0.30 0.020\nCa1 Ca 0 0 0.5 0.012\n") \
    .replace("_exptl_absorpt_coefficient_mu 1.234\n", "_exptl_absorpt_coefficient_mu 1.234\n_exptl_absorpt_correction_type analytical\n_exptl_crystal_size_max 0.10\n_exptl_absorpt_correction_T_min 0.40\n_exptl_absorpt_correction_T_max 0.95\n") \
    .replace("SFAC Mg O H\nUNIT 1 2 2\n", "SFAC MG O H FE CA\nUNIT 2 4 4 2 2\nFVAR 0.5 0.62 0.30\nBASF 0.23\n") \
    .replace("MG1   1   0.000000  0.000000  0.000000  11.00000  0.01000\n", "MG1   1   0.000000  0.000000  0.000000  10.50000  0.01000\n") \
    .replace("OW1   2   0.000000  0.500000  0.000000  11.00000  0.03000\n",
             "OW1   2   0.000000  0.500000  0.000000  10.50000  0.03000\nFE1   4   0.300000  0.200000  0.100000  10.31000  0.01000\nMG2   1   0.300000  0.200000  0.100000  10.22500  0.01000\n"
             "O5A   2   0.300000  0.300000  0.300000  21.00000  0.02000\nO5B   2   0.340000  0.340000  0.300000  31.00000  0.02000\nCA1   5   0.000000  0.000000  0.500000  10.50000  0.01200\n")


class Occupancies(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cifocc_')
        self.cif = os.path.join(self.tmp, 'o.cif')
        with open(self.cif, 'w', encoding='utf-8') as f:
            f.write(CIF_OCC)
        self.st = B.Structure(self.cif)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_res_model_reads_upper_case_sfac_and_codes(self):
        m = CA.res_model(self.st)
        self.assertEqual(m['fvar'], [0.5, 0.62, 0.30]); self.assertEqual(m['basf'], [0.23])
        els = {a['label']: a['element'] for a in m['atoms']}
        self.assertEqual((els['FE1'], els['CA1'], els['MG2']), ('Fe', 'Ca', 'Mg'))
        self.assertEqual(CA.sof_value(10.31, m['fvar']), (0.31, 'fixed', None))
        self.assertEqual(CA.sof_value(21.0, m['fvar']), (0.62, 'fv', 2))
        v, kind, k = CA.sof_value(-21.0, m['fvar']); self.assertAlmostEqual(v, 0.38); self.assertEqual((kind, k), ('1-fv', 2))

    def test_occupancies(self):
        recs = CA.check_occupancies(self.st)
        texts = [r['text'] for r in recs]
        # Fe1/Mg1 share a general position (sym factor 1): 0.31 + 0.225 fixed… no: the site is general, sof = occupancy
        over = [r for r in recs if r['severity'] == 'flag']
        self.assertEqual(over, [], texts)                                  # 0.31 + 0.225 = 0.535: not over-occupied
        self.assertTrue(any(t.startswith('occupancies fixed, not refined: FE1 0.310, MG2 0.225') for t in texts), texts)
        self.assertTrue(any(t.startswith('split pair O5A/O5B') and 'adding to 0.920' in t for t in texts), texts)   # fv2 0.62 + fv3 0.30, two free variables
        self.assertFalse(any('CA1' in t for t in texts), texts)            # sof 10.5 on the inversion centre is a full site

    def test_refinement_triage(self):
        recs = CA.check_refinement(self.st, [('p', 'The crystal was examined and no twinning was observed.')])
        flags = [r['text'] for r in recs if r['severity'] == 'flag']
        self.assertEqual(len(flags), 2, [r['text'] for r in recs])
        self.assertTrue(any(t.startswith('Tmin/Tmax = 0.421 vs exp(−2 μ dmax) = 0.781') for t in flags), flags)   # analytical: a flag
        self.assertTrue(any('refines a twin (BASF 0.230) but the manuscript says' in t for t in flags), flags)
        recs = CA.check_refinement(self.st, [('p', 'The structure was refined as a two-component twin.')])
        self.assertFalse(any('BASF' in r['text'] for r in recs if r['severity'] == 'flag'))
        recs = CA.check_refinement(self.st, [('p', 'Nothing about it.')])
        self.assertTrue(any('does not mention twinning' in r['text'] for r in recs))


class CrystalShape(unittest.TestCase):
    """A plate or needle that absorbs strongly, corrected by a fit to equivalents: the range of transmission is said."""
    def notes(self, extra):
        tmp = tempfile.mkdtemp(prefix='cifshape_')
        try:
            path = os.path.join(tmp, 's.cif')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(CIF.replace('_exptl_absorpt_coefficient_mu 1.234\n', extra))
            return [r['text'] for r in CA.check_refinement(B.Structure(path)) if r['text'].startswith('crystal ')]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_thin_plate_under_a_multi_scan_correction(self):
        size = '_exptl_crystal_size_max 0.20\n_exptl_crystal_size_mid 0.15\n_exptl_crystal_size_min 0.01\n'
        t = self.notes('_exptl_absorpt_coefficient_mu 25.0\n_exptl_absorpt_correction_type multi-scan\n' + size)
        self.assertEqual(len(t), 1, t)
        self.assertIn('crystal 0.2 × 0.15 × 0.01 mm (a plate, 20 : 1) with μ 25.00 mm⁻¹', t[0])
        self.assertIn('transmitted 0.78, one along its longest 0.0067 — 116 times less', t[0]); self.assertIn('the correction is multi-scan', t[0])
        # the same crystal corrected from its faces, a weak absorber, an equant crystal: nothing to say
        self.assertEqual(self.notes('_exptl_absorpt_coefficient_mu 25.0\n_exptl_absorpt_correction_type analytical\n' + size), [])
        self.assertEqual(self.notes('_exptl_absorpt_coefficient_mu 1.5\n_exptl_absorpt_correction_type multi-scan\n' + size), [])
        self.assertEqual(self.notes('_exptl_absorpt_coefficient_mu 25.0\n_exptl_absorpt_correction_type multi-scan\n' + size.replace('min 0.01', 'min 0.10')), [])
        needle = self.notes('_exptl_absorpt_coefficient_mu 12.0\n' + size.replace('mid 0.15', 'mid 0.02'))
        self.assertIn('(a needle, 20 : 1)', needle[0]); self.assertIn('the correction is not stated', needle[0])
        # an electron-diffraction refinement has no X-ray transmission
        self.assertEqual(self.notes('_exptl_absorpt_coefficient_mu 25.0\n_diffrn_radiation_probe electron\n' + size), [])


class FlackNote(unittest.TestCase):
    """A Flack parameter between 0.15 and 0.85 is a doubt only when no inversion twin was refined: refined as one, it is
    the fraction of the inverted component."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cifflack_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def notes(self, items='', res='', loop=''):
        cif = CIF.replace("_exptl_crystal_density_diffrn 1.9", "_exptl_crystal_density_diffrn 1.9\n" + items) \
                 .replace('HKLF 4', res + '\nHKLF 4').replace('_shelx_res_file', loop + '_shelx_res_file')
        path = os.path.join(self.tmp, 'f.cif')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(cif)
        return [r['text'] for r in CA.check_refinement(B.Structure(path)) if 'Flack' in r['text']]

    def test_no_twin_refined(self):
        t = self.notes("_refine_ls_abs_structure_Flack 0.27(6)")
        self.assertEqual(len(t), 1, t); self.assertIn('an inversion twin not modelled', t[0]); self.assertNotIn('another law', t[0])
        self.assertEqual(self.notes("_refine_ls_abs_structure_Flack 0.03(4)"), [])

    def test_refined_as_an_inversion_twin_is_silent_below_one_half(self):
        self.assertEqual(self.notes("_refine_ls_abs_structure_Flack 0.38(5)", "TWIN\nBASF 0.38112"), [])
        self.assertEqual(self.notes("_refine_ls_abs_structure_Flack 0.47(4)", "TWIN -1 0 0 0 -1 0 0 0 -1\nBASF 0.47231"), [])
        self.assertEqual(self.notes("_refine_ls_abs_structure_Flack 0.5", "TWIN -1 0 0 0 -1 0 0 0 -1 2"), [])       # a perfect inversion twin, no BASF
        self.assertEqual(self.notes("_refine_ls_abs_structure_Flack 0.33(5)\n_refine_ls_abs_structure_details 'Refined as an inversion twin.'"), [])

    def test_the_inverted_component_the_larger_one(self):
        t = self.notes("_refine_ls_abs_structure_Flack 0.71(2)", "TWIN\nBASF 0.70963")
        self.assertEqual(len(t), 1, t); self.assertTrue(t[0].startswith('Flack parameter 0.71(2): refined as an inversion twin'), t)
        self.assertIn('invert the model', t[0])
        self.assertEqual(self.notes("_refine_ls_abs_structure_Flack 0.53(6)", "TWIN\nBASF 0.53"), [])               # within 3 s.u. of one half

    def test_an_improper_law_whose_basf_is_the_flack_parameter(self):
        t = self.notes("_refine_ls_abs_structure_Flack 0.81(1)", "TWIN 1 0 0 0 1 0 0 0 -1\nBASF 0.80914")
        self.assertEqual(len(t), 1, t); self.assertIn('refined as an inversion twin', t[0])

    def test_a_twin_with_no_basf_is_held_equal(self):
        cif = CIF.replace('HKLF 4', 'TWIN -1 0 0 0 -1 0 0 0 -1 2\nHKLF 4')
        path = os.path.join(self.tmp, 'nb.cif')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(cif)
        t = [r['text'] for r in CA.check_refinement(B.Structure(path))]
        self.assertTrue(any(x.startswith('the .res has a TWIN and no BASF: the 2 components are held equal (0.50 each)') for x in t), t)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(cif.replace('HKLF 4', 'BASF 0.28\nHKLF 4'))
        self.assertFalse(any('no BASF' in r['text'] for r in CA.check_refinement(B.Structure(path))))

    def test_a_mirror_twin_is_not_an_inversion_twin(self):
        # P 1 here: a mirror law differs from the inversion by no operation of the group, and its BASF is not the Flack parameter
        t = self.notes("_refine_ls_abs_structure_Flack 0.45(3)", "TWIN 1 0 0 0 1 0 0 0 -1\nBASF 0.20")
        self.assertEqual(len(t), 1, t); self.assertIn('an inversion twin not modelled', t[0]); self.assertIn('by another law', t[0])
        self.assertFalse(any('invert the model' in x for x in self.notes("_refine_ls_abs_structure_Flack 0.81(1)", "TWIN 1 0 0 0 1 0 0 0 -1\nBASF 0.20")))

    def test_a_sentence_that_denies_the_inversion_twin(self):
        for details in ("'Inversion twinning was tested and not found.'", "'Racemic twinning was excluded.'", "'Refined without inversion twinning.'"):
            t = self.notes("_refine_ls_abs_structure_Flack 0.71(2)\n_refine_ls_abs_structure_details %s" % details)
            self.assertEqual(len(t), 1, (details, t)); self.assertIn('an inversion twin not modelled', t[0], details)
        # with no s.u. printed, 'the larger one' needs a fraction well past one half
        self.assertEqual(self.notes("_refine_ls_abs_structure_Flack 0.53", "TWIN\nBASF 0.53"), [])
        self.assertEqual(len(self.notes("_refine_ls_abs_structure_Flack 0.66", "TWIN\nBASF 0.66")), 1)

    def test_the_twin_loop_holds_the_inversion(self):
        loop = ("loop_\n_twin_individual_id\n_twin_individual_mass_fraction_refined\n" +
                "".join("_twin_individual_twin_matrix_%d%d\n" % (i, j) for i in (1, 2, 3) for j in (1, 2, 3)) +
                "1 0.61(2) 1 0 0 0 1 0 0 0 1\n2 0.39(2) -1 0 0 0 -1 0 0 0 -1\n")
        self.assertEqual(self.notes("_refine_ls_abs_structure_Flack 0.39(2)", loop=loop), [])

    def test_two_laws_and_a_stated_axis(self):
        # a .res law and another in the twin loop, and a text that names the twin axis: every law is judged (the second once raised)
        loop = ("loop_\n_twin_individual_id\n_twin_individual_mass_fraction_refined\n" +
                "".join("_twin_individual_twin_matrix_%d%d\n" % (i, j) for i in (1, 2, 3) for j in (1, 2, 3)) +
                "1 0.7 1 0 0 0 1 0 0 0 1\n2 0.3 0 1 0 1 0 0 0 0 -1\n")
        cif = CIF.replace('HKLF 4', 'TWIN -1 0 0 0 -1 0 0 0 1\nBASF 0.3\nHKLF 4').replace('_shelx_res_file', loop + '_shelx_res_file')
        path = os.path.join(self.tmp, 'two.cif')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(cif)
        recs = CA.check_twin(B.Structure(path), [('p', 'The crystal is twinned by merohedry, with a twin axis along [001].')])
        self.assertGreaterEqual(sum(1 for r in recs if 'TWIN' in r['text'] or 'twin loop' in r['text']), 2, recs)

    def test_a_twin_by_another_law_does_not_settle_it(self):
        t = self.notes("_refine_ls_abs_structure_Flack 0.26(8)", "TWIN 1 0 0 0 -1 0 0 0 -1\nBASF 0.58310")
        self.assertEqual(len(t), 1, t); self.assertIn('an inversion twin not modelled', t[0]); self.assertIn('by another law', t[0])


# a monoclinic P 1 21/c 1 cell (β = 100°) with a TWIN law in the .res, swapped per test
CIF_TWIN = """data_twin
_chemical_formula_sum 'Ca O'
_cell_length_a 10
_cell_length_b 8
_cell_length_c 12
_cell_angle_alpha 90
_cell_angle_beta 100
_cell_angle_gamma 90
_cell_formula_units_z 4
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
Ca1 Ca 0.1 0.2 0.3 0.010
O1 O 0.3 0.1 0.2 0.015
_shelx_res_file
;
TITL twin
CELL 0.71073 10 8 12 90 100 90
ZERR 4 0 0 0 0 0 0
LATT 1
SYMM -X, 0.5+Y, 0.5-Z
SFAC CA O
UNIT 4 4
TWINLINE
BASF 0.30
CA1   1   0.100000  0.200000  0.300000  11.00000  0.01000
O1    2   0.300000  0.100000  0.200000  11.00000  0.01500
HKLF 4
END
;
"""


CIF_SPLIT = CIF_OCC.split('loop_\n_space_group_symop_operation_xyz')[0] + """loop_
_space_group_symop_operation_xyz
'x, y, z'
'-x, -y, -z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_U_iso_or_equiv
P1 P 0 0 0.5 0.010
C1 C 0.03 0 0.5 0.010
O1 O 0.25 0.25 0.25 0.010
_shelx_res_file
;
TITL split
CELL 0.71073 8 8 8 90 90 90
SFAC P C O
UNIT 1 2 2
P1    1   0.000000  0.000000  0.500000  10.30000  0.01000
C1    2   0.030000  0.000000  0.500000  10.20000  0.01000
O1    3   0.250000  0.250000  0.250000  11.00000  0.01000
HKLF 4
END
;
"""


class SplitPairMultiplicity(unittest.TestCase):
    def test_the_partner_on_the_lower_symmetry_site_counts_once_per_position(self):
        # P1 on the inversion centre (occupancy 0.6: sof 0.3) with C1 at two positions about it (0.2 each): one atom's
        # place, 0.6 + 2 × 0.2 = 1 — not 0.8
        tmp = tempfile.mkdtemp()
        try:
            path = os.path.join(tmp, 's.cif'); open(path, 'w', encoding='utf-8').write(CIF_SPLIT)
            texts = [r['text'] for r in CA.check_occupancies(B.Structure(path))]
            self.assertFalse(any(t.startswith('split pair') for t in texts), texts)
            path2 = os.path.join(tmp, 's2.cif'); open(path2, 'w', encoding='utf-8').write(CIF_SPLIT.replace('10.20000', '10.10000'))
            texts = [r['text'] for r in CA.check_occupancies(B.Structure(path2))]
            self.assertTrue(any('0.600 + 2 × 0.100' in t and 'adding to 0.800' in t for t in texts), texts)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TwinLaw(unittest.TestCase):
    def _st(self, twin):
        self.tmp = tempfile.mkdtemp(prefix='ciftwin_')
        path = os.path.join(self.tmp, 't.cif')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(CIF_TWIN.replace('TWINLINE', twin))
        return B.Structure(path)

    def tearDown(self):
        shutil.rmtree(getattr(self, 'tmp', ''), ignore_errors=True)

    @staticmethod
    def _twofold_about(st, v, direct=True):
        """The hkl matrix of a 180° rotation about a direct [uvw] (direct=True) or reciprocal (hkl)* direction."""
        Bd = B.cart_matrix(st); Bi = CA._inv3(Bd); Bs = CA._transpose(Bi); Bsi = CA._inv3(Bs)
        n = CA._mv(Bd, v) if direct else CA._mv(Bs, v)
        L = (sum(x * x for x in n)) ** 0.5; n = [x / L for x in n]
        R = [[2 * n[i] * n[j] - (1.0 if i == j else 0.0) for j in range(3)] for i in range(3)]
        return CA._mul(CA._mul(Bsi, R), Bs)

    def test_the_law_is_classified_in_the_cells_geometry(self):
        st = self._st('TWIN -1 0 0 0 -1 0 0 0 -1 2')
        tl = CA.twin_law(st, [[-1, 0, 0], [0, -1, 0], [0, 0, -1]])
        self.assertEqual((tl['kind'], tl['symop'], tl['centro']), ('inversion', '+', True))
        # a twofold about b (the monoclinic axis) is the space group's own operation
        tl = CA.twin_law(st, [[-1, 0, 0], [0, 1, 0], [0, 0, -1]])
        self.assertEqual((tl['kind'], tl['symop']), ('twofold', '+'))
        # a twofold about c*: exact in reciprocal space, irrational in direct space at β = 100°, and no symmetry operation
        Mcs = self._twofold_about(st, [0, 0, 1], direct=False)
        tl = CA.twin_law(st, Mcs)
        self.assertEqual((tl['kind'], tl['symop'], tl['exact'], tl['axis_recip']), ('twofold', None, 'reciprocal', [0, 0, 1]))
        self.assertFalse(tl['rational'])
        # a twofold about c (direct)
        tl = CA.twin_law(st, self._twofold_about(st, [0, 0, 1], direct=True))
        self.assertEqual((tl['kind'], tl['axis_direct'], tl['exact']), ('twofold', [0, 0, 1], 'direct'))
        self.assertEqual(CA.twin_law(st, [[1, 0, 0], [0, 1, 0], [0, 0, 1]])['kind'], 'identity')
        # a reticular law: h -> -h, k -> -k, l -> h/2 + l maps half the lattice points onto lattice points
        self.assertEqual(CA.twin_law(st, [[-1, 0, 0], [0, -1, 0], [0.5, 0, 1]])['index'], 2)

    def test_a_twin_loop_written_for_the_axes(self):
        """A .cif twin loop (JANA) gives the matrix for the direct axes: read as acting on hkl it is no point operation, and
        its axis came out in the wrong space — (201)* for a twofold about [201]."""
        st = self._st('')
        Mh = self._twofold_about(st, [2, 0, 1], direct=True)               # acts on hkl
        Mt = CA._transpose(Mh)                                             # the same law written for the axes
        self.assertEqual(CA._as_hkl_law(st, Mh), Mh)
        got = CA._as_hkl_law(st, Mt)
        self.assertTrue(all(abs(got[i][j] - Mh[i][j]) < 1e-9 for i in range(3) for j in range(3)))
        tl = CA.twin_law(st, got)
        self.assertEqual((tl['kind'], tl['axis_direct'], tl['exact']), ('twofold', [2, 0, 1], 'direct'))
        # fifths are a twin index of 5 only when written exactly
        tl = CA.twin_law(st, [[0.6, 0, 0.8], [0, -1, 0], [0.8, 0, -0.6]])
        self.assertTrue(tl['rational']); self.assertEqual(tl['index'], 5)
        self.assertFalse(CA.twin_law(st, [[0.6, 0, 0.7832], [0, -1, 0], [0.8, 0, -0.6]])['rational'])

    def test_findings(self):
        # the inversion in a centrosymmetric structure: not a twin law at all
        recs = CA.check_twin(self._st('TWIN -1 0 0 0 -1 0 0 0 -1 2'), [('p', 'The structure was refined as an inversion twin.')])
        self.assertEqual([r['severity'] for r in recs], ['flag'], recs); self.assertIn('symmetry operation of the space group: not a twin law', recs[0]['text'])
        # the identity
        recs = CA.check_twin(self._st('TWIN 1 0 0 0 1 0 0 0 1 2'), None)
        self.assertIn('the identity', recs[0]['text']); self.assertEqual(recs[0]['severity'], 'flag')
        # a twofold about c* called an inversion twin in the text; the text's [001] axis is the reciprocal one
        st0 = self._st('TWIN -1 0 0 0 -1 0 0 0 -1 2'); Mcs = self._twofold_about(st0, [0, 0, 1], direct=False)
        st = self._st('TWIN ' + ' '.join('%.5f' % x for r in Mcs for x in r) + ' 2')
        recs = CA.check_twin(st, [('p', 'The crystal was refined as an inversion twin, twofold about [001].')])
        texts = [r['text'] for r in recs]
        self.assertTrue(any(r['severity'] == 'flag' and 'calls it an inversion twin, but' in r['text'] for r in recs), texts)
        self.assertTrue(any('about (001)*' in t for t in texts), texts)
        self.assertTrue(any('[001] is the reciprocal axis' in t for t in texts), texts)
        # the text's own matrix: the identity is a flag; 'related by inversion' counts as an inversion twin
        recs = CA.check_twin(self._st('TWIN -1 0 0 0 -1 0 0 0 -1 2'), [('p', 'Twinning is by reflection on (001), two-fold rotation about [001] or inversion. Twin matrix [1 0 0 / 0 1 0 / 0 0 1]. The two twin components are related by inversion.')])
        texts = [r['text'] for r in recs]
        self.assertTrue(any('the text prints, (1 0 0; 0 1 0; 0 0 1), is the identity' in t for t in texts), texts)
        self.assertFalse(any('describes a rotation or reflection twin' in t for t in texts), texts)
        self.assertEqual(CA.printed_twin_matrix('twin law ¯101,0¯10,00¯1 for the merohedral twin'), [[-1, 0, 1], [0, -1, 0], [0, 0, -1]])
        # a bare TWIN is the inversion twin: the absolute structure, which 'Twinning: not observed' says nothing against
        st = self._st('TWIN\nBASF 0.008')
        recs = CA.check_refinement(st, [('p', 'Morphology. Habit: prismatic. Twinning: not observed.')])
        self.assertFalse(any('refines a twin' in r['text'] for r in recs), [r['text'] for r in recs])
        self.assertTrue(any('inversion-twin fraction refined to 0.008' in r['text'] for r in CA.check_twin(st, None)))
        st = self._st('TWIN 0 1 0 1 0 0 0 0 -1 2\nBASF 0.30')
        recs = CA.check_refinement(st, [('p', 'Morphology. Habit: prismatic. Twinning: not observed.')])
        self.assertTrue(any('refines a twin' in r['text'] and r['severity'] == 'flag' for r in recs), [r['text'] for r in recs])
        # 'inversion' in a twin sentence is not the twin being called one, and a negative TWIN n is the law AND racemic twinning
        tw = 'TWIN ' + ' '.join('%.5f' % x for r in Mcs for x in r)
        called = lambda st_, t: any('calls it an inversion twin' in r['text'] for r in CA.check_twin(st_, [('p', t)]))
        st = self._st(tw + ' 2')
        self.assertFalse(called(st, 'The crystal was refined as a twin by twofold rotation about (001), with the Ca1 atom close to an inversion centre.'))
        self.assertFalse(called(st, 'The crystal is twinned by a twofold rotation about (001); no inversion twinning is possible in this group.'))
        self.assertTrue(called(st, 'The crystal was treated as twinned by inversion.'))
        self.assertTrue(called(st, 'The crystal was refined as a racemic twin.'))
        self.assertFalse(called(self._st(tw + ' -4'), 'The crystal was refined as a four-component twin: a twofold rotation about (001) combined with racemic twinning.'))
        # a twin fraction that refined to nothing
        recs = CA.check_twin(self._st('TWIN -1 0 0 0 -1 0 0.41680 0 1 2\nBASF 0.004'), None)
        self.assertTrue(any('second component is absent' in r['text'] for r in recs), [r['text'] for r in recs])


class SiteFormula(unittest.TestCase):
    def test_sites_against_the_formula_sum_and_f000(self):
        tmp = tempfile.mkdtemp(prefix='cifsf_')
        try:
            path = os.path.join(tmp, 's.cif')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(CIF)                                        # formula sum 'Mg O2 H2', F(000) 40; the sites hold Mg O2 H — one H short, 29 electrons
            st = B.Structure(path)
            self.assertEqual({k: round(v, 3) for k, v in CA.site_totals(st).items()}, {'Mg': 1.0, 'O': 2.0, 'H': 1.0})
            recs = CA.check_site_formula(st, [('p', 'The structural formula is Mg2O2H2.')])
            texts = [r['text'] for r in recs]
            self.assertEqual(recs, [], texts)                                                        # Mg and O agree; H is not judged
            recs = CA.check_site_formula(st, [('p', 'The structural formula, from the refined occupancies, is Mg2.00O2.00H2.00.')])
            texts = [r['text'] for r in recs]
            self.assertTrue(any("manuscript's structural formula" in t and 'Mg 1.00 from the sites vs 2 in the formula' in t for t in texts), texts)
            f = CA.check_f000(st)
            self.assertEqual(len(f), 1); self.assertIn('F(000) 40 in the .cif vs 29 electrons from the sites', f[0]['text'])
            # an electron-diffraction refinement: its F(000) is no count of electrons, and it has no X-ray transmission
            for tag in ("_diffrn_radiation_probe electron", "_diffrn_radiation_type electron", "_diffrn_radiation_wavelength 0.0251"):
                p2 = os.path.join(tmp, 'e.cif')
                with open(p2, 'w', encoding='utf-8') as fh:
                    fh.write(CIF.replace('_exptl_crystal_F_000 40', '_exptl_crystal_F_000 12.3\n' + tag))
                se = B.Structure(p2)
                self.assertTrue(CA.electron_data(se), tag); self.assertEqual(CA.check_f000(se), [], tag)
            self.assertFalse(CA.electron_data(st))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Mu(unittest.TestCase):
    def test_mu_from_the_sites_at_mo_ka(self):
        tmp = tempfile.mkdtemp(prefix='cifmu_')
        try:
            path = os.path.join(tmp, 'm.cif')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(CIF.replace('_exptl_absorpt_coefficient_mu 1.234\n', '_exptl_absorpt_coefficient_mu 1.234\n_diffrn_radiation_wavelength 0.71073\n'))
            st = B.Structure(path)
            mu, missing = CA.mu_from_sites(st)
            self.assertEqual(missing, []); self.assertAlmostEqual(mu, 0.0457, places=3)         # Mg O2 H in 512 Å³: (24.305·4.06 + 2·15.999·1.31 + 1.008·0.373) / (N_A · V)
            recs = CA.check_mu(st)
            self.assertEqual(len(recs), 1); self.assertIn('μ 1.234 mm⁻¹ in the .cif vs 0.046 from the sites at Mo Kα', recs[0]['text'])
            self.assertEqual(CA.mu_from_sites(st, lam=1.5418), (None, []))                        # the table is Mo Kα's: another radiation is not judged
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
