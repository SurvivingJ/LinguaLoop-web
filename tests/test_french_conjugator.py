"""The French verb rules, pinned on the forms learners and spelling rules get wrong,
and the stored conjugation files against them."""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('french_conjugator', os.path.join(ROOT, 'scripts', 'french_conjugator.py'))
fc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fc)


@pytest.mark.parametrize('verb, tense, person, want', [
    ('manger', 'present', 3, 'mangeons'), ('manger', 'imparfait', 3, 'mangions'),
    ('commencer', 'present', 3, 'commençons'), ('commencer', 'imparfait', 4, 'commenciez'),
    ('acheter', 'futur', 0, 'achèterai'), ('appeler', 'present', 5, 'appellent'),
    ('préférer', 'futur', 0, 'préférerai'), ('régler', 'present', 2, 'règle'), ('vexer', 'present', 0, 'vexe'),
    ('envoyer', 'futur', 3, 'enverrons'), ('étudier', 'imparfait', 3, 'étudiions'),
    ('dire', 'present', 4, 'dites'), ('interdire', 'present', 4, 'interdisez'),
    ('venir', 'subjonctif', 3, 'venions'), ('venir', 'subjonctif', 5, 'viennent'),
    ('aller', 'subjonctif', 0, 'aille'), ('aller', 'subjonctif', 4, 'alliez'), ('avoir', 'subjonctif', 2, 'ait'),
    ('peindre', 'present', 3, 'peignons'), ('convaincre', 'present', 2, 'convainc'),
    ('prévoir', 'futur', 2, 'prévoira'), ('revoir', 'futur', 2, 'reverra'), ('falloir', 'conditionnel', 2, 'faudrait'),
    ('falloir', 'present', 0, '-'),
])
def test_forms(verb, tense, person, want):
    assert fc.forms(verb)[tense][person] == want


def test_auxiliary_participle_and_past_historic():
    assert fc.forms('se lever')['aux'] == 'être' and fc.forms('marcher')['aux'] == 'avoir'
    assert fc.forms('sortir')['aux'] == 'être' and fc.forms('monter')['aux'] == 'both'
    assert fc.forms('naître')['pp'] == 'né' and fc.forms('savoir')['ppr'] == 'sachant'
    assert fc.forms('manger')['passe_simple'] == ['mangea', 'mangèrent']
    assert fc.forms('venir')['passe_simple'] == ['vint', 'vinrent']


def test_stored_conjugation_files_follow_the_rules():
    assert fc.problems() == []
