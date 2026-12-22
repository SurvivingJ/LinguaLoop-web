# services/exercise_generation/config.py

from services import language_registry

# language_id -> ISO code (llm_calls.language_code and friends). A local
# constant rather than DimensionService: a DB-cached lookup needs an
# app-startup init that judges and batch scripts cannot rely on, and the id
# space is small and stable.
LANG_ID_TO_CODE: dict[int, str] = language_registry.id_to_code()
