"""Where Back goes: the page hierarchy (ADR-081).

Back always goes one level up, to the page's parent here. The one exception: when the learner
opened the page from one of its ancestors or from a tab root (Today, Practice, Tests, Me),
Back returns there instead, so a drill opened from Today goes back to Today. It never goes back
to a page further down (a finished test, a result screen), which is what made the old
"history" Back jump and loop.

Pages not listed have no parent (the tab roots, sign-in, onboarding).
"""

from __future__ import annotations

from typing import Callable, Optional

# endpoint -> (parent endpoint, extra url_for arguments). A parent of None for the
# extra arguments means "pass the current page's view arguments on" (the test pages
# share a slug with their preview).
PRACTICE = ('study_session_page', {'mode': 'practice'})
PROFILE = ('profile', {})
TESTS = ('tests', {})
PREVIEW = ('test_preview', None)

PARENT: dict[str, tuple[str, Optional[dict]]] = {
    # Tests tab
    'test_preview': TESTS,
    'test_prestudy_page': PREVIEW,
    'test_page': PREVIEW,
    'pinyin_test_page': PREVIEW,
    'pitch_accent_test_page': PREVIEW,
    'dictation_test_page': PREVIEW,
    'shadowing_test_page': PREVIEW,
    # Practice tab
    'flashcards': PRACTICE,
    'dual_translation_page': PRACTICE,
    'dual_translation_profile_page': ('dual_translation_page', {}),
    'classifier_drill_page': PRACTICE,
    'counter_drill_page': PRACTICE,
    'particle_drill_page': PRACTICE,
    'conjugation_drill_page': PRACTICE,
    'reading_drill_page': PRACTICE,
    'grammar_drill_page': PRACTICE,
    'grammar_drill_zh_page': PRACTICE,
    'grammar_drill_ja_page': PRACTICE,
    'idiom_trainer_page': PRACTICE,
    'idiom_trainer_zh_page': PRACTICE,
    'idiom_trainer_ja_page': PRACTICE,
    # Me tab
    'study_plan_page': PROFILE,
    'word_list_page': PROFILE,
    'calibration_page': PROFILE,
    'placement_page': PROFILE,
    'level_test_page': PROFILE,
    'language_selection': PROFILE,
    'knowledge_page': PROFILE,
    'root_garden_page': PROFILE,
    'admin_vocab_preview': PROFILE,
}

TAB_ROOTS = (('study_session_page', {}), ('tests', {}), ('profile', {}))


def back_for(endpoint: Optional[str], view_args: Optional[dict],
             url_for: Callable[..., str]) -> Optional[dict]:
    """The Back target for a page, or None for a page with no parent.

    Returns {'href': parent URL, 'ok_paths': [paths Back may return to as they are]}:
    the parent's and every further ancestor's path, then the tab roots' paths (no query
    strings: /session covers Today and Practice).
    """
    if not endpoint or endpoint not in PARENT:
        return None
    args = dict(view_args or {})
    href = None
    ok_paths: list[str] = []
    seen = {endpoint}
    current, current_args = endpoint, args
    while current in PARENT:
        parent, extra = PARENT[current]
        if parent in seen:  # a cycle in the table is a bug; stop rather than loop
            break
        seen.add(parent)
        parent_args = dict(current_args) if extra is None else dict(extra)
        url = url_for(parent, **parent_args)
        if href is None:
            href = url
        path = url.split('?', 1)[0]
        if path not in ok_paths:
            ok_paths.append(path)
        # Only a page's own route arguments carry on up the chain; query extras do not.
        current, current_args = parent, (parent_args if extra is None else {})
    for root, root_args in TAB_ROOTS:
        path = url_for(root, **root_args).split('?', 1)[0]
        if path not in ok_paths:
            ok_paths.append(path)
    return {'href': href, 'ok_paths': ok_paths}
