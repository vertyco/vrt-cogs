import asyncio
import shutil
import sqlite3

import pytest
import pytest_asyncio

from vegas.common.store import Store
from vegas.db.tables import TABLES
from vegas.engine import engine

GUILD = 1


@pytest_asyncio.fixture
async def folder(store, tmp_path):
    """A cog's data folder with the database of a casino that ran before write-ahead logging was turned on"""
    await store.casino(GUILD)
    folder = tmp_path / "data"
    folder.mkdir()
    shutil.copy(tmp_path / "casino.sqlite", folder / "db.sqlite")
    return folder


@pytest.fixture
def other(folder):
    """A second connection to the same file"""
    conn = sqlite3.connect(folder / "db.sqlite", isolation_level=None)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    yield conn
    conn.close()


@pytest.mark.asyncio
async def test_reads_work_while_another_connection_is_saving(folder, other):
    await engine.register_cog(folder, TABLES, skip_migrations=True)
    other.execute("BEGIN EXCLUSIVE")
    other.execute("UPDATE casino_settings SET name = 'new'")
    casino = await Store().casino(GUILD)
    assert casino.name != "new"
    other.execute("COMMIT")
    assert (await Store().casino(GUILD)).name == "new"


@pytest.mark.asyncio
async def test_a_write_outlasts_a_long_lock(folder, other):
    await engine.register_cog(folder, TABLES, skip_migrations=True)
    other.execute("BEGIN IMMEDIATE")
    write = asyncio.create_task(Store().save_casino(GUILD, limit_amount=77))
    # Longer than the 5 seconds SQLite waits when nothing else is set
    await asyncio.sleep(6)
    other.execute("COMMIT")
    await write
    assert (await Store().casino(GUILD)).limit_amount == 77


@pytest.mark.asyncio
async def test_the_casino_still_opens_when_the_file_is_locked(folder, other, monkeypatch, caplog):
    monkeypatch.setattr(engine, "BUSY_TIMEOUT", 0.1)
    other.execute("BEGIN EXCLUSIVE")
    await engine.register_cog(folder, TABLES, skip_migrations=True)
    other.execute("COMMIT")
    assert "Couldn't turn on write-ahead logging" in caplog.text
    assert (await Store().casino(GUILD)).id == GUILD
