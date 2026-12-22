"""Render smoke tests for the native-language (L1) picker UI (TASK-619).

These don't drive a real browser — they render the actual Jinja templates
through the Flask test client (route + base.html + extends), which catches
template syntax errors and confirms the new picker markup is present and
wired to the right endpoints/i18n keys. Full interactive click-through
(real login + live PATCH round-trip) is a manual step on top of this.
"""


from tests._page_source import page_source


class TestWelcome:
    """GET /welcome renders the shell onboarding.js draws the steps into."""

    def test_welcome_renders_and_saves_through_one_endpoint(self, client):
        html = page_source(client, '/welcome')
        assert 'id="wlStep"' in html and 'id="wlDock"' in html
        assert 'data-session-url="/session"' in html and 'data-placement-url="/placement"' in html
        assert "'/api/welcome'" in html
        assert 'mark-welcome-seen' not in html


class TestProfileNativeField:
    """GET /profile renders profile.html with the native-language setting."""

    def test_profile_renders_native_section(self, client):
        html = page_source(client, '/profile')
        assert 'nativeLanguageSection' in html
        assert 'nativeLanguageCards' in html
        assert 'profile.native_title' in html
        assert '/api/users/native-language' in html
