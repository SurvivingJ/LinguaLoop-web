"""The Spanish verb rules, pinned on the forms learners and spelling rules get wrong,
and the stored conjugation files against them."""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('spanish_conjugator', os.path.join(ROOT, 'scripts', 'spanish_conjugator.py'))
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)


@pytest.mark.parametrize('verb, tense, person, want', [
    ('buscar', 'preterite', 0, 'busqué'), ('llegar', 'subjunctive', 3, 'lleguemos'), ('empezar', 'preterite', 0, 'empecé'),
    ('empezar', 'present', 3, 'empezamos'), ('volver', 'present', 5, 'vuelven'), ('jugar', 'present', 0, 'juego'),
    ('pedir', 'preterite', 2, 'pidió'), ('pedir', 'subjunctive', 3, 'pidamos'), ('dormir', 'subjunctive', 4, 'durmáis'),
    ('coger', 'present', 0, 'cojo'), ('seguir', 'present', 0, 'sigo'), ('conocer', 'present', 0, 'conozco'),
    ('vencer', 'present', 0, 'venzo'), ('construir', 'preterite', 5, 'construyeron'), ('leer', 'preterite', 2, 'leyó'),
    ('conducir', 'preterite', 5, 'condujeron'), ('decir', 'preterite', 5, 'dijeron'), ('hacer', 'preterite', 2, 'hizo'),
    ('rehacer', 'preterite', 2, 'rehízo'), ('tener', 'future', 0, 'tendré'), ('caber', 'conditional', 2, 'cabría'),
    ('ver', 'imperfect', 0, 'veía'), ('ir', 'subjunctive', 3, 'vayamos'), ('dar', 'subjunctive', 2, 'dé'),
    ('actuar', 'present', 0, 'actúo'), ('enviar', 'present', 1, 'envías'), ('prohibir', 'present', 2, 'prohíbe'),
    ('reír', 'preterite', 2, 'rio'), ('poder', 'subjunctive_imperfect', 3, 'pudiéramos'), ('averiguar', 'preterite', 0, 'averigüé'),
    ('hacer', 'imperative', 0, 'haz'), ('mantener', 'imperative', 0, 'mantén'), ('ir', 'imperative', 3, 'id'),
])
def test_forms(verb, tense, person, want):
    assert sc.forms(verb)[tense][person] == want


def test_participles_and_gerunds():
    assert [sc.forms(v)['pp'] for v in ('escribir', 'inscribir', 'volver', 'resolver', 'abrir', 'caer')] == [
        'escrito', 'inscrito', 'vuelto', 'resuelto', 'abierto', 'caído']
    assert [sc.forms(v)['ger'] for v in ('leer', 'dormir', 'pedir', 'ir')] == ['leyendo', 'durmiendo', 'pidiendo', 'yendo']


@pytest.mark.parametrize('form, pronouns, want', [
    ('di', ('me', 'lo'), 'dímelo'), ('da', ('me',), 'dame'), ('levanta', ('te',), 'levántate'), ('sentad', ('os',), 'sentaos'),
    ('ponga', ('se',), 'póngase'), ('contar', ('te', 'lo'), 'contártelo'), ('leyendo', ('lo',), 'leyéndolo'),
])
def test_pronouns_joined_to_the_end(form, pronouns, want):
    assert sc.attach(form, *pronouns) == want


def test_se_twin_of_the_imperfect_subjunctive():
    assert sc.se_form('habláramos') == 'hablásemos' and sc.se_form('tuvieras') == 'tuvieses'


def test_stored_conjugation_files_follow_the_rules():
    assert sc.problems() == []
