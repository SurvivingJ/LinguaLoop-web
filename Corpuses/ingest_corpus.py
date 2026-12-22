"""
Ingest text into the corpus analysis pipeline.

Modes:
    FILE MODE:        Analyse a .txt file from the Corpuses/ folder.
    TRANSCRIPT MODE:  Analyse all test transcripts for a language from the DB.

Writes corpus_sources, corpus_collocations and (with --analyze-style)
corpus_style_profiles, only with --apply. A dry run reports what would be read.

Usage:
    python Corpuses/ingest_corpus.py <filename> <language> [--apply]
    python Corpuses/ingest_corpus.py --transcripts <language> [--apply]

Examples:
    python Corpuses/ingest_corpus.py economics_article.txt english
    python Corpuses/ingest_corpus.py news_zh.txt chinese
    python Corpuses/ingest_corpus.py --transcripts english
    python Corpuses/ingest_corpus.py --transcripts zh --apply

Arguments:
    filename        Name of the .txt file inside the Corpuses/ folder
    language        One of: english, chinese, japanese (or en, zh, ja)

Optional:
    --transcripts   Use all test transcripts from the DB instead of a file
    --tags          Comma-separated tags (default: derived from filename)
    --title         Custom title (default: derived from filename)
    --analyze-style Also build the style profile
    --llm-enhance   Validate and tag collocations with an LLM (costs money)
"""
import argparse
import os
import sys

# Add project root to path so imports work
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from dotenv import load_dotenv
load_dotenv()

from supabase import create_client
from scripts._common import base_parser  # noqa: E402
from services import language_registry  # noqa: E402
from services.corpus.ingestion import CorpusIngestionService

# English name or code -> dim_languages.id, e.g. 'chinese' / 'zh' -> 1.
LANGUAGE_MAP = {key: lang.id for lang in language_registry.all_languages() for key in (lang.name, lang.code)}

LANGUAGE_NAMES = language_registry.id_to_display()

CORPUSES_DIR = os.path.dirname(os.path.abspath(__file__))


def _get_db():
    supabase_url = os.environ.get('SUPABASE_URL')
    supabase_key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
    if not supabase_url or not supabase_key:
        print("Error: SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set in .env")
        sys.exit(1)
    return create_client(supabase_url, supabase_key)


def _resolve_language(lang_str: str) -> int:
    language_id = LANGUAGE_MAP.get(lang_str.lower())
    if language_id is None:
        print(f"Error: Unknown language '{lang_str}'.")
        print(f"Valid options: {', '.join(LANGUAGE_MAP.keys())}")
        sys.exit(1)
    return language_id


def run_file_mode(args):
    """Ingest a .txt file from the Corpuses/ folder."""
    language_id = _resolve_language(args.language)

    filepath = os.path.join(CORPUSES_DIR, args.filename)
    if not os.path.isfile(filepath):
        print(f"Error: File not found: {filepath}")
        print("Place your .txt file in the Corpuses/ folder and try again.")
        sys.exit(1)

    with open(filepath, 'r', encoding='utf-8') as f:
        text = f.read()

    if not text.strip():
        print(f"Error: File is empty: {filepath}")
        sys.exit(1)

    word_count = len(text.split())
    basename = os.path.splitext(args.filename)[0]
    title = args.title or basename.replace('_', ' ').replace('-', ' ').title()
    tags = [t.strip() for t in args.tags.split(',')] if args.tags else [basename.lower().replace(' ', '_')]

    print(f"File:     {args.filename}")
    print(f"Language: {LANGUAGE_NAMES[language_id]} (id={language_id})")
    print(f"Words:    {word_count:,}")
    print(f"Title:    {title}")
    print(f"Tags:     {tags}")
    print()
    if args.dry_run:
        print("Dry run: nothing analysed or written. Re-run with --apply.")
        return

    db = _get_db()
    service = CorpusIngestionService(db=db)

    if args.llm_enhance:
        print("LLM enhancement enabled (validation, tagging, discourse discovery)")
    if args.analyze_style:
        print("Style analysis enabled")
    print()

    print("Running corpus analysis pipeline...")
    source_id = service.ingest_text(
        text, title, language_id, tags,
        analyze_style=args.analyze_style,
        llm_enhance=args.llm_enhance,
    )
    print(f"Done! corpus_source_id = {source_id}")
    print()
    print("Verify results:")
    print("  SELECT collocation_text, head_word, collocate, pmi_score, frequency, collocation_type")
    print(f"  FROM corpus_collocations WHERE corpus_source_id = {source_id}")
    print("  ORDER BY pmi_score DESC LIMIT 30;")


def run_transcript_mode(args):
    """Ingest all test transcripts for a language from the database."""
    language_id = _resolve_language(args.language)
    lang_name = LANGUAGE_NAMES[language_id]

    print(f"Language: {lang_name} (id={language_id})")
    print("Source:   All active test transcripts")
    print()

    db = _get_db()
    if args.dry_run:
        n = (db.table('tests').select('id', count='exact').eq('language_id', language_id)
             .eq('is_active', True).limit(1).execute()).count
        print(f"Dry run: {n} active test(s) would be analysed. Re-run with --apply.")
        return
    service = CorpusIngestionService(db=db)

    extra_tags = [t.strip() for t in args.tags.split(',')] if args.tags else None

    if args.llm_enhance:
        print("LLM enhancement enabled")
    if args.analyze_style:
        print("Style analysis enabled")
    print()

    print("Fetching transcripts and running corpus analysis pipeline...")
    try:
        source_id = service.ingest_transcripts(
            language_id,
            extra_tags=extra_tags,
            analyze_style=args.analyze_style,
            llm_enhance=args.llm_enhance,
        )
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    print(f"Done! corpus_source_id = {source_id}")
    print()
    print("Verify results:")
    print("  SELECT collocation_text, head_word, collocate, pmi_score, frequency, collocation_type")
    print(f"  FROM corpus_collocations WHERE corpus_source_id = {source_id}")
    print("  ORDER BY pmi_score DESC LIMIT 30;")


def main():
    parser = base_parser(
        description='Ingest text into the corpus analysis pipeline.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('filename', nargs='?', default=None,
                        help='Name of the .txt file inside the Corpuses/ folder')
    parser.add_argument('language', help='Language: english/en, chinese/zh, japanese/ja')
    parser.add_argument('--transcripts', action='store_true',
                        help='Analyse all test transcripts from DB instead of a file')
    parser.add_argument('--tags', default=None,
                        help='Comma-separated tags (e.g. "news,economics")')
    parser.add_argument('--title', default=None,
                        help='Custom title for the corpus source')
    parser.add_argument('--analyze-style', action='store_true',
                        help='Run style analysis pipeline on the corpus')
    parser.add_argument('--llm-enhance', action='store_true',
                        help='Run LLM-powered enhancements (validation, tagging, '
                             'discourse discovery, style narrative)')
    args = parser.parse_args()

    if args.transcripts:
        run_transcript_mode(args)
    elif args.filename:
        run_file_mode(args)
    else:
        print("Error: Provide a filename or use --transcripts")
        print("  python Corpuses/ingest_corpus.py my_text.txt english")
        print("  python Corpuses/ingest_corpus.py --transcripts english")
        sys.exit(1)


if __name__ == '__main__':
    main()
