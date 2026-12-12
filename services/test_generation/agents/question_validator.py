"""
Question Validator Agent

Validates question format, content quality, and semantic overlap.
"""

import logging
import re
from typing import List, Dict, Optional, Tuple

logger = logging.getLogger(__name__)


# Quoted-span extraction for the vocabulary_context hallucination check.
# Each pattern captures the text BETWEEN a matched pair of quote marks.
# Straight single quotes are word-boundary guarded so apostrophes inside
# contractions ("the author's point") are not mistaken for an opening quote.
_QUOTE_PATTERNS = [
    re.compile(r'"([^"]+?)"'),                              # straight double "
    re.compile(r'(?:^|[\s(\[{:])\'([^\']+?)\'(?=[\s).\]}?!,;:]|$)'),  # straight single '
    re.compile('“([^”]+?)”'),                # curly double “ ”
    re.compile('‘([^’]+?)’'),                # curly single ‘ ’
    re.compile('「([^」]+?)」'),                # CJK corner 「 」
    re.compile('『([^』]+?)』'),                # CJK white corner 『 』
]


def _normalize_text(s: str) -> str:
    """Lowercase + collapse whitespace for a forgiving substring match."""
    return re.sub(r'\s+', ' ', s).strip().lower()


def check_quoted_phrase_in_passage(question_text: str, prose: str) -> Optional[str]:
    """Catch hallucinated quoted phrases in a vocabulary-in-context question.

    Vocabulary questions often quote the target word/phrase (e.g. "What does
    'turn a blind eye' mean?"). When the LLM invents an idiom the passage never
    contains, the question is unanswerable. This is cheaply checkable without
    an LLM call.

    Extracts quoted spans (straight/curly/CJK quote marks) and, for any span of
    six or fewer words that is NOT present in the passage (case-insensitive,
    whitespace-normalized), returns an error string. Longer spans are skipped to
    avoid false positives on paraphrased multi-sentence quotes.

    Returns None when every short quoted span is found in the passage.
    """
    if not question_text or not prose:
        return None

    norm_prose = _normalize_text(prose)

    for pattern in _QUOTE_PATTERNS:
        for raw_span in pattern.findall(question_text):
            span = raw_span.strip()
            if not span:
                continue
            # Only short spans (likely a word/idiom) — long quotes may be
            # legitimately paraphrased excerpts.
            if len(span.split()) > 6:
                continue
            if _normalize_text(span) not in norm_prose:
                return (
                    f"Quoted phrase {span!r} is not present in the passage "
                    f"(possible hallucinated vocabulary item)"
                )
    return None


# A correct answer may be at most this much longer than the longest wrong
# choice (ratio), and the gap must also reach MIN_GAP_CHARS so that two short
# CJK options a character apart ("三本" / "三本目") are not rejected.
ANSWER_LENGTH_MAX_RATIO = 1.2
ANSWER_LENGTH_MIN_GAP_CHARS = 2
_LENGTH_IGNORED = re.compile(r'[\s\W_]+', re.UNICODE)


def choice_length(text: str) -> int:
    """Visible length of a choice: letters, digits and CJK characters, with
    spaces and punctuation left out, so a trailing full stop or a space-free
    language is measured the same way as any other."""
    return len(_LENGTH_IGNORED.sub('', text or ''))


def answer_length_error(answer: str, choices: List[str]) -> Optional[str]:
    """An error message when the right answer is clearly the longest choice.

    The answer counts as clearly longest when it is longer than every wrong
    choice by more than ANSWER_LENGTH_MAX_RATIO and by at least
    ANSWER_LENGTH_MIN_GAP_CHARS characters. Returns None otherwise.
    """
    answer_stripped = (answer or '').strip()
    others = [c for c in (choices or []) if (c or '').strip() != answer_stripped]
    if not answer_stripped or not others:
        return None
    answer_len = choice_length(answer_stripped)
    longest_other = max(choice_length(c) for c in others)
    if (answer_len > ANSWER_LENGTH_MAX_RATIO * longest_other
            and answer_len - longest_other >= ANSWER_LENGTH_MIN_GAP_CHARS):
        return (
            f"Correct answer is clearly the longest choice ({answer_len} vs "
            f"{longest_other} characters); write the wrong choices at about "
            f"the same length as the answer"
        )
    return None


class QuestionValidator:
    """Validates question quality and format."""

    def __init__(self):
        """Initialize the Question Validator."""
        self.validation_errors = []

    def validate_question(
        self,
        question: Dict,
        prose: str,
        previous_questions: List[str] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Validate a single question.

        Args:
            question: Question dict with question, choices, answer keys
            prose: Original prose text (for context validation)
            previous_questions: Previously validated questions

        Returns:
            Tuple of (is_valid, error_message)
        """
        try:
            # Validate structure
            self._validate_structure(question)

            # Validate content
            self._validate_content(question)

            # Vocabulary-in-context questions sometimes quote an idiom/phrase
            # the passage never contains (hallucinated). Catch it for free.
            if question.get('type_code') == 'vocabulary_context':
                phrase_error = check_quoted_phrase_in_passage(
                    question.get('question', ''), prose
                )
                if phrase_error:
                    raise ValueError(phrase_error)

            # Check for semantic overlap
            if previous_questions:
                self._check_overlap(question['question'], previous_questions)

            return (True, None)

        except ValueError as e:
            error_msg = str(e)
            logger.warning(f"Question validation failed: {error_msg}")
            return (False, error_msg)

    def validate_all_questions(
        self,
        questions: List[Dict],
        prose: str
    ) -> Tuple[List[Dict], List[str]]:
        """
        Validate a list of questions.

        Args:
            questions: List of question dicts
            prose: Original prose text

        Returns:
            Tuple of (valid_questions, error_messages)
        """
        valid_questions = []
        errors = []
        validated_texts = []

        for i, q in enumerate(questions):
            is_valid, error = self.validate_question(
                q, prose, validated_texts
            )

            if is_valid:
                valid_questions.append(q)
                validated_texts.append(q.get('question', ''))
            else:
                errors.append(f"Q{i+1}: {error}")

        logger.info(f"Validated {len(valid_questions)}/{len(questions)} questions")
        return (valid_questions, errors)

    def _validate_structure(self, question: Dict) -> None:
        """Validate question has required structure."""
        # Check required fields
        required_fields = ['question', 'choices', 'answer']
        for field in required_fields:
            if field not in question:
                raise ValueError(f"Missing required field: {field}")

        # Validate question text
        q_text = question['question']
        if not isinstance(q_text, str) or len(q_text.strip()) < 5:
            raise ValueError("Question text too short or invalid")

        # Validate choices
        choices = question['choices']
        if not isinstance(choices, list):
            raise ValueError("Choices must be a list")
        if len(choices) != 4:
            raise ValueError(f"Expected 4 choices, got {len(choices)}")

        # Validate all choices are non-empty strings
        for i, choice in enumerate(choices):
            if not isinstance(choice, str) or not choice.strip():
                raise ValueError(f"Choice {i+1} is empty or invalid")

        # Validate answer
        answer = question['answer']
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Answer is empty or invalid")

        # Validate answer is in choices
        answer_stripped = answer.strip()
        choices_stripped = [c.strip() for c in choices]
        if answer_stripped not in choices_stripped:
            raise ValueError(f"Answer '{answer_stripped[:30]}' not found in choices")

    def _validate_content(self, question: Dict) -> None:
        """Validate question content quality."""
        q_text = question['question']
        choices = question['choices']
        answer = question['answer']

        # Check question ends with question mark (flexible for different languages)
        if not any(q_text.rstrip().endswith(c) for c in ['?', '？', '؟', '¿']):
            # Not a hard error, just log
            logger.debug(f"Question may not end with question mark: {q_text[:50]}")

        # Check for duplicate choices
        unique_choices = set(c.strip().lower() for c in choices)
        if len(unique_choices) < 4:
            raise ValueError("Duplicate choices detected")

        # Check choice length variety (all shouldn't be same length)
        lengths = [len(c.strip()) for c in choices]
        if len(set(lengths)) == 1 and max(lengths) > 20:
            logger.debug("All choices have same length - may indicate pattern")

        # The right answer must not stand out as the longest choice: in the
        # live bank (2026-12-11) it was strictly the longest in 50% of 3,275
        # questions, so "pick the longest" beat chance (25%) twice over.
        length_error = answer_length_error(answer, choices)
        if length_error:
            raise ValueError(length_error)

    def _check_overlap(
        self,
        new_question: str,
        previous_questions: List[str],
        threshold: float = 0.65
    ) -> None:
        """
        Check for semantic overlap with previous questions.

        Args:
            new_question: New question text
            previous_questions: List of previous question texts
            threshold: Jaccard similarity threshold

        Raises:
            ValueError: If overlap exceeds threshold
        """
        new_words = set(new_question.lower().split())

        for prev in previous_questions:
            prev_words = set(prev.lower().split())

            # Calculate Jaccard similarity
            intersection = new_words.intersection(prev_words)
            union = new_words.union(prev_words)

            if len(union) > 0:
                similarity = len(intersection) / len(union)
                if similarity >= threshold:
                    raise ValueError(
                        f"Question too similar to existing question "
                        f"(similarity: {similarity:.1%})"
                    )
