# models/welcome.py
"""Request model for POST /api/welcome (wiki/features/welcome-flow.tech.md).

Rules that need the language's data (its levels, the modules it offers) are
checked by services.welcome.
"""

from __future__ import annotations

from typing import Annotated, Any, List, Optional

from pydantic import BaseModel, Field, StrictInt, StrictStr, ValidationError, field_validator

from config import Config

MIN_DAILY_MINUTES, MAX_DAILY_MINUTES = 10, 120


class InvalidWelcomeRequest(ValueError):
    """The request body failed validation; ``str()`` is the API message."""


class WelcomeSave(BaseModel):
    language_id: StrictInt
    #: The learner's own language; null = "Other" (translations in English).
    native_language_id: Optional[StrictInt]
    stated_level: StrictStr
    daily_minutes: Annotated[StrictInt, Field(ge=MIN_DAILY_MINUTES, le=MAX_DAILY_MINUTES)]
    excluded_modules: List[StrictStr]
    #: The language the placement should show meanings in (the interface's).
    definition_language_id: Optional[StrictInt] = None

    @field_validator('language_id', 'native_language_id', 'definition_language_id')
    @classmethod
    def _supported(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and value not in Config.VALID_LANGUAGE_IDS:
            raise ValueError('unsupported language')
        return value


_MESSAGES = {
    'language_id': "language_id must be a supported language id",
    'native_language_id': "native_language_id must be a supported language id or null",
    'stated_level': "stated_level (string) required",
    'daily_minutes': f"daily_minutes must be int in [{MIN_DAILY_MINUTES}, {MAX_DAILY_MINUTES}]",
    'excluded_modules': "excluded_modules must be a list of module codes",
    'definition_language_id': "definition_language_id must be a supported language id",
}


def parse_welcome_request(data: Any) -> WelcomeSave:
    try:
        body = WelcomeSave.model_validate(data if isinstance(data, dict) else {})
    except ValidationError as exc:
        loc = exc.errors()[0]['loc']
        raise InvalidWelcomeRequest(_MESSAGES.get(loc[0] if loc else None, "invalid request body")) from None
    if body.native_language_id == body.language_id:
        raise InvalidWelcomeRequest("native_language_id must differ from language_id")
    return body
