# services/calibration_service.py
"""Calibration service — build items, record answers, report the ability curve.

Calibration is a measuring instrument, not a lesson. It sits outside session
planning: nothing here writes to ELO, mastery, or weekly plan state directly. See
decision 4 in ``migrations/calibration_sessions_and_ability.sql`` for why — a
measurement that silently moved the thing it measures would be a feedback loop,
not a calibration. The one sanctioned path to the ratings is the hand-off at the
end of a definition-mode run (:func:`apply_calibration_to_ratings`, TASK-752),
which calls the guarded SQL writer and owns none of its policy.

The item shape is: one prompt word, four definitions, exactly one of them right.
The three wrong ones come from ``semantic_distractors()`` (ADR-025, ADR-090), which
makes them related and difficulty-matched, but never a meaning of the word.

Since TASK-769/770 this module does not BUILD items or GRADE answers in Python.
Both are single SQL functions -- ``calibration_build_items`` and
``calibration_record_answer`` -- because the work was never the expensive part:
answering one item cost eight sequential Supabase round trips and serving one
cost seven, on a link whose median round trip is ~65 ms. What is left here is
the estimator, which is genuinely Python's job.
"""

from __future__ import annotations

import logging
import math
from typing import Optional

from services import language_registry
from services.supabase_factory import get_supabase_admin
from services.vocabulary.usual_spelling import shown

logger = logging.getLogger(__name__)

#: Options per item. Four is a product constant, not a tunable: the UI, the
#: 1-in-4 guess rate the ability curve assumes, and the over-fetch in
#: semantic_distractors' pool all assume it.
OPTIONS_PER_ITEM = 4

#: Chance of a correct answer with no knowledge at all. Fixed, not fitted: with
#: four options it is known a priori, and fitting it as a free parameter on a few
#: dozen responses makes the fit wander badly.
GUESS_RATE = 1.0 / OPTIONS_PER_ITEM

#: Most items one /next may build. Mirrors the clamp inside
#: ``calibration_build_items`` -- the SQL is the authority, this only stops the
#: service asking for something it knows will be trimmed.
MAX_BATCH = 25

#: log(0.85 / 0.15) — the logit of the 85% knowledge target the ADR-024 contract
#: names. Precomputed because it is a constant of the contract, not of the data.
_LOGIT_85 = math.log(0.85 / 0.15)

#: Below this many answers the curve is not identifiable and the fit returns None
#: rather than a confident-looking number derived from nothing.
MIN_RESPONSES_FOR_FIT = 12

#: Measured standard error of ability_zipf_85, in Zipf points, by answer count.
#:
#: From 60 simulated learners per row (scripts/calibration_estimator_bias.py,
#: --learner logistic, 2026-09-08). The headline finding is that after TASK-764
#: **bias is negligible at every size** (|bias| <= 0.12, mostly <= 0.05) and
#: PRECISION is the binding constraint instead:
#:
#:     items    bias      sd   p90|err|
#:        20  -0.118   0.631      0.95
#:        40  -0.053   0.416      0.57
#:        60  -0.035   0.270      0.43
#:        84  -0.040   0.238      0.39
#:       120  -0.044   0.157      0.26
#:       200  -0.002   0.156      0.26
#:       300  -0.051   0.109      0.20
#:
#: This matters for ADR-024, whose Zipf->ELO mapping the wiki log records as
#: swinging 430 points across plausible definitions: a +-0.27 Zipf standard error
#: at 60 items is not a rounding detail there. Consumers should read
#: `ability_zipf_85_sd` and propagate it rather than treating the point estimate
#: as exact.
_SD_BY_ITEMS = [(20, 0.63), (40, 0.42), (60, 0.27), (84, 0.24),
                (120, 0.16), (200, 0.16), (300, 0.11)]


def expected_sd(answered: int) -> Optional[float]:
    """Expected standard error of ability_zipf_85 at this many answers.

    Linearly interpolated between the measured points above, flat outside them.
    An estimate of the estimate's own precision, not a guarantee.
    """
    if answered < MIN_RESPONSES_FOR_FIT:
        return None
    if answered <= _SD_BY_ITEMS[0][0]:
        return _SD_BY_ITEMS[0][1]
    if answered >= _SD_BY_ITEMS[-1][0]:
        return _SD_BY_ITEMS[-1][1]
    for (n0, sd0), (n1, sd1) in zip(_SD_BY_ITEMS, _SD_BY_ITEMS[1:]):
        if n0 <= answered <= n1:
            span = n1 - n0
            return sd0 + (sd1 - sd0) * ((answered - n0) / span) if span else sd0
    return None


class CalibrationError(Exception):
    """Raised when an item cannot be built or an answer cannot be recorded."""


#: The two item shapes. They are different distractor problems, not a display
#: toggle: 'definition' needs semantic nearness, 'pronunciation' needs
#: audio/orthographic confusability, and they share no picker.
MODE_DEFINITION = 'definition'
MODE_PRONUNCIATION = 'pronunciation'
MODES = (MODE_DEFINITION, MODE_PRONUNCIATION)
#: services/calibration_placement.py MODE; not a mode this service starts.
MODE_PLACEMENT = 'placement'

#: Languages with enough stored readings to run pronunciation mode. English has
#: 21 senses with a pronunciation out of 6,555 (0.3%), so an English
#: pronunciation run would fail to build almost every item; it is refused at the
#: route rather than silently degrading. zh has 3,890 words and ja 2,385.
PRONUNCIATION_LANGUAGE_IDS = tuple(language_registry.ids_with('pronunciation_calibration'))


def start_session(user_id: str, word_language_id: int,
                  definition_language_id: int,
                  mode: str = MODE_DEFINITION) -> dict:
    """Open a calibration session and return it."""
    if mode not in MODES:
        raise CalibrationError(f'unknown calibration mode {mode!r}')
    if mode == MODE_PRONUNCIATION and int(word_language_id) not in PRONUNCIATION_LANGUAGE_IDS:
        raise CalibrationError(
            'pronunciation calibration is available for Chinese and Japanese only')

    db = get_supabase_admin()
    resp = db.table('calibration_sessions').insert({
        'user_id': user_id,
        'word_language_id': int(word_language_id),
        'definition_language_id': int(definition_language_id),
        'mode': mode,
    }).execute()
    if not resp.data:
        raise CalibrationError('could not open calibration session')
    return resp.data[0]


def get_session(user_id: str, session_id: str) -> Optional[dict]:
    """Fetch a session, but only if it belongs to this user.

    The ownership check is here rather than left to RLS because the Flask layer
    talks to Supabase with the service role, which bypasses RLS entirely. Without
    this, a session id from another account would be readable.
    """
    db = get_supabase_admin()
    resp = (db.table('calibration_sessions')
              .select('*')
              .eq('id', session_id)
              .eq('user_id', user_id)
              .limit(1)
              .execute())
    rows = resp.data or []
    return rows[0] if rows else None


def build_items(user_id: str, session: dict, count: int = 1) -> dict:
    """Build up to ``count`` items in ONE round trip, persisting what was served.

    TASK-770. Everything this used to do in Python -- pick an anchor, fetch
    distractors, insert the response, shuffle four options, insert them, bump the
    served counter -- now happens inside ``calibration_build_items``. The old
    version cost six Supabase round trips and two slow RPCs PER ITEM (~1.8-2.1 s
    measured); twenty items is now one request.

    The distractor pickers are gone from this module for the same reason. They
    were two round trips on the hot path and their results are cached in SQL
    (TASK-773); ``semantic_distractors`` is deterministic, so the cache returns
    the identical foils. The random-foil fallback is retired with them: a batch
    builder that comes up short on one anchor simply uses the next, which is
    strictly better than padding an item with foils that make it answerable by
    elimination.

    Returns ``{'items': [...], 'built': int, 'exhausted': bool}``.
    ``exhausted`` is True only when the language pair has no unseen anchors left
    -- NOT when a batch merely happened to build nothing.
    """
    db = get_supabase_admin()
    mode = session.get('mode') or MODE_DEFINITION
    wanted = max(1, min(int(count or 1), MAX_BATCH))

    try:
        resp = db.rpc('calibration_build_items', {
            'p_session_id': session['id'],
            'p_user_id': user_id,
            'p_word_language_id': int(session['word_language_id']),
            'p_definition_language_id': int(session['definition_language_id']),
            'p_mode': mode,
            'p_count': wanted,
        }).execute()
    except Exception as exc:
        logger.error('calibration_build_items failed: %s', exc)
        raise CalibrationError('could not build calibration items') from exc

    payload = resp.data if isinstance(resp.data, dict) else {}
    items = payload.get('items') or []
    if mode == MODE_DEFINITION:
        for item in items:
            item['lemma'] = shown(item.get('lemma'), session['word_language_id'])
    built = int(payload.get('built') or 0)
    skipped = int(payload.get('skipped') or 0)
    filled = int(payload.get('filled') or 0)

    if skipped:
        # Expected to be ~0 once the distractor cache is built. A persistently
        # high number means either the cache is cold for this language pair or
        # real anchors cannot be filled, and both are worth seeing.
        logger.info(
            'calibration batch: built %d/%d, skipped %d anchors, filled %d cold '
            '(session %s, mode %s)', built, wanted, skipped, filled,
            session['id'], mode)

    session['items_served'] = int(session.get('items_served', 0)) + built
    return {
        'items': items,
        'built': built,
        'exhausted': bool(payload.get('exhausted')),
    }


def next_item(user_id: str, session: dict) -> Optional[dict]:
    """One item, or None when the language pair is exhausted.

    Kept as the single-item face of :func:`build_items` so callers that only want
    one need not change. The correct answer is still recorded server-side and
    never sent to the client as a flag; the client learns which option was right
    only when it submits one.
    """
    batch = build_items(user_id, session, count=1)
    if batch['items']:
        return batch['items'][0]
    if batch['exhausted']:
        return None
    # Anchors were available but none could be filled. Same outcome the old
    # builder produced when an anchor came up short of foils.
    raise CalibrationError('could not build an item for this word')


def record_answer(user_id: str, session: dict, response_id: int,
                  position: Optional[int], latency_ms: Optional[int] = None) -> dict:
    """Grade and persist one answer in ONE round trip.

    TASK-769. This was eight sequential Supabase calls -- a session read, a
    response read, an options read, three writes and an ability RPC -- for ~570 ms
    of latency the learner felt as a lag between clicking and seeing whether they
    were right. ``calibration_record_answer`` does all of it, and returns the two
    running counts the header needs, so nothing else is asked for afterwards.

    `position` may be None, meaning the learner skipped. A skip is recorded as
    incorrect: not knowing is the thing being measured, and dropping skips would
    bias the curve upward.

    Ownership, session membership and double-answer checks all live in the RPC
    and come back as an ``error`` string, which is re-raised here as the same
    :class:`CalibrationError` the route has always turned into a 400.
    """
    db = get_supabase_admin()
    try:
        resp = db.rpc('calibration_record_answer', {
            'p_response_id': int(response_id),
            'p_user_id': user_id,
            'p_session_id': session['id'],
            'p_position': position,
            'p_latency_ms': latency_ms,
        }).execute()
    except Exception as exc:
        logger.error('calibration_record_answer failed for response %s: %s',
                     response_id, exc)
        raise CalibrationError('could not record the answer') from exc

    result = resp.data if isinstance(resp.data, dict) else {}
    if result.get('error'):
        raise CalibrationError(str(result['error']))

    answered = int(result.get('answered') or 0)
    correct = int(result.get('correct') or 0)
    session['items_answered'] = answered
    session['items_correct'] = correct

    return {
        'is_correct': bool(result.get('is_correct')),
        'correct_position': result.get('correct_position'),
        'skipped': bool(result.get('skipped')),
        # The running header reads these directly. Computing them used to mean
        # calling calibration_ability() on the hot path to read two integers out
        # of a report whose every other field was thrown away.
        'answered': answered,
        'correct': correct,
    }


def discard_unanswered(user_id: str, session: dict) -> int:
    """Drop items that were prefetched but never reached. Best-effort.

    TASK-770. Prefetching means a learner who stops mid-batch leaves served rows
    with is_correct NULL. They never affected an estimate -- every consumer
    filters on is_correct IS NOT NULL -- but they would keep their anchors marked
    "already seen" for the session and leave items_served overstating the run.

    Never fatal: a learner's result must not be lost because tidying failed.
    """
    db = get_supabase_admin()
    try:
        resp = db.rpc('calibration_discard_unanswered', {
            'p_session_id': session['id'],
            'p_user_id': user_id,
        }).execute()
    except Exception as exc:
        logger.warning('calibration_discard_unanswered failed for session %s: %s',
                       session['id'], exc)
        return 0
    return resp.data if isinstance(resp.data, int) else 0


def _log_likelihood(points: list[tuple[float, bool]], slope: float,
                    midpoint: float, guess: float = GUESS_RATE) -> float:
    """Log-likelihood of the responses under a guess-floored logistic.

    p(z) = c + (1 - c) * sigma(slope * (z - midpoint)), with c = ``guess``, the
    1-in-4 guess rate unless given. `midpoint` is the Zipf at which *true knowledge* is 0.5,
    so the observed accuracy there is 0.625, not 0.5 — the guess floor lifts the
    whole curve and is exactly what the band-interpolation estimator ignored.
    """
    total = 0.0
    for zipf, correct in points:
        # Guard the exponent: a steep slope far from the midpoint overflows.
        x = slope * (zipf - midpoint)
        if x < -60.0:
            knowledge = 0.0
        elif x > 60.0:
            knowledge = 1.0
        else:
            knowledge = 1.0 / (1.0 + math.exp(-x))
        p = guess + (1.0 - guess) * knowledge
        p = min(max(p, 1e-9), 1.0 - 1e-9)
        total += math.log(p) if correct else math.log(1.0 - p)
    return total


def _fit_ability(points: list[tuple[float, bool]]) -> tuple[Optional[float], Optional[float]]:
    """Maximum-likelihood fit of the knowledge curve. Returns (zipf_85, zipf_50).

    Replaces the piecewise-linear interpolation between band midpoints that
    TASK-764 measured as biased high by ~+0.24 Zipf. Two things change:

    * It fits the RAW responses, so nothing is discretized into 0.5-wide bands.
      The old bias was a discretization artifact — a step in ability falling
      inside a band was smeared into a partial average, and interpolating up to a
      high target landed late.
    * It models the 1-in-4 guess floor explicitly, so "85%" means 85% of words
      genuinely known rather than 85% of items answered right. Those differ by a
      lot near the bottom of the curve, which is where a struggling learner sits.

    Coarse-to-fine grid search rather than gradient descent: the surface is
    two-dimensional and well behaved, a grid cannot diverge or land in a local
    optimum the way an unbounded Newton step can, and at these sizes it costs
    under a millisecond.

    Returns (None, None) when the data cannot identify a curve — too few
    responses, or every answer the same, where the likelihood is maximised by an
    arbitrarily steep slope anywhere outside the observed range.
    """
    if len(points) < MIN_RESPONSES_FOR_FIT:
        return None, None
    outcomes = {correct for _, correct in points}
    if len(outcomes) < 2:
        return None, None

    zipfs = [z for z, _ in points]
    lo, hi = min(zipfs), max(zipfs)
    if hi - lo < 0.5:
        return None, None

    #: A curve flatter than this shows no relationship between word frequency and
    #: whether the learner got it right. The likelihood is then maximised by an
    #: almost-flat logistic whose 85% point sits arbitrarily far away, which is how
    #: a session of random answers produced ability_zipf_85 = 8.43 — a Zipf no word
    #: in the corpus reaches (the maximum is 6.56). Unidentifiable, so report None.
    min_slope = 0.35

    # Slope is searched in log space: the difference between 1.0 and 2.0 matters,
    # the difference between 19 and 20 does not.
    slope_grid = [math.exp(v) for v in
                  [(-0.7 + 0.13 * i) for i in range(28)]]        # ~0.50 .. ~26
    span = hi - lo
    mid_lo, mid_hi = lo - 0.5 * span, hi + 0.5 * span

    def search(slopes: list[float], mids: list[float]) -> tuple[float, float, float]:
        best = (-math.inf, slopes[0], mids[0])
        for slope in slopes:
            for mid in mids:
                ll = _log_likelihood(points, slope, mid)
                if ll > best[0]:
                    best = (ll, slope, mid)
        return best

    coarse_mids = [mid_lo + (mid_hi - mid_lo) * i / 47.0 for i in range(48)]
    _, slope, mid = search(slope_grid, coarse_mids)

    # Refine around the coarse optimum.
    fine_slopes = [slope * math.exp(-0.13 + 0.013 * i) for i in range(21)]
    step = (mid_hi - mid_lo) / 47.0
    fine_mids = [mid - step + (2 * step) * i / 20.0 for i in range(21)]
    best_ll, slope, mid = search(fine_slopes, fine_mids)

    if slope < min_slope:
        return None, None

    # IDENTIFIABILITY. A two-parameter curve can always be bent through noise, and
    # a fit of noise still yields a confident-looking number — a session of random
    # answers produced a midpoint of 3.77 with no frequency relationship in the
    # data at all. So require the curve to beat the null model (one constant
    # accuracy, no dependence on frequency) by more than chance would give. The
    # threshold is a likelihood-ratio test at 2 degrees of freedom: chi-square
    # 5.99 at p=0.05, i.e. a log-likelihood gain of about 3.
    accuracy = sum(1 for _, correct in points if correct) / len(points)
    accuracy = min(max(accuracy, 1e-9), 1.0 - 1e-9)
    null_ll = sum(math.log(accuracy) if correct else math.log(1.0 - accuracy)
                  for _, correct in points)
    if best_ll - null_ll < 3.0:
        return None, None

    # knowledge(z) = 0.5 at the midpoint; = 0.85 at midpoint + logit(0.85)/slope.
    zipf_50 = mid
    zipf_85 = mid + _LOGIT_85 / slope

    # A crossing outside the words actually asked about is an extrapolation, not a
    # measurement. The bound is the OBSERVED range, not the wider search envelope:
    # a learner who got everything right has a crossing somewhere below the easiest
    # word we showed them, and the honest answer is "not measured yet", not a
    # number invented past the edge of the evidence.
    if not (lo <= zipf_85 <= hi):
        zipf_85 = None
    if not (lo <= zipf_50 <= hi):
        zipf_50 = None
    return zipf_85, zipf_50


#: Slope of the frequency prior every reader of the ability uses (services/prestudy.py ``prior_p_known``,
#: SQL ``recommended_tests_ranked``).
_PRIOR_SLOPE = 1.5


def _fit_ability_with_skips(points: list[tuple[float, bool]], skips: int) -> Optional[float]:
    """zipf_85 of answers that include "I don't know" (placements, ADR-094); None when not measured.

    ``skips`` of the wrong answers were "I don't know". A learner who skips part of what they do not know
    guesses only on the rest, so P(right) = K + (1 - K)(1 - s)/4, with s the share of unknown words
    skipped: wrong picks are 3/4 of the guesses, so s = skips / (skips + wrong picks * 4/3).

    One parameter: K is the prior's own curve, so a placement of 40-60 words is enough, and the ability is
    the one that makes the prior fit the answers best. None under the rules of :func:`_fit_ability`: too few
    answers, all alike, a crossing outside the words asked, or a curve no better than one constant accuracy.
    """
    if len(points) < MIN_RESPONSES_FOR_FIT or len({c for _, c in points}) < 2:
        return None
    lo, hi = min(z for z, _ in points), max(z for z, _ in points)
    if hi - lo < 0.5:
        return None
    wrong_picks = sum(1 for _, c in points if not c) - skips
    guess = GUESS_RATE * (1.0 - skips / (skips + wrong_picks / (1.0 - GUESS_RATE)))

    def fit(ability: float) -> float:
        return _log_likelihood(points, _PRIOR_SLOPE, ability - _LOGIT_85 / _PRIOR_SLOPE, guess)

    coarse = max((lo - 0.1 + 0.1 * i for i in range(int((hi - lo) / 0.1) + 3)), key=fit)
    best = max((coarse - 0.1 + 0.01 * i for i in range(21)), key=fit)
    accuracy = sum(1 for _, c in points if c) / len(points)
    constant = sum(math.log(accuracy if c else 1.0 - accuracy) for _, c in points)
    if not lo <= best <= hi or fit(best) <= constant:
        return None
    return round(best, 2)


def _fit_points(db, session_id: str) -> list[tuple[float, bool]]:
    """Raw (zipf, correct) pairs for a session — the fit's input."""
    rows = (db.table('calibration_responses')
              .select('anchor_zipf, is_correct')
              .eq('session_id', session_id)
              .not_.is_('is_correct', 'null')
              .not_.is_('anchor_zipf', 'null')
              .limit(5000)
              .execute().data) or []
    return [(float(r['anchor_zipf']), bool(r['is_correct'])) for r in rows]


def ability(user_id: str, session: dict) -> dict:
    """The Zipf knowledge curve and where it crosses.

    `ability_zipf_85` is the statistic the ADR-024 §1.2 contract names: the Zipf
    at which *knowledge* crosses 85%. It is None until the data can identify it —
    an honest "not measured yet" rather than an extrapolation.

    The per-band curve still comes from the SQL RPC, because that is the evidence
    the UI shows. The crossings come from :func:`_fit_ability`, which owns them
    outright: two estimators disagreeing about the headline number would be worse
    than either.

    This is NOT on the hot path. It used to be called after every answer with
    ``fit=False``, purely to read `answered` and `correct` out of a report whose
    every other field was then discarded — 47 ms of SQL plus a round trip for two
    integers. Since TASK-769 the grading RPC returns those counts itself, so this
    runs only at /end, where someone actually reads the curve.
    """
    db = get_supabase_admin()
    try:
        resp = db.rpc('calibration_ability', {
            'p_session_id': session['id'],
        }).execute()
        report = resp.data or {}
    except Exception as exc:
        logger.error('calibration_ability failed for session %s: %s',
                     session['id'], exc)
        return {'answered': 0, 'correct': 0, 'bands': [],
                'ability_zipf_85': None, 'ability_zipf_50': None,
                'confidence': 'none'}

    try:
        zipf_85, zipf_50 = _fit_ability(_fit_points(db, session['id']))
        report['ability_zipf_85'] = zipf_85
        report['ability_zipf_50'] = zipf_50
    except Exception as exc:
        logger.error('ability fit failed for session %s: %s', session['id'], exc)
        report['ability_zipf_85'] = None
        report['ability_zipf_50'] = None

    # Confidence is recomputed here, overriding the RPC's item-count heuristic.
    # The RPC's thresholds were a guess made before the estimator was measured;
    # these are read off the measured standard error, which is the honest basis —
    # bias is negligible at every size, so precision is what "confident" means.
    answered = int(report.get('answered') or 0)
    sd = expected_sd(answered)
    report['ability_zipf_85_sd'] = sd
    if report.get('ability_zipf_85') is None or sd is None:
        report['confidence'] = 'none'
    elif sd > 0.40:
        report['confidence'] = 'low'
    elif sd > 0.20:
        report['confidence'] = 'medium'
    else:
        report['confidence'] = 'good'
    return report


def pooled_ability(user_id: str, language_id: int,
                   mode: str = MODE_DEFINITION) -> dict:
    """Ability pooled over ALL of this user's sessions in one language and mode.

    Pooling rather than reporting the last session, because precision is the
    binding constraint on this estimate and precision is what pooling buys: the
    measured standard error falls from 0.63 Zipf at 20 answers to 0.27 at 60 and
    0.16 at 120. A learner who does three short runs should get the benefit of all
    three, and there is no reason to prefer the most recent one — vocabulary
    knowledge does not decay over the span of a few sessions.

    Modes are pooled separately, never averaged together: 'definition' measures
    vocabulary knowledge and 'pronunciation' measures reading ability, and the
    consumer of this number (test selection) wants the former.

    A placement also measures vocabulary knowledge: the meaning answers of every
    placement that reached a result, and was not answered too fast to be read,
    join the 'definition' pool (ADR-094). Its readings and extra questions do not.
    A pool that holds a placement is fitted by :func:`_fit_ability_with_skips`.
    """
    db = get_supabase_admin()

    modes = [mode, MODE_PLACEMENT] if mode == MODE_DEFINITION else [mode]
    sessions = [s for s in (db.table('calibration_sessions')
                  .select('id, mode, result')
                  .eq('user_id', user_id)
                  .eq('word_language_id', int(language_id))
                  .in_('mode', modes)
                  .limit(1000)
                  .execute().data) or []
                if s['mode'] != MODE_PLACEMENT
                or (s.get('result') and not s['result'].get('fast'))]
    with_placement = any(s['mode'] == MODE_PLACEMENT for s in sessions)
    session_ids = [s['id'] for s in sessions]
    if not session_ids:
        return {'ability_zipf': None, 'ability_se': None, 'items_answered': 0,
                'sessions_pooled': 0, 'bands': []}

    points: list[tuple[float, bool]] = []
    skips = 0
    band_counts: dict[int, list[int]] = {}
    for start in range(0, len(session_ids), 50):
        chunk = session_ids[start:start + 50]
        rows = (db.table('calibration_responses')
                  .select('anchor_zipf, is_correct, zipf_band, item_kind, probe_kind, '
                          'chosen_sense_id, chosen_position')
                  .in_('session_id', chunk)
                  .not_.is_('is_correct', 'null')
                  .not_.is_('anchor_zipf', 'null')
                  .limit(5000)
                  .execute().data) or []
        for r in rows:
            # Placement rows only: readings and extra questions are not vocabulary answers.
            if r.get('item_kind') not in (None, 'meaning') or r.get('probe_kind'):
                continue
            correct = bool(r['is_correct'])
            if not correct and r.get('chosen_sense_id') is None and r.get('chosen_position') is None:
                skips += 1
            points.append((float(r['anchor_zipf']), correct))
            if r.get('zipf_band') is not None:
                slot = band_counts.setdefault(int(r['zipf_band']), [0, 0])
                slot[0] += 1
                slot[1] += 1 if correct else 0

    zipf_85 = _fit_ability_with_skips(points, skips) if with_placement else _fit_ability(points)[0]
    return {
        'ability_zipf': zipf_85,
        'ability_se': expected_sd(len(points)) if zipf_85 is not None else None,
        'items_answered': len(points),
        'sessions_pooled': len(session_ids),
        'bands': [{'band': b, 'n': n, 'correct': c,
                   'known_share': round(c / n, 3) if n else None}
                  for b, (n, c) in sorted(band_counts.items())],
    }


def write_calibration_state(user_id: str, language_id: int,
                            mode: str = MODE_DEFINITION) -> Optional[dict]:
    """Persist pooled ability to `user_calibration_state` for test selection.

    This is the whole handoff. Calibration writes the table; selection reads it
    (features/vocabulary-aware-test-selection.tech §1.1). Neither calls the other,
    so this function does not touch `user_skill_ratings`, `get_recommended_tests`
    or `process_test_submission` — ADR-024 §4/§5 put the rating write behind hard
    guards and an audit trail that belong with that writer, not here.

    FAILS CLOSED. If the table is absent the migration has not been applied, and
    this logs and returns None rather than raising: a learner finishing a
    calibration run must not see an error because a downstream integration is not
    switched on yet. Returns None on any write failure for the same reason.
    """
    report = pooled_ability(user_id, language_id, mode)
    if not report['items_answered']:
        return None

    db = get_supabase_admin()
    try:
        db.table('user_calibration_state').upsert({
            'user_id': user_id,
            'language_id': int(language_id),
            'mode': mode,
            'ability_zipf': report['ability_zipf'],
            'ability_se': report['ability_se'],
            'band_accuracies': report['bands'],
            'items_answered': report['items_answered'],
            'sessions_pooled': report['sessions_pooled'],
            'last_run_at': 'now()',
        }, on_conflict='user_id,language_id,mode').execute()
    except Exception as exc:
        logger.warning(
            'user_calibration_state not written for user=%s lang=%s mode=%s (%s). '
            'If this is PGRST205, apply '
            'migrations/calibration_user_state_and_zipf_to_elo.sql — the handoff '
            'to test selection is off until then.',
            user_id, language_id, mode, str(exc)[:160])
        return None
    return report


def apply_calibration_to_ratings(user_id: str,
                                 language_id: int) -> Optional[list]:
    """Hand the freshly published state to the guarded rating writer (TASK-752).

    Every rule — gates G1-G6, seed vs. damped correction, the clamp, the audit
    row — lives in ``apply_calibration_to_skill_ratings`` (TASK-747). Nothing is
    re-checked here, so this cannot bypass a gate. A refusal is a normal outcome:
    it comes back as a ``skipped`` decision naming its gate, and is returned like
    any other so the result view can show it.

    NON-FATAL. Returns None, logged, if the call itself fails — a learner's
    calibration result must never be lost because the rating write could not run.
    """
    db = get_supabase_admin()
    try:
        resp = db.rpc('apply_calibration_to_skill_ratings', {
            'p_user_id': user_id,
            'p_language_id': int(language_id),
        }).execute()
    except Exception as exc:
        logger.warning(
            'apply_calibration_to_skill_ratings failed for user=%s lang=%s (%s); '
            'the calibration result is kept and ratings are unchanged.',
            user_id, language_id, str(exc)[:160])
        return None
    data = resp.data if isinstance(resp.data, dict) else {}
    decisions = data.get('decisions')
    return list(decisions) if isinstance(decisions, list) else []


def apply_calibration_to_vocabulary(user_id: str, session: dict) -> Optional[dict]:
    """Write BKT evidence for the answered anchors of a definition-mode run.

    TASK-873 (cold start 4B). Calibration used to write only calibration tables,
    ``user_calibration_state`` and ELO. This sends each answered anchor sense
    through the batch word-test RPC so ``user_vocabulary_knowledge`` reflects what
    the run showed.

    Exercise type: semantically ``definition_match`` (a four-option definition
    recognition item, as in the post-test word quiz). The batch RPC takes no
    ``p_exercise_type`` and applies ``bkt_update_word_test``, whose slip 0.05 /
    guess 0.25 / transit 0.05 equal the ``definition_match`` branch of
    ``bkt_update_exercise``; a SQL test pins the equality.

    Rules:
      * Definition mode only. Pronunciation runs are never sent.
      * Idempotent through ``calibration_sessions.bkt_applied_at``: the write is
        claimed with a conditional UPDATE, so a second ``/end`` is a no-op.
      * Predicate ``answered_at IS NOT NULL AND is_correct IS NOT NULL``. An
        explicit skip ("I don't know") is stored with ``chosen_sense_id`` NULL,
        ``is_correct`` false and ``answered_at`` set, so it is sent as wrong,
        exactly like a wrong option. Never-answered items are ignored.
      * ``side_effects=False``: no flashcards, no ladder rows (admission goes
        through the daily quota and the supply gate), no frequency inference.

    NON-FATAL. Any failure is logged at WARNING and the marker is reset
    (best effort) so a retried ``/end`` can try again. Returns the summary
    ``{'sent': n}`` when the write ran, else None.
    """
    mode = session.get('mode') or MODE_DEFINITION
    if mode != MODE_DEFINITION:
        return None

    db = get_supabase_admin()
    session_id = session['id']
    claimed = False
    try:
        claim = (db.table('calibration_sessions')
                   .update({'bkt_applied_at': 'now()'})
                   .eq('id', session_id)
                   .eq('user_id', user_id)
                   .eq('mode', MODE_DEFINITION)
                   .is_('bkt_applied_at', 'null')
                   .execute())
        if not (claim.data or []):
            return None
        claimed = True

        rows = (db.table('calibration_responses')
                  .select('anchor_sense_id, is_correct')
                  .eq('session_id', session_id)
                  .not_.is_('answered_at', 'null')
                  .not_.is_('is_correct', 'null')
                  .limit(1000)
                  .execute().data) or []
        results = [
            {'sense_id': int(r['anchor_sense_id']), 'is_correct': bool(r['is_correct'])}
            for r in rows if r.get('anchor_sense_id') is not None
        ]
        if not results:
            return {'sent': 0}

        from services.vocabulary.knowledge_service import VocabularyKnowledgeService
        updated = VocabularyKnowledgeService().update_from_word_tests_batch(
            user_id, int(session['word_language_id']), results,
            side_effects=False,
        )
        # The wrapper swallows its own errors and returns [] on failure; the RPC
        # returns one row per unique sense, so [] for a non-empty input is a failure.
        if not updated:
            raise RuntimeError('batch word-test RPC returned no rows')
        return {'sent': len(results)}
    except Exception as exc:
        logger.warning(
            'calibration BKT evidence not written for session %s user=%s (%s); '
            'the calibration result is kept.', session_id, user_id, str(exc)[:160])
        if claimed:
            try:
                (db.table('calibration_sessions')
                   .update({'bkt_applied_at': None})
                   .eq('id', session_id)
                   .eq('user_id', user_id)
                   .execute())
            except Exception as reset_exc:
                logger.warning('could not reset bkt_applied_at for session %s: %s',
                               session_id, reset_exc)
        return None


def end_session(user_id: str, session: dict) -> dict:
    """Close a session, publish pooled ability, and return the final report."""
    db = get_supabase_admin()

    # BEFORE the report is computed, not after: prefetched items the learner
    # never reached are not part of this run, and leaving them behind would
    # overstate items_served in the session row the report is built from.
    discard_unanswered(user_id, session)

    db.table('calibration_sessions').update({
        'ended_at': 'now()',
    }).eq('id', session['id']).eq('user_id', user_id).execute()

    report = ability(user_id, session)

    # Publish AFTER the session is closed so its answers are included in the pool.
    # Best-effort by design: the learner's result is already computed and must not
    # depend on a downstream integration being live.
    language_id = int(session['word_language_id'])
    mode = session.get('mode') or MODE_DEFINITION
    pooled = write_calibration_state(user_id, language_id, mode)

    # TASK-873 (cold start 4B): BKT evidence for the answered anchors. Definition
    # mode only, once per session, non-fatal; independent of whether the pooled
    # state write above landed.
    if mode == MODE_DEFINITION:
        apply_calibration_to_vocabulary(user_id, session)

    if pooled:
        report['pooled'] = {
            'ability_zipf': pooled['ability_zipf'],
            'ability_se': pooled['ability_se'],
            'items_answered': pooled['items_answered'],
            'sessions_pooled': pooled['sessions_pooled'],
        }
        # Once, and only after the state write has landed. Definition mode only:
        # the writer reads the 'definition' row, so a pronunciation run changes
        # nothing it could act on.
        if mode == MODE_DEFINITION:
            decisions = apply_calibration_to_ratings(user_id, language_id)
            if decisions is not None:
                report['rating_decisions'] = decisions
    return report
