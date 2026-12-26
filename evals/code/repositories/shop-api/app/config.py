import os

DATABASE_URL = os.environ["DATABASE_URL"]
PROVIDER_URL = os.getenv("PROVIDER_URL", "https://pay.example.com")
PROVIDER_SECRET = os.getenv("PROVIDER_SECRET", "")
PAGE_SIZE = 50
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
