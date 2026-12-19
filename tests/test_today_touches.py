"""Today's finishing touches from the prototype (ADR-081, TASK-1360):
"Want more today?", the seal calendar beside / under the session, and the
seal animation switch on Me."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as fh:
        return fh.read()


def test_want_more_links_to_practice():
    html = read('templates', 'study_session.html')
    assert 'id="sessionWantMore"' in html
    assert "url_for('study_session_page', mode='practice', extra='new_words')" in html
    assert "url_for('study_session_page', mode='practice', extra='reviews')" in html
    # after the tail prompt, so session.css can hide it while today's leftovers show
    assert html.index('id="sessionTailPrompt"') < html.index('id="sessionWantMore"')
    css = read('static', 'css', 'redesign', 'session.css')
    assert '#sessionTailPrompt:not(.d-none) ~ .want-more' in css


def test_seal_calendar_has_a_place_on_today_and_on_session_complete():
    html = read('templates', 'study_session.html')
    start = html.index('data-seal-slot="start"')
    assert start < html.index('id="sealCalendar"') < html.index('id="sessionStage"')
    done = html.index('data-seal-slot="done"')
    assert html.index('id="sessionSeal"') < done < html.index('id="sessionTailPrompt"')


def test_wide_screens_put_the_calendar_beside_the_session():
    css = read('static', 'css', 'redesign', 'session.css')
    wide = css[css.index('@media (width >= 1024px)'):]
    assert 'grid-template-columns: minmax(0, 1fr) minmax(300px, 360px)' in wide
    assert '.session-today > .seal-slot' in wide and '> .session-seal' in wide


def test_me_has_the_seal_animation_switch():
    assert 'id="meSealMotion"' in read('templates', 'profile.html')
    assert "wireSwitch('meSealMotion', 'ld-seal-motion')" in read('static', 'js', 'pages', 'profile.js')
    js = read('static', 'js', 'seals', 'seal-calendar.js')
    assert "const MOTION_KEY = 'ld-seal-motion'" in js and 'prefers-reduced-motion: reduce' in js
