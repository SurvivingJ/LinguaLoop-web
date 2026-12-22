from services.ai_service import AIService
from services.llm_service import get_client

class ServiceFactory:
    def __init__(self, config):
        self.config = config
        self._ai_service = None

    @property
    def openai_service(self):
        """Initialize AI service with OpenRouter support"""
        if self._ai_service is None:
            use_openrouter = getattr(self.config, 'USE_OPENROUTER', False)

            if use_openrouter and getattr(self.config, 'OPENROUTER_API_KEY', None):
                # Use shared client pool — OpenRouter for TTS/moderation fallback
                openai_client = get_client('openrouter')
                self._ai_service = AIService(
                    openai_client,
                    self.config,
                    use_openrouter=True
                )
            elif self.config.OPENAI_API_KEY:
                # Use shared client pool — direct OpenAI for TTS/moderation
                openai_client = get_client(
                    base_url='https://api.openai.com/v1',
                    api_key=self.config.OPENAI_API_KEY,
                )
                self._ai_service = AIService(
                    openai_client,
                    self.config,
                    use_openrouter=False
                )
        return self._ai_service