import sqlite3
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from voynich import Research
from voynich.graphs import corpus_hypergraph, word_graph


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

    def test_hypergraph_merges_member_orders_and_preserves_example_positions(self):
        self.add_locus(4, 'f2r', 'f2r.2,+P0', 'A', [
            (4, 'chol', 1, 1, 0), (5, 'daiin', 1, 1, 0),
            (6, 'ol', 1, 1, 0), (7, 'qokedy', 1, 1, 0),
        ])
        self.add_locus(5, 'f2r', 'f2r.3,+P0', 'A', [
            (1, 'daiin', 1, 1, 0), (2, 'ol', 1, 1, 0), (3, 'chol', 1, 1, 0),
        ])
        self.add_locus(6, 'f1v', 'f1v.3,+P0', 'B', [
            (2, 'ol', 1, 1, 0), (3, 'chol', 1, 1, 0), (4, 'daiin', 1, 1, 0),
        ])

        graph = word_graph(self.research, word='daiin', mode='hypergraph', limit=1)
        self.assertEqual(graph['group_total'], 2)
        self.assertEqual(dict(graph['word_counts']), {'chol': 5, 'daiin': 5, 'ol': 4})
        self.assertEqual(graph['hyperedges'], [{
            'members': ('chol', 'daiin', 'ol'),
            'count': 3,
            'folios': 2,
            'examples': [
                {'folio': 'f2r', 'locus': 'f2r.2,+P0', 'position': 4, 'anchor_position': 5,
                 'sequence': ['chol', 'daiin', 'ol']},
                {'folio': 'f1v', 'locus': 'f1v.3,+P0', 'position': 2, 'anchor_position': 4,
                 'sequence': ['ol', 'chol', 'daiin']},
            ],
        }])

    def test_hypergraph_does_not_cross_discontinuities(self):
        rows = [
            [(1, 'daiin', 1, 1, 0), (2, '?', 0, 0, 0), (3, 'ol', 1, 1, 0), (4, 'chol', 1, 1, 0)],
            [(1, 'ol', 1, 1, 0), (2, 'daiin', 0, 1, 0), (3, 'chol', 1, 1, 0)],
            [(1, 'daiin', 1, 1, 0), (2, 'ytain', 0, 1, 0), (3, 'shedy', 1, 1, 0)],
            [(1, 'daiin', 1, 1, 0), (2, 'qokedy', 1, 1, 1), (3, 'okeey', 1, 1, 0)],
            [(1, 'daiin', 1, 1, 0), (3, 'otar', 1, 1, 0), (4, 'fchedy', 1, 1, 0)],
            [(1, 'daiin', 1, 1, 0), (2, 'ykaiin', 1, 1, 0)],
            [(1, 'daiin', 1, 1, 0), (2, 'dy', 1, 1, 0)],
        ]
        for locus_id, words in enumerate(rows, start=4):
            self.add_locus(locus_id, 'f3r', f'f3r.{locus_id},+P0', 'B', words)

        options = {'word': 'daiin', 'mode': 'hypergraph', 'folio': 'f3r'}
        self.assertEqual(word_graph(self.research, **options)['hyperedges'], [])
        readable = word_graph(self.research, **options, include_uncertain=True)
        self.assertEqual([(edge['members'], edge['count']) for edge in readable['hyperedges']], [
            (('chol', 'daiin', 'ol'), 1),
            (('daiin', 'shedy', 'ytain'), 1),
        ])
        self.assertEqual(dict(readable['word_counts']), {'daiin': 7, 'chol': 2, 'ol': 2, 'shedy': 1, 'ytain': 1})

    def test_hypergraph_counts_repeated_anchor_window_once_at_each_width(self):
        self.add_locus(4, 'f2r', 'f2r.2,+P0', 'A', [
            (7, 'daiin', 1, 1, 0), (8, 'chol', 1, 1, 0), (9, 'daiin', 1, 1, 0),
            (10, 'ol', 1, 1, 0), (11, 'qokeey', 1, 1, 0),
        ])
        for width, first_sequence, group_total in (
            (3, ['chol', 'daiin', 'ol'], 2),
            (4, ['daiin', 'chol', 'daiin', 'ol'], 2),
            (5, ['daiin', 'chol', 'daiin', 'ol', 'qokeey'], 1),
        ):
            with self.subTest(width=width):
                graph = word_graph(self.research, word='daiin', mode='hypergraph', window=width)
                self.assertEqual(graph['window'], width)
                self.assertEqual(graph['group_total'], group_total)
                self.assertEqual(graph['hyperedges'][0]['count'], 1)
                self.assertEqual(graph['hyperedges'][0]['examples'][0]['sequence'], first_sequence)
                self.assertEqual(graph['hyperedges'][0]['examples'][0]['anchor_position'], 9 if width == 3 else 7)

    def test_hypergraph_scopes_contexts_by_edition_folio_and_currier_group(self):
        for locus_id, edition, folio, language, neighbor in (
            (4, 'ZL3b', 'f2r', 'A', 'ol'),
            (5, 'ZL3b', 'f2r', 'B', 'qokedy'),
            (6, 'ZL3b', 'f1v', 'B', 'shedy'),
            (7, 'other', 'f2r', 'B', 'ykaiin'),
        ):
            self.add_locus(locus_id, folio, f'{folio}.{locus_id},+P0', language, [
                (1, 'daiin', 1, 1, 0), (2, neighbor, 1, 1, 0), (3, 'chol', 1, 1, 0),
            ], edition)
        options = {'word': 'daiin', 'mode': 'hypergraph', 'folio': 'f2r', 'language': 'B'}
        for edition, neighbor in (('ZL3b', 'qokedy'), ('other', 'ykaiin')):
            with self.subTest(edition=edition):
                graph = word_graph(self.research, **options, edition=edition)
                self.assertEqual([edge['members'] for edge in graph['hyperedges']], [('chol', 'daiin', neighbor)])
                self.assertEqual(dict(graph['word_counts']), {'chol': 1, 'daiin': 1, neighbor: 1})
        for width in (2, 6):
            with self.subTest(width=width), self.assertRaisesRegex(ValueError, 'context of 3, 4, or 5'):
                word_graph(self.research, **options, window=width)

    def test_corpus_hypergraph_counts_all_windows_and_keeps_isolated_words(self):
        self.add_locus(4, 'f2r', 'f2r.2,+P0', 'A', [
            (4, 'daiin', 1, 1, 0), (5, 'chol', 1, 1, 0), (6, 'daiin', 1, 1, 0),
            (7, 'daiin', 1, 1, 0), (8, 'daiin', 1, 1, 0),
        ])
        self.add_locus(5, 'f1v', 'f1v.3,+P0', 'B', [
            (8, 'chol', 1, 1, 0), (9, 'daiin', 1, 1, 0), (10, 'daiin', 1, 1, 0),
        ])
        self.add_locus(6, 'f1v', 'f1v.4,+P0', 'B', [(1, 'otal', 1, 1, 0)])
        counts_by_members = Counter()
        for width, expected in (
            (2, [[[0, 1], 4, 2], [[0], 3, 2]]),
            (3, [[[0, 1], 3, 2], [[0], 1, 1]]),
            (4, [[[0, 1], 2, 1]]),
            (5, [[[0, 1], 1, 1]]),
        ):
            with self.subTest(width=width):
                graph = corpus_hypergraph(self.research, window=width)
                self.assertEqual(graph['words'], [['daiin', 8], ['chol', 4], ['ol', 1], ['otal', 1]])
                self.assertEqual(graph['tokens'], 14)
                self.assertEqual(graph['windows'], sum(edge[1] for edge in expected))
                self.assertEqual(graph['edges'], expected)
                counts_by_members.update({tuple(members): count for members, count, _ in graph['edges']})

        combined = corpus_hypergraph(self.research, window=0)
        self.assertEqual({tuple(members): count for members, count, _ in combined['edges']}, counts_by_members)
        self.assertEqual(combined['windows'], sum(counts_by_members.values()))
        self.assertEqual(combined['edges'], [[[0, 1], 10, 2], [[0], 4, 2]])

        evidence = corpus_hypergraph(self.research, window=3, members=(1, 0))
        self.assertEqual((evidence['count'], evidence['folios']), (3, 2))
        self.assertEqual(evidence['examples'], [
            {'folio': 'f2r', 'locus': 'f2r.2,+P0', 'position': 4, 'sequence': ['daiin', 'chol', 'daiin']},
            {'folio': 'f1v', 'locus': 'f1v.3,+P0', 'position': 8, 'sequence': ['chol', 'daiin', 'daiin']},
        ])
        singleton = corpus_hypergraph(self.research, window=3, members=(0,))
        self.assertEqual(singleton['examples'][0]['sequence'], ['daiin'] * 3)
        self.assertEqual(corpus_hypergraph(self.research, window=3, members=(3,))['examples'], [])

    def test_corpus_combined_evidence_preserves_order_and_length(self):
        sequence = ['kaiin', 'daiin', 'chol', 'ol', 'qokedy']
        self.add_locus(4, 'f3r', 'f3r.1,+P0', 'A',
                       [(position, word, 1, 1, 0) for position, word in enumerate(sequence, start=7)])
        evidence = corpus_hypergraph(self.research, window=0, folio='f3r', members=(0, 1, 2, 3, 4))
        self.assertEqual((evidence['count'], evidence['folios']), (1, 1))
        self.assertEqual(evidence['examples'], [
            {'folio': 'f3r', 'locus': 'f3r.1,+P0', 'position': 7, 'sequence': sequence},
        ])

    def test_corpus_ordered_groups_keep_sequence_repetitions_and_folios(self):
        self.add_locus(4, 'f2r', 'f2r.2,+P0', 'A', [
            (4, 'daiin', 1, 1, 0), (5, 'chol', 1, 1, 0), (6, 'daiin', 1, 1, 0), (7, 'daiin', 1, 1, 0),
        ])
        self.add_locus(5, 'f1v', 'f1v.3,+P0', 'B', [
            (8, 'chol', 1, 1, 0), (9, 'daiin', 1, 1, 0), (10, 'chol', 1, 1, 0),
        ])
        self.add_locus(6, 'f1v', 'f1v.4,+P0', 'B', [(1, 'daiin', 1, 1, 0), (2, 'daiin', 1, 1, 0)])

        ordered = corpus_hypergraph(self.research, window=0, ordered=True)
        self.assertTrue(ordered['ordered'])
        self.assertEqual(ordered['windows'], 11)
        self.assertEqual(ordered['edges'], [
            [[1, 0], 3, 2], [[0, 0], 2, 2], [[0, 1], 2, 2], [[0, 1, 0], 1, 1],
            [[0, 1, 0, 0], 1, 1], [[1, 0, 0], 1, 1], [[1, 0, 1], 1, 1],
        ])
        unordered = corpus_hypergraph(self.research, window=0)
        self.assertFalse(unordered['ordered'])
        self.assertEqual(ordered['words'], unordered['words'])
        self.assertEqual(ordered['windows'], unordered['windows'])
        self.assertEqual(unordered['edges'], [[[0, 1], 9, 2], [[0], 2, 2]])

        loop = corpus_hypergraph(self.research, window=0, members=(0, 0), ordered=True)
        self.assertTrue(loop['ordered'])
        self.assertEqual((loop['count'], loop['folios']), (2, 2))
        self.assertEqual(loop['examples'], [
            {'folio': 'f2r', 'locus': 'f2r.2,+P0', 'position': 6, 'sequence': ['daiin', 'daiin']},
            {'folio': 'f1v', 'locus': 'f1v.4,+P0', 'position': 1, 'sequence': ['daiin', 'daiin']},
        ])
        path = corpus_hypergraph(self.research, window=3, members=(0, 1, 0), ordered=True)
        self.assertEqual(path['examples'], [
            {'folio': 'f2r', 'locus': 'f2r.2,+P0', 'position': 4, 'sequence': ['daiin', 'chol', 'daiin']},
        ])
        self.assertEqual(corpus_hypergraph(self.research, window=0, members=(0, 0, 1),
                                           ordered=True)['count'], 0)

    def test_corpus_hypergraph_scopes_vocabulary_and_respects_every_boundary(self):
        self.add_locus(4, 'f3r', 'f3r.1,+P0', 'A', [
            (1, 'one', 1, 1, 0), (2, '?', 0, 0, 0), (3, 'two', 1, 1, 0),
            (4, 'three', 1, 1, 1), (5, 'four', 0, 1, 0), (6, 'five', 1, 1, 0), (8, 'six', 1, 1, 0),
        ])
        self.add_locus(5, 'f3r', 'f3r.2,+P0', 'A', [(1, 'seven', 1, 1, 0)])
        self.add_locus(6, 'f3r', 'f3r.3,+P0', 'B', [(1, 'eight', 1, 1, 0), (2, 'nine', 1, 1, 0)])
        self.add_locus(7, 'f3r', 'f3r.1,+P0', 'A',
                       [(1, 'other', 1, 1, 0), (2, 'edition', 1, 1, 0)], edition='other')
        scope = {'window': 2, 'folio': 'f3r', 'language': 'A'}
        certain = corpus_hypergraph(self.research, **scope)
        self.assertEqual(certain['edges'], [])
        self.assertEqual(certain['tokens'], 6)
        readable = corpus_hypergraph(self.research, include_uncertain=True, **scope)
        self.assertEqual(readable['words'], [[word, 1] for word in
                                             ('five', 'four', 'one', 'seven', 'six', 'three', 'two')])
        self.assertEqual(readable['edges'], [[[0, 1], 1, 1], [[1, 5], 1, 1]])
        other = corpus_hypergraph(self.research, edition='other', **scope)
        self.assertEqual(other['words'], [['edition', 1], ['other', 1]])
        self.assertEqual(other['edges'], [[[0, 1], 1, 1]])

    def test_corpus_evidence_limits_examples_but_keeps_full_counts(self):
        for index in range(4, 11):
            self.add_locus(index, f'f{index}r', f'f{index}r.1,+P0', 'A', [
                (1, 'repeat', 1, 1, 0), (2, 'repeat', 1, 1, 0), (3, 'repeat', 1, 1, 0),
            ])
        evidence = corpus_hypergraph(self.research, window=2, members=(0,))
        self.assertEqual((evidence['count'], evidence['folios']), (14, 7))
        self.assertEqual([item['folio'] for item in evidence['examples']], [f'f{i}r' for i in range(4, 9)])
        self.assertTrue(all(item['position'] == 1 for item in evidence['examples']))

    def test_corpus_hypergraph_rejects_invalid_scope_width_and_member_indices(self):
        for options in ({'window': 1}, {'window': 6}, {'language': 'Z'}, {'folio': 'absent'},
                        {'edition': 'absent'}, {'members': ()}, {'members': (0, 0)}, {'members': (-1,)},
                        {'members': (1000,)}, {'window': 2, 'members': (0, 1, 2)},
                        {'window': 3, 'members': (0, 0), 'ordered': True},
                        {'window': 0, 'members': (0,), 'ordered': True}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                corpus_hypergraph(self.research, **options)
