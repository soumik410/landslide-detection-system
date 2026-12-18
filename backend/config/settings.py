from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BASE_DIR / '.env'), extra='ignore')
    APP_NAME: str = 'Landslide Early-Warning Prototype'
    ENV: str = 'development'
    DEBUG: bool = False
    DATABASE_URL: str = f"sqlite:///{BASE_DIR / 'landslide_v2.db'}"
    SERIAL_PORT: str = 'COM3'
    SERIAL_BAUDRATE: int = 115200
    SERIAL_TIMEOUT: float = 1.0
    SIMULATE_HARDWARE: bool = False
    REPLAY_FILE: str = ''
    REPLAY_SPEED: float = 1.0
    POLL_INTERVAL_SECONDS: float = 0.5
    ENABLE_DEMO_MODEL: bool = True
    AUTO_ALERT_GROQ: bool = False  # opt in to sending alert snapshot context to Groq
    GROQ_API_KEY: str = ''
    LLM_MODEL: str = 'llama-3.3-70b-versatile'
    LLM_MAX_TOKENS: int = 600
    EMBEDDING_MODEL: str = 'all-MiniLM-L6-v2'
    VECTOR_DB_PATH: str = str(BASE_DIR / 'rag' / 'vector_store.pkl')
    KNOWLEDGE_BASE_DIR: str = str(BASE_DIR / 'knowledge_base')
    MOISTURE_HIGH_PCT: float = 70.0
    RAIN_HIGH_MM_PER_HR: float = 20.0  # legacy field: proxy, NOT measured mm/h
    TILT_HIGH_DEGREES: float = 2.0
    DISPLACEMENT_HIGH_CM: float = 2.0
    @property
    def source(self):
        return 'hardware' if not self.SIMULATE_HARDWARE else ('replay' if self.REPLAY_FILE else 'simulation')

settings = Settings()
