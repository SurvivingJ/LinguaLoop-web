"""Root garden: the learner's words grouped by root (services/root_garden.py, ADR-081)."""

from services import root_garden as rg
from tests.test_seals import FakeDB

U, ZH, JA, ES = 'u1', 1, 3, 5


def _db(language_id=JA):
    return FakeDB({
        'user_vocabulary_knowledge': [
            {'user_id': U, 'language_id': language_id, 'sense_id': 1, 'status': 'known', 'p_known': 0.96},
            {'user_id': U, 'language_id': language_id, 'sense_id': 2, 'status': 'learning', 'p_known': 0.5},
            {'user_id': U, 'language_id': language_id, 'sense_id': 3, 'status': 'encountered', 'p_known': 0.2},
            {'user_id': U, 'language_id': language_id, 'sense_id': 4, 'status': 'unknown', 'p_known': 0.05},
            # a second sense of 海: one blossom, at its better stage
            {'user_id': U, 'language_id': language_id, 'sense_id': 5, 'status': 'probably_known', 'p_known': 0.8},
            {'user_id': 'other', 'language_id': language_id, 'sense_id': 1, 'status': 'known', 'p_known': 1},
        ],
        'dim_word_senses': [
            {'id': 1, 'definition': 'sea', 'pronunciation': '', 'dim_vocabulary': {'lemma': '海', 'reading': 'うみ'}},
            {'id': 2, 'definition': 'Japanese tea', 'pronunciation': '', 'dim_vocabulary': {'lemma': 'お茶', 'reading': 'おちゃ'}},
            {'id': 3, 'definition': 'river', 'pronunciation': 'かわ', 'dim_vocabulary': [{'lemma': '河', 'reading': None}]},
            {'id': 4, 'definition': 'to eat', 'pronunciation': '', 'dim_vocabulary': {'lemma': 'たべる', 'reading': ''}},
            {'id': 5, 'definition': 'ocean', 'pronunciation': '', 'dim_vocabulary': {'lemma': '海', 'reading': 'うみ'}},
        ],
        'dim_character_components': [
            {'character': '海', 'radical': '⽔'},   # Kangxi radical WATER, U+2F54
            {'character': '河', 'radical': '⽔'},
            {'character': '茶', 'radical': '⾋'},   # GRASS, U+2F8B
        ],
    })


def test_tree_groups_words_by_root():
    tree = rg.build_tree(_db(), U, JA)
    assert tree['supported'] is True and tree['rootless'] == 1      # たべる: kana only
    words = [w['w'] for w in tree['words']]
    assert words == ['海', 'お茶', '河', 'たべる']                    # most in bloom first
    sea = tree['words'][0]
    assert sea == {'id': 1, 'w': '海', 'rd': 'うみ', 'd': 'sea', 'st': 'K', 'p': 96}
    assert tree['words'][2]['rd'] == 'かわ'                          # reading from the sense
    water, grass = tree['roots']
    assert water['main'] == '水' and water['alt'] == '氵' and water['gloss'] == 'water'
    assert [tree['words'][i]['w'] for i in water['words']] == ['海', '河']
    assert grass['main'] == '艸' and grass['alt'] == '艹' and grass['gloss'] == 'grass'


def test_variant_follows_the_script():
    db = _db(ZH)
    db.rows['dim_character_components'].append({'character': '说', 'radical': '⾔'})
    db.rows['dim_word_senses'].append(
        {'id': 6, 'definition': 'speak', 'pronunciation': 'shuō', 'dim_vocabulary': {'lemma': '说', 'reading': ''}})
    db.rows['user_vocabulary_knowledge'].append(
        {'user_id': U, 'language_id': ZH, 'sense_id': 6, 'status': 'known', 'p_known': 0.9})
    speech = next(r for r in rg.build_tree(db, U, ZH)['roots'] if r['main'] == '言')
    assert speech['alt'] == '讠'
    assert rg.VARIANT['言'][1] == '訁'


def test_alphabet_languages_wait_for_stems():
    tree = rg.build_tree(_db(ES), U, ES)
    assert tree == {'supported': False, 'language_id': ES, 'words': [], 'roots': [], 'rootless': 0}


def test_radical_entry():
    assert rg.radical_entry('⼈') == {'key': '人', 'main': '人', 'gloss': 'man'}
    assert rg.radical_entry('木') == {'key': '木', 'main': '木', 'gloss': ''}
    assert rg.radical_entry('') is None and rg.radical_entry(None) is None


def test_route_guards_and_serves(monkeypatch):
    import json
    from flask import Flask, g
    from routes import knowledge
    monkeypatch.setattr(knowledge, 'get_db', lambda: 'db')
    monkeypatch.setattr(knowledge.root_garden_service, 'build_tree',
                        lambda db, u, lang: {'supported': True, 'user': u, 'lang': lang})
    app = Flask(__name__)

    def call(user, qs):
        with app.test_request_context('/api/knowledge/root-garden' + qs):
            g.current_user_id = user
            resp = knowledge.root_garden.__wrapped__()
        code = resp[1] if isinstance(resp, tuple) else resp.status_code
        resp = resp[0] if isinstance(resp, tuple) else resp
        return code, json.loads(resp.get_data())

    uid = '7c9e6679-7425-40de-944b-e07fc1f90ae7'
    code, body = call(uid, '?language_id=3')
    assert code == 200 and body['lang'] == 3 and body['user'] == uid
    assert call('not-a-uuid', '?language_id=3')[0] == 403
    assert call(uid, '')[0] == 400
