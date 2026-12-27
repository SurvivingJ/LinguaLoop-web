# tests/test_flashcards.py
"""Tests for flashcard endpoints (due, review)."""

import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch


def resp_json(resp):
    return json.loads(resp.data)


def _make_chain(data, count=None):
    """Build a MagicMock where every chained method returns self,
    and .execute() returns SimpleNamespace(data=data, count=count)."""
    chain = MagicMock()
    result = SimpleNamespace(data=data, count=count or 0)
    chain.execute.return_value = result
    for m in ('select', 'eq', 'neq', 'lte', 'single', 'order', 'or_',
              'limit', 'offset', 'insert', 'update', 'delete', 'filter', 'is_'):
        getattr(chain, m).return_value = chain
    return chain


class TestGetDueCards:
    """GET /api/flashcards/due"""

    def test_requires_language_id(self, client, auth_headers):
        resp = client.get('/api/flashcards/due', headers=auth_headers)
        assert resp.status_code == 400
        data = resp_json(resp)
        assert 'error' in data

    def test_returns_empty_list(self, client, auth_headers, app):
        db_mock = MagicMock()
        db_mock.table.return_value = _make_chain([])
        with patch('routes.flashcards.get_db', return_value=db_mock):
            resp = client.get('/api/flashcards/due?language_id=1', headers=auth_headers)
        assert resp.status_code == 200
        data = resp_json(resp)
        assert data['cards'] == []
        assert data['total'] == 0
        assert data['truncated'] is False
        assert data['limit'] == 500

    def test_returns_cards(self, client, auth_headers, app):
        db_mock = MagicMock()
        db_mock.table.return_value = _make_chain([{
            'id': 1,
            'sense_id': 42,
            'stability': 5.0,
            'difficulty': 0.3,
            'due_date': '2026-03-17',
            'last_review': '2026-03-16',
            'reps': 3,
            'lapses': 0,
            'state': 'review',
            'example_sentence': 'Hola mundo',
            'audio_url': None,
            'dim_word_senses': {
                'id': 42,
                'definition': 'hello',
                'pronunciation': '/ola/',
                'example_sentence': 'Hola amigo',
                'dim_vocabulary': {
                    'lemma': 'hola',
                    'language_id': 1,
                    'frequency_rank': 10,
                },
            },
        }])
        with patch('routes.flashcards.get_db', return_value=db_mock):
            resp = client.get('/api/flashcards/due?language_id=1', headers=auth_headers)
        assert resp.status_code == 200
        data = resp_json(resp)
        assert data['total'] == 1
        assert data['cards'][0]['lemma'] == 'hola'
        assert data['cards'][0]['definition'] == 'hello'
        assert data['cards'][0]['example_sentence'] == 'Hola mundo'
        assert data['truncated'] is False
        assert data['limit'] == 500

    @staticmethod
    def _card(i):
        return {
            'id': i, 'sense_id': 40 + i, 'due_date': '2026-03-17',
            'reps': 1, 'state': 'review', 'example_sentence': None,
            'audio_url': None,
            'dim_word_senses': {
                'vocab_id': None, 'definition': f'def{i}',
                'pronunciation': None, 'example_sentence': '',
                'sense_rank': 1, 'definition_level': None,
                'dim_vocabulary': {'lemma': f'word{i}', 'language_id': 1},
            },
        }

    def _get_due(self, client, auth_headers, rows, query='', known=()):
        db_mock = MagicMock()
        chain = _make_chain(rows)
        db_mock.table.return_value = chain
        with patch('routes.flashcards.get_db', return_value=db_mock), \
                patch('routes.flashcards.known_new_cards', return_value=set(known)):
            resp = client.get(
                f'/api/flashcards/due?language_id=1{query}',
                headers=auth_headers,
            )
        return resp, db_mock, chain

    def test_limit_caps_and_reports_truncated(self, client, auth_headers):
        rows = [self._card(i) for i in range(3)]
        resp, _db, chain = self._get_due(
            client, auth_headers, rows, '&limit=2')
        assert resp.status_code == 200
        data = resp_json(resp)
        assert data['total'] == 2
        assert [c['card_id'] for c in data['cards']] == [0, 1]
        assert data['truncated'] is True
        assert data['limit'] == 2
        # One extra row fetched purely to detect truncation. (First limit
        # call: the shared mock chain also serves the gloss lookup's
        # users read, which limits to 1.)
        assert chain.limit.call_args_list[0] == call(3)

    def test_new_cards_of_known_words_are_left_out_and_do_not_use_up_the_cap(
            self, client, auth_headers):
        resp, _db, chain = self._get_due(
            client, auth_headers, [self._card(i) for i in range(4)], '&limit=2', known=[0, 2])
        data = resp_json(resp)
        assert [c['card_id'] for c in data['cards']] == [1, 3]
        assert data['truncated'] is False
        assert chain.limit.call_args_list[0] == call(5)

    def test_exactly_at_limit_is_not_truncated(self, client, auth_headers):
        rows = [self._card(i) for i in range(2)]
        resp, _db, _chain = self._get_due(
            client, auth_headers, rows, '&limit=2')
        data = resp_json(resp)
        assert data['total'] == 2
        assert data['truncated'] is False

    def test_limit_clamping_matches_catalog_convention(
            self, client, auth_headers):
        # Missing/invalid/0 -> default 500; otherwise clamped to [1, 1000].
        cases = [
            ('', 500), ('&limit=abc', 500), ('&limit=0', 500),
            ('&limit=-3', 1), ('&limit=99999', 1000), ('&limit=15', 15),
        ]
        for query, expected in cases:
            resp, _db, chain = self._get_due(
                client, auth_headers, [self._card(0)], query)
            assert resp.status_code == 200, query
            assert resp_json(resp)['limit'] == expected, query
            # First limit call is the due query's (see above).
            assert chain.limit.call_args_list[0] == call(expected + 1), query

    def test_empty_deck_skips_gloss_lookup(self, client, auth_headers):
        db_mock = MagicMock()
        db_mock.table.return_value = _make_chain([])
        gloss = 'services.vocabulary.gloss_lookup'
        with patch('routes.flashcards.get_db', return_value=db_mock), \
                patch('routes.flashcards.known_new_cards', return_value=set()), \
                patch(f'{gloss}.get_user_definition_language_id',
                      side_effect=AssertionError('gloss lookup ran')), \
                patch(f'{gloss}.apply_definition_language_preference',
                      side_effect=AssertionError('gloss apply ran')):
            resp = client.get('/api/flashcards/due?language_id=1',
                              headers=auth_headers)
        assert resp.status_code == 200
        assert resp_json(resp)['cards'] == []
        # Only the due-cards query: no users/gloss query on an empty deck.
        assert db_mock.table.call_args_list == [call('user_flashcards')]

    def test_select_omits_unused_columns_and_orders_stably(
            self, client, auth_headers):
        _resp, _db, chain = self._get_due(
            client, auth_headers, [self._card(0)])
        # First select is the due query's; the gloss lookup selects later
        # on the same shared mock chain.
        select = chain.select.call_args_list[0][0][0]
        for unused in ('lapses', 'frequency_rank'):
            assert unused not in select
        # Sense id already rides on the card as sense_id.
        assert 'dim_word_senses!inner(id' not in select
        assert 'dim_word_senses!inner(vocab_id' in select
        assert chain.order.call_args_list == [call('due_date'), call('id')]

    def test_next_days_say_when_each_button_brings_the_card_back(
            self, client, auth_headers):
        today = date(2026, 12, 26)
        review = {**self._card(0), 'stability': 10.0, 'difficulty': 5.0,
                  'last_review': '2026-12-16T00:00:00+00:00', 'reps': 4}
        new = {**self._card(1), 'state': 'new', 'reps': 0, 'due_date': None,
               'stability': 0.0, 'difficulty': 0.3, 'last_review': None}
        with patch('routes.flashcards.review_today', return_value=today):
            resp, _db, _chain = self._get_due(client, auth_headers, [review, new])
        cards = resp_json(resp)['cards']
        assert [c['next_days'] for c in cards] == [[1, 15, 29, 67], [1, 1, 2, 6]]

    def _japanese_card(self, **over):
        card = self._card(0)
        card['dim_word_senses'].update(
            vocab_id=9, sense_rank=2, definition_level='standard', definition='どうさ',
            pronunciation='する', dim_vocabulary={'lemma': '為る', 'language_id': 3})
        return {**card, **over}

    def _one_due(self, client, auth_headers, card, glosses):
        pool = SimpleNamespace(glosses=glosses)
        with patch('services.vocabulary_ladder.definition_serving.cached_pool', return_value=pool), \
                patch('services.vocabulary.gloss_lookup.get_user_definition_language_id', return_value=2):
            db_mock = MagicMock()
            chain = _make_chain([card])
            db_mock.table.return_value = chain
            with patch('routes.flashcards.get_db', return_value=db_mock), \
                    patch('routes.flashcards.known_new_cards', return_value=set()):
                resp = client.get('/api/flashcards/due?language_id=3', headers=auth_headers)
        return resp_json(resp)['cards'][0], db_mock, chain

    def test_word_is_shown_in_its_usual_spelling_with_its_example(self, client, auth_headers):
        card, db, chain = self._one_due(
            client, auth_headers, self._japanese_card(example_sentence='べんきょうを する。'),
            {(9, 2): {'standard': 'to do'}})
        assert (card['lemma'], card['definition'], card['definition_untranslated']) == ('する', 'to do', False)
        assert card['example_sentence'] == 'べんきょうを する。'
        # One read, and it leaves out the quarantined senses.
        assert db.table.call_args_list == [call('user_flashcards')]
        chain.is_.assert_called_once_with('dim_word_senses.calibration_anchor_blocklist', 'null')

    def test_a_meaning_without_a_gloss_says_so(self, client, auth_headers):
        card, _db, _chain = self._one_due(client, auth_headers, self._japanese_card(),
                                          {(9, 1): {'standard': 'to become'}})
        assert card['definition'] == 'どうさ'
        assert card['definition_is_gloss'] is False
        assert card['definition_untranslated'] is True
        assert card['main_gloss'] == 'to become'
        card, _db, _chain = self._one_due(client, auth_headers, self._japanese_card(), {})
        assert (card['definition_untranslated'], card['main_gloss']) == (True, None)


class TestSubmitReview:
    """POST /api/flashcards/review"""

    def test_rejects_missing_card_id(self, client, auth_headers):
        resp = client.post('/api/flashcards/review',
                           json={'rating': 3},
                           headers=auth_headers)
        assert resp.status_code == 400

    def test_rejects_invalid_rating(self, client, auth_headers):
        resp = client.post('/api/flashcards/review',
                           json={'card_id': 1, 'rating': 5},
                           headers=auth_headers)
        assert resp.status_code == 400

    def test_rejects_rating_zero(self, client, auth_headers):
        resp = client.post('/api/flashcards/review',
                           json={'card_id': 1, 'rating': 0},
                           headers=auth_headers)
        assert resp.status_code == 400
