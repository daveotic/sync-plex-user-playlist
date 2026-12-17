"""Exercise the panel and real sync engine together with in-memory Plex accounts."""
import json
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from http.client import HTTPConnection
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from syncuserplaylist import run, web
from syncuserplaylist.utils import cacheplaylist
from test_merge import Playlist


@pytest.fixture
def sync_folder():
    # Keep nested group and SHA-256 cache paths within Windows path limits.
    with TemporaryDirectory() as directory:
        yield Path(directory)


@pytest.fixture
def panel(sync_folder, monkeypatch):
    monkeypatch.setattr(web, "DATA", sync_folder)
    monkeypatch.setattr(cacheplaylist, "cache_directory", str(sync_folder))
    for key, value in dict(PLEX_URL="http://example.invalid", PLEX_TOKEN="fake-token",
                           RUN_AS_TEST="0", SYNC_DATA_DIR=str(sync_folder), INCLUDE_ADMIN="1",
                           SYNC_USER_CREATED_PLAYLIST="1").items():
        monkeypatch.setenv(key, value)

    with web.ThreadingHTTPServer(("127.0.0.1", 0), web.Panel) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()

        def request(path, data=None, status=200):
            client = HTTPConnection(*server.server_address, timeout=3)
            try:
                client.request("GET" if data is None else "POST", "/api/" + path,
                               None if data is None else json.dumps(data),
                               {"X-Panel": "1", "Content-Type": "application/json"})
                response = client.getresponse()
                body = response.read()
                assert response.status == status, body
                return json.loads(body)
            finally:
                client.close()

        try:
            yield request
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def accounts(monkeypatch):
    accounts = {}
    for index, (name, tracks) in enumerate(dict(Owner=[90], Alice=[1, 2], Bob=[1],
                                                 Carol=[3], Dave=[3, 4]).items()):
        copy = Playlist(tracks)
        copy.ratingKey = index + 10
        copy._server = SimpleNamespace(machineIdentifier="server")
        copy.posters = lambda: []
        copy.playlists = Mock(return_value=[copy])
        accounts[name] = copy

    owner = accounts["Owner"]
    users = [SimpleNamespace(username=name) for name in accounts if name != "Owner"]
    owner.myPlexAccount = lambda: SimpleNamespace(username="Owner", users=lambda: users)
    owner.switchUser = lambda name: accounts[getattr(name, "username", name)]
    monkeypatch.setattr(run, "PlexServer", lambda *args, **kwargs: owner)
    return accounts


def tracks(account):
    return [row.ratingKey for row in account.items()]


def group(name, users, admin=False):
    return dict(name=name, users=users, playlists=["Mix"], include_admin=admin)


def test_disjoint_groups_share_a_title_but_never_a_history(panel, accounts, sync_folder):
    saved = panel("groups", {"groups": [group("First", ["Alice", "Bob"]),
                                        group("Second", ["Carol", "Dave"])]})
    assert saved == panel("groups")
    first, second = saved["groups"]
    assert first["id"] != second["id"]
    run.run_once(sync_folder)
    assert panel("status")["state"] == "success"
    assert tracks(accounts["Bob"]) == [1, 2]
    assert tracks(accounts["Carol"]) == [3, 4]

    # Reordering and renaming must preserve each baseline. Without a baseline
    # either deletion below would be mistaken for an addition on the peer.
    first["name"] = "Renamed"
    panel("groups", {"groups": [second, first]})
    accounts["Bob"].rows.pop()
    accounts["Dave"].rows.pop(0)
    run.run_once(sync_folder)
    assert tracks(accounts["Alice"]) == [1]
    assert tracks(accounts["Carol"]) == [4]
    accounts["Owner"].playlists.assert_not_called()
    assert tracks(accounts["Owner"]) == [90]


def test_legacy_group_migration_and_disable_all(panel, accounts, sync_folder):
    (sync_folder / "settings.json").write_text(json.dumps({"users": ["Alice"], "playlists": ["Mix"]}))
    old, = panel("groups")["groups"]
    assert old["include_admin"] and old["users"] == ["Alice"]
    run.run_once(sync_folder)
    assert tracks(accounts["Owner"]) == [90, 1, 2]
    panel("groups", {"groups": [old]})
    accounts["Alice"].rows.pop()
    run.run_once(sync_folder)
    assert tracks(accounts["Owner"]) == [90, 1]
    old.update(users=["Alice", "Bob"], include_admin=False)
    panel("groups", {"groups": [old]})
    accounts["Bob"].append(5)
    run.run_once(sync_folder)
    assert 5 in tracks(accounts["Alice"])
    assert 5 not in tracks(accounts["Owner"])
    panel("groups", {"groups": []})
    accounts["Alice"].append(6)
    run.run_once(sync_folder)
    assert panel("groups")["groups"] == []
    assert 6 not in tracks(accounts["Bob"])


def test_rejected_group_changes_leave_settings_untouched(panel):
    original = panel("groups", {"groups": [group("Shared", ["Alice"], True)]})
    for invalid in [group("Solo", ["Bob"]), group("Overlap", ["Alice", "Bob"]),
                    group("Shared", ["Carol", "Dave"]), group("Both admins", ["Dave"], True)]:
        panel("groups", {"groups": original["groups"] + [invalid]}, status=400)
        assert panel("groups") == original


def test_environment_default_allows_per_group_admin_override(panel, accounts, sync_folder, monkeypatch):
    monkeypatch.setenv("INCLUDE_ADMIN", "0")
    monkeypatch.setenv("USER_LIST", "Alice,Bob")
    monkeypatch.setenv("PLAYLIST_LIST", "Mix")
    defaults = panel("groups")
    assert defaults["default_include_admin"] is False
    assert defaults["groups"][0]["include_admin"] is False
    run.run_once(sync_folder)
    accounts["Owner"].playlists.assert_not_called()
    assert tracks(accounts["Bob"]) == [1, 2]

    panel("groups", {"groups": [group("Friends", ["Alice", "Bob"]),
                                 group("Family", ["Carol"], True)]})
    run.run_once(sync_folder)
    assert tracks(accounts["Owner"]) == [90, 3]
    assert tracks(accounts["Carol"]) == [90, 3]
    assert tracks(accounts["Alice"]) == [1, 2]


def test_run_options(panel, sync_folder, accounts, monkeypatch):
    monkeypatch.setenv("TIME_BETWEEN_RUNS", "120")
    panel("groups", {"groups": [group("Friends", ["Alice", "Bob"])]})
    original = panel("runtime")
    assert original["test"] is False and original["interval"] == 120
    saved = panel("runtime", {"test": True, "interval": 0.5})
    assert saved == panel("runtime")
    run.run_once(sync_folder)
    assert tracks(accounts["Bob"]) == [1]
    assert panel("status")["test"] is True
    for bad in (-1, True, "5", float("inf"), float("nan")):
        panel("runtime", {"test": False, "interval": bad}, status=400)
    panel("runtime", {"test": "false", "interval": 5}, status=400)
    assert panel("runtime") == saved
    assert panel("runtime", {"test": None, "interval": None}) == original
    assert panel("status")["test"] is True
    run.run_once(sync_folder)
    assert panel("status")["test"] is False
    assert tracks(accounts["Bob"]) == [1, 2]


def test_scheduler_reloads_interval_while_waiting(panel, sync_folder, monkeypatch):
    panel("runtime", {"test": True, "interval": 300})
    def shorten(seconds):
        assert seconds == 1
        panel("runtime", {"test": True, "interval": 0})
    delay = Mock(side_effect=shorten)
    monkeypatch.setattr(run, "sleep", delay)
    run.wait_for_next_run(sync_folder)
    delay.assert_called_once()


def test_broken_run_settings_prevent_live_sync(panel, accounts, sync_folder):
    panel("groups", {"groups": [group("Friends", ["Alice", "Bob"])]})
    (sync_folder / "runtime.json").write_text("{}")
    run.run_once(sync_folder)
    assert panel("status")["state"] == "error"
    assert tracks(accounts["Bob"]) == [1]


def test_cover_choice(panel, accounts, sync_folder, monkeypatch):
    from syncuserplaylist.utils import covers
    from syncuserplaylist import reviews

    panel("groups", {"groups": [dict(group("Friends", ["Alice", "Bob"]), cover_playlists=["Mix"])]})
    from io import BytesIO
    from PIL import Image

    def original(color):
        buffer = BytesIO()
        Image.new("RGB", (1200, 900), color).save(buffer, format="JPEG")
        return buffer.getvalue()

    artwork = {11: original("red"), 12: original("blue")}
    monkeypatch.setattr(covers, "_read", lambda playlist: artwork[playlist.ratingKey])
    def upload(filepath):
        artwork[11] = filepath.read()
    accounts["Alice"].uploadPoster = Mock(side_effect=upload)
    monkeypatch.setenv("RUN_AS_TEST", "1")
    run.run_once(sync_folder)
    status = panel("status")
    conflict, = status["conflicts"]
    assert conflict["group"] == "Friends"
    a, b = conflict["options"]
    assert [a["user"], b["user"]] == ["Alice", "Bob"]
    preview, mime = reviews.picture(sync_folder, status, a["image"])
    assert mime == "image/webp"
    assert Image.open(BytesIO(preview)).size == (420, 315)
    assert reviews.picture(sync_folder, status, "../settings.json") is None
    panel("covers", {"id": conflict["id"], "image": "unknown"}, status=400)
    decision = {"id": conflict["id"], "image": b["image"]}
    panel("covers", decision)
    run.run_once(sync_folder)
    assert panel("status")["conflicts"][0]["selected"] == b["image"]
    accounts["Alice"].uploadPoster.assert_not_called()
    panel("covers", dict(decision, image=None))
    assert panel("status")["conflicts"][0]["selected"] is None
    panel("covers", decision)
    artwork[11] = original("green")
    monkeypatch.setenv("RUN_AS_TEST", "0")
    run.run_once(sync_folder)
    accounts["Alice"].uploadPoster.assert_not_called()
    panel("covers", decision, status=409)
    changed, = panel("status")["conflicts"]
    assert changed["selected"] is None
    panel("covers", dict(decision, id=changed["id"]))
    run.run_once(sync_folder)
    assert artwork[11] == artwork[12]
    assert panel("status")["conflicts"] == []
    assert not list((sync_folder / "cover-review").iterdir())
    run.run_once(sync_folder)
    accounts["Alice"].uploadPoster.assert_called_once()
    accounts["Owner"].playlists.assert_not_called()


def test_cover_opt_in(panel, accounts, sync_folder, monkeypatch):
    from syncuserplaylist.utils import covers

    friends = group("Friends", ["Alice", "Bob"])
    friends["playlists"].append("Other")
    for i, name in enumerate(friends["users"]):
        playlist = accounts[name]
        other = Playlist([4])
        other.title = "Other"
        other.ratingKey = 30 + i
        other._server = playlist._server
        playlist.playlists.return_value = [playlist, other]
    read = Mock(return_value=None)
    monkeypatch.setattr(covers, "_read", read)
    saved = panel("groups", {"groups": [friends]})
    saved.pop("default_include_admin")
    item = saved["groups"][0]
    assert item.pop("cover_playlists") == []
    # Simulate a group saved before per-playlist artwork existed.
    (sync_folder / "settings.json").write_text(json.dumps(saved))
    run.run_once(sync_folder)
    read.assert_not_called()
    assert tracks(accounts["Bob"]) == [1, 2]
    item["cover_playlists"] = ["Missing"]
    panel("groups", saved, status=400)
    item["cover_playlists"] = ["Other"]
    panel("groups", saved)
    assert panel("groups")["groups"] == saved["groups"]
    for preview in ("1", "0"):
        monkeypatch.setenv("RUN_AS_TEST", preview)
        read.reset_mock()
        run.run_once(sync_folder)
        assert [call.args[0].title for call in read.call_args_list] == ["Other", "Other"]
    item["cover_playlists"] = []
    panel("groups", saved)
    read.reset_mock()
    accounts["Bob"].summary = "Changed"
    run.run_once(sync_folder)
    read.assert_not_called()
    assert accounts["Alice"].summary == "Changed"
