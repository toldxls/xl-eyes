"""pxrd_review.paper_extract — the composition check's LINES: which are findings and which are notes.

A line of the paper checks is read twice, by `proposal.is_flag` (a Word comment in the proposal copy) and by
`review_gui._calc_kind` (a red line in the Manuscript window). Both know a finding by its words, so every line
that is a doubt, a note or information carries a mark (`paper_extract.note_grade`) and both must grade it the
same. The fixtures are synthetic: an invented mineral, wt% computed from its formula.

    python3 -m unittest tests.test_paper_formula_lines -v
"""
import re, unittest

from pxrd_review import paper_extract as PE, epma as EP, proposal as PR
from pxrd_review.gui import review_gui as G

BASE = {'SiO2': 3.01, 'Al2O3': 2.95, 'Fe2O3': 0.06, 'CaO': 1.98}        # cations per formula unit of 'testite'
FORMULA = 'Ca1.98Al2.95Fe0.06Si3.01O12.5'
TYPO = 'Ca1.68Al2.95Fe0.06Si3.01O12.5'                                   # Ca 1.98 mistyped


def wt_from(cations, total=98.0):
    """{'SiO2': cations pfu, …} -> wt% scaled to `total`."""
    raw = {c: n / EP.parse_constituent(c).n_cat * EP.parse_constituent(c).mw for c, n in cations.items()}
    k = total / sum(raw.values())
    return {c: round(v * k, 2) for c, v in raw.items()}


def mk_ex(wt, basis=('O', 12.5), apfu=None, header='Constituent wt% Range SD', ranges=None, total=None, name='testite', sentence='', **table):
    rows = [{'constituent': c, 'mean': v, 'range': (ranges or {}).get(c), 'sd': None, 'standard': None, 'all': [v]} for c, v in wt.items()]
    e = {'rows': rows, 'total': round(sum(wt.values()), 2) if total is None else total, 'header': header, 'page': 3,
         'caption': 'Table 1. Chemical composition (wt%)', 'apfu': apfu or {}}
    e.update(table)
    return {'epma': e, 'basis': basis, 'name': name, 'basis_sentence': sentence, 'method': {}, 'pxrd': {'obs': 0, 'calc': 0}}


def text_of(formula=FORMULA, basis='12.5 O', before='Testite is new. ', after=' Other text.'):
    return '%sThe empirical formula calculated on the basis of %s is %s.%s' % (before, basis, formula, after)


def both(line):
    """How the two readers grade one line of the checks, as they are handed it: (Manuscript window, proposal report)."""
    s = line.strip(); head = not line.startswith('  ')
    return G._calc_kind(s, head), (not head) and PR.is_flag(s)


# the forms a FINDING of the composition check takes — everything else it prints under its head is a note
FINDING_FORMS = [r"^[A-Z][a-z]?: paper \d+\.\d+, from the paper's own wt%",
                 r'wt% in the table vs [\d.]+ that both the printed total',
                 r'^the formula in the abstract does not agree with the one the table reproduces',
                 r'the wt% and the apfu column disagree with each other on',
                 r'^the paper states its formula is calculated on .+, but every coefficient follows from']


class _Base(unittest.TestCase):
    def setUp(self):
        self._species = PE.species_record
        PE.species_record = lambda name: None                     # no species cache in a unit test
        self.wt = wt_from(BASE)

    def tearDown(self):
        PE.species_record = self._species

    def comp(self, ex, text):
        c = PE.check_composition(ex, text)
        self.assertIsNotNone(c)
        self.graded(c['lines'])
        return c

    def graded(self, lines):
        """Every line under the head is a finding in one of its known forms, or it carries a note's mark; and the two
        readers agree on every line that is not a finding."""
        for ln in lines:
            s = ln.strip(); gui, flag = both(ln)
            if not ln.startswith('  '):
                self.assertEqual((gui, flag), ('calcinfo', False), ln)                  # a head is never a finding
                continue
            finding = any(re.search(f, s) for f in FINDING_FORMS) and not PE.note_grade(s)
            if finding:
                self.assertEqual(gui, 'calc', ln)
                if not re.search(FINDING_FORMS[0], s):                                  # the bare coefficient line is the window's red line; the report's comment
                    self.assertTrue(flag, ln)                                           # goes to the line that names the two sides (' vs ', 'disagree', 'does not')
            else:
                self.assertEqual((gui, flag), ('calcinfo', False), ln)
                said = s == 'every coefficient of the published formula follows from the published wt%' or "the formula's coefficient is the slip" in s
                self.assertTrue(PE.note_grade(s) or said, 'a note without its mark: ' + ln)   # the verdict, and the block backing a coefficient finding

    def line(self, c, part):
        hits = [l for l in c['lines'] if part in l]
        self.assertEqual(len(hits), 1, (part, c['lines']))
        return hits[0]

    def info(self, c, part):
        ln = self.line(c, part)
        self.assertEqual(both(ln), ('calcinfo', False), ln)
        return ln

    def finding(self, c, part):
        ln = self.line(c, part)
        self.assertEqual(both(ln), ('calc', True), ln)
        return ln


class Marks(unittest.TestCase):
    """The marks themselves, on lines as the checks word them."""
    NOTES = ["H (informational): paper 0.900, from the paper's own wt% 1.978 — hydrate/hydroxyl notation is read approximately",
             'not verifiable: Fe is off by a factor (0.06 vs 0.45) — a multiplier or notation problem in the read, not a coefficient slip',
             'Ca: paper 1.980, from the paper\'s own wt% 1.694 (-0.286) [unverified]',
             '2V is given as 46° vs 81° in different places (information: the paper describes more than one mineral)',
             'charge balance of the empirical formula X: Σ(+) − Σ(−) = -0.57, a quarter of an O or more (information; Ca+2 from the analysis)',
             'table 1: the Pb column sits 0.03–0.08 vu above the set throughout — a parameter set for Pb the tool does not have (5 cells, not counted)',
             'table 1: O8–Na2 is blank — the .cif has that bond at 0.03 vu, under the cutoff most tables print (not a difference)',
             'the stated 13.0 anions apfu less the water the table does not give (H/2 = 0.50): the anhydrous count (information)']
    FINDINGS = ['table 1: Σ for As2/S2 5.48 vs 5.31 from the .cif (parameters: Gagné & Hawthorne 2015)',
                'the formula in the abstract does not agree with the one the table reproduces: Al 2.59 vs 2.95',
                '2V is given as 46° vs 81° in different places',
                'the paper states its formula is calculated on 12.0 anions apfu, but every coefficient follows from 8.0 cations apfu — the stated basis does not reproduce the formula; one of the two is a slip',
                'MgO 44.35 wt% in the table vs 49.35 that both the printed total (99.99) and the formula call for — the rows add to 94.99; with MgO = 49.35 every coefficient of the formula follows (rms 4.1 % → 0.1 %): that one cell is the slip']

    def test_a_marked_line_is_information_to_both_readers(self):
        for s in self.NOTES:
            self.assertTrue(PE.note_grade(s), s)
            self.assertEqual((G._calc_kind(s), PR.is_flag(s)), ('calcinfo', False), s)

    def test_an_unmarked_finding_stays_one_for_both(self):
        for s in self.FINDINGS:
            self.assertFalse(PE.note_grade(s), s)
            self.assertEqual((G._calc_kind(s), PR.is_flag(s)), ('calc', True), s)

    def test_the_mark_is_added_once(self):
        self.assertEqual(PE._note('the table does not give it'), 'the table does not give it (information)')
        for s in self.NOTES:
            self.assertEqual(PE._note(s), s)
        self.assertFalse(PE.note_grade('X (not counted in the stated 6) is a cation'))           # a clause of a sentence, not the set-aside mark


class NoteLines(_Base):
    """Each kind of note the composition check prints, driven from a table and a formula: information to both readers."""

    def test_anhydrous_basis_on_a_formula_that_follows(self):
        c = self.comp(mk_ex(self.wt, basis=('O', 13.0)), text_of('Ca1.98Al2.95Fe0.06Si3.01O12(OH)1.00', '13 anions'))
        self.assertTrue(c['ok'] and c['verified'], c['lines'])
        self.info(c, 'less the water the table does not give')
        self.info(c, 'calculated by the authors, not analysed: H')
        self.assertEqual({both(l) for l in c['lines']}, {('calcinfo', False)})          # a clean reduction: nothing red, no comment

    def test_reading_doubts_set_aside(self):
        c = self.comp(mk_ex(self.wt, ranges={'SiO2': (10.0, 11.0)}), text_of())       # a mean outside its own range, and the formula follows all the same
        self.assertTrue(c['ok'] and c['verified'], c['lines'])
        self.info(c, 'so the doubts about that reading do not carry')
        c = self.comp(mk_ex(self.wt, header='x y z', caption=''), text_of(TYPO))       # an unrecognised header, one coefficient off
        self.info(c, 'do not carry to it')
        self.assertEqual(both(self.line(c, 'Ca: paper 1.680'))[0], 'calc')

    def test_a_formula_on_another_unit_stays_under_the_head(self):
        c = self.comp(mk_ex(self.wt, basis=('O', 13.0)), text_of('Ca2.11Al3.15Fe0.06Si3.21O13.33', '13 O'))
        ln = self.info(c, 'the published coefficients are the replicated ones')
        self.assertTrue(ln.startswith('  '), ln)                                        # flush left it would open a section of its own in the window
        self.assertEqual([l for l in c['lines'] if not l.startswith('  ')], c['lines'][:1])

    def test_hydrogen_is_information(self):
        wt = wt_from(dict(BASE, H2O=1.30), 99.5)
        c = self.comp(mk_ex(wt, basis=('O', 13.0)), text_of('Ca1.98Al2.95Fe0.06Si3.01O12(OH)1.00', '13 anions'))
        self.assertTrue(c['ok'] and c['verified'], c['lines'])
        ln = self.info(c, 'H (informational): paper 1.000')
        self.assertTrue(re.match(r'([A-Z][a-z]?)(?: \(informational\))?:', ln.strip()))     # the prefix the Manuscript window finds the constituent by

    def test_every_doubt_is_information(self):
        extra = wt_from(dict(BASE, MgO=0.20))
        cases = [(mk_ex(extra), text_of(TYPO), 'the formula read does not carry'),                                            # 'does not'
                 (mk_ex(wt_from(dict(BASE, Fe2O3=0.45), 98.5)), text_of(), 'is off by a factor (0.06 vs 0.45)'),               # ' vs '
                 (mk_ex({k: v for k, v in self.wt.items() if k != 'CaO'}, total=98.0), text_of(), 'the table read has no Ca although the formula carries it'),
                 (mk_ex(self.wt, basis=None), text_of('(Ca1.68Al2.95)Σ5.00Fe0.06Si3.01O12.5'), 'the formula did not parse cleanly'),   # '… do not add up'
                 (self.two_columns(), text_of('Ca1.68Al2.65Fe0.06Si3.01O12.5'), 'a residual disagreement there is not evidence')]   # 'disagree'
        for ex, text, part in cases:
            c = self.comp(ex, text)
            self.assertFalse(c['verified'], c['lines'])
            ln = self.info(c, part)
            self.assertTrue(ln.strip().startswith('not verifiable: '), ln)
            self.assertEqual({both(l) for l in c['lines']}, {('calcinfo', False)}, c['lines'])     # with a doubt standing, nothing is a finding

    def test_no_formula_read(self):
        c = PE.check_composition(mk_ex(self.wt), 'Testite is new. No formula is given here.')
        self.graded(c['lines'])
        self.assertIn('[unverified]', c['lines'][0])
        self.info(c, 'takes a form the tool does not read')

    def test_another_formula_in_the_body(self):
        body = ' ' + 'the crystals are small and the grains are intergrown. ' * 90 + 'For the second grain the empirical formula is Ca1.98Al2.59Fe0.06Si3.01O12.5.'
        c = self.comp(mk_ex(self.wt), text_of(after=body))
        self.assertTrue(c['ok'] and c['verified'], c['lines'])
        ln = self.info(c, 'another formula sentence in the body differs')
        self.assertIn('Al 2.59 / 2.95', ln)

    def test_species_lines(self):
        PE.species_record = lambda name: {'formula': 'Ca<sub>2</sub>Al<sub>3</sub>Fe<sup>2+</sup>ZnSi<sub>3</sub>O<sub>12.5</sub>', 'ox': {'Fe': {2}}, 'elements': {'Ca', 'Al', 'Fe', 'Zn', 'Si', 'O'}}
        c = self.comp(mk_ex(self.wt), text_of('Ca1.98Al2.95Fe3+0.06Si3.01O12.5'))
        self.info(c, 'carries Zn, absent from both the wt% table and the formula')
        self.info(c, "Mindat's ideal formula has Fe2+")

    def two_columns(self):
        """A table of two analyses: a relative's first, with its apfu block, and the formula's own in the second column."""
        other = wt_from({'SiO2': 3.00, 'Al2O3': 2.40, 'Fe2O3': 0.60, 'CaO': 2.00}, 99.0)
        ex = mk_ex(other, apfu={'Si': 3.00, 'Al': 2.40, 'Fe': 0.60, 'Ca': 2.00})
        for r in ex['epma']['rows']:
            r['all'] = [r['mean'], self.wt[r['constituent']]]
        return ex

    def test_column_notes(self):
        c = self.comp(self.two_columns(), text_of())
        self.assertTrue(c['ok'], c['lines'])
        self.info(c, 'are column 2 of the table, not the first (mean) column')
        self.assertFalse(any('apfu column' in l for l in c['lines']), c['lines'])       # the block read is the first column's: nothing is said of it


class ApfuColumn(_Base):
    """The paper's own apfu block: what it may vouch for, and when its disagreement is the paper's."""

    def test_a_block_on_another_basis_or_of_another_analysis_is_a_note(self):
        c = self.comp(mk_ex(self.wt, apfu={'Si': 6.02, 'Al': 5.90, 'Fe': 0.12, 'Ca': 3.96}), text_of())     # per 25 O beside a formula per 12.5
        self.assertTrue(c['ok'] and c['verified'], c['lines'])
        ln = self.info(c, 'apfu column reads otherwise than its formula')
        self.assertIn('× 2.00 throughout', ln); self.assertNotIn(' vs ', ln)
        c = self.comp(mk_ex(self.wt, apfu={'Si': 3.00, 'Al': 2.40, 'Fe': 0.60, 'Ca': 2.00}), text_of())     # two coefficients off: another analysis's block
        self.info(c, "the column may be rounded or another sample's")

    def test_one_coefficient_of_the_block_off_is_still_a_note(self):
        # Al on two sites, 1.95 and 1.00, under a formula's Al2.95: the block's first row is what is read — not the paper against itself
        c = self.comp(mk_ex(self.wt, apfu={'Si': 3.01, 'Al': 1.95, 'Fe': 0.06, 'Ca': 1.98}), text_of())
        self.assertTrue(c['ok'] and c['verified'], c['lines'])
        ln = self.info(c, 'apfu column reads otherwise than its formula (Al 1.95 / 2.95)')
        self.assertIn('one coefficient only', ln)
        self.assertEqual({both(l) for l in c['lines']}, {('calcinfo', False)})

    def test_a_partial_block_does_not_vouch_for_what_it_lacks(self):
        part = {'Si': 3.01, 'Al': 2.95, 'Fe': 0.06}
        c = self.comp(mk_ex(self.wt, apfu=part), text_of(TYPO))                        # nothing doubts the table: the Ca finding stands, and the block is not held against the wt%
        self.assertFalse(c['ok']); self.assertTrue(c['verified'])
        self.info(c, 'it holds no Ca')
        self.assertFalse(any('disagree with each other' in l for l in c['lines']), c['lines'])
        extra = wt_from(dict(BASE, MgO=0.20))
        f13 = 'Ca1.68Al2.95Fe0.06Si3.01O13'
        c = self.comp(mk_ex(extra, basis=('O', 13.0), apfu=part), text_of(f13, '13 O'))  # a hard doubt on the table: a block without Ca cannot clear the Ca deviation
        self.assertFalse(c['ok']); self.assertFalse(c['verified'])
        self.info(c, 'it holds no Ca')
        self.assertIn('[unverified]', self.line(c, 'Ca: paper 1.680'))
        # the whole block, agreeing with the formula, still vouches — and then no basis is held against the paper on a reduction that missed
        c = self.comp(mk_ex(extra, basis=('O', 13.0), apfu=dict(part, Ca=1.68), sentence='The empirical formula calculated on the basis of 13 O'), text_of(f13, '13 O'))
        self.assertTrue(c['ok'] and c['verified'] and c['apfu_vouched'], c['lines'])
        self.info(c, "the paper's own apfu column reproduces it (Si, Al, Fe, Ca)")
        self.assertFalse(c['basis_flag'], c['lines'])

    def test_block_against_the_wt_is_a_finding_only_undoubted(self):
        full = {'Si': 3.01, 'Al': 2.95, 'Fe': 0.06, 'Ca': 1.68}
        c = self.comp(mk_ex(self.wt, apfu=full), text_of(TYPO))
        self.finding(c, 'the wt% and the apfu column disagree with each other on Ca')
        # two coefficients off: 'a basis or table-reading problem rather than one slip' stands, and the block's word with it
        c = self.comp(mk_ex(self.wt, apfu=dict(full, Al=2.65)), text_of('Ca1.68Al2.65Fe0.06Si3.01O12.5'))
        self.assertFalse(c['verified'], c['lines'])
        ln = self.info(c, 'the wt% and the apfu column disagree with each other on Ca, Al')
        self.assertTrue(ln.endswith('[unverified]'), ln)


class OtherTable(_Base):
    def test_a_switch_takes_the_whole_table(self):
        other = wt_from({'SiO2': 2.0, 'Al2O3': 2.0, 'CaO': 1.0, 'Na2O': 0.2, 'K2O': 0.1, 'MgO': 0.1}, 99.0)   # an intergrown phase, read first, with its own apfu block
        ex = mk_ex(other, apfu={'Si': 2.00, 'Al': 2.00, 'Ca': 1.00, 'Na': 0.20, 'K': 0.10, 'Mg': 0.10}, total_other=97.0, o_eq=1.5)
        own = mk_ex(self.wt, apfu={'Si': 3.01, 'Al': 2.95, 'Fe': 0.06, 'Ca': 1.98})['epma']
        ex['epma']['candidates'] = [dict(own, page=5)]
        c = self.comp(ex, text_of())
        self.assertTrue(c['ok'] and c['verified'], c['lines'])
        self.info(c, 'table on page 5 reproduces the formula')
        self.assertFalse(any('apfu column' in l for l in c['lines']), c['lines'])       # the first table's block says nothing about this one
        self.assertEqual({both(l) for l in c['lines']}, {('calcinfo', False)})


class FormulaForms(_Base):
    def test_a_sigma_printed_as_S(self):
        c = self.comp(mk_ex(self.wt), text_of('Ca1.98Al2.95Fe0.06 S3.01Si3.01O12.5'))    # 'Σ3.01' reaches the text as ' S3.01'; the table has no sulfur
        self.assertTrue(c['ok'] and c['verified'], c['lines'])
        self.assertFalse(any('S:' in l or 'has no S' in l for l in c['lines']), c['lines'])

    def test_a_grouped_REE_with_yttrium(self):
        cat = {'CaO': 0.48, 'La2O3': 0.12, 'Ce2O3': 0.22, 'Nd2O3': 0.08, 'Y2O3': 0.10, 'TiO2': 1.98, 'Nb2O5': 0.02}
        f = '(Ca0.48REE0.52)Σ1.00(Ti1.98Nb0.02)Σ2.00O5.27'
        ex = lambda cations: mk_ex(wt_from(cations, 99.2), basis=('element', 'Ti+Nb', 2.0))
        c = self.comp(ex(cat), text_of(f, '2 Ti + Nb'))                                 # REE = the lanthanides and Y: the table's Y2O3 belongs to the group
        self.assertTrue(c['ok'] and c['verified'], c['lines'])
        self.info(c, "Y2O3 of the table counted in the formula's grouped REE")
        c = self.comp(ex(dict(cat, Ce2O3=0.32, Y2O3=0.0001)), text_of(f, '2 Ti + Nb'))  # the lanthanides alone carry it: Y stays out, nothing is said
        self.assertTrue(c['ok'], c['lines']); self.assertFalse(any('grouped REE' in l for l in c['lines']), c['lines'])
        c = self.comp(ex(cat), text_of('(Ca0.48REE0.42Y0.10)Σ1.00(Ti1.98Nb0.02)Σ2.00O5.27', '2 Ti + Nb'))   # Y written on its own: never folded
        self.assertTrue(c['ok'], c['lines']); self.assertFalse(any('grouped REE' in l for l in c['lines']), c['lines'])
        # the group short, Y in the table, and the fold does not settle it (Ca is off too): a doubt, never 'Ce is the slip'
        c = self.comp(ex(dict(cat, CaO=0.60)), text_of(f, '2 Ti + Nb'))
        self.assertFalse(c['verified'], c['lines'])
        self.info(c, 'whether the group counts it is not stated')
        self.assertIn("Ce stands for the formula's grouped REE", self.line(c, 'Ce: paper 0.520'))


class TwoFormulas(_Base):
    ABSTRACT = 'Abstract. Testite, ideally Ca2Al3Si3O12.5, is a new mineral. Crystals are colourless prisms. Cleavage is perfect. The empirical formula is Ca1.98Al2.59Fe0.06Si3.01O12.5. '
    FILL = 'The new mineral was found in 2020 and is described here. ' * 20

    def test_abstract_against_body_in_ordinary_prose(self):
        body = 'Chemical composition. Analytical data are given in Table 1. Water was not determined. The empirical formula calculated on the basis of 12.5 O is %s.' % FORMULA
        c = self.comp(mk_ex(self.wt), self.ABSTRACT + self.FILL + body)
        self.assertFalse(c['ok'])
        self.finding(c, 'the formula in the abstract does not agree with the one the table reproduces: Al 2.59 vs 2.95')

    def test_the_same_formula_on_another_unit_is_a_note(self):
        a = self.ABSTRACT.replace('Ca1.98Al2.59Fe0.06Si3.01O12.5', 'Ca3.96Al5.90Fe0.12Si6.02O25')      # the doubled unit: every coefficient × 2 — it follows from the table too
        body = 'Chemical composition. Analytical data are given in Table 1. The empirical formula calculated on the basis of 12.5 O is %s.' % FORMULA
        c = self.comp(mk_ex(self.wt), a + self.FILL + body)
        self.assertTrue(c['ok'] and c['verified'], c['lines'])
        self.info(c, 'another formula sentence in the body differs')

    def test_two_tagged_samples_are_not_one_paper_against_itself(self):
        a = self.ABSTRACT.replace('The empirical formula is', 'The empirical formula of testite (FR) is')
        body = 'Chemical composition. The empirical formula of testite (NM) calculated on the basis of 12.5 O is %s.' % FORMULA
        c = self.comp(mk_ex(self.wt), a + self.FILL + body)
        self.assertTrue(c['ok'], c['lines'])
        self.assertFalse(any('abstract' in l for l in c['lines']), c['lines'])
        self.assertEqual(PE.sample_hints('Crystals are colourless. Water was not determined. The empirical formula of testite')['tags'], [])
        self.assertIn('Crystals', PE.sample_hints('Crystals are colourless. The empirical formula of testite')['codes'])   # still offered as a column heading


class Attribution(unittest.TestCase):
    def test_the_owner_of_a_formula_is_the_subject(self):
        own = ['The mineral is associated with calcite and has the empirical formula Ca1.98',
               'Electron-microprobe analysis of grains in the dolomite matrix gave the empirical formula Ca1.98',
               'Grains in the dolomite-ankerite matrix gave the empirical formula Ca1.98',
               'Chemical analysis is given in Table 2; the empirical formula']
        for s in own:
            self.assertEqual(PE._attributed_to(s), '', s)
        for s, who in (('x. The empirical formula of otherite is Ca', 'otherite'), ('whereas otherite has the empirical formula', 'otherite'),
                       ('The associated otherite-(Ce) (sample 2) gave the formula', 'otherite-(ce)'), ('Ferro-otherite has the empirical formula', 'ferro-otherite'),
                       ('x. Otherite, which occurs with calcite, has the empirical formula', 'otherite'), ('coexisting otherite from the dump has the formula', 'otherite'),
                       ('The crystals of otherite have the empirical formula', 'otherite'), ('Testite is the Mn analogue of otherite, with the empirical formula', 'testite'),
                       ('It is intergrown with otherite with the empirical formula', 'otherite'), ('It is associated with otherite, which has the formula', 'otherite'),
                       ('Otherite is common and has the formula', 'otherite'), ('the associated otherite, analysed in the same run, gave the formula', 'otherite')):
            self.assertEqual(PE._attributed_to(s), who, s)

    def test_the_papers_own_formula_is_kept(self):
        t = 'Testite is new. Electron-microprobe analysis of grains in the dolomite matrix gave the empirical formula %s, calculated on the basis of 12.5 O.' % FORMULA
        self.assertEqual([f[0] for f in PE._formulas(t, 'testite')], [FORMULA])
        t = 'Testite is new. The associated otherite has the empirical formula %s, calculated on the basis of 12.5 O.' % FORMULA
        self.assertEqual(PE._formulas(t, 'testite'), [])
        t = 'Ferro-testite is new. Ferro-testite has the empirical formula %s.' % FORMULA
        self.assertEqual(len(PE._formulas(t, 'ferro-testite')), 1); self.assertEqual(len(PE._formulas(t, 'testite')), 1)


class Manuscript(unittest.TestCase):
    """The same through a manuscript .docx and the proposal review: a note is never written as a Word comment."""

    def _docx(self, path, wt, formula_sentence, more=()):
        import docx
        d = docx.Document()
        d.add_paragraph('Testite, a new mineral from Nowhere')
        d.add_paragraph('Abstract. Testite, ideally Ca2Al3Si3O12(OH), is a new mineral. Testite forms colourless prisms.')
        d.add_paragraph('Chemical composition. Testite was analysed by electron microprobe (Table 1). ' + formula_sentence)
        for p_ in more:
            d.add_paragraph(p_)
        d.add_paragraph('Table 1. Chemical composition of testite (wt%).')
        t = d.add_table(rows=1, cols=2); t.rows[0].cells[0].text = 'Constituent'; t.rows[0].cells[1].text = 'Mean wt%'
        for c, v in list(wt.items()) + [('Total', sum(wt.values()))]:
            r = t.add_row().cells; r[0].text = c; r[1].text = '%.2f' % v
        d.save(path)

    def test_notes_and_doubts_are_not_comments(self):
        try:
            import docx  # noqa: F401
        except ImportError:
            self.skipTest('python-docx not installed')
        import os, shutil, tempfile
        species = PE.species_record; PE.species_record = lambda name: None
        tmp = tempfile.mkdtemp(prefix='formula_lines_')
        try:
            cases = {
                # a clean reduction on the anhydrous count; '0.50' stands elsewhere in the text, where a comment would land
                'anhydrous': (wt_from(BASE), 'H2O was not determined. The empirical formula of testite calculated on the basis of 13 anions is Ca1.98Al2.95Fe0.06Si3.01O12(OH)1.00.',
                              ['Crystals are up to 0.50 mm long.'], 'the anhydrous count'),
                # a doubt that quotes two numbers of the manuscript
                'factor': (wt_from(dict(BASE, Fe2O3=0.45), 98.5), 'The empirical formula of testite calculated on the basis of 12.5 O is %s.' % FORMULA, [], 'off by a factor'),
                # hydrogen, read approximately
                'water': (wt_from(dict(BASE, H2O=1.30), 99.5), 'H2O was determined by TGA. The empirical formula of testite calculated on the basis of 13 anions is Ca1.98Al2.95Fe0.06Si3.01O12(OH)1.00.',
                          [], 'H (informational)')}
            for tag, (wt, sentence, more, part) in cases.items():
                path = os.path.join(tmp, tag + '_testite.docx'); self._docx(path, wt, sentence, more)
                chk = PE.check_paper(path, None, out_dir=None)
                comp = [l for l in chk['composition']['lines']]
                self.assertTrue(any(part in l for l in comp), (tag, comp))
                for ln in comp:
                    self.assertEqual(both(ln), ('calcinfo', False), (tag, ln))
                out = PR.review(path, out_dir=os.path.join(tmp, 'out_' + tag), quiet=True)
                self.assertEqual([f[0] for f in out['flags'] if any(f[0] == l.strip() for l in comp)], [], tag)
                self.assertEqual(out['comments'], 0, (tag, out['flags']))
        finally:
            PE.species_record = species
            shutil.rmtree(tmp, ignore_errors=True)


class Findings(_Base):
    """The controls: what the paper gets wrong is still a finding for both readers."""

    def test_a_coefficient_the_table_does_not_give(self):
        c = self.comp(mk_ex(self.wt), text_of(TYPO))
        self.assertFalse(c['ok']); self.assertTrue(c['verified'])
        ln = self.line(c, 'Ca: paper 1.680')
        self.assertFalse(PE.note_grade(ln)); self.assertEqual(G._calc_kind(ln.strip()), 'calc')

    def test_a_slipped_cell_the_total_names(self):
        wt = dict(self.wt, CaO=round(self.wt['CaO'] - 5.0, 2))                         # one cell mistyped under the printed total
        c = self.comp(mk_ex(wt, total=98.0), text_of())
        self.assertTrue(c['slip'] and c['slip'][0] == 'CaO', c['lines'])
        self.finding(c, 'that one cell is the slip')


if __name__ == '__main__':
    unittest.main()
