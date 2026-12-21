#!/usr/bin/env python3
"""
Topic Generation Cron Job Entry Point

Run with: python -m scripts.run_topic_generation [--dry-run]

Arguments:
    --dry-run: Generate without persisting (skip all database writes).
        Default is a real, writing run -- this is a cron entry point, so
        writing is the run itself.

Environment variables:
    TOPIC_DAILY_QUOTA: Number of topics to generate per run (default: 5)
    TOPIC_SIMILARITY_THRESHOLD: Cosine similarity threshold (default: 0.85)
    TOPIC_LOG_LEVEL: Logging level (default: INFO)
    LLM_DEFAULT_PROVIDER: 'openrouter' (default, pay-per-token) or 'claude_cli'
        to route generation through Claude Code headless mode under a Claude
        subscription. This entry point is a cron job whose only flag is
        --dry-run, so the provider switch is an env var rather than the
        --provider flag the interactive backfills carry. Note that under
        'claude_cli' the model in prompt_templates is ignored and
        llm_calls.model records 'claude-cli:<model>'.

Exit codes:
    0: Success - all topics generated
    1: Partial success - some topics generated but below quota
    2: Failure - error during execution
"""

import argparse
import sys
import os
import logging
from datetime import datetime

# Add parent directory to path for imports
try:
    from _common import bootstrap
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import bootstrap

bootstrap(log_level=None)


# Load environment variables


def setup_logging():
    """Configure logging for the script."""
    log_level = os.getenv('TOPIC_LOG_LEVEL', 'INFO').upper()

    logging.basicConfig(
        level=getattr(logging, log_level, logging.INFO),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(sys.stdout)
        ]
    )

    # Set specific loggers
    logging.getLogger('services.topic_generation').setLevel(
        getattr(logging, log_level, logging.INFO)
    )

    # Reduce noise from HTTP libraries
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description='Generate new topics via LLM with embedding-based dedup.')
    parser.add_argument(
        '--dry-run', action='store_true',
        help='generate without persisting: skip all database writes '
             '(default: a real, writing run)')
    return parser.parse_args(argv)


def main(argv=None):
    """Run daily topic generation."""
    args = parse_args(argv)
    setup_logging()
    logger = logging.getLogger(__name__)

    logger.info("=" * 70)
    logger.info("  LinguaDojo Topic Generation")
    logger.info(f"  Started: {datetime.now().isoformat()}")
    logger.info("=" * 70)

    # Import after path setup (before try block for exception handling)
    from services.supabase_factory import SupabaseFactory
    from services.topic_generation.orchestrator import (
        TopicGenerationOrchestrator,
        NoEligibleCategoryError
    )
    from services.topic_generation.config import topic_gen_config

    try:
        # Initialize Supabase
        logger.info("Initializing Supabase connection...")
        SupabaseFactory.initialize()

        # --dry-run is the only way to set dry_run; the orchestrator reads
        # it off this same config object in run().
        topic_gen_config.dry_run = args.dry_run

        # Log configuration
        logger.info("Configuration:")
        logger.info(f"  Daily Quota: {topic_gen_config.daily_topic_quota}")
        logger.info(f"  Similarity Threshold: {topic_gen_config.similarity_threshold}")
        logger.info(f"  LLM Model: {topic_gen_config.llm_model}")
        logger.info(f"  Embedding Model: {topic_gen_config.embedding_model}")
        logger.info(f"  Dry Run: {topic_gen_config.dry_run}")

        # Run orchestrator
        orchestrator = TopicGenerationOrchestrator()
        metrics = orchestrator.run()

        # Determine exit code
        if metrics.error_message:
            logger.error(f"Run completed with error: {metrics.error_message}")
            sys.exit(2)

        if metrics.topics_generated < topic_gen_config.daily_topic_quota:
            logger.warning(
                f"Quota not met: generated {metrics.topics_generated} "
                f"of {topic_gen_config.daily_topic_quota} topics"
            )
            sys.exit(1)

        logger.info(f"Success: generated {metrics.topics_generated} topics")
        sys.exit(0)

    except NoEligibleCategoryError as e:
        logger.warning(f"No categories available: {e}")
        # This is not a failure - just nothing to do
        sys.exit(0)

    except Exception as e:
        logger.exception(f"Fatal error: {e}")
        sys.exit(2)


if __name__ == '__main__':
    main()
