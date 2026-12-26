"""User report submission routes."""
from flask import Blueprint, g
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
