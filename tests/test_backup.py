import sqlite3
from contextlib import closing
import pytest
from scripts.backup import transfer


def test_backup_wal_restore(database, tmp_path):
    bak = tmp_path / "snapshot.db"
    out = tmp_path / "restored.db"
    with closing(sqlite3.connect(database)) as live:
        live.execute("pragma journal_mode=wal")
        live.execute("update users set name='快照' where id=1")
        live.commit()
        transfer(database, bak)
        live.execute("update users set name='修改' where id=1")
        live.commit()
        with pytest.raises(FileExistsError):
            transfer(bak, database)
        transfer(bak, out)
        with closing(sqlite3.connect(out)) as copy:
            assert (
                copy.execute("select name from users where id=1").fetchone()[0]
                == "快照"
            )
            assert copy.execute("select count(*) from shifts").fetchone()[0] == 210
        assert live.execute("select name from users where id=1").fetchone()[0] == "修改"


def test_reject_empty(tmp_path):
    source = tmp_path / "bad.db"
    source.touch()
    with pytest.raises(ValueError):
        transfer(source, tmp_path / "out.db")
    assert not (tmp_path / "out.db").exists()
