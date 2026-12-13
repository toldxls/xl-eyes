"""pxrd_review.paper_extract — the analytical-table reader, on pages of typeset lines built by hand: the
row walker (values, their s.d. and their x), the caption's extent, the source legend under a comparison
table, the Total row in Russian, dashes in value cells, statistics rows, an element printed twice.

    python3 -m unittest tests.test_paper_table_reader -v
"""
import unittest

from pxrd_review import paper_extract as PE

CW = 5.0          # a character's width, pt
SP = 2.5          # a word space


def _word(x, y, t):
    return (float(x), y - 8.0, x + CW * len(t), y + 2.0, t)


def _line(y, *cells):
    """One typeset line in the shape `paper_extract._pages` returns: each (x, text) is a run of words set a
    word space apart from x on — a table cell, or a line of prose."""
    ws = []
    for x, text in cells:
        for tok in text.split():
            ws.append(_word(x, y, tok)); x += CW * len(tok) + SP
    return {'y': float(y), 'top': y - 8.0, 'bot': y + 2.0, 'w': sorted(ws, key=lambda w: w[0])}


def _table(y0, xs, rows, dy=12):
    return [_line(y0 + dy * k, *[(x, c) for x, c in zip(xs, r) if c]) for k, r in enumerate(rows)]


class _Pages(unittest.TestCase):
    """The reader on hand-built pages: `_pages` and the document text are stood in for."""

    def read(self, lines, name='testite', text=''):
        saved = PE._pages, PE.text_of
        PE._pages = lambda _pdf, **kw: [list(lines)]
        PE.text_of = lambda _pdf: text
        self.addCleanup(lambda: (setattr(PE, '_pages', saved[0]), setattr(PE, 'text_of', saved[1])))
        return PE.epma_table('x.pdf', name)

    @staticmethod
    def means(e):
        return {r['constituent']: r['mean'] for r in e['rows']}


X4 = (60, 160, 230, 330)
BODY = [['SiO2', '30.00', '29.50–30.50', '0.31'], ['Al2O3', '20.00', '19.50–20.50', '0.22'], ['CaO', '40.00', '39.50–40.50', '0.35'],
        ['Na2O', '2.45', '2.40–2.60', '0.05'], ['H2O', '7.55', '7.40–7.70', '0.08'], ['Total', '100.00', None, None]]
MEANS = {'SiO2': 30.0, 'Al2O3': 20.0, 'CaO': 40.0, 'Na2O': 2.45, 'H2O': 7.55}


class EntriesAndWords(unittest.TestCase):
    """A row's entries do not pair with its words: a value with its s.d. is two entries of one word, a spaced range one of three."""

    def test_numbers_says_which_token_each_entry_came_from(self):
        self.assertEqual(PE._numbers(['38.23(58)', '37.5–39.1'], ix=True), [('num', 38.23, 0), ('esd', 0.58, 0), ('range', (37.5, 39.1), 1)])
        self.assertEqual(PE._numbers(['1.20', '–', '3.40', '0.5'], ix=True), [('range', (1.2, 3.4), 2), ('num', 0.5, 3)])
        self.assertEqual(PE._numbers(['38.23(58)', '37.5–39.1']), [('num', 38.23), ('esd', 0.58), ('range', (37.5, 39.1))])   # the pairs, as before

    def test_a_range_after_a_value_with_its_sd_is_kept(self):
        ws = _line(100, (60, 'SiO2'), (160, '38.23(58)'), (260, '37.5–39.1'))['w']
        self.assertEqual(PE._row_at(ws, None)[2], [('num', 38.23), ('esd', 0.58), ('range', (37.5, 39.1))])

    def test_every_column_of_bracketed_values_is_kept(self):
        ws = _line(100, (60, 'SiO2'), (160, '38.23(58)'), (260, '37.10(40)'), (360, '36.50(30)'), (440, 'quartz'))['w']
        c, kind, vals, x0, xs = PE._row_at(ws, None, True)
        self.assertEqual([v for k, v in vals if k == 'num'], [38.23, 37.10, 36.50])
        self.assertEqual(vals[-1], ('text', 'quartz'))                                   # and the standard's name after them
        self.assertEqual(len(xs), len(vals))
        self.assertEqual([round(x) for (k, _), x in zip(vals, xs) if k == 'num'], [182, 282, 382])   # each value's own word

    def test_the_fourth_analysis_of_a_range_value_apfu_table(self):
        cells = [(60, 'SiO2')]
        for q, (rng, v, a) in enumerate((('30.10–30.90', '30.50(21)', '3.010'), ('31.20–31.80', '31.50(15)', '3.020'),
                                         ('32.05–32.95', '32.50(24)', '3.030'), ('33.10–33.90', '33.50(31)', '3.040'))):
            cells += [(100 + 150 * q, rng), (165 + 150 * q, v), (220 + 150 * q, a)]
        vals = PE._row_at(_line(100, *cells)['w'], None)[2]
        self.assertEqual([v for k, v in vals if k == 'num'], [30.5, 3.01, 31.5, 3.02, 32.5, 3.03, 33.5, 3.04])


class ValuesAndTheirColumns(_Pages):
    """`xs` holds one x per entry of `all`, from the same cells — the columns of `all` are found by it."""

    def two_minerals(self, prose):
        tab = [['Table 1. Chemical composition (wt%).', None, None], ['Constituent', 'testite', 'otherite'], ['SiO2', '30.00', '45.00'], ['Al2O3', '20.00', '10.00'],
               ['CaO', '40.00', '25.00'], ['Na2O', '2.45', '12.00'], ['H2O', '7.55', '8.00'], ['Total', '100.00', '100.00']]
        lines = []
        for k in range(max(len(prose), len(tab))):
            cells = [(40, prose[k])] if k < len(prose) else []
            cells += [(x, c) for x, c in zip((320, 400, 480), tab[k] if k < len(tab) else ()) if c]
            lines.append(_line(100 + 12 * k, *cells))
        return self.read(lines)

    def test_numbers_of_the_facing_page_column_are_no_cells(self):
        e = self.two_minerals(['The crystals are up to 0.5 mm across and', 'occur in a vein about 12 cm wide. The', 'density by flotation is 3.45 g/cm3',
                               'and the hardness is close to 4 on the', 'Mohs scale; cleavage was not seen in', 'any of the 25 grains examined under', 'the microscope.'])
        self.assertEqual(self.means(e), MEANS)
        for r in e['rows_all']:
            self.assertEqual(len(r['xs']), len(r['all']), r)
            self.assertTrue(all(x > 320 for x in r['xs']), r)                            # right of the label column, every one
        own = PE.headline_columns(e, 'testite', {})
        self.assertEqual(own[0][0], MEANS)                                               # the column under its own name, whatever the prose beside it holds
        self.assertEqual(PE.headline_columns(e, 'otherite', {})[0][0], {'SiO2': 45.0, 'Al2O3': 10.0, 'CaO': 25.0, 'Na2O': 12.0, 'H2O': 8.0})

    def test_a_range_set_as_three_words_takes_no_place_in_the_columns(self):
        rows = [[c, m, lo, '–', hi, sd, idl] for c, m, lo, hi, sd, idl in (('SiO2', '30.00', '29.50', '30.50', '0.31', '30.10'), ('Al2O3', '20.00', '19.50', '20.50', '0.22', '20.20'),
                                                                        ('CaO', '40.00', '39.50', '40.50', '0.35', '39.90'), ('H2O', '10.00', '9.90', '10.10', '0.08', '9.80'))]
        lines = [_line(88, (60, 'Table 1. Chemical composition (wt%) of testite.'))] + \
            _table(100, (60, 160, 230, 262, 274, 330, 400), [['Constituent', 'Mean', 'Range', None, None, 'S.D.', 'Ideal']] + rows + [['Total', '100.00', None, None, None, None, '100.00']])
        e = self.read(lines)
        for r in e['rows_all']:
            self.assertEqual(r['range'], (float(r['range'][0]), float(r['range'][1])))
            self.assertEqual(len(r['all']), 3); self.assertEqual(len(r['xs']), 3, r)       # mean, s.d., ideal — each under its header
            self.assertTrue(all(abs(x - h) < 15 for x, h in zip(r['xs'], (170, 340, 412))), r)


class CaptionWordsHeadNoColumn(_Pages):
    """A caption is a sentence: the column that happens to stand under one of its words is not headed by it."""

    CAP1 = 'Table 1. Chemical composition (wt%) of testite from the type locality: twelve spots'

    def test_mean_in_the_second_line_of_the_caption(self):
        # '… deviation follows the mean and its range.' with 'mean' over the S.D. column
        lines = [_line(76, (60, self.CAP1)), _line(88, (60, 'were analysed; the estimated standard deviation follows the mean and its range.'))] + \
            _table(100, X4, [[None, 'wt%', 'Range', 'S.D.']] + BODY)
        self.assertTrue(any(w[4] == 'mean' and abs((w[0] + w[2]) / 2 - 340) < 22 for w in lines[1]['w']))     # the fixture: the word does stand over that column
        e = self.read(lines)
        self.assertEqual(self.means(e), MEANS); self.assertEqual(e['total'], 100.0)
        self.assertNotIn('mean', [t for t, _ in e['head_cells']])

    def test_the_unit_in_the_second_line_of_the_caption(self):
        lines = [_line(76, (60, self.CAP1)), _line(88, (60, 'were analysed; the standard deviations stand beside each range, wt%'))] + \
            _table(100, X4, [[None, 'Mean_', 'Range', 'S.D.']] + BODY)
        self.assertEqual(self.means(self.read(lines)), MEANS)

    def test_holotype_in_the_caption_names_no_numbered_column(self):
        spots = [['Constituent', '1', '2', '3', '4'], ['SiO2', '28.00', '30.00', '31.00', '31.00'], ['Al2O3', '22.00', '20.00', '19.00', '19.00'], ['CaO', '40.00', '40.00', '40.00', '40.00'],
                 ['Na2O', '2.45', '2.45', '2.45', '2.45'], ['H2O', '7.55', '7.55', '7.55', '7.55'], ['Total', '100.00', '100.00', '100.00', '100.00']]
        lines = [_line(88, (60, 'Table 1. Composition (wt%) of testite: spot analyses of the holotype grain.'))] + _table(100, (60, 150, 210, 270, 330), spots)
        self.assertTrue(any(w[4] == 'holotype' and abs((w[0] + w[2]) / 2 - 342) < 30 for w in lines[0]['w']))   # the fixture: the word stands over column 4
        self.assertEqual(self.means(self.read(lines)), MEANS)                             # the four spots averaged, not the one under the word
        # a header line that says it still does
        lines = [_line(76, (60, 'Table 1. Chemical composition (wt%) of testite and its relatives.')), _line(88, (262, '(holotype)'))] + _table(100, (60, 150, 210, 270, 330), spots)
        self.assertEqual(self.means(self.read(lines))['SiO2'], 31.0)

    def test_the_mineral_named_in_the_caption_over_another_column(self):
        lines = [_line(76, (60, 'Table 1. Chemical composition (wt%) of the two new minerals of the Test mine and')),
                 _line(88, (60, 'their totals; the data given for otherite precede those of testite in the text.'))] + \
            _table(100, (60, 160, 330), [['Constituent', 'testite', 'otherite'], ['SiO2', '30.00', '45.00'], ['Al2O3', '20.00', '10.00'], ['CaO', '40.00', '25.00'],
                                         ['Na2O', '2.45', '12.00'], ['H2O', '7.55', '8.00'], ['Total', '100.00', '100.00']])
        self.assertTrue(any(w[4] == 'testite' and abs((w[0] + w[2]) / 2 - 342) < 30 for w in lines[1]['w']))  # the fixture: the name stands over otherite's column
        e = self.read(lines)
        self.assertEqual(PE.headline_columns(e, 'testite', {})[0][0], MEANS)

    def test_the_extent_of_a_caption(self):
        cap = [_line(76, (60, self.CAP1)), _line(88, (60, 'were analysed, and their mean is given with its range.'))]
        head = _line(100, (60, 'Constituent'), (160, 'Mean (n = 12)'), (230, 'Range'), (330, 'S.D.'))
        row = _line(112, (60, 'SiO2'), (160, '30.00'))
        got = PE._caption_words(cap + [head, row], 3, x_col=60.0)
        self.assertEqual(sorted(got), [0, 1]); self.assertEqual(len(got[1]), len(cap[1]['w']))
        self.assertEqual(sorted(PE._caption_words(cap + [head, row], 3, wraps=False)), [0])               # a manuscript's caption is one paragraph
        # a short last line ('were analysed.') is left alone: two words say too little
        self.assertEqual(sorted(PE._caption_words([cap[0], _line(88, (60, 'were analysed.')), head, row], 3, x_col=60.0)), [0])

    def test_a_header_under_a_centred_caption_stays_a_header(self):
        # the caption starts where the header's second cell does: 'Average of 10 analyses' is four words a word space apart — and a header
        cap = _line(70, (132, 'TABLE 1. CHEMICAL COMPOSITION FOR TESTITE (wt.%)'))
        head = _line(88, (42, 'Constituent'), (132, 'Average of 10 analyses'), (276, 'Range'), (370, 'Reference samples'))
        row = _line(102, (42, 'SiO2'), (166, '47.00'), (265, '46.50–47.50'), (360, 'quartz'))
        self.assertEqual(sorted(PE._caption_words([cap, head, row], 2, x_col=42.0)), [0])                 # 'Constituent' stands in the label column, left of the caption
        self.assertEqual(sorted(PE._caption_words([cap, _line(88, (132, 'Average of 10 analyses'), (276, 'Range'), (370, 'Reference samples')), row], 2, x_col=42.0)), [0])   # set off below the caption
        head2 = _line(82, (117, 'Mean (n = 9)'), (216, 'Range'), (291, 'Stand. Dev. (r)'), (399, 'Standard'))
        self.assertEqual(sorted(PE._caption_words([cap, head2, row], 2, x_col=42.0)), [0])                # starts elsewhere, in cells a column apart
        e = self.read([cap, head] + _table(102, (42, 166, 265), [['SiO2', '47.00', '46.50–47.50'], ['Al2O3', '20.00', '19.50–20.50'], ['K2O', '30.00', '29.50–30.50'], ['Total', '97.00', None]]))
        self.assertIn('Average', [t for t, _ in e['head_cells']])


class SourceLegend(_Pages):
    """Numbers keyed to sources under a numbered-column table make it a literature comparison; a figure cited in the text below does not."""

    SPOTS = [['Constituent', '1', '2', '3', '4'], ['SiO2', '28.00', '30.00', '31.00', '31.00'], ['Al2O3', '22.00', '20.00', '19.00', '19.00'], ['CaO', '40.00', '40.00', '40.00', '40.00'],
             ['Na2O', '2.45', '2.45', '2.45', '2.45'], ['H2O', '7.55', '7.55', '7.55', '7.55'], ['Total', '100.00', '100.00', '100.00', '100.00']]

    def page(self, *tail):
        lines = [_line(88, (60, 'Table 1. Chemical composition (wt%) of testite: four spot analyses.'))] + _table(100, (60, 150, 210, 270, 330), self.SPOTS)
        return lines + [_line(200 + 12 * k, (60, t)) for k, t in enumerate(tail)]

    def test_figures_cited_in_the_text_below_are_no_legend(self):
        ints = [1, 2, 3, 4]
        prose = 'Testite forms colourless plates on quartz (Fig. 2) like those that Smith et al. (2001) described from the same vein. ' \
                'Its Raman spectrum (Fig. 3) resembles the one given by Jones (2005) for the related sulfate.'
        self.assertEqual(PE._source_keys(prose, ints), {})
        self.assertEqual(PE._source_keys('Data were collected at 293 K. 3 crystals were tried, as in Brown (2010). The structure was solved (Sheldrick 2015); 2 domains were refined as in Jones (2005).', ints), {})
        self.assertEqual(self.means(self.read(self.page(*[prose[:95], prose[95:]]))), MEANS)             # the spots averaged, not column 1 alone

    def test_the_forms_of_a_legend(self):
        ints = [1, 2, 3, 4]
        self.assertEqual(sorted(PE._source_keys('1 = this study. 2 = Smith et al. (2001). 3 = Jones (2005). 4 = Brown and Green (1999).', ints)), ints)
        self.assertEqual(sorted(PE._source_keys('2 Smith et al. (1966). Wet chemical analysis. 3 Jones et al. (2004). EMP analysis of Na, Ca, Fe. 4 Brown and Green (1999). SIMS.', ints)), [2, 3, 4])
        self.assertEqual(sorted(PE._source_keys('1 this study; 2 Smith (2001); 3 – pale pink crystal (Jones et al. 1998)', ints)), [1, 2, 3])
        self.assertEqual(sorted(PE._source_keys('See Fig. 4 – after Smith (2001). 1 = this study; 2 = Jones (2005).', ints)), [1, 2])   # the legend after a figure reference is still read
        e = self.read(self.page('1 = Smith et al. (2001). 2 = this study. 3 = Jones (2005). 4 = Brown and Green (1999).'))
        self.assertEqual(self.means(e)['SiO2'], 30.0); self.assertEqual(self.means(e)['Al2O3'], 20.0)    # column 2, the paper's own


class CyrillicTotal(_Pages):
    def test_the_word_is_a_total(self):
        self.assertEqual(PE._constituent_ok('Сумма'), ('Сумма', 'total'))
        self.assertEqual(PE._constituent_ok('Итого'), ('Итого', 'total'))
        self.assertEqual(PE._constituent_ok('Сумма:'), ('Сумма', 'total'))
        self.assertEqual(PE._constituent_ok('Na2О')[0], 'Na2O')                           # the Cyrillic lookalikes of a constituent are still translated

    def test_a_russian_table_ends_at_its_total(self):
        for word in ('Total', 'Сумма', 'Итого'):
            lines = [_line(88, (60, 'Таблица 1. Химический состав (мас.%) тестита.'))] + _table(100, (60, 160, 230), [
                ['Компонент', 'Среднее', 'Пределы'], ['SiO2', '30.00', '29.50–30.50'], ['Al2O3', '20.00', '19.50–20.50'], ['CaO', '40.00', '39.50–40.50'], ['SO3', '10.00', '9.50–10.50'],
                [word, '100.00', None], ['Si', '1.02', None], ['Al', '0.80', None], ['Ca', '1.45', None], ['S', '0.25', None]])
            e = self.read(lines, name='тестит')
            self.assertEqual(e['total'], 100.0, word)
            self.assertEqual(self.means(e), {'SiO2': 30.0, 'Al2O3': 20.0, 'CaO': 40.0, 'SO3': 10.0}, word)   # 'S 0.25' is atoms per formula unit
            self.assertEqual(e['apfu'], {'Si': 1.02, 'Al': 0.8, 'Ca': 1.45, 'S': 0.25}, word)


class DashesInCells(_Pages):
    """A negative value is set with whichever dash the journal has; a dash alone is an empty cell."""

    def test_the_value_of_a_cell(self):
        for d in ('-', '−', '–'):
            self.assertEqual(PE._cell_value(d + '0.02'), -0.02)
        self.assertEqual(PE._cell_value('29(3)'), 29.0); self.assertEqual(PE._cell_value('(13.16)'), 13.16)
        self.assertIsNone(PE._cell_value('–')); self.assertIsNone(PE._cell_value('n.d.'))

    def spots(self, neg):
        return [_line(88, (60, 'Table 1. Chemical composition (wt%) of testite: four spot analyses.'))] + _table(100, (60, 150, 210, 270, 330), [
            ['Constituent', '1', '2', '3', '4'], ['SiO2', '28.00', '30.00', '31.00', '31.00'], ['Al2O3', '22.00', '20.00', '19.00', '19.00'], ['CaO', '40.00', '40.00', '40.00', '40.00'],
            ['Na2O', '2.45', '2.45', '2.45', '2.45'], ['F', '0.03', neg, '0.05', '0.02'], ['H2O', '7.55', '7.55', '7.55', '7.55'], ['Total', '100.03', '99.98', '100.05', '100.02']])

    def test_a_negative_spot_under_numbered_columns(self):
        for d in ('−', '–', '-'):
            e = self.read(self.spots(d + '0.02'))
            self.assertEqual(self.means(e), dict(MEANS, F=0.02), d); self.assertEqual(e['total'], 100.02)

    def test_a_negative_mean_under_the_mean_column(self):
        lines = [_line(88, (60, 'Table 1. Chemical composition (wt%) of testite.'))] + _table(100, (60, 150, 210, 270, 330), [
            [None, 'Mean', 'Min', 'Max', 'S.D.'], ['SiO2', '30.00', '29.50', '30.50', '0.31'], ['CaO', '60.00', '59.50', '60.50', '0.35'], ['F', '–0.02', '–0.05', '0.03', '0.02'],
            ['H2O', '10.00', '9.90', '10.10', '0.08'], ['Total', '99.98', None, None, None]])
        e = self.read(lines)
        self.assertEqual(self.means(e), {'SiO2': 30.0, 'CaO': 60.0, 'F': -0.02, 'H2O': 10.0}); self.assertEqual(e['total'], 99.98)

    def test_the_own_column_prints_no_total(self):
        def keyed(total):
            return [_line(88, (60, 'Table 1. Chemical composition (wt%) of testite and related minerals.'))] + _table(100, (60, 150, 210, 270, 330), [
                ['Constituent', '1', '2', '3', '4'], ['SiO2', '28.00', '30.00', '31.00', '31.00'], ['Al2O3', '22.00', '20.00', '19.00', '19.00'], ['CaO', '40.00', '40.00', '40.00', '40.00'],
                ['H2O', '7.55', '7.55', '7.55', '7.55'], total]) + [_line(180, (60, '1 = Smith et al. (2001). 2 = this study. 3 = Jones (2005). 4 = Brown and Green (1999).'))]
        e = self.read(keyed(['Total', '97.55', '97.55', '97.55', '97.55']))
        self.assertEqual(e['total'], 97.55); self.assertEqual(self.means(e)['SiO2'], 30.0)
        e = self.read(keyed(['Total', '95.55', '–', '97.55', '97.55']))
        self.assertIsNone(e['total'])                                                    # a dash under column 2: not another column's 95.55
        self.assertEqual(self.means(e), {'SiO2': 30.0, 'Al2O3': 20.0, 'CaO': 40.0, 'H2O': 7.55})


class SdOfTheRow(_Pages):
    def test_a_bracketed_esd_of_the_facing_column_is_not_the_rows(self):
        # '… 0.12 | V (Å3) 1052.2(2)': a crystal-data table set beside the analysis
        lines = [_line(88, (40, 'Table 1. Chemical composition (wt%) of testite.'))] + _table(100, (40, 80, 115, 165), [
            ['Cu', '48.00', '47.50–48.50', '0.30'], ['Fe', '3.00', '2.80–3.20', '0.11'], ['As', '20.00', '19.50–20.50', '0.40'], ['S', '28.00', '27.50–28.50', '0.35'], ['Total', '99.00', None, None]])
        lines[2]['w'] += [_word(306, 112, 'V'), _word(314, 112, '(Å3)'), _word(468, 112, '1234.5(2)')]
        e = self.read(lines)
        self.assertEqual({r['constituent']: r['sd'] for r in e['rows']}, {'Cu': 0.30, 'Fe': 0.11, 'As': 0.40, 'S': 0.35})

    def test_the_esd_after_the_mean_is_the_rows(self):
        lines = [_line(88, (60, 'Table 1. Chemical composition (wt%) of testite.'))] + _table(100, (60, 160, 260), [
            ['Constituent', 'Mean', 'Range'], ['SiO2', '30.00(31)', '29.50–30.50'], ['Al2O3', '20.00(22)', '19.50–20.50'], ['CaO', '40.00(35)', '39.50–40.50'],
            ['H2O', '10.00(8)', '9.90–10.10'], ['Total', '100.00', None]])
        e = self.read(lines)
        self.assertEqual([(r['constituent'], r['mean'], r['range'], r['sd']) for r in e['rows']],
                         [('SiO2', 30.0, (29.5, 30.5), 0.31), ('Al2O3', 20.0, (19.5, 20.5), 0.22), ('CaO', 40.0, (39.5, 40.5), 0.35), ('H2O', 10.0, (9.9, 10.1), 0.08)])


class StatisticRowLabels(_Pages):
    """In a table with the constituents across, a row is a statistic by its label — the word, not its first letters."""

    def test_names_and_sample_codes_are_analyses(self):
        for label in ('Natrolite', 'NT-1', 'N1', 'No.', 'Mineral', 'Minium', 'Maxwellite', 'Standards', 'Rangeite', 'Nontronite'):
            self.assertIsNone(PE._STATROW.match(label), label)
        for label in ('n', 'N', 'n=5', 'n:', 'Range', 'Ranges', 'range:', 'S.D.', 'SD', 'sd', 'σ', 'Min', 'Min.', 'Minimum', 'max', 'Max.', 'Maximum', 'esd', 'Standard', 'stdev', 'St.dev.', 'apfu', 'wt%', 'wt.%'):
            self.assertIsNotNone(PE._STATROW.match(label), label)

    def across(self, labels, vals):
        return [_line(88, (60, 'Table 1. Chemical composition (wt%) of the minerals of the vein.'))] + \
            _table(100, (60, 150, 210, 270, 330, 390, 450), [['Mineral', 'SiO2', 'Al2O3', 'CaO', 'Na2O', 'H2O', 'Total']] + [[l] + v for l, v in zip(labels, vals)])

    VALS = [['30.00', '20.00', '40.00', '2.45', '7.55', '100.00'], ['45.00', '10.00', '25.00', '12.00', '8.00', '100.00'], ['50.00', '5.00', '30.00', '5.00', '10.00', '100.00']]

    def test_a_mineral_whose_name_begins_like_a_statistic_keeps_its_row(self):
        for labels in (['Natrotestite', 'Otherite', 'Thirdite'], ['Minatestite', 'Otherite', 'Thirdite'], ['NT-1', 'NT-2', 'NT-3']):
            e = self.read(self.across(labels, self.VALS), name=labels[0].lower())
            self.assertTrue(e and e.get('transposed'), labels)
            self.assertEqual(len(e['labelled_rows']), 3, labels)
            self.assertEqual(e['labelled_rows'][0][0], labels[0]); self.assertEqual(e['labelled_rows'][0][1], MEANS)   # the headline mineral's own row

    def test_statistics_rows_are_still_left_out(self):
        vals = [['30.00', '20.00', '40.00', '2.45', '7.55', '100.00'], ['31.00', '19.00', '40.00', '2.45', '7.55', '100.00'],
                ['29.00', '19.00', '39.00', '2.40', '7.40', '99.00'], ['32.00', '21.00', '41.00', '2.50', '7.70', '101.00'], ['0.70', '0.70', '0.50', '0.03', '0.10', '0.50']]
        e = self.read(self.across(['1', '2', 'Min.', 'Max.', 'S.D.'], vals))
        self.assertEqual(len(e['labelled_rows']), 2)
        self.assertEqual(self.means(e)['SiO2'], 30.5); self.assertEqual(self.means(e)['Al2O3'], 19.5)


class TotalRowOfASplit(_Pages):
    """An element in several rows: which of them, if any, is the total of the others."""

    @staticmethod
    def rows(pairs):
        return [{'constituent': c, 'mean': v} for c, v in pairs]

    def test_three_oxides_of_one_element_are_three_constituents(self):
        rows = self.rows([('MnO', 10.0), ('Mn2O3', 30.0), ('MnO2', 40.0), ('CaO', 12.0), ('H2O', 8.0)])
        self.assertEqual(PE._drop_totals(rows), rows)

    def test_the_total_printed_below_the_split(self):
        # FeO 5.00 + Fe2O3 3.00, then 'FeO(tot) 7.70' — the row that carries the iron of both
        got = PE._drop_totals(self.rows([('SiO2', 40.0), ('FeO', 5.0), ('Fe2O3', 3.0), ('CaO', 44.0), ('H2O', 8.0), ('FeO', 7.7)]))
        self.assertEqual([(r['constituent'], r['mean']) for r in got], [('SiO2', 40.0), ('FeO', 5.0), ('Fe2O3', 3.0), ('CaO', 44.0), ('H2O', 8.0)])

    def test_the_total_printed_first_and_a_total_in_a_third_form(self):
        got = PE._drop_totals(self.rows([('CaO', 5.0), ('FeO', 12.0), ('FeO', 10.0), ('Fe2O3', 2.22), ('P2O5', 34.0)]))
        self.assertEqual([(r['constituent'], r['mean']) for r in got], [('CaO', 5.0), ('FeO', 10.0), ('Fe2O3', 2.22), ('P2O5', 34.0)])
        got = PE._drop_totals(self.rows([('V2O5', 60.0), ('VO2', 20.0), ('V2O5', 38.07), ('CaO', 9.0)]))        # total V as V2O5, apportioned below
        self.assertEqual([(r['constituent'], r['mean']) for r in got], [('VO2', 20.0), ('V2O5', 38.07), ('CaO', 9.0)])
        got = PE._drop_totals(self.rows([('MnO', 10.0), ('Mn2O3', 5.56), ('MnO2', 6.13), ('CaO', 80.0)]))       # MnO(tot) = the Mn of the two below it
        self.assertEqual([r['constituent'] for r in got], ['Mn2O3', 'MnO2', 'CaO'])

    def test_through_the_reader(self):
        head = [_line(88, (60, 'Table 1. Chemical composition (wt%) of testite.'))]
        e = self.read(head + _table(100, (60, 160), [['Constituent', 'Mean'], ['MnO', '10.00'], ['Mn2O3', '30.00'], ['MnO2', '40.00'], ['CaO', '12.00'], ['H2O', '8.00'], ['Total', '100.00']]))
        self.assertEqual(self.means(e), {'MnO': 10.0, 'Mn2O3': 30.0, 'MnO2': 40.0, 'CaO': 12.0, 'H2O': 8.0})
        self.assertTrue(PE.rows_add_up(e['rows'], e['total'])[1])
        e = self.read(head + _table(100, (60, 160), [['Constituent', 'Mean'], ['SiO2', '40.00'], ['FeO', '5.00'], ['Fe2O3', '3.00'], ['CaO', '44.00'], ['H2O', '8.00'], ['Total', '100.00'], ['FeO(tot)', '7.70']]))
        self.assertEqual(self.means(e), {'SiO2': 40.0, 'FeO': 5.0, 'Fe2O3': 3.0, 'CaO': 44.0, 'H2O': 8.0})


class RecalculatedRowAndTheDeduction(_Pages):
    """The rows of a fluorine-bearing table exceed its Total by the O ≡ F the Total is net of: that excess is no row's."""

    @staticmethod
    def rows(pairs):
        return [{'constituent': c, 'mean': v, 'range': None, 'sd': None, 'standard': None} for c, v in pairs]

    WT = [('SiO2', 38.0), ('Al2O3', 21.0), ('Fe2O3', 6.0), ('FeO', 1.0), ('MgO', 9.0), ('CaO', 23.55), ('F', 2.5)]     # add to 101.05; O ≡ F = 1.05

    def test_a_row_equal_to_the_printed_deduction_stays(self):
        e = PE._drop_recalculated({'rows': self.rows(self.WT), 'total': 100.0, 'o_eq': 1.05})
        self.assertEqual(len(e['rows']), 7); self.assertNotIn('dropped', e)

    def test_and_to_the_deduction_the_table_does_not_print(self):
        e = PE._drop_recalculated({'rows': self.rows(self.WT), 'total': 100.0})          # the Total is net of 0.42 × F all the same
        self.assertEqual(len(e['rows']), 7); self.assertNotIn('dropped', e)

    def test_a_recalculated_row_past_the_deduction_is_still_found(self):
        wt = [('SiO2', 30.11), ('Al2O3', 24.57), ('CaO', 40.0), ('MnO', 2.40), ('Mn2O3', 1.10), ('F', 2.5)]   # 100.68; less Mn2O3 and O ≡ F: 98.53
        e = PE._drop_recalculated({'rows': self.rows(wt), 'total': 98.53, 'o_eq': 1.05})
        self.assertIn('Mn2O3 1.1 left out', e['dropped']); self.assertEqual(len(e['rows']), 5)
        e = PE._drop_recalculated({'rows': self.rows([p for p in wt if p[0] != 'F']), 'total': 97.08})      # and with no halogen at all, as before
        self.assertIn('Mn2O3 1.1 left out', e['dropped'])

    def test_through_the_reader(self):
        lines = [_line(88, (60, 'Table 1. Chemical composition (wt%) of testite.'))] + _table(100, (60, 160), [['Constituent', 'Mean']] +
                                                                                           [[c, '%.2f' % v] for c, v in self.WT] + [['O=F', '–1.05'], ['Total', '100.00']])
        e = self.read(lines)
        self.assertEqual(self.means(e), dict(self.WT)); self.assertEqual(e['o_eq'], 1.05); self.assertFalse(e.get('dropped'))
        self.assertTrue(PE.rows_add_up(e['rows'], e['total'], o_eq=e['o_eq'])[1])


class MercuryOne(unittest.TestCase):
    def test_hg2o_is_read_as_printed(self):
        self.assertEqual(PE._constituent_ok('Hg2O'), ('Hg2O', 'constituent'))            # mercury(I) oxide: there is no Hg2O3
        self.assertEqual(PE._constituent_ok('HgO'), ('HgO', 'constituent'))
        self.assertEqual(PE._constituent_ok('Fe2O')[0], 'Fe2O3')                          # a lost subscript is still restored
        self.assertEqual(PE._constituent_ok('P2O')[0], 'P2O5')


if __name__ == '__main__':
    unittest.main()
