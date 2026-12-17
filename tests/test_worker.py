import json
import logging
from unittest.mock import ANY, patch

from syncuserplaylist import run, web


def test_worker_reloads_panel_selections_and_redacts(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PLEX_TOKEN", "secret-token")
    monkeypatch.setenv("PLEX_URL", "http://localhost")
    monkeypatch.setenv("PLAYLIST_LIST", "Music, Mix")
    monkeypatch.setenv("USER_LIST", "Guest")
    monkeypatch.setenv("RUN_AS_TEST", "1")
    monkeypatch.setattr(web, "DATA", tmp_path)

    def simulate(*args, **kwargs):
        logging.warning("Cover denied for Guest on Music secret-token")

    with patch.object(run, "PlexServer") as server, patch.object(
        run, "sync_playlists", side_effect=simulate
    ) as sync:
        run.run_once(tmp_path)
        sync.assert_called_once_with(server.return_value, ["Music", "Mix"], ["Guest"], True, True, review=ANY, group=ANY)
        web.save({"users": ["Friend"], "playlists": ["Mix, Vol. 2"]})
        run.run_once(tmp_path)
        sync.assert_called_with(server.return_value, ["Mix, Vol. 2"], ["Friend"], True, True, review=ANY, group=ANY)
        status = web.read_data("status.json", {})
        assert status["state"] == "warning"
        assert "secret-token" not in json.dumps(status) + capsys.readouterr().out
        (tmp_path / "settings.json").write_text('{"users":[],"playlists":[]}')
        run.run_once(tmp_path)
        assert sync.call_count == 2
        assert web.read_data("status.json", {})["state"] == "error"
