"""
tests/conftest.py

Shared pytest configuration and deterministic environment defaults so all unit tests
run completely offline without requiring a live .env file, database, or API keys.
"""
import os

_TEST_ENV_DEFAULTS: dict[str, str] = {
    "SECRET_KEY": "test-secret-key-not-for-production-use",
    "POSTGRES_USER": "test_user",
    "POSTGRES_PASSWORD": "test_password",
    "POSTGRES_HOST": "localhost",
    "POSTGRES_DB": "test_db",
    "QDRANT_URL": "http://localhost:6333",
    "OPENAI_API_KEY": "sk-test-placeholder-key",
}

for _key, _value in _TEST_ENV_DEFAULTS.items():
    os.environ.setdefault(_key, _value)
