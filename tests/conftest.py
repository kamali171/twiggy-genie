"""Shared pytest fixtures for Twiggy Genie.

Runs FastAPI lifespan (and MCP StreamableHTTPSessionManager.run()) exactly once per
test session so tests never violate mcp 1.x's single-run session manager constraint.
Production code and authentication remain completely unchanged.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from backend.main import app


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    """Session-scoped FastAPI TestClient sharing one MCP StreamableHTTPSessionManager lifespan."""
    with TestClient(app) as test_client:
        yield test_client
