"""Unit and module-import tests for production vs local DATABASE_URL configuration."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend.config import resolve_database_url

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _import_config_in_subprocess(env_overrides: dict[str, str | None]) -> subprocess.CompletedProcess[str]:
    """Import `backend.config` in a clean Python process with explicit env overrides.

    Passes explicit values (including empty string for unset tests) so `load_dotenv(...,
    override=False)` never masks the test env value with a local `.env` file.
    """
    env = os.environ.copy()
    for key, val in env_overrides.items():
        if val is None:
            env.pop(key, None)
        else:
            env[key] = val

    return subprocess.run(
        [sys.executable, "-c", "import backend.config as c; print(c.DATABASE_URL.split('://', 1)[0])"],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )


def test_production_with_neon_database_url_normalizes_for_psycopg():
    base = PROJECT_ROOT
    data = PROJECT_ROOT / "data"

    # postgresql:// -> postgresql+psycopg://
    pg_url = "postgresql://user:pass@ep-example.aws.neon.tech/neondb?sslmode=require"
    assert resolve_database_url(pg_url, "production", base, data) == (
        "postgresql+psycopg://user:pass@ep-example.aws.neon.tech/neondb?sslmode=require"
    )

    # postgres:// -> postgresql+psycopg://
    legacy_url = "postgres://user:pass@ep-example.aws.neon.tech/neondb?sslmode=require"
    assert resolve_database_url(legacy_url, "production", base, data) == (
        "postgresql+psycopg://user:pass@ep-example.aws.neon.tech/neondb?sslmode=require"
    )

    # Already normalized stays unchanged
    psycopg_url = "postgresql+psycopg://user:pass@ep-example.aws.neon.tech/neondb?sslmode=require"
    assert resolve_database_url(psycopg_url, "production", base, data) == psycopg_url

    # Subprocess import smoke test (never prints full URL or credentials)
    proc = _import_config_in_subprocess({
        "APP_ENV": "production",
        "DATABASE_URL": pg_url,
    })
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "postgresql+psycopg"


def test_production_with_missing_database_url_fails_immediately():
    base = PROJECT_ROOT
    data = PROJECT_ROOT / "data"

    for missing in (None, "", "   "):
        with pytest.raises(RuntimeError, match="DATABASE_URL is required"):
            resolve_database_url(missing, "production", base, data)

    # Subprocess import with APP_ENV=production and empty DATABASE_URL
    proc = _import_config_in_subprocess({
        "APP_ENV": "production",
        "DATABASE_URL": "",
    })
    assert proc.returncode != 0
    assert "DATABASE_URL is required" in proc.stderr


def test_production_with_sqlite_database_url_fails_immediately():
    base = PROJECT_ROOT
    data = PROJECT_ROOT / "data"

    for sqlite_url in (
        "sqlite:///./data/twiggy_genie.db",
        "sqlite:///:memory:",
        "sqlite+pysqlite:///:memory:",
    ):
        with pytest.raises(RuntimeError, match="SQLite DATABASE_URL is not allowed"):
            resolve_database_url(sqlite_url, "production", base, data)

    proc = _import_config_in_subprocess({
        "APP_ENV": "production",
        "DATABASE_URL": "sqlite:///./data/twiggy_genie.db",
    })
    assert proc.returncode != 0
    assert "SQLite DATABASE_URL is not allowed" in proc.stderr


def test_local_development_without_database_url_uses_sqlite():
    base = PROJECT_ROOT
    data = PROJECT_ROOT / "data"
    expected_suffix = "/data/twiggy_genie.db"

    for missing in (None, "", "   "):
        resolved = resolve_database_url(missing, "development", base, data)
        assert resolved.startswith("sqlite:///")
        assert resolved.endswith(expected_suffix)

    # Relative SQLite URL resolves against repository root
    rel = resolve_database_url("sqlite:///./data/twiggy_genie.db", "development", base, data)
    assert rel == f"sqlite:///{(base / 'data' / 'twiggy_genie.db').resolve().as_posix()}"

    # Subprocess import with APP_ENV=development and empty DATABASE_URL
    proc = _import_config_in_subprocess({
        "APP_ENV": "development",
        "DATABASE_URL": "",
    })
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "sqlite"
