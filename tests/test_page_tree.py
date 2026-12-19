"""Back goes one level up the page hierarchy (web/page_tree.py, ADR-081)."""

import ast
import os

from web import page_tree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

URLS = {
    'study_session_page': '/session', 'tests': '/tests', 'profile': '/profile',
    'test_preview': '/test/{slug}/preview', 'dual_translation_page': '/dual-translation',
}


def fake_url_for(endpoint, **kw):
    path = URLS[endpoint].format(**kw)
    extra = {k: v for k, v in kw.items() if '{' + k + '}' not in URLS[endpoint]}
    return path + ('?' + '&'.join(f'{k}={v}' for k, v in sorted(extra.items())) if extra else '')


def _page_endpoints():
    """Endpoints registered in web/pages.py (the page table), read without importing Flask."""
    tree = ast.parse(open(os.path.join(ROOT, 'web', 'pages.py'), encoding='utf-8').read())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Tuple) and len(node.elts) >= 2 and all(
                isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts[:2]):
            if node.elts[0].value.startswith('/'):
                found.add(node.elts[1].value)
    return found


def test_every_page_and_parent_in_the_tree_exists():
    pages = _page_endpoints()
    for child, (parent, _) in page_tree.PARENT.items():
        assert child in pages, child
        assert parent in pages, parent


def test_the_tree_has_no_cycles():
    for start in page_tree.PARENT:
        seen, node = set(), start
        while node in page_tree.PARENT:
            assert node not in seen, start
            seen.add(node)
            node = page_tree.PARENT[node][0]


def test_tab_roots_have_no_back():
    for root in ('study_session_page', 'tests', 'profile', None, 'login'):
        assert page_tree.back_for(root, {}, fake_url_for) is None


def test_a_test_goes_back_to_its_own_preview():
    back = page_tree.back_for('test_page', {'slug': 'market-day'}, fake_url_for)
    assert back['href'] == '/test/market-day/preview'
    # its ancestors first, then the tab roots
    assert back['ok_paths'] == ['/test/market-day/preview', '/tests', '/session', '/profile']


def test_a_drill_goes_back_to_practice_and_may_return_to_today():
    back = page_tree.back_for('counter_drill_page', {}, fake_url_for)
    assert back['href'] == '/session?mode=practice'
    assert back['ok_paths'] == ['/session', '/tests', '/profile']


def test_two_levels_under_practice():
    back = page_tree.back_for('dual_translation_profile_page', {}, fake_url_for)
    assert back['href'] == '/dual-translation'
    assert back['ok_paths'] == ['/dual-translation', '/session', '/tests', '/profile']


def test_me_pages_go_back_to_me():
    for endpoint in ('study_plan_page', 'word_list_page', 'calibration_page', 'placement_page',
                     'language_selection', 'knowledge_page'):
        assert page_tree.back_for(endpoint, {}, fake_url_for)['href'] == '/profile', endpoint
