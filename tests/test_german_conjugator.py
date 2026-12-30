"""The German verb rules, pinned on the forms learners and spelling rules get wrong,
and the stored conjugation files against them."""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('german_conjugator', os.path.join(ROOT, 'scripts', 'german_conjugator.py'))
gc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gc)


@pytest.mark.parametrize('verb, tense, person, want', [
    ('arbeiten', 'praesens', 1, 'arbeitest'), ('heißen', 'praesens', 1, 'heißt'), ('reisen', 'praesens', 1, 'reist'),
    ('sammeln', 'praesens', 0, 'sammle'), ('öffnen', 'praesens', 2, 'öffnet'), ('lernen', 'praesens', 2, 'lernt'),
    ('fahren', 'praesens', 1, 'fährst'), ('nehmen', 'praesens', 2, 'nimmt'), ('lesen', 'praesens', 1, 'liest'),
    ('halten', 'praesens', 2, 'hält'), ('laden', 'praesens', 1, 'lädst'), ('raten', 'praesens', 2, 'rät'),
    ('können', 'praesens', 0, 'kann'), ('wissen', 'praesens', 2, 'weiß'), ('sein', 'praesens', 4, 'seid'),
    ('arbeiten', 'praeteritum', 0, 'arbeitete'), ('finden', 'praeteritum', 1, 'fandest'), ('bringen', 'praeteritum', 5, 'brachten'),
    ('werden', 'praeteritum', 2, 'wurde'), ('sein', 'konjunktiv2', 0, 'wäre'), ('kommen', 'konjunktiv2', 2, 'käme'),
    ('sein', 'konjunktiv1', 2, 'sei'), ('haben', 'konjunktiv1', 2, 'habe'),
])
def test_forms(verb, tense, person, want):
    assert gc.forms(verb)[tense][person] == want


@pytest.mark.parametrize('verb, participle, zu', [
    ('an+rufen', 'angerufen', 'anzurufen'), ('verstehen', 'verstanden', 'zu verstehen'),
    ('studieren', 'studiert', 'zu studieren'), ('wiederher+stellen', 'wiederhergestellt', 'wiederherzustellen'),
    ('vor+bereiten', 'vorbereitet', 'vorzubereiten'), ('missverstehen', 'missverstanden', 'misszuverstehen'),
    ('essen', 'gegessen', 'zu essen'),
])
def test_where_ge_and_zu_go(verb, participle, zu):
    f = gc.forms(verb)
    assert (f['partizip2'], f['zu_infinitiv']) == (participle, zu)


def test_a_separable_verb_splits_and_joins_again():
    assert gc.clause('an+rufen', 'praesens', 0) == ('rufe', '', 'an')
    assert gc.clause('an+rufen', 'perfekt', 0) == ('habe', '', 'angerufen')
    assert gc.clause('sich vor+stellen', 'praesens', 1) == ('stellst', 'dich', 'vor')
    # the same spelling with and without a separable prefix
    assert gc.forms('übersetzen')['partizip2'] == 'übersetzt'
    assert gc.forms('über+setzen')['partizip2'] == 'übergesetzt'


def test_haben_or_sein():
    aux = {v: gc.forms(v)['hilfsverb'] for v in ('auf+stehen', 'bleiben', 'wohnen', 'fahren', 'um+gehen', 'umgehen')}
    assert aux == {'auf+stehen': 'sein', 'bleiben': 'sein', 'wohnen': 'haben', 'fahren': 'both',
                   'um+gehen': 'sein', 'umgehen': 'haben'}


def test_imperative_keeps_the_vowel_change_of_nehmen_but_not_the_umlaut_of_fahren():
    assert gc.forms('nehmen')['imperativ'][0] == 'nimm'
    assert gc.forms('fahren')['imperativ'][0] == 'fahr'
    assert gc.forms('sein')['imperativ'][0] == 'sei'


def test_stored_conjugation_files_follow_the_rules():
    assert gc.problems() == []
