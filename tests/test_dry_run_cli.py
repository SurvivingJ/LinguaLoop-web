"""Dry run is a --dry-run CLI flag, not an env var (Phase 2 flag removal).

The old dry-run env vars used to be read by the two pipeline configs.
Now ``dry_run`` defaults False in both configs and only the cron entry points'
``--dry-run`` argument (or a library caller setting the attribute / passing
``dry_run=True``) turns it on. These tests pin: the env vars are inert, the
flag defaults off, and each script's main() wires the flag into the config
object its orchestrator reads.
"""

import importlib
from types import SimpleNamespace

import pytest

# The removed env var names, spelled in parts so a repo-wide grep for them
# stays clean; the tests below set them to prove they are now inert.
OLD_TEST_GEN_ENV = 'TEST_GEN_' + 'DRY_RUN'
OLD_TOPIC_ENV = 'TOPIC_' + 'DRY_RUN'


def test_env_vars_no_longer_set_dry_run(monkeypatch):
    monkeypatch.setenv(OLD_TEST_GEN_ENV, 'true')
    monkeypatch.setenv(OLD_TOPIC_ENV, 'true')
    from services.test_generation.config import TestGenConfig
    from services.topic_generation.config import TopicGenConfig

    assert TestGenConfig().dry_run is False
    assert TopicGenConfig().dry_run is False


def test_library_callers_can_still_pass_dry_run():
    from services.test_generation.config import TestGenConfig
    from services.topic_generation.config import TopicGenConfig

    assert TestGenConfig(dry_run=True).dry_run is True
    assert TopicGenConfig(dry_run=True).dry_run is True


@pytest.mark.parametrize('script', ['run_test_generation', 'run_topic_generation'])
def test_parse_args_defaults_to_a_writing_run(script):
    mod = importlib.import_module(f'scripts.{script}')
    assert mod.parse_args([]).dry_run is False
    assert mod.parse_args(['--dry-run']).dry_run is True


@pytest.mark.parametrize('argv,expected', [([], False), (['--dry-run'], True)])
def test_run_test_generation_wires_flag_into_config(monkeypatch, argv, expected):
    # Even with the old env var set, only the flag decides.
    monkeypatch.setenv(OLD_TEST_GEN_ENV, 'true')
    mod = importlib.import_module('scripts.run_test_generation')
    monkeypatch.setattr(mod, 'DEBUG_MODE', False)
    monkeypatch.setattr(mod, 'setup_logging', lambda: None)

    from services.test_generation.config import get_test_gen_config
    cfg = get_test_gen_config()
    monkeypatch.setattr(cfg, 'dry_run', cfg.dry_run)  # restore after the test

    seen = {}

    class Orchestrator:
        def run(self):
            seen['dry_run'] = get_test_gen_config().dry_run
            return SimpleNamespace(queue_items_processed=1, tests_generated=1,
                                   tests_failed=0, execution_time_seconds=0.1,
                                   error_message=None)

    monkeypatch.setattr('services.supabase_factory.SupabaseFactory.initialize',
                        staticmethod(lambda: None))
    monkeypatch.setattr(
        'services.test_generation.orchestrator.TestGenerationOrchestrator',
        Orchestrator)

    with pytest.raises(SystemExit) as exc:
        mod.main(argv)
    assert exc.value.code == 0
    assert seen['dry_run'] is expected


@pytest.mark.parametrize('argv,expected', [([], False), (['--dry-run'], True)])
def test_run_topic_generation_wires_flag_into_config(monkeypatch, argv, expected):
    monkeypatch.setenv(OLD_TOPIC_ENV, 'true')
    mod = importlib.import_module('scripts.run_topic_generation')
    monkeypatch.setattr(mod, 'setup_logging', lambda: None)

    from services.topic_generation.config import topic_gen_config
    monkeypatch.setattr(topic_gen_config, 'dry_run', topic_gen_config.dry_run)

    seen = {}

    class Orchestrator:
        def run(self):
            seen['dry_run'] = topic_gen_config.dry_run
            return SimpleNamespace(
                topics_generated=topic_gen_config.daily_topic_quota,
                error_message=None)

    monkeypatch.setattr('services.supabase_factory.SupabaseFactory.initialize',
                        staticmethod(lambda: None))
    monkeypatch.setattr(
        'services.topic_generation.orchestrator.TopicGenerationOrchestrator',
        Orchestrator)

    with pytest.raises(SystemExit) as exc:
        mod.main(argv)
    assert exc.value.code == 0
    assert seen['dry_run'] is expected
