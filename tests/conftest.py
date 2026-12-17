import pytest, shutil
from fastapi.testclient import TestClient
from backend.core import connect, Context
from backend.bootstrap import initialize


@pytest.fixture(scope="session")
def source(tmp_path_factory):
    file = tmp_path_factory.mktemp("dcms") / "test.db"
    with pytest.MonkeyPatch.context() as m:
        m.setenv("DCMS_DB", str(file))
        initialize(True)
    return file


@pytest.fixture
def database(source, tmp_path, monkeypatch):
    path = tmp_path / "isolated.db"
    shutil.copyfile(source, path)
    monkeypatch.setenv("DCMS_DB", str(path))
    monkeypatch.setenv("DCMS_DEMO", "1")
    return path


@pytest.fixture
def c(database):
    db = connect()
    yield Context(db)
    db.close()


def login(client, username, password="Demo12345"):
    r = client.post(
        "/api/v1/auth/login", json=dict(username=username, password=password)
    )
    assert r.status_code == 200, r.text
    client.headers["Authorization"] = "Bearer " + r.json()["token"]
    return client


@pytest.fixture
def client(database):
    from backend.main import app

    with TestClient(app) as cl:
        yield login(cl, "admin")
