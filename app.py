"""
Flask Backend for LinguaDojo Language Learning Platform
Clean, production-ready implementation with proper error handling
"""

from flask import Flask, request, jsonify, make_response, url_for, has_request_context
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix
from datetime import datetime, timezone
from services.supabase_factory import (
    SupabaseFactory, SupabaseConfigError, get_supabase, get_supabase_admin,
)
import logging
import os

# Internal imports
from config import Config
from services import language_registry
from services.service_factory import ServiceFactory
from services.r2_service import R2Service
from services.auth_service import AuthService
from services.device_service import DeviceService
from services.dimension_service import DimensionService
from web.errors import register_error_handlers
from web import page_tree
from web.pages import register_pages
from web.rate_limits import init_rate_limits
from web.scheduler import init_scheduler
from web.preload import scheduler_starts_post_fork
from web.security import init_request_size_limit, init_security_headers

# Import blueprints
from routes.auth import auth_bp
from routes.tests import tests_bp
from routes.reports import reports_bp
from routes.vocabulary import vocabulary_bp
from routes.flashcards import flashcards_bp
from routes.users import users_bp
from routes.vocab_dojo import vocab_dojo_bp
from routes.vocab_admin import vocab_admin_bp
from routes.calibration import calibration_bp
from routes.drills import classifier_drill_bp, counter_drill_bp
from routes.particle_drill import particle_drill_bp
from routes.grammar_drill import grammar_drill_bp
from routes.practice import practice_bp
from routes.study_plan import study_plan_bp
from routes.study_session import study_session_bp
from routes.dual_translation import dual_translation_bp
from routes.dt_repair import dt_repair_bp
from routes.test_intros import test_intros_bp
from routes.word_list_import import word_list_import_bp
from routes.knowledge import knowledge_bp
from routes.welcome import welcome_bp


def create_app(config_class=Config):
    """Create and configure Flask application"""
    config_class.validate()

    app = Flask(__name__)
    app.config.from_object(config_class)

    # Trust X-Forwarded-* from the immediate proxy hop so request.is_secure
    # and request.remote_addr reflect the real client. Required for the
    # trusted-device cookie's Secure flag to be set correctly when Flask
    # runs behind a reverse proxy (Cloud Run, fly.io, Heroku, nginx, ...).
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # Disable strict slashes to prevent 308 redirects from /api/tests to /api/tests/
    app.url_map.strict_slashes = False

    # Set secret key for sessions (validate() guarantees this is set).
    app.secret_key = config_class.SECRET_KEY
    
    # Configure logging
    logging.basicConfig(
        level=logging.INFO if not config_class.DEBUG else logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    _setup_cors(app)
    init_security_headers(app)
    init_request_size_limit(app)

    # Compression + content-hashed, long-cached static URLs (latency 2026-11)
    from services.static_assets import init_static_assets
    init_static_assets(app)

    _initialize_services(app, config_class)
    # Test apps never run background jobs. Under gunicorn (gunicorn.conf.py)
    # this runs in the --preload master, so the post_fork hook starts the
    # scheduler in each worker instead.
    if not app.config.get('TESTING') and not scheduler_starts_post_fork():
        _initialize_scheduler(app)

    _register_blueprints(app)
    register_error_handlers(app)
    _register_core_routes(app)
    register_pages(app)

    # After every route exists: limits are attached by endpoint name.
    init_rate_limits(app)

    app.logger.info("LinguaDojo application initialized successfully")
    return app


def _cors_origins():
    """Configured CORS origins with '*' removed.

    Credentials are supported, so reflecting an arbitrary Origin would let any
    site make credentialed cross-origin calls. A '*' in CORS_ORIGINS is
    therefore ignored (with a warning) rather than honoured; explicit origins
    — the localhost defaults included — pass through unchanged.
    """
    origins = list(Config.CORS_ORIGINS or [])
    if "*" in origins:
        logging.getLogger(__name__).warning(
            "CORS_ORIGINS contains '*', which is ignored because credentials "
            "are supported; list explicit origins instead")
        origins = [o for o in origins if o != "*"]
    return origins


def _setup_cors(app):
    """Configure CORS with proper settings"""
    origins = _cors_origins()
    CORS(app, resources={
        r"/api/*": {
            "origins": origins,
            "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            "allow_headers": ["Content-Type", "Authorization", "Accept"],
            "supports_credentials": True,
            "max_age": 86400
        }
    })
    
    @app.before_request
    def handle_preflight():
        """Handle CORS preflight requests"""
        if request.method == 'OPTIONS':
            origin = request.headers.get('Origin', '')
            response = make_response()
            
            if origin and origin in origins:
                response.headers['Access-Control-Allow-Origin'] = origin
            elif origins:
                response.headers['Access-Control-Allow-Origin'] = origins[0]
            
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
            response.headers['Access-Control-Allow-Headers'] = 'Authorization, Content-Type, Accept'
            response.headers['Access-Control-Allow-Credentials'] = 'true'
            response.headers['Access-Control-Max-Age'] = '86400'
            return response


def _initialize_services(app, config_class=Config):
    """Initialize all external services with error handling"""

    # Supabase initialization via centralized factory
    try:
        if config_class.SUPABASE_URL and config_class.SUPABASE_KEY:
            SupabaseFactory.initialize(
                supabase_url=config_class.SUPABASE_URL,
                supabase_key=config_class.SUPABASE_KEY,
                service_role_key=config_class.SUPABASE_SERVICE_ROLE_KEY,
                postgrest_timeout=config_class.SUPABASE_POSTGREST_TIMEOUT,
                # Test configurations run on mocked clients.
                require_service_role=not getattr(config_class, 'TESTING', False),
            )
            app.supabase = get_supabase()
            app.supabase_service = get_supabase_admin()
            app.auth_service = AuthService(app.supabase)
            app.device_service = DeviceService(supabase_admin=app.supabase_service)
            app.logger.info("Supabase clients initialized via SupabaseFactory")

            # Initialize dimension table cache for fast lookups (use service client to bypass RLS)
            from services.test_service import get_test_service
            from services.practice_session_service import get_practice_session_service
            DimensionService.initialize(app.supabase_service)
            # Build the singletons now, before worker threads can race to.
            get_test_service()
            get_practice_session_service()
            app.logger.info("DimensionService cache, TestService, and PracticeSessionService initialized")
        else:
            raise ValueError("Missing Supabase credentials")
    except SupabaseConfigError:
        raise
    except Exception as e:
        app.logger.error(f"Supabase initialization failed: {e}")
        app.supabase = None
        app.supabase_service = None
        app.auth_service = None
        app.device_service = None

    try:
        service_factory = ServiceFactory(config_class)
        app.openai_service = service_factory.openai_service if config_class.OPENAI_API_KEY else None
        app.logger.info(f"OpenAI service: {'enabled' if app.openai_service else 'disabled'}")
    except Exception as e:
        app.logger.error(f"Service factory error: {e}")
        app.openai_service = None

    try:
        app.r2_service = R2Service(config_class) if config_class.R2_ACCESS_KEY_ID else None
        app.logger.info(f"R2 service: {'enabled' if app.r2_service else 'disabled'}")
    except Exception as e:
        app.logger.error(f"R2 service error: {e}")
        app.r2_service = None

    # Vocabulary extraction pipeline
    try:
        if app.openai_service and app.supabase_service:
            from services.vocabulary import VocabularyExtractionPipeline
            from services.test_generation.database_client import TestDatabaseClient

            vocab_db = TestDatabaseClient()
            app.vocab_pipeline = VocabularyExtractionPipeline(
                openai_client=app.openai_service.client,
                db_client=vocab_db,
            )
            app.logger.info("Vocabulary extraction pipeline initialized")
        else:
            app.vocab_pipeline = None
            app.logger.warning("Vocabulary pipeline disabled (missing OpenAI or Supabase)")
    except Exception as e:
        app.logger.error(f"Vocabulary pipeline error: {e}")
        app.vocab_pipeline = None


def _initialize_scheduler(app):
    """Start the background scheduler (jobs are declared in web/scheduler.py)."""
    init_scheduler(app)


def _register_blueprints(app):
    """Register all application blueprints"""
    auth_bp.auth_service = app.auth_service
    auth_bp.device_service = app.device_service

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(tests_bp, url_prefix='/api/tests')
    app.register_blueprint(reports_bp, url_prefix='/api/reports')
    app.register_blueprint(vocabulary_bp, url_prefix='/api/vocabulary')
    app.register_blueprint(flashcards_bp, url_prefix='/api/flashcards')
    app.register_blueprint(users_bp, url_prefix='/api/users')
    app.register_blueprint(vocab_dojo_bp, url_prefix='/api/vocab-dojo')
    app.register_blueprint(vocab_admin_bp, url_prefix='/api/admin/vocab')
    app.register_blueprint(calibration_bp, url_prefix='/api/calibration')
    app.register_blueprint(classifier_drill_bp, url_prefix='/api/classifier-drill')
    app.register_blueprint(counter_drill_bp, url_prefix='/api/counter-drill')
    app.register_blueprint(particle_drill_bp, url_prefix='/api/particle-drill')
    app.register_blueprint(grammar_drill_bp, url_prefix='/api/grammar-drill')
    # Phase 12/13: unified Practice surface + Study Plan orchestration.
    app.register_blueprint(practice_bp, url_prefix='/api/practice')
    app.register_blueprint(study_plan_bp, url_prefix='/api/study-plan')
    app.register_blueprint(welcome_bp, url_prefix='/api/welcome')
    app.register_blueprint(study_session_bp, url_prefix='/api/study-session')
    app.register_blueprint(dual_translation_bp, url_prefix='/api/dual-translation')
    app.register_blueprint(dt_repair_bp, url_prefix='/api/dual-translation/repair')
    app.register_blueprint(test_intros_bp)
    app.register_blueprint(word_list_import_bp)
    # Knowledge Report ("My vocabulary"); always on.
    app.register_blueprint(knowledge_bp, url_prefix='/api/knowledge')

    app.logger.info("Blueprints registered")


def _register_core_routes(app):
    """Register core application API routes"""

    @app.route('/api/health', methods=['GET'])
    def health_check():
        """Health check endpoint for monitoring"""
        return jsonify({
            "status": "healthy",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "version": "2.2.0",
            "services": {
                "openai": app.openai_service is not None,
                "supabase": app.supabase is not None,
                "auth": app.auth_service is not None,
                "r2": app.r2_service is not None,
                "vocabulary": app.vocab_pipeline is not None
            }
        })
    
    @app.context_processor
    def _inline_metadata():
        """/api/metadata, embedded in every page (latency 2026-11).

        Pages awaited this fetch before their first real API call. It is served
        from DimensionService's in-memory cache, so embedding it costs no
        database work. None (client fetches as before) unless both lists are
        cached.
        """
        langs = DimensionService.get_all_languages()
        types = DimensionService._test_types_metadata
        # Language cards and pickers are rendered from the registry, not typed into templates.
        registry = {
            'study_languages': language_registry.all_languages(),
            'native_language_choices': language_registry.native_language_choices(Config.DEFAULT_NATIVE_LANGUAGE),
        }
        # Where the task header's Back goes (web/page_tree.py, ADR-081).
        registry['ld_back'] = (page_tree.back_for(request.endpoint, request.view_args, url_for)
                               if has_request_context() else None)
        if isinstance(langs, list) and langs and isinstance(types, list) and types:
            return {'lingua_metadata': {'languages': langs, 'test_types': types, 'status': 'success'}, **registry}
        return {'lingua_metadata': None, **registry}

    @app.route('/api/metadata', methods=['GET'])
    def get_metadata():
        """Return available languages and test types from cached dimension tables"""
        return jsonify({
            'languages': DimensionService.get_all_languages(),
            'test_types': DimensionService.get_all_test_types(),
            'status': 'success'
        })


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    create_app().run(host='0.0.0.0', port=port, debug=Config.DEBUG)
