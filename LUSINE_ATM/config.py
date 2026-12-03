
import os
from pathlib import Path
from dotenv import load_dotenv

# Get the exact project folder
BASE_DIR = Path(__file__).resolve().parent

# Find .env file
ENV_FILE = BASE_DIR / ".env"

# Force load values from .env
load_dotenv(dotenv_path=ENV_FILE, override=True)

# Database settings
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_NAME = os.getenv("DB_NAME", "atm_management")
DB_PORT = int(os.getenv("DB_PORT", "3306"))

# Optional: online databases (TiDB, Aiven ...) need a secure connection.
# Put DB_SSL_CA=/etc/ssl/certs/ca-certificates.crt in the host settings to turn it on.
DB_SSL_CA = os.getenv("DB_SSL_CA")
DB_EXTRA = {"ssl_ca": DB_SSL_CA} if DB_SSL_CA else {}

# Flask secret
SECRET_KEY = os.getenv("SECRET_KEY")

# Debug information
print("CONFIG FILE:", __file__)
print("ENV FILE:", ENV_FILE)
print("ENV EXISTS:", ENV_FILE.exists())
print("PASSWORD FOUND:", bool(DB_PASSWORD))
print("SECRET FOUND:", bool(SECRET_KEY))

if not DB_PASSWORD:
    raise RuntimeError("DB_PASSWORD is missing from .env")

if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY is missing from .env")
