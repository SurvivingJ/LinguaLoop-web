# routes/welcome.py
"""Welcome steps of a new learner (wiki/features/welcome-flow.tech.md).

  GET  /api/welcome/options?language_id=L[&definition_language_id=D]
  POST /api/welcome
"""

from __future__ import annotations

import logging

from flask import Blueprint, g, request

from middleware.auth import jwt_required as supabase_jwt_required
from models.welcome import InvalidWelcomeRequest, parse_welcome_request
from routes.common import get_db
from services import user_settings_cache, welcome
from services.day_boundary import plan_today
from services.dimension_service import parse_language_id
from services.study_plan_settings import PlanUpdateRejected, TemplateApplyFailed
from utils.responses import ApiResponse, api_errors, api_success, bad_request, server_error
from utils.validation import json_body

logger = logging.getLogger(__name__)
welcome_bp = Blueprint("welcome_api", __name__)


@welcome_bp.route('/options', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to load the welcome options")
def get_options() -> ApiResponse:
    """Levels, modules, templates and minutes for one language."""
    language_id = parse_language_id(request.args.get('language_id'))
    if language_id is None:
        return bad_request("language_id must be a supported language id")
    return api_success(welcome.options(
        get_db(), language_id, parse_language_id(request.args.get('definition_language_id'))))


@welcome_bp.route('', methods=['POST'])
@supabase_jwt_required
@api_errors("Failed to save the welcome answers")
def save_welcome() -> ApiResponse:
    """Create the plan, store the answers and mark the welcome as seen. Safe to repeat."""
    try:
        body = parse_welcome_request(json_body(silent=True))
    except InvalidWelcomeRequest as e:
        return bad_request(str(e))
    db = get_db()
    user_id = g.current_user_id
    try:
        return api_success(welcome.save(
            db, user_id, body, lambda: plan_today(db, user_id, body.language_id)))
    except (welcome.WelcomeRejected, PlanUpdateRejected) as e:
        return bad_request(str(e))
    except (TemplateApplyFailed, welcome.WelcomeUnavailable) as e:
        logger.error('welcome save failed user=%s lang=%s: %s', user_id, body.language_id, e)
        return server_error("Failed to save the welcome answers")
    finally:
        # Both the native language and the plan are cached per process.
        user_settings_cache.forget(user_id)
