"""TASK-1329/1330 — services/shadowing.py: shadowing lines, reading aids, clips.

Pure functions; no Flask, no database. The route is covered in
tests/test_shadowing_route.py.
"""

from services.shadowing import (
    MAX_LINE_CHARS_CJK, MAX_LINE_CHARS_LATIN, align_furigana, align_pinyin,
    attach_clips, build_lines, client_split_sentences, line_text_hash,
    normalize_language_code, reading_annotations, reading_for_span, speed_key,
    split_long_sentence,
)


def _pieces(text, lang):
    return [text[s:e] for s, e in split_long_sentence(text, lang)]


def _plain(tokens):
    return ''.join(t.get('t', t.get('b', '')) for t in tokens)


class TestSplitLongSentence:

    def test_short_sentence_is_one_chunk(self):
        assert split_long_sentence('我很好。', 'zh') == [(0, 4)]
        assert split_long_sentence('', 'zh') == []

    def test_long_chinese_sentence_splits_after_commas_within_the_limit(self):
        text = ('近日，一项由北京大学和清华大学联合开展的研究发现，每天坚持阅读三十分钟的成年人，'
                '在记忆力、注意力和情绪稳定性方面，都明显优于不读书的人，而且这种效果在六十岁以上的人群中尤为显著。')
        pieces = _pieces(text, 'zh')
        assert len(pieces) >= 2
        assert ''.join(pieces) == text
        assert all(len(p) <= MAX_LINE_CHARS_CJK for p in pieces)
        assert all(p[-1] in '，、。' for p in pieces)

    def test_latin_limit_is_longer_and_spaces_are_trimmed(self):
        text = ('The committee, which had met for three hours on Tuesday, decided that the new '
                'library would open in spring; however, several members argued that the budget, '
                'already stretched thin, could not cover the extra staff required.')
        pieces = _pieces(text, 'en')
        assert len(pieces) == 2
        assert all(len(p) <= MAX_LINE_CHARS_LATIN for p in pieces)
        assert all(p == p.strip() for p in pieces)
        assert ' '.join(pieces) == text

    def test_no_break_mark_keeps_the_sentence_whole(self):
        text = 'あ' * 80
        assert split_long_sentence(text, 'ja') == [(0, 80)]

    def test_short_tail_joins_the_chunk_before(self):
        text = 'あ' * 45 + '、' + 'い' * 30 + '、うえ。'
        pieces = _pieces(text, 'ja')
        assert pieces[-1].endswith('うえ。')
        assert all(len(p) >= 8 for p in pieces)

    def test_legacy_language_codes(self):
        assert normalize_language_code('cn') == 'zh'
        assert normalize_language_code('JP') == 'ja'
        assert normalize_language_code('en') == 'en'
        assert split_long_sentence('，'.join(['字' * 20] * 4), 'cn') != [(0, 83)]


class TestLines:

    def test_client_split_mirrors_the_page_split(self):
        rows = client_split_sentences(' 你好。 我很好！ 再见')
        assert [r['l2_text'] for r in rows] == ['你好。', '我很好！', '再见']
        assert [(r['char_start'], r['char_end']) for r in rows] == [(1, 4), (5, 9), (10, 12)]
        assert all(r['id'] is None for r in rows)

    def test_build_lines_keeps_transcript_offsets_and_hashes(self):
        transcript = '猫がいる。犬もいる。'
        rows = [
            {'id': 101, 'idx': 0, 'l2_text': '猫がいる。', 'char_start': 0},
            {'id': 102, 'idx': 1, 'l2_text': '犬もいる。', 'char_start': 5},
        ]
        lines = build_lines(rows, 'ja')
        assert [ln['text'] for ln in lines] == ['猫がいる。', '犬もいる。']
        for ln in lines:
            assert transcript[ln['char_start']:ln['char_end']] == ln['text']
            assert ln['text_hash'] == line_text_hash(ln['text'])
            assert (ln['chunk_idx'], ln['chunk_count']) == (0, 1)

    def test_hash_is_stable(self):
        assert line_text_hash('你好。') == line_text_hash('你好。')
        assert line_text_hash('你好。') != line_text_hash('你好！')
        assert len(line_text_hash('x')) == 32


PINYIN = [
    {'char': '你', 'pinyin_text': 'ni', 'base_tone': 3, 'context_tone': 2, 'is_punctuation': False},
    {'char': '好', 'pinyin_text': 'hao', 'base_tone': 3, 'context_tone': 3, 'is_punctuation': False},
    {'char': '。', 'pinyin_text': '', 'base_tone': 0, 'context_tone': 0, 'is_punctuation': True},
    {'char': '绿', 'pinyin_text': 'lv', 'base_tone': 4, 'context_tone': 4, 'is_punctuation': False},
    {'char': '的', 'pinyin_text': 'de', 'base_tone': 5, 'context_tone': 5, 'is_punctuation': False},
]


class TestReadingAids:

    def test_pinyin_uses_the_citation_tone_and_skips_spaces(self):
        transcript = '你好。 绿的'
        annots = align_pinyin(transcript, PINYIN)
        assert annots == [(0, 1, 'nǐ'), (1, 2, 'hǎo'), (4, 5, 'lǜ'), (5, 6, 'de')]
        tokens = reading_for_span(transcript, annots, 0, 3)
        assert tokens == [{'b': '你', 'r': 'nǐ'}, {'b': '好', 'r': 'hǎo'}, {'t': '。'}]

    def test_pinyin_that_does_not_match_gives_no_aid(self):
        assert align_pinyin('他们走了。', PINYIN) is None
        assert align_pinyin('你好。', 'not a list') is None

    def test_furigana_aligns_tokens_and_ignores_added_spaces(self):
        transcript = '本を読む。'
        payload = {'transcript': [
            {'kind': 'ruby', 'base': '本', 'rt': 'ほん'},
            {'kind': 'plain', 'text': 'を'},
            {'kind': 'plain', 'text': ' '},
            {'kind': 'ruby', 'segments': [{'base': '読', 'rt': 'よ'}]},
            {'kind': 'plain', 'text': 'む。'},
        ]}
        annots = align_furigana(transcript, payload)
        assert annots == [(0, 1, 'ほん'), (2, 3, 'よ')]
        tokens = reading_for_span(transcript, annots, 0, len(transcript))
        assert _plain(tokens) == transcript
        assert tokens[0] == {'b': '本', 'r': 'ほん'}

    def test_annotation_crossing_a_line_edge_shows_plain(self):
        transcript = '東京都'
        annots = [(0, 2, 'とうきょう'), (2, 3, 'と')]
        assert reading_for_span(transcript, annots, 1, 3) == [{'t': '京'}, {'b': '都', 'r': 'と'}]

    def test_only_zh_and_ja_get_an_aid(self):
        assert reading_annotations('en', 'Hello.', PINYIN, None) is None
        assert reading_annotations('cn', '你好。', PINYIN[:3], None) is not None


class TestClips:

    def _lines(self):
        rows = [{'id': 7, 'idx': 0, 'l2_text': '你好。', 'char_start': 0}]
        return build_lines(rows, 'zh')

    def test_fresh_clips_attach_by_speed(self):
        lines = self._lines()
        h = lines[0]['text_hash']
        n = attach_clips(lines, [
            {'sentence_id': 7, 'chunk_idx': 0, 'speed': 1.0, 'audio_url': 'https://a/1.mp3',
             'duration_ms': 900, 'text_hash': h},
            {'sentence_id': 7, 'chunk_idx': 0, 'speed': 0.75, 'audio_url': 'https://a/2.mp3',
             'duration_ms': 1200, 'text_hash': h},
        ])
        assert n == 1
        assert lines[0]['clips'] == {
            '1': {'url': 'https://a/1.mp3', 'duration_ms': 900},
            '0.75': {'url': 'https://a/2.mp3', 'duration_ms': 1200},
        }

    def test_stale_and_unmatched_clips_are_ignored(self):
        lines = self._lines()
        n = attach_clips(lines, [
            {'sentence_id': 7, 'chunk_idx': 0, 'speed': 1.0, 'audio_url': 'https://a/1.mp3',
             'duration_ms': 900, 'text_hash': 'old'},
            {'sentence_id': 8, 'chunk_idx': 0, 'speed': 1.0, 'audio_url': 'https://a/3.mp3',
             'duration_ms': 900, 'text_hash': lines[0]['text_hash']},
        ])
        assert n == 0
        assert lines[0]['clips'] == {}

    def test_speed_keys(self):
        assert speed_key(1.0) == '1'
        assert speed_key(0.75) == '0.75'


def test_furigana_segments_keep_okurigana_plain():
    transcript = '近ごろ雨だ。'
    payload = {'transcript': [
        {'kind': 'ruby', 'base': '近ごろ', 'rt': 'ちかごろ',
         'segments': [{'base': '近', 'rt': 'ちか'}, {'base': 'ごろ', 'rt': ''}]},
        {'kind': 'ruby', 'base': '雨', 'rt': 'あめ'},
        {'kind': 'plain', 'text': 'だ。'},
    ]}
    annots = align_furigana(transcript, payload)
    assert reading_for_span(transcript, annots, 0, len(transcript)) == [
        {'b': '近', 'r': 'ちか'}, {'t': 'ごろ'}, {'b': '雨', 'r': 'あめ'}, {'t': 'だ。'},
    ]
