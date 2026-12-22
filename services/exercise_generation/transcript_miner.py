# services/exercise_generation/transcript_miner.py

import logging
from services.exercise_generation.language_processor import LanguageProcessor

logger = logging.getLogger(__name__)


class TranscriptMiner:
    """
    Extracts usable sentences from tests.transcript for a given source.
    Uses the Reuse First strategy; does not call the LLM.
    """

    def __init__(self, db, language_processor: LanguageProcessor):
        self.db = db
        self.lp = language_processor

    def mine(
        self,
        source_type: str,
        source_id: int,
        language_id: int,
    ) -> list[dict]:
        """
        Entry point. Dispatches to the appropriate mining strategy.
        Returns deduplicated list of sentence dicts.
        """
        if source_type == 'vocabulary':
            raw = self._mine_vocabulary(source_id, language_id)
        elif source_type == 'collocation':
            raw = self._mine_collocation(source_id, language_id)
        else:
            raise ValueError(f"Unknown source_type: {source_type}")

        return SentenceFilter.deduplicate(raw)

    def _mine_vocabulary(self, sense_id: int, language_id: int) -> list[dict]:
        """Vocabulary mining via GIN-indexed vocab_sense_ids array."""
        result = self.db.rpc('tests_containing_sense', {
            'p_sense_id': sense_id,
            'p_language_id': language_id,
        }).execute()

        sentences = []
        for test in (result.data or []):
            transcript = test.get('transcript', '')
            token_map  = test.get('vocab_token_map', [])
            tier       = self._difficulty_to_tier(test.get('difficulty', 2))

            target_tokens = [entry[0] for entry in token_map if entry[1] == sense_id]
            if not target_tokens:
                continue

            for token_text in target_tokens:
                extracted = self._extract_sentences_containing(
                    transcript, token_text, test['id'], tier
                )
                sentences.extend(extracted)

        return sentences

    def _mine_collocation(self, collocation_id: int, language_id: int) -> list[dict]:
        """Collocation mining: substring-search all active transcripts."""
        col_row = self.db.table('corpus_collocations') \
            .select('collocation_text') \
            .eq('id', collocation_id) \
            .single() \
            .execute().data

        collocation_text = col_row['collocation_text']

        tests = self.db.table('tests') \
            .select('id, transcript, difficulty') \
            .eq('language_id', language_id) \
            .eq('is_active', True) \
            .execute()

        sentences = []
        for test in (tests.data or []):
            transcript = test.get('transcript', '')
            tier       = self._difficulty_to_tier(test.get('difficulty', 2))
            raw_sents  = self.lp.split_sentences(transcript)

            for sent in raw_sents:
                if self.lp.contains_collocation(sent, collocation_text):
                    sentences.append(self._make_sentence_dict(sent, test['id'], tier))

        return sentences

    def _extract_sentences_containing(
        self, transcript: str, token_text: str, test_id: str, tier: str,
    ) -> list[dict]:
        raw_sents = self.lp.split_sentences(transcript)
        return [
            self._make_sentence_dict(sent, test_id, tier)
            for sent in raw_sents
            if self.lp.contains_collocation(sent, token_text)
        ]

    @staticmethod
    def _strip_markup(sentence: str) -> str:
        """Remove stray markdown bold (** / __) that leaks in from mined corpora.

        The eval found leftover bold on NON-target tokens in flashcard fronts
        (e.g. "**import** and **export**"). Strip the markers; keep the words.
        """
        return sentence.replace('**', '').replace('__', '')

    @classmethod
    def _make_sentence_dict(cls, sentence: str, test_id: str, tier: str) -> dict:
        return {
            'sentence':        cls._strip_markup(sentence),
            'translation':     None,
            'topic':           'existing_content',
            'source':          'transcript',
            'complexity_tier': tier,
            'test_id':         test_id,
        }

    @staticmethod
    def _difficulty_to_tier(difficulty: float) -> str:
        if difficulty < 1.5:  return 'T1'
        if difficulty < 2.5:  return 'T2'
        if difficulty < 3.5:  return 'T3'
        if difficulty < 4.0:  return 'T4'
        if difficulty < 4.5:  return 'T5'
        return 'T6'


class SentenceFilter:
    """Stateless utility for deduplication and quality filtering of sentence pools."""

    @staticmethod
    def deduplicate(sentences: list[dict]) -> list[dict]:
        seen: set[str] = set()
        result = []
        for s in sentences:
            key = s.get('sentence', '').lower().strip()
            if key and key not in seen:
                seen.add(key)
                result.append(s)
        return result
