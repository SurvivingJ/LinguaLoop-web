"""User report submission routes."""
from flask import Blueprint, g, request
import logging

from middleware.auth import jwt_required as supabase_jwt_required
from routes.common import get_db
from utils.responses import api_errors, ApiResponse, api_success, bad_request
from utils.validation import json_body

logger = logging.getLogger(__name__)
reports_bp = Blueprint("reports", __name__)

VALID_CATEGORIES = [
    'test_answer_incorrect',
    'test_load_error',
    'website_crash',
    'improvement_idea',
    'audio_quality',
    'other'
]

MAX_DESCRIPTION_CHARS = 5000    # templates/base.html #reportDescription has the same maxlength
# Browser-supplied context: cut to size rather than refuse the report.
CONTEXT_LIMITS = {'current_page': 500, 'test_type': 50, 'user_agent': 500, 'screen_resolution': 50}


@reports_bp.route('/submit', methods=['POST'])
@supabase_jwt_required
@api_errors("Failed to submit report")
def submit_report() -> ApiResponse:
    """Submit a user report with metadata."""
    user_id = g.current_user_id

    data = json_body()
    category = data.get('report_category')
    description = str(data.get('description') or '').strip()

    if category not in VALID_CATEGORIES:
        return bad_request("Invalid category")
    if len(description) < 10:
        return bad_request("Description too short")
    if len(description) > MAX_DESCRIPTION_CHARS:
        return bad_request(f"Description must be {MAX_DESCRIPTION_CHARS} characters or fewer")
    context = {k: str(data[k])[:n] if data.get(k) else None for k, n in CONTEXT_LIMITS.items()}

    result = get_db().table('user_reports').insert({
        'user_id': user_id,
        'report_category': category,
        'description': description,
        'current_page': context['current_page'] or '',
        'test_id': data.get('test_id'),
        'test_type': context['test_type'],
        'user_agent': context['user_agent'] or '',
        'screen_resolution': context['screen_resolution'] or '',
        'status': 'pending'
    }).execute()

    if not result.data:
        raise Exception("Insert failed")

    logger.info(f"Report submitted: user={user_id}, category={category}")
    return api_success({"report_id": result.data[0]['id']}, status_code=201)


# A drill sentence goes on the to-check list once this many different learners
# have reported it (TASK-1283). Until then its reports stay 'pending'.
DRILL_REPORTERS_TO_CHECK = 3
_DRILL_CATEGORY = 'test_answer_incorrect'    # the table's CHECK allows no new one
_DRILL_LIMITS = {'item_id': 120, 'skill_id': 80, 'mode': 20, 'given': 200, 'sentence': 500}


@reports_bp.route('/drill-sentence', methods=['POST'])
@supabase_jwt_required
@api_errors("Failed to submit report")
def report_drill_sentence() -> ApiResponse:
    """Report one grammar/particle drill sentence.

    Body: ``item_id``, ``skill_id``, ``language_id``, ``mode``, ``given``,
    ``sentence``. One row per learner and sentence; when
    ``DRILL_REPORTERS_TO_CHECK`` learners have reported the same sentence, its
    pending rows become ``reviewing``.
    """
    user_id = g.current_user_id
    data = json_body()
    f = {k: str(data.get(k) or '').strip()[:n] for k, n in _DRILL_LIMITS.items()}
    language_id = data.get('language_id')
    if not f['item_id'] or not f['skill_id'] or not isinstance(language_id, int):
        return bad_request("item_id, skill_id and language_id are required")

    page = f"/particle-drill#sentence/{language_id}:{f['skill_id']}:{f['item_id']}"
    db = get_db()
    rows = (db.table('user_reports').select('user_id, status')
            .eq('report_category', _DRILL_CATEGORY).eq('current_page', page)
            .execute()).data or []

    if not any(str(r['user_id']) == str(user_id) for r in rows):
        db.table('user_reports').insert({
            'user_id': user_id,
            'report_category': _DRILL_CATEGORY,
            'description': (
                f"Drill sentence report\nitem: {f['item_id']}\nskill: {f['skill_id']}\n"
                f"mode: {f['mode']}\nanswer given: {f['given']}\nsentence: {f['sentence']}"),
            'current_page': page,
            'user_agent': str(request.user_agent)[:500],
            'screen_resolution': '',
            'status': 'pending',
        }).execute()
        rows.append({'user_id': user_id, 'status': 'pending'})

    # Dismissed and resolved reports do not count towards a new check.
    reporters = {str(r['user_id']) for r in rows if r.get('status') in ('pending', 'reviewing')}
    if len(reporters) >= DRILL_REPORTERS_TO_CHECK:
        (db.table('user_reports').update({'status': 'reviewing'})
         .eq('report_category', _DRILL_CATEGORY).eq('current_page', page)
         .eq('status', 'pending').execute())
        logger.warning('Drill sentence to check (%d reporters): %s', len(reporters), page)
    return api_success({'reported': True}, status_code=201)
