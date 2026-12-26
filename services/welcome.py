"""The welcome steps of a new learner: what they show for a language, and the one save at the end
(wiki/features/welcome-flow.tech.md, ADR-087)."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from models.welcome import WelcomeSave
from services import calibration_placement, placement_design, study_plan_settings

logger = logging.getLogger(__name__)

NEW, UNSURE = 'new', placement_design.UNSURE

# (code, label, words) per level, easiest first. ``words`` = about how many words the level covers in
# all: HSK (2025) as published, JLPT from the open lists the app uses (scripts/measure_level_bands.py);
# CEFR has no word list.
LEVELS: Dict[int, Tuple[Tuple[str, str, Optional[int]], ...]] = {
    placement_design.LANG_ZH: (
        ('hsk1', 'HSK 1', 300), ('hsk2', 'HSK 2', 500), ('hsk3', 'HSK 3', 1000), ('hsk4', 'HSK 4', 2000),
        ('hsk5', 'HSK 5', 3600), ('hsk6', 'HSK 6', 5400), ('hsk7', 'HSK 7–9', 11000)),
    placement_design.LANG_JA: (
        ('n5', 'N5', 700), ('n4', 'N4', 1350), ('n3', 'N3', 3400), ('n2', 'N2', 5100), ('n1', 'N1', 7700)),
    placement_design.LANG_EN: tuple((c, c.upper(), None) for c in ('a1', 'a2', 'b1', 'b2', 'c1', 'c2')),
}


class WelcomeRejected(Exception):
    """The answers do not fit the language; ``str()`` is the API message (400)."""


class WelcomeUnavailable(Exception):
    """The language has no study-plan template, so no plan can be made."""


def level_choices(language_id: int) -> List[Dict[str, Any]]:
    return [{'code': c, 'label': label, 'words': words} for c, label, words in LEVELS[language_id]]


def _templates(db, language_id: int) -> List[Dict[str, Any]]:
    """The language's templates, shortest day first."""
    templates = study_plan_settings.list_templates(db, language_id)
    if not templates:
        raise WelcomeUnavailable(f'no study plan template for language {language_id}')
    return templates


def pick_template(templates: Sequence[Dict[str, Any]], daily_minutes: int) -> Dict[str, Any]:
    """The largest template that fits in the chosen day, else the smallest."""
    fitting = [t for t in templates if int(t['daily_minutes']) <= daily_minutes]
    key = lambda t: int(t['daily_minutes'])  # noqa: E731
    return max(fitting, key=key) if fitting else min(templates, key=key)


def new_words_for(daily_minutes: int) -> int:
    """New words a day: the default of a new plan (ADR-040), on the minutes the learner chose."""
    return max(10, daily_minutes // 6)


def options(db, language_id: int, definition_language_id: Optional[int]) -> Dict[str, Any]:
    from services.study_plan_service import _test_time_estimate
    templates = _templates(db, language_id)
    modules = study_plan_settings.available_modules(db, language_id)
    return {
        'levels': level_choices(language_id),
        'modules': modules,
        'templates': [{k: t[k] for k in ('template_id', 'daily_minutes', 'weekly_test_counts',
                                         'practice_total_minutes')} for t in templates],
        'minutes_per_slot': {m: _test_time_estimate(m, db) for m in modules
                             if m != study_plan_settings.MODULE_PRACTICE},
        'placement_ready': calibration_placement.definition_language_for(
            language_id, definition_language_id) is not None,
    }


def save(db, user_id: str, body: WelcomeSave, local_today: Callable) -> Dict[str, Any]:
    """Store every answer; ``has_seen_welcome`` goes last, so a failure part-way leaves the learner in the
    welcome steps and a retry writes the same values."""
    language_id = body.language_id
    if body.stated_level not in {NEW, UNSURE, *(c for c, _, _ in LEVELS[language_id])}:
        raise WelcomeRejected(f'unknown level for this language: {body.stated_level}')
    templates = _templates(db, language_id)
    modules = study_plan_settings.available_modules(db, language_id)
    unknown = [m for m in body.excluded_modules if m not in modules]
    if unknown:
        raise WelcomeRejected(f'unknown module for this language: {unknown[0]}')
    if not set(modules) - set(body.excluded_modules):
        raise WelcomeRejected('at least one module must remain included')
    definition_language_id = None
    if body.stated_level != NEW:
        definition_language_id = calibration_placement.definition_language_for(
            language_id, body.definition_language_id)

    template = pick_template(templates, body.daily_minutes)
    study_plan_settings.apply_template(db, user_id, language_id, int(template['template_id']), local_today)
    saved = study_plan_settings.update_plan(db, user_id, language_id, {
        'daily_minutes': body.daily_minutes,
        'new_words_per_day': new_words_for(body.daily_minutes),
        'excluded_modules': body.excluded_modules,
        'stated_level': body.stated_level,
    }, local_today)
    # The template step computed this week from the template's minutes; update_plan only computes it again
    # when the modules or new words changed.
    if not saved['session_rebuilt'] and body.daily_minutes != int(template['daily_minutes']):
        study_plan_settings.recompute_and_rebuild(db, user_id, language_id, local_today)

    db.table('users').update({
        'native_language_id': body.native_language_id, 'has_seen_welcome': True,
    }).eq('id', user_id).execute()
    return {
        'plan': saved['plan'],
        'next': 'session' if definition_language_id is None else 'placement',
        'definition_language_id': definition_language_id,
    }
