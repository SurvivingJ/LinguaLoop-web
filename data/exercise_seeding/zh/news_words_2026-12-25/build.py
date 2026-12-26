#!/usr/bin/env python3
"""Expand the hand-written words in src/*.txt into the files the upload scripts take.

    python data/exercise_seeding/zh/news_words_2026-12-25/build.py

Writes new_sets.jsonl here and rows/news.psv in data/sense_seeding/zh_news/. Never touches the
database. Needs pypinyin and dragonmapper. Readings pypinyin gets wrong go in readings.txt.

One word is one block, blocks separated by an empty line:

    =word|pos|class|zh_simple|zh_standard|en_simple|en_standard
    =word|@sense_id|class|pos                      (the meaning is in the app already)
    =word|=zh_standard|class|pos                   (the meaning is in another pack: no row here)
    ten sentences separated by |
    A wrong:why|wrong:why|wrong:why                gap in sentence 1
    a6 sentence~why|sentence~why|sentence~why      wrong uses; the right use is sentence 3
    a7 wrong>right>why                             the other right sentences shown come from 5-10
    B ...                                          gap in sentence 2
    b6 ...                                         the right use is sentence 4
    b7 ...
    y syn|word   or   y ant|word                   optional, only for a true pair
"""
import glob
import json
import os
import re
import sys

from dragonmapper import transcriptions
from pypinyin import Style, lazy_pinyin

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
SENSES = os.path.join(ROOT, 'data/sense_seeding/zh_news')
CLASSES = {'c': 'concrete', 'ab': 'abstract', 'ac': 'action', 'p': 'property', 'f': 'function'}
POS = {'n': '名词', 'v': '动词', 'a': '形容词', 'd': '副词', 'r': '代词', 'c': '连词', 'p': '介词', 'q': '量词'}
BY_CLASS = {'concrete': '名词', 'abstract': '名词', 'action': '动词', 'property': '形容词', 'function': '连词'}
# Wrong answers of the synonym/antonym question: plain words of the same kind with nothing to do with the target.
UNRELATED = {
    'concrete': [('雨伞', 'umbrella'), ('钥匙', 'key'), ('毛巾', 'towel'), ('邮票', 'stamp'), ('枕头', 'pillow'),
                 ('筷子', 'chopsticks'), ('窗帘', 'curtain'), ('楼梯', 'stairs'), ('香蕉', 'banana'), ('蜡烛', 'candle')],
    'action': [('睡觉', 'to sleep'), ('唱歌', 'to sing'), ('游泳', 'to swim'), ('洗澡', 'to take a bath'),
               ('做梦', 'to dream'), ('钓鱼', 'to fish'), ('刷牙', 'to brush teeth'), ('打喷嚏', 'to sneeze'),
               ('爬树', 'to climb a tree'), ('画画', 'to draw')],
    'property': [('圆', 'round'), ('甜', 'sweet'), ('绿色', 'green'), ('咸', 'salty'), ('毛茸茸', 'furry'),
                 ('香喷喷', 'smelling good'), ('酸', 'sour'), ('紫色', 'purple'), ('椭圆', 'oval'), ('湿漉漉', 'wet')],
}
MARKS = {'a': 'āáǎà', 'e': 'ēéěè', 'i': 'īíǐì', 'o': 'ōóǒò', 'u': 'ūúǔù', 'ü': 'ǖǘǚǜ'}
GROUNDING = {'status': 'no_source', 'reason': 'no collocate asserted for this sense'}


def mark(syllable):
    letters, tone = re.fullmatch(r'([a-zü]+)([1-5])', syllable).groups()
    if tone == '5':
        return letters
    at = next((letters.index(v) for v in ('a', 'e', 'ou') if v in letters), None)
    if at is None:
        at = max(i for i, c in enumerate(letters) if c in 'iouü')
    return letters[:at] + MARKS[letters[at]][int(tone) - 1] + letters[at + 1:]


def overrides():
    with open(os.path.join(HERE, 'readings.txt'), encoding='utf-8') as fh:
        return dict(line.strip().split(' ', 1) for line in fh if line.strip() and not line.startswith('#'))


def digits(word):
    fixed = overrides().get(word)
    if fixed:
        return fixed
    return ' '.join(lazy_pinyin(word, style=Style.TONE3, neutral_tone_with_five=True, v_to_u=True))


def clean(why):
    """An explanation is read by the learner: short, and no notes to self."""
    if '...' in why or ' — ' in why or len(why) > 120:
        raise ValueError('explanation is too long or unfinished: ' + why)


def options(word, sentence, spec):
    """level_3: the word and three wrong words, each with its explanation."""
    opts = [{'text': word, 'is_correct': True, 'explanation': 'Correct: ' + sentence}]
    for item in spec.split('|'):
        text, why = item.split(':', 1)
        clean(why)
        opts.append({'text': text, 'is_correct': False, 'explanation': why})
    if len({o['text'] for o in opts}) != 4:
        raise ValueError('four different gap choices needed')
    return opts


def gap(word, sentences, index, spec):
    opts = options(word, sentences[index], spec)
    return {'options': opts, 'explanations': {o['text']: o['explanation'] for o in opts},
            'sentence_index': index, 'correct_answer': word}


def wrong_use(word, correct, spec):
    out = []
    for item in spec.split('|'):
        text, why = item.split('~', 1)
        clean(why)
        if word not in text:
            raise ValueError('wrong sentence without the word: ' + text)
        out.append({'text': text, 'explanation': why})
    if len(out) != 3:
        raise ValueError('three wrong sentences needed')
    return {'correct_sentence_index': correct, 'wrong_sentences': out}


def fix(word, sentences, indices, spec):
    wrong, right, why = spec.split('>', 2)
    if wrong == right or word not in right:
        raise ValueError('bad level_7: ' + spec)
    # The three right sentences shown beside the wrong one must not include its corrected form.
    shown = [i for i in indices + [3, 2, 1, 0] if sentences[i] != right][:3]
    return {'incorrect_sentence': wrong, 'corrected_sentence': right, 'error_description': why,
            'correct_sentence_indices': sorted(shown)}


def pair(word, klass, spec, seq):
    relation, other = spec.split('|')
    relation = {'syn': 'synonym', 'ant': 'antonym'}[relation]
    pool = UNRELATED['concrete' if klass in ('concrete', 'abstract') else klass if klass in UNRELATED else 'property']
    picks = [p for p in (pool[(seq + k * 3) % len(pool)] for k in range(len(pool)))
             if not set(p[0]) & set(word + other)][:3]
    close = 'close in meaning' if relation == 'synonym' else 'opposite in meaning'
    opts = [{'text': other, 'is_correct': True, 'explanation': f'{other} and {word} are {close}.'}]
    opts += [{'text': t, 'is_correct': False, 'explanation': f'{t} means {g}. It is not {close} to {word}.'}
             for t, g in picks]
    return {'relation': relation, 'options': opts, 'correct_answer': other,
            'explanations': {o['text']: o['explanation'] for o in opts}, 'sentence_index': 4}


def parse(block, seq):
    lines = block.split('\n')
    head = lines[0][1:].split('|')
    word = head[0]
    entry = {'word': word}
    if head[1].startswith('@'):
        entry['sense_id'] = int(head[1][1:])
        klass, pos = CLASSES[head[2]], head[3]
        definition, meaning = None, None
    elif head[1].startswith('='):
        definition, meaning = head[1][1:], None
        klass, pos = CLASSES[head[2]], head[3]
        entry['definition'] = definition
    else:
        pos, klass = head[1], CLASSES[head[2]]
        simple, definition, en_simple, en_standard = head[3:]
        entry['definition'] = definition
        pinyin = digits(word)
        meaning = [word, pos, pinyin, simple, definition, None, en_simple, en_standard]
    pinyin = meaning[2] if meaning else digits(word)
    syllables = pinyin.split()
    sentences = lines[1].split('|')
    if len(sentences) != 10 or len(set(sentences)) != 10:
        raise ValueError('ten different sentences needed')
    for s in sentences:
        if word not in s:
            raise ValueError('sentence without the word: ' + s)
    tags = dict(line.split(' ', 1) for line in lines[2:])
    core = {
        'pos': POS.get(pos, BY_CLASS[klass]), 'semantic_class': klass, 'definition': definition,
        'primary_collocate': None, 'pronunciation': ' '.join(mark(s) for s in syllables),
        'ipa': ' '.join(transcriptions.pinyin_to_ipa(s.replace('5', '')).strip() for s in syllables),
        'syllable_count': len(syllables),
        'sentences': [{'text': s, 'target_word': word, 'complexity_tier': 'T4' if len(s) <= 30 else 'T5',
                       'sentence_source': 'generated'} for s in sentences],
        'morphological_forms': [], 'register': '中性', 'collocate_grounding': GROUNDING,
    }
    assets = {'prompt1_core': core}
    for v, gi, ci, idx in (('A', 0, 2, [4, 5, 6]), ('B', 1, 3, [7, 8, 9])):
        low = v.lower()
        assets[f'prompt2_exercises_{v}'] = {'level_3': gap(word, sentences, gi, tags[v]),
                                            'level_6': wrong_use(word, ci, tags[low + '6'])}
        assets[f'prompt3_transforms_{v}'] = {'level_7': fix(word, sentences, idx, tags[low + '7'])}
        assets[f'llm_types_{v}'] = {}
    if 'y' in tags:
        assets['llm_types_A'] = {'synonym_antonym_match': pair(word, klass, tags['y'], seq)}
    entry['assets'] = assets
    if meaning:
        meaning[5] = sentences[0]
    return entry, meaning


def blocks():
    for path in sorted(glob.glob(os.path.join(HERE, 'src', '*.txt'))):
        with open(path, encoding='utf-8') as fh:
            for block in re.split(r'\n\s*\n', fh.read()):
                if block.strip():
                    yield os.path.basename(path), block.strip('\n')


def build(context):
    """context: {word: {'level': subject, 'definition': live definition}} for every word."""
    sets, rows, seen, errors = [], [], set(), []
    for seq, (path, block) in enumerate(blocks()):
        name = block.split('|', 1)[0].lstrip('=')
        try:
            if not block.startswith('='):
                raise ValueError('block does not start with =')
            entry, meaning = parse(block, seq)
            if name in seen:
                raise ValueError('word written twice')
            if name not in context:
                raise ValueError('word is not in the context file')
            seen.add(name)
            entry['level'] = context[name]['level']
            core = entry['assets']['prompt1_core']
            if 'sense_id' in entry:
                core['definition'] = context[name]['definitions'][str(entry['sense_id'])]
            core['sense_fingerprint'] = core['definition'][:40].rstrip('。')
            sets.append(entry)
            if meaning:
                rows.append(meaning)
        except (ValueError, KeyError, IndexError) as exc:
            errors.append(f'{path} {name}: {exc!r}')
    return sets, rows, errors


def main():
    with open(os.path.join(HERE, 'words.json'), encoding='utf-8') as fh:
        context = json.load(fh)
    sets, rows, errors = build(context)
    if errors:
        sys.exit('\n'.join(errors))
    with open(os.path.join(HERE, 'new_sets.jsonl'), 'w', encoding='utf-8') as fh:
        for e in sets:
            fh.write(json.dumps(e, ensure_ascii=False) + '\n')
    with open(os.path.join(SENSES, 'rows', 'news.psv'), 'w', encoding='utf-8') as fh:
        fh.write('lemma|pos|pinyin|zh_simple|zh_standard|example|en_simple|en_standard\n')
        for r in rows:
            fh.write('|'.join(r) + '\n')
    print(f'{len(sets)} sets, {len(rows)} new meanings')


if __name__ == '__main__':
    main()
