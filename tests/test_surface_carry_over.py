"""Weekly carry-over must not snowball the plannable surfaces (flashcards, dual translation).

Found on a real account: the template asks for 7 flashcard blocks a week, but the
plan said 21 (3x), because every week added half of the unfinished blocks and a
surface the daily planner never reached is never finished. With nothing completed
``next = base + 0.5 * last`` climbs toward twice the base, and 21 blocks is 147
slot-minutes against a 105-minute week. Surfaces are therefore never carried over;
tests still are.
"""

from datetime import date, timedelta


from services import study_plan_service as sps
from services.study_plan_service import (
    PLANNABLE_SURFACE_SKILLS,
    _carry_over_tests,
    derive_weekly_plan,
)

# The failing account: Japanese template 301, 15 minutes a day, pitch accent off,
# a stronger dual-translation weight.
TEMPLATE = {
    'weekly_test_counts': {
        'reading': 6, 'dictation': 2, 'listening': 6, 'flashcards': 7,
        'pitch_accent': 1, 'dual_translation': 2,
    },
    'practice_total_minutes': 95,
    'practice_minutes_flex_pct': 0.2,
    'base_maintenance_share': 0.30,
}
PLAN = {
    'daily_minutes': 15, 'excluded_modules': ['pitch_accent'],
    'budget_scope': 'tests_and_review', 'new_words_per_day': 15,
    'weekday_shape': [1, 1, 1, 1, 1, 1, 1],
    'skill_weight_overrides': {'dual_translation': 1.55},
}
MINUTES = {'reading': 6, 'dictation': 6, 'listening': 5, 'flashcards': 7,
           'pitch_accent': 4, 'dual_translation': 12}
SIGNALS = {'user_mean_elo': 1200, 'ladder': {}, 'fsrs': {}, 'bkt': {}, 'skills': {}}


def _week(prior, week_start):
    signals = dict(SIGNALS, prior_week=prior)
    return derive_weekly_plan(
        PLAN, TEMPLATE, signals, 'user-1', week_start,
        lambda s: float(MINUTES[s]), lambda: 3.0,
    )


# ---------------------------------------------------------------------------
# the carry-over helper
# ---------------------------------------------------------------------------

def test_surfaces_are_not_carried_over():
    counts = {'flashcards': 7, 'dual_translation': 2, 'reading': 6}
    prior = {'target_counts': {'flashcards': 21, 'dual_translation': 5, 'reading': 8},
             'completed_counts': {}}
    _carry_over_tests(counts, prior)
    assert counts['flashcards'] == 7
    assert counts['dual_translation'] == 2


def test_tests_are_still_carried_over_at_half():
    counts = {'listening': 6, 'reading': 6}
    prior = {'target_counts': {'listening': 6, 'reading': 6},
             'completed_counts': {'listening': 2}}
    _carry_over_tests(counts, prior)
    assert counts['listening'] == 6 + round(0.5 * 4)     # 4 unfinished -> +2
    assert counts['reading'] == 6 + round(0.5 * 6)       # 6 unfinished -> +3


def test_no_prior_week_is_a_no_op():
    counts = {'flashcards': 7, 'listening': 6}
    _carry_over_tests(counts, None)
    assert counts == {'flashcards': 7, 'listening': 6}


def test_both_surfaces_are_covered_by_the_guard():
    # If a third surface is ever planned it must be added to PLANNABLE_SURFACE_SKILLS
    # (ADR-021), which is what keeps it out of the carry-over.
    assert set(PLANNABLE_SURFACE_SKILLS) == {'flashcards', 'dual_translation'}


# ---------------------------------------------------------------------------
# the real failure: weeks in a row with nothing completed
# ---------------------------------------------------------------------------

def _run_weeks(n, carry_surfaces):
    """n consecutive weeks where the learner completes nothing."""
    original = sps._carry_over_tests
    if carry_surfaces:
        # the pre-fix behaviour, for the before/after comparison
        def old(target_counts, prior_week):
            if not prior_week:
                return
            for s in list(target_counts):
                left = max(0, int(prior_week['target_counts'].get(s, 0))
                           - int(prior_week['completed_counts'].get(s, 0)))
                if left:
                    target_counts[s] += round(sps.CARRY_OVER_DECAY * left)
        sps._carry_over_tests = old
    try:
        prior, week, history = None, date(2026, 11, 2), []
        for _ in range(n):
            planned = _week(prior, week)
            history.append(planned['target_counts'])
            prior = {'target_counts': planned['target_counts'], 'completed_counts': {},
                     'review_target_minutes': 0, 'practice_completed_maint_min': 0}
            week += timedelta(days=7)
        return history
    finally:
        sps._carry_over_tests = original


# The allocator itself keeps each skill inside [0.5 x, 1.5 x] of the template
# (flashcards 4..11, dual translation 1..3). Only carry-over can push a surface
# past that ceiling, so "never above the ceiling" is the property to pin.
FLASHCARD_CEILING = 11     # ceil(1.5 * 7)
DT_CEILING = 3             # ceil(1.5 * 2)


def test_before_the_fix_surfaces_climbed_past_the_allocator_ceiling():
    """Documents the bug: with the old rule the targets really do leave the ceiling."""
    history = _run_weeks(8, carry_surfaces=True)
    assert max(w['flashcards'] for w in history) > FLASHCARD_CEILING
    assert max(w['dual_translation'] for w in history) > DT_CEILING


def test_surfaces_never_leave_the_allocator_ceiling_week_after_week():
    history = _run_weeks(8, carry_surfaces=False)
    assert max(w['flashcards'] for w in history) <= FLASHCARD_CEILING
    assert max(w['dual_translation'] for w in history) <= DT_CEILING


def test_surface_slot_minutes_fall_by_a_third_or_more_over_eight_idle_weeks():
    def surface_minutes(history):
        return sum(MINUTES[s] * w[s] for w in history for s in PLANNABLE_SURFACE_SKILLS)

    before = surface_minutes(_run_weeks(8, carry_surfaces=True))
    after = surface_minutes(_run_weeks(8, carry_surfaces=False))
    assert after < before * 0.7


def test_tests_still_carry_over_so_the_change_is_scoped_to_surfaces():
    """Not a goal, a pin: tests keep their existing carry-over (a separate decision)."""
    history = _run_weeks(8, carry_surfaces=False)
    assert max(w['reading'] for w in history) > TEMPLATE['weekly_test_counts']['reading']
