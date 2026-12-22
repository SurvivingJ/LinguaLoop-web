# routes/knowledge.py
"""Knowledge Report ("My vocabulary") API — wiki/features/knowledge-report.tech.md §6.2.

``GET /api/knowledge/summary``              the §6.3 summary (all tiers; TASK-1039)
``GET /api/knowledge/prestudy-suggestion``  next-step rule 2 (all tiers; TASK-1041)
``GET /api/knowledge/activity``             13 weeks of direct checks and rated-known (all tiers)
``GET /api/knowledge/read-next``            tests with the learner's share of their words (all tiers)
``GET /api/knowledge/lists/<code>/words``   one exam level's words, by bucket (Pro)
``GET /api/knowledge/missed``               the words missed most recently (Pro)

The other Pro routes (``/words``, ``/words/<vocab_id>/<sense_rank>``, ``/export``) are added by
TASK-1045 – TASK-1048.

Every route: JWT → ``api_errors`` → ``require_language_id`` → learner guard (a non-UUID identity,
e.g. the batch service token, gets 403) → language ∈ {1, 2, 3}. The report is always on (no feature
switch). The user id sent to an RPC is always ``g.current_user_id``. Every response is
``Cache-Control: private, no-store``.
"""

import logging
import uuid

from flask import Blueprint, g, request

from config import Config
from middleware.auth import jwt_required as supabase_jwt_required
from routes.common import get_db
from services import root_garden as root_garden_service
from services.vocabulary import knowledge_path, knowledge_report, word_lists
from utils.responses import (
    ApiResponse, api_errors, api_success, bad_request, forbidden, not_found, service_unavailable,
)
from utils.validation import require_language_id

logger = logging.getLogger(__name__)

knowledge_bp = Blueprint('knowledge', __name__)


@knowledge_bp.after_request
def _private_no_store(response):
    response.headers['Cache-Control'] = 'private, no-store'
    return response


def _is_uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return False
    return True


def _guard(language_id: int):
    """None when the request may proceed, else the error response (tech §6.2 order)."""
    if not _is_uuid(getattr(g, 'current_user_id', None)):
        return forbidden('Learner token required')
    if language_id not in Config.VALID_LANGUAGE_IDS:
        return bad_request('Unsupported language_id')
    return None


@knowledge_bp.route('/root-garden', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to load your root garden")
@require_language_id
def root_garden(language_id: int) -> ApiResponse:
    """The learner's words as one tree grouped by root (services/root_garden.py, ADR-081)."""
    blocked = _guard(language_id)
    if blocked:
        return blocked
    return api_success(root_garden_service.build_tree(get_db(), g.current_user_id, language_id))


@knowledge_bp.route('/summary', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to load your vocabulary summary")
@require_language_id
def summary(language_id: int) -> ApiResponse:
    blocked = _guard(language_id)
    if blocked:
        return blocked
    payload = knowledge_report.summary(get_db(), g.current_user_id, language_id)
    if payload is None:
        return service_unavailable('The vocabulary report is not available yet')
    return api_success(payload)


@knowledge_bp.route('/prestudy-suggestion', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to load a prestudy suggestion")
@require_language_id
def prestudy_suggestion(language_id: int) -> ApiResponse:
    blocked = _guard(language_id)
    if blocked:
        return blocked
    suggestion = knowledge_report.prestudy_suggestion(get_db(), g.current_user_id, language_id)
    return api_success({'suggestion': suggestion})


def _read(language_id: int, build) -> ApiResponse:
    """The guard, then ``build()``; a missing or failing report RPC is 503."""
    blocked = _guard(language_id)
    if blocked:
        return blocked
    try:
        return api_success(build())
    except knowledge_path.ReportUnavailable:
        return service_unavailable('The vocabulary report is not available yet')


@knowledge_bp.route('/activity', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to load your activity")
@require_language_id
def activity(language_id: int) -> ApiResponse:
    return _read(language_id, lambda: knowledge_path.activity(get_db(), g.current_user_id, language_id))


@knowledge_bp.route('/read-next', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to load tests to read next")
@require_language_id
def read_next(language_id: int) -> ApiResponse:
    return _read(language_id, lambda: {
        'tests': knowledge_path.read_next(get_db(), g.current_user_id, language_id)})


@knowledge_bp.route('/missed', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to load the words you missed")
@require_language_id
def missed(language_id: int) -> ApiResponse:
    blocked = _guard(language_id)
    if blocked:
        return blocked
    denied = knowledge_report.entitlement_gate(get_db(), g.current_user_id, 'knowledge.missed')
    if denied:
        return denied
    return _read(language_id, lambda: knowledge_path.missed_words(get_db(), g.current_user_id, language_id))


def _int_arg(name: str, default: int) -> int:
    try:
        return int(request.args.get(name, default))
    except (TypeError, ValueError):
        return -1


@knowledge_bp.route('/lists/<list_code>/words', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to load the words of this level")
@require_language_id
def list_words(language_id: int, list_code: str) -> ApiResponse:
    """``level`` (a level code), optional ``bucket``, ``offset``, ``limit`` (1-50). ``auto=1`` marks
    the page opening a level by itself, which is not counted as demand."""
    blocked = _guard(language_id)
    if blocked:
        return blocked
    denied = knowledge_report.entitlement_gate(get_db(), g.current_user_id, 'knowledge.list_words')
    if denied:
        return denied
    bucket = request.args.get('bucket') or None
    offset = _int_arg('offset', 0)
    limit = _int_arg('limit', knowledge_path.MAX_LEVEL_PAGE)
    if bucket is not None and bucket not in knowledge_path.LEVEL_BUCKETS:
        return bad_request('Unknown bucket')
    if offset < 0 or not 1 <= limit <= knowledge_path.MAX_LEVEL_PAGE:
        return bad_request('offset or limit out of range')
    if list_code not in word_lists.LIST_CODES_BY_LANGUAGE.get(language_id, ()):
        return not_found('Unknown list')
    try:
        word_list = word_lists.default_store().latest(list_code)
    except word_lists.WordListsUnavailable:
        return api_success({'lists_unavailable': True, 'rows': [], 'total': 0})
    if word_list is None:
        return not_found('Unknown list')
    level = request.args.get('level')
    if level not in word_list.level_codes:
        return bad_request('Unknown level')
    if request.args.get('auto') != '1':
        knowledge_report.log_pro_intent(
            knowledge_report.pro_intent_action('knowledge.list_words', request.args), g.current_user_id)
    return _read(language_id, lambda: {
        'lists_unavailable': False, 'level': level,
        **knowledge_path.level_words(get_db(), g.current_user_id, word_list,
                                     word_list.level_codes.index(level) + 1, bucket, offset, limit)})
