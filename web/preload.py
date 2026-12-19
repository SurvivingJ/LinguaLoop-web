"""Work the gunicorn master does once before it forks the workers (--preload).

gunicorn.conf.py calls :func:`warm_shared_caches` in the master, after the app
is built and before any worker exists, and :func:`start_worker` in each worker
right after the fork.

Loading the big read-only word lists in the master means a worker restart (or
the second worker) does not pay for them again: the children start with the
lists already in memory, shared copy-on-write. ``gc.freeze()`` moves those
objects out of the collector's reach so a collection in a worker does not touch
(and so copy) every page that holds them.

What is warmed is set by two environment variables:

``PRELOAD_GLOSS_POOLS``
    ``study:gloss`` language-id pairs for ``definition_serving``'s gloss pool
    (the dim_word_senses + dim_vocabulary pages behind localised definitions
    and the word quiz). Default ``1:2,3:2`` (zh→en, ja→en: the pairs learners
    use as of 2026-12-12). Empty turns it off.
``PRELOAD_LEXICON_LANGUAGES``
    Language ids for the deterministic distractor lexicon
    (``vocabulary_ladder.deterministic.lexicon``). Default ``1,3``.

Fork safety: every module-level thread pool and the Supabase clients reset
themselves in the child through ``os.register_at_fork``, so nothing here has to
remember to do it.
"""

from __future__ import annotations

import gc
import logging
import os
import time

logger = logging.getLogger(__name__)

DEFAULT_GLOSS_POOLS = '1:2,3:2'
DEFAULT_LEXICON_LANGUAGES = '1,3'

# Set by gunicorn.conf.py when it loads: create_app then leaves the scheduler
# to the post_fork hook instead of starting it in the master.
SCHEDULER_IN_POST_FORK_ENV = 'LINGUADOJO_SCHEDULER_POST_FORK'


def scheduler_starts_post_fork() -> bool:
    return os.environ.get(SCHEDULER_IN_POST_FORK_ENV) == '1'


def parse_gloss_pairs(raw: str | None) -> list[tuple[int, int]]:
    """``"1:2, 3:2"`` → ``[(1, 2), (3, 2)]``; malformed entries are skipped."""
    pairs = []
    for part in (raw or '').split(','):
        part = part.strip()
        if not part:
            continue
        try:
            study, gloss = (int(x) for x in part.split(':'))
        except ValueError:
            logger.warning('PRELOAD_GLOSS_POOLS: ignoring %r (want study:gloss)', part)
            continue
        if study != gloss:
            pairs.append((study, gloss))
    return pairs


def parse_ids(raw: str | None) -> list[int]:
    ids = []
    for part in (raw or '').split(','):
        part = part.strip()
        if part.isdigit():
            ids.append(int(part))
        elif part:
            logger.warning('PRELOAD_LEXICON_LANGUAGES: ignoring %r', part)
    return ids


def warm_shared_caches(app) -> dict:
    """Load the configured word lists in this process; never raises.

    Returns ``{'gloss_pools': [...], 'lexicons': [...], 'seconds': float}`` for the log.
    """
    started = time.monotonic()
    done = {'gloss_pools': [], 'lexicons': []}
    try:
        from services.static_assets import warm_minified
        done['minified_static_files'] = warm_minified(app)
    except Exception:
        logger.exception('preload: static minify warm-up failed')
    db = getattr(app, 'supabase_service', None)
    if db is None:
        logger.warning('preload: no service client, nothing warmed')
        return {**done, 'seconds': 0.0}

    from services.vocabulary_ladder import definition_serving
    from services.vocabulary_ladder.deterministic.lexicon import get_lexicon

    for study, gloss in parse_gloss_pairs(os.environ.get('PRELOAD_GLOSS_POOLS', DEFAULT_GLOSS_POOLS)):
        try:
            pool = definition_serving.get_pool(db, study, gloss, timeout=120)
            if pool is not None and pool.ok:
                done['gloss_pools'].append(f'{study}:{gloss}')
        except Exception as exc:  # a failed warm only costs the first request time
            logger.warning('preload: gloss pool %s:%s failed: %s', study, gloss, exc)

    for language_id in parse_ids(os.environ.get('PRELOAD_LEXICON_LANGUAGES', DEFAULT_LEXICON_LANGUAGES)):
        try:
            if get_lexicon(db, language_id).entries:
                done['lexicons'].append(language_id)
        except Exception as exc:
            logger.warning('preload: lexicon %s failed: %s', language_id, exc)

    done['seconds'] = round(time.monotonic() - started, 1)
    return done


def before_fork(app) -> None:
    """Master, once, after the app is built and before the first fork."""
    summary = warm_shared_caches(app)
    logger.info('preload: warmed %s', summary)
    # The master serves nothing: drop its connections so no child inherits one.
    from services.supabase_factory import SupabaseFactory
    SupabaseFactory.forget_clients()
    gc.collect()
    gc.freeze()


def start_worker(app) -> None:
    """Each worker, right after the fork."""
    from web.scheduler import init_scheduler
    init_scheduler(app)
