import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or os.urandom(32).hex()
    DATABASE = os.environ.get("ENERGY_DATABASE", str(BASE_DIR / "database" / "energy.db"))
    ELECTRICITY_RATE = float(os.environ.get("ELECTRICITY_RATE", "8.5"))
    SIMULATE_SENSOR = os.environ.get("SIMULATE_SENSOR", "true").lower() in {"1", "true", "yes"}
    API_TOKEN = os.environ.get("ENERGY_API_TOKEN", "")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").lower() in {"1", "true", "yes"}
    MAX_CONTENT_LENGTH = 16 * 1024
