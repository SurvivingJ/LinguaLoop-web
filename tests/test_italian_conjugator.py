"""The Italian verb rules, pinned on the forms learners and spelling rules get wrong,
and the stored conjugation files against them."""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('italian_conjugator', os.path.join(ROOT, 'scripts', 'italian_conjugator.py'))
ic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ic)


@pytest.mark.parametrize('verb, tense, person, want', [
    ('mangiare', 'presente', 1, 'mangi'), ('mangiare', 'futuro', 0, 'mangerò'), ('cercare', 'presente', 1, 'cerchi'),
    ('pagare', 'futuro', 2, 'pagherà'), ('studiare', 'presente', 1, 'studi'), ('sciare', 'presente', 1, 'scii'),
    ('finire', 'presente', 0, 'finisco'), ('dormire', 'presente', 0, 'dormo'), ('leggere', 'presente', 0, 'leggo'),
    ('dire', 'presente', 4, 'dite'), ('uscire', 'presente', 5, 'escono'), ('rimanere', 'presente', 0, 'rimango'),
    ('tenere', 'presente', 5, 'tengono'), ('bere', 'imperfetto', 0, 'bevevo'), ('venire', 'futuro', 0, 'verrò'),
    ('vedere', 'futuro', 2, 'vedrà'), ('prevedere', 'futuro', 2, 'prevedrà'), ('condurre', 'futuro', 0, 'condurrò'),
    ('svenire', 'futuro', 0, 'svenirò'), ('investire', 'presente', 0, 'investo'), ('fare', 'condizionale', 2, 'farebbe'),
    ('andare', 'congiuntivo', 0, 'vada'), ('stare', 'congiuntivo', 3, 'stiamo'), ('distrarre', 'presente', 0, 'distraggo'),
    ('essere', 'congiuntivo_imperfetto', 0, 'fossi'), ('dare', 'congiuntivo_imperfetto', 0, 'dessi'),
])
def test_forms(verb, tense, person, want):
    assert ic.forms(verb)[tense][person] == want


def test_verbs_in_trarsi_that_are_not_trarre():
    assert ic.forms('incontrarsi')['presente'][0].endswith('incontro')
    assert ic.forms('concentrarsi')['pp'] == 'concentrato'


def test_auxiliary_participle_and_passato_remoto():
    assert ic.forms('alzarsi')['aux'] == 'essere' and ic.forms('camminare')['aux'] == 'avere'
    assert ic.forms('uscire')['aux'] == 'essere' and ic.forms('correre')['aux'] == 'both'
    assert ic.forms('nascere')['pp'] == 'nato' and ic.forms('bere')['ger'] == 'bevendo'
    assert ic.forms('mettere')['passato_remoto'] == ['misi', 'mise', 'misero']
    assert ic.forms('venire')['passato_remoto'] == ['venni', 'venne', 'vennero']


def test_stored_conjugation_files_follow_the_rules():
    assert ic.problems() == []
