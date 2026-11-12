# tests/conftest.py
"""Shared test configuration.

Async database drivers (psycopg, asyncmy, asyncpg, ...) cannot use Windows'
default ProactorEventLoop.  Selecting the selector loop for the whole session
lets the async fixture matrix run alongside the sync one.
"""

import asyncio
import sys

import pytest


@pytest.fixture(scope="session")
def event_loop_policy():
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.get_event_loop_policy()
