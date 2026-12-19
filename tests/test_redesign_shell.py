"""The 2026-11 redesign app shell in templates/base.html (see FOUNDATION hand-off)."""


def test_app_pages_carry_tabs_and_viewport_fit(client):
    html = client.get('/tests').get_data(as_text=True)
    assert 'viewport-fit=cover' in html
    assert 'id="ldTabbar"' in html
    assert 'ld-has-tabs' in html
    # the Tests tab is the current one on /tests
    assert 'class="ld-tab is-active" href="/tests' in html
    for area in ('auth', 'session', 'tests', 'prestudy', 'translation', 'trainers', 'settings'):
        assert f'/static/css/redesign/{area}.css' in html
    # everything the old navbar offered stays reachable
    for hook in ('id="logout-btn"', 'id="themeSwitcherMenu"', 'id="langSwitcherMenu"',
                 'data-lang-gate="zh"', 'data-lang-gate="ja"', 'data-bs-target="#reportModal"',
                 '/study-plan', '/word-list', '/calibration'):
        assert hook in html, hook


def test_redesign_stylesheets_are_versioned_and_long_cached(client):
    """The seven area stylesheets go through url_for('static'), so they carry a
    content hash (?v=) and are served with the one-year Cache-Control like every
    other static asset (services/static_assets.py)."""
    import re
    html = client.get('/tests').get_data(as_text=True)
    for area in ('auth', 'session', 'tests', 'prestudy', 'translation', 'trainers', 'settings'):
        m = re.search(rf'/static/css/redesign/{area}\.css\?v=([0-9a-f]{{10}})', html)
        assert m, area
        resp = client.get(f'/static/css/redesign/{area}.css?v={m.group(1)}')
        assert resp.status_code == 200
        assert 'max-age=31536000' in resp.headers.get('Cache-Control', ''), area


def test_bare_pages_have_no_tabs(client):
    html = client.get('/login').get_data(as_text=True)
    assert 'id="ldTabbar"' not in html
    assert 'ld-bare' in html


def test_task_mode_blocks_render(app):
    from flask import render_template_string
    tpl = ('{% extends "base.html" %}{% set task_mode = true %}'
           '{% block task_title %}Quiz{% endblock %}{% block task_back_href %}/tests{% endblock %}'
           '{% block content %}<div class="ld-stage">Q</div>{% endblock %}'
           '{% block dock %}<button class="ld-btn">Check</button>{% endblock %}')
    with app.test_request_context('/tests'):
        html = render_template_string(tpl)
    assert 'ld-body ld-task' in html
    assert 'class="ld-main ld-main--task"' in html
    assert '<div class="ld-dock ld-dock--page" id="ldDock"><button class="ld-btn">Check</button></div>' in html
    assert 'id="ldBack" href="/tests"' in html
    assert '<b id="ldTaskTitle">Quiz</b>' in html


def test_no_empty_dock_without_block(app):
    from flask import render_template_string
    with app.test_request_context('/tests'):
        html = render_template_string('{% extends "base.html" %}{% block content %}x{% endblock %}')
    assert 'id="ldDock"' not in html


def test_back_goes_one_level_up(client):
    """ADR-081: Back's target comes from web/page_tree.py, and the page lists the
    paths Back may return to as they are (its ancestors and the tab roots)."""
    import html as htmllib
    import json
    import re
    page = client.get('/test/market-day').get_data(as_text=True)
    assert 'id="ldBack" href="/test/market-day/preview"' in page
    m = re.search(r'data-ld-back="up" data-ld-back-ok="([^"]*)"', page)
    assert m
    assert json.loads(htmllib.unescape(m.group(1))) == [
        '/test/market-day/preview', '/tests', '/session', '/profile']
    drill = client.get('/counter-drill').get_data(as_text=True)
    assert 'id="ldBack" href="/session?mode=practice"' in drill
    assert 'data-ld-back="history"' not in drill


def test_phone_app_bar_shows_only_the_language(client):
    page = client.get('/tests').get_data(as_text=True)
    assert 'data-bs-target="#ldLangSheet"' in page
    assert 'id="ldLangSheet"' in page and 'data-ld-root="/tests"' in page
    assert 'ld-phone-only" data-ld-mode-toggle' not in page
    # tab glyphs
    for glyph in ('今', '練', '试', '我'):
        assert glyph in page


def test_practice_shows_the_icon_launcher(client):
    """ADR-081: Practice lists every tool as an icon, grouped Review / Drills / Trainer;
    Today keeps its quick-access chips."""
    practice = client.get('/session?mode=practice').get_data(as_text=True)
    assert 'class="ld-launcher"' in practice
    for key in ('practice.group_review', 'practice.group_drills', 'practice.group_trainer'):
        assert f'data-i18n="{key}"' in practice
    for path in ('/flashcards', '/dual-translation', '/classifier-drill', '/counter-drill',
                 '/particle-drill', '/conjugation-drill', '/grammar-drill/zh', '/grammar-drill/ja',
                 '/idiom-trainer/zh', '/idiom-trainer/ja', '/reading-drill', '/calibration'):
        assert f'href="{path}"' in practice, path
    assert 'id="sessionQuickTitle"' not in practice
    today = client.get('/session').get_data(as_text=True)
    assert 'id="sessionQuickTitle"' in today and 'class="ld-launcher"' not in today


def test_me_groups_settings_in_one_card(client):
    page = client.get('/profile').get_data(as_text=True)
    settings = page[page.index('me-settings'):page.index('me-profile"')]
    for hook in ('id="meLanguageRow"', 'data-bs-target="#ldLangSheet"', 'id="meThemeRow"',
                 'data-ld-mode-picker', 'data-ld-ui-lang-picker', 'data-bs-target="#reportModal"',
                 'data-ld-logout'):
        assert hook in settings, hook
    hub = page[page.index('me-links'):page.index('me-settings')]
    # the drills and trainers moved to the Practice launcher
    for path in ('/classifier-drill', '/counter-drill', '/reading-drill', '/calibration'):
        assert f'href="{path}"' not in hub, path
    assert 'ld-tab-me' in page


def test_test_selection_cards_are_paper():
    import os
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'static', 'js', 'pages', 'test-list.js'), encoding='utf-8').read()
    assert src.count('ld-paper') >= 3       # suggested, daily and list cards
    assert src.count('dataset.type = ') == 2 and 'data-type="${' in src
