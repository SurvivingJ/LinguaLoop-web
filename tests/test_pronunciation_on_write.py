"""Every new zh/ja sense row carries the word's pronunciation."""

from services.pronunciation import JA, ZH, pronunciation_for, pronunciation_for_vocab


def test_zh_format():
    assert pronunciation_for('外交', ZH) == 'wài jiāo (wai4 jiao1)'


def test_zh_latin_letters_are_not_spelled_out():
    assert pronunciation_for('4G', ZH) is None
    assert pronunciation_for('T恤', ZH) is None


def test_ja_prefers_the_stored_reading():
    assert pronunciation_for('留まる', JA, 'とどまる') == 'とどまる'


def test_ja_derives_when_there_is_no_kana_reading():
    assert pronunciation_for('外交', JA) == 'がいこう'
    assert pronunciation_for('DNA', JA, 'DNA') is None


def test_other_languages_have_none():
    assert pronunciation_for('diplomacy', 2) is None


def test_lookup_uses_the_words_reading():
    class Query:
        data = [{'reading': 'じ'}]

        def __getattr__(self, name):
            return lambda *a, **k: self

    class Db:
        def table(self, name):
            return Query()

    assert pronunciation_for_vocab(Db(), 1, '時', JA) == 'じ'


def test_backfill_copies_a_sense_value_but_not_a_kanji_one():
    from scripts.backfill_pronunciations import fetch_senses

    def row(i, vocab, pron):
        return {'id': i, 'vocab_id': vocab, 'sense_rank': 1, 'pronunciation': pron}

    class Query:
        data = [row(1, 1, 'じゅうぶん'), row(2, 1, None), row(3, 2, '格好'), row(4, 2, None)]

        def __getattr__(self, name):
            return lambda *a, **k: self

    class Db:
        def table(self, name):
            return Query()

    assert [(r['id'], r['copy_from']) for r in fetch_senses(Db(), JA, False, 0)] == [
        (2, 'じゅうぶん'), (4, None)]
