# module1/config/settings.py
import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv(override=True)

# Disable Chroma telemetry early (before any chromadb import)
os.environ.setdefault("CHROMA_TELEMETRY_ENABLED", "false")

class Settings:
    # Base directory
    BASE_DIR = Path(__file__).parent.parent
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    
    # Application Settings
    DEBUG = os.getenv("DEBUG", "false").lower() == "true"
    
    # Database Configuration
    DB_URL = os.getenv("SURVEILX_DB_URL")
    if not DB_URL:
        raise ValueError("SURVEILX_DB_URL environment variable not set")
    
    # Vector DB (Chroma) — configured via CHROMA_HOST / CHROMA_TOKEN in .env
    
    # Camera Configuration (Loaded natively from DB now)
    CAMERA_SOURCES = {}
    CAMERA_LOCATIONS = {}
    
    # Detection/pose models
    MODELS_DIR = BASE_DIR / "models"
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    _default_ckpt = MODELS_DIR / "cnn_lstm_fusion_best_new.pth"
    if not _default_ckpt.exists():
        _default_ckpt = MODELS_DIR / "cnn_lstm_fusion.pth"
    VIOLENCE_CKPT_PATH = Path(os.getenv("VIOLENCE_CKPT_PATH", str(_default_ckpt)))
    
    # Storage Directories
    DATA_DIR = BASE_DIR / "data"
    OUTPUT_DIR = DATA_DIR / "output"
    PROCESSED_DIR = DATA_DIR / "processed"
    
    # Create necessary directories
    for directory in [OUTPUT_DIR, PROCESSED_DIR]:
        directory.mkdir(parents=True, exist_ok=True)
    
    
    # Logging Configuration
    LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
    
    @property
    def database_url(self) -> str:
        """Get the database URL with masked password for logging."""
        if "@" not in self.DB_URL:
            return self.DB_URL
        parts = self.DB_URL.split("@", 1)
        return f"{parts[0].split('//')[0]}//***:***@{parts[1]}"

# Initialize settings
settings = Settings()

# Configure logging
import logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL),
    format=settings.LOG_FORMAT,
    datefmt=settings.LOG_DATE_FORMAT
)

# Log database connection info (with masked password)
logging.getLogger(__name__).info(f"Database URL: {settings.database_url}")
logging.getLogger(__name__).info(f"Chroma host: {os.getenv('CHROMA_HOST', 'not set')}")