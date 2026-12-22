"""
Title Generator Agent

Generates concise, difficulty-appropriate titles for listening comprehension tests.
Routes through the unified llm_service so calls are logged to llm_calls.
"""

import logging
from typing import Optional

from services.llm_service import call_llm
from services.llm_output_cleaner import clean_text

from ..config import get_test_gen_config

logger = logging.getLogger(__name__)


class TitleGenerator:
    """Generates titles for tests using LLM."""

    def __init__(self, api_key: str = None, model: str = None):
        """Initialize the Title Generator.

        api_key is retained for backwards-compatible callers; the unified
        llm_service uses OPENROUTER_API_KEY from the environment.
        """
        cfg = get_test_gen_config()
        self.api_key = api_key or cfg.openrouter_api_key
        self.model = model or cfg.default_question_model  # use the lighter model
        self.api_call_count = 0
        logger.info(f"TitleGenerator initialized with model: {self.model}")

    def generate_title(
        self,
        prose: str,
        topic_concept: str,
        difficulty: int,
        complexity_tier: str,
        language_name: str,
        language_code: str,
        prompt_template: str,
        model_override: Optional[str] = None,
        seed: Optional[int] = None,
        template_version: Optional[int] = None,
    ) -> str:
        """Generate a title for a test based on its prose content.

        Returns the cleaned title string. Raises on empty / errored response;
        the unified llm_service handles its own retry on transient API errors.
        """
        model = model_override or self.model

        # Placeholder names match active DB templates:
        # {prose}, {topic_concept}, {difficulty}, {complexity_tier},
        # {language}, {language_code}
        prompt = prompt_template.format(
            prose=prose,
            topic_concept=topic_concept,
            difficulty=difficulty,
            complexity_tier=complexity_tier,
            language=language_name,
            language_code=language_code,
        )

        try:
            content = call_llm(
                prompt,
                model=model,
                temperature=0.5,
                response_format='text',
                seed=seed,
                timeout=30,
                pipeline='test_gen',
                task_name='title_generation',
                template_version=template_version,
                language_code=language_code,
            )
        except Exception as e:
            logger.error(f"Title generation failed: {e}")
            raise

        self.api_call_count += 1
        title = clean_text(content.strip()).cleaned
        logger.info(f"Generated title: {title[:50]}...")
        return title

    def reset_call_count(self) -> None:
        """Reset the API call counter."""
        self.api_call_count = 0
