import sqlite3
import tempfile
import unittest
from pathlib import Path

from voynich import Research
from voynich.graphs import word_graph


class WordGraphTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        self.database = directory / 'eva.sqlite3'
        with sqlite3.connect(self.database) as db:
            db.executescript('''
                CREATE TABLE editions (id TEXT, is_default INTEGER);
                CREATE TABLE loci (id INTEGER PRIMARY KEY, edition TEXT, folio TEXT, locus TEXT, metadata TEXT);
                CREATE TABLE word_occurrences (
                    locus_id INTEGER, position INTEGER, word TEXT, certain INTEGER, readable INTEGER, break_before INTEGER
                );
                INSERT INTO editions VALUES ('ZL3b', 1), ('other', 0);
                INSERT INTO loci VALUES
                  (1, 'ZL3b', 'f2r', 'f2r.1,+P0', '{"L":"A"}'),
                  (2, 'ZL3b', 'f1v', 'f1v.1,+P0', '{"L":"B"}'),
                  (3, 'ZL3b', 'f1v', 'f1v.2,+P0', '{"L":"B"}');
                INSERT INTO word_occurrences VALUES
                  (1, 1, 'chol', 1, 1, 0), (1, 2, 'daiin', 1, 1, 0), (1, 3, 'ol', 1, 1, 1),
                  (2, 1, 'daiin', 0, 1, 0), (2, 2, 'chol', 1, 1, 0), (2, 3, '?', 0, 0, 0),
                  (3, 1, 'daiin', 1, 1, 0);
            ''')
        self.research = Research(directory)

    def add_locus(self, locus_id, folio, locus, language, words, edition='ZL3b'):
        with sqlite3.connect(self.database) as db:
            db.execute(
                "INSERT INTO loci VALUES (?, ?, ?, ?, json_object('L', ?))",
                (locus_id, edition, folio, locus, language),
            )
            db.executemany(
                'INSERT INTO word_occurrences VALUES (?, ?, ?, ?, ?, ?)',
                [(locus_id, *word) for word in words],
            )

    def test_edges_respect_locus_boundary_drawings_and_uncertainty(self):
        certain = word_graph(self.research, word='daiin')
        self.assertEqual((certain['occurrences'], certain['surfaces']), (2, 2))
        self.assertEqual(certain['before'], [{'direction': 'before', 'word': 'chol', 'count': 1,
                                              'folios': 1, 'locus': 'f2r.1,+P0'}])
        self.assertEqual(certain['after'], [])
        readable = word_graph(self.research, word='daiin', include_uncertain=True)
        self.assertEqual(readable['occurrences'], 3)
        self.assertEqual([(edge['word'], edge['count']) for edge in readable['after']], [('chol', 1)])

    def test_folio_chart_uses_source_order_and_shared_denominator(self):
        data = word_graph(self.research, word='daiin', compare='chol', mode='folios')
        self.assertEqual([row['folio'] for row in data['folios']], ['f2r', 'f1v'])
        self.assertEqual([row['tokens'] for row in data['folios']], [3, 2])
        self.assertEqual(data['folios'][1]['rate'], 500)
        self.assertEqual(data['folios'][1]['comparison_rate'], 500)
        scope = word_graph(self.research, word='daiin', mode='folios', language='B')
        self.assertEqual([row['folio'] for row in scope['folios']], ['f1v'])
        zero = word_graph(self.research, word='absent', mode='folios')
        self.assertEqual(zero['occurrences'], 0)
        self.assertEqual(len(zero['folios']), 2)

    def test_unknown_folio_and_invalid_options_are_rejected(self):
        for options in ({'folio': 'f999r'}, {'language': 'Z'}, {'mode': 'other'}, {'limit': 13}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                word_graph(self.research, word='daiin', **options)

    def test_removed_hypergraph_mode_is_rejected(self):
        for mode in ('hypergraph', 'corpus'):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                word_graph(self.research, word='daiin', mode=mode)
