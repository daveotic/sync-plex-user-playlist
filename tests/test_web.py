import json
import os
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from syncuserplaylist import web


class PanelTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(web, "DATA", self.folder))
        self.enterContext(patch.dict(os.environ, PLEX_TOKEN="private_token", USER_LIST="guest",
                                     PLAYLIST_LIST="Radio"))
        server = web.ThreadingHTTPServer(("127.0.0.1", 0), web.Panel)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.client = HTTPConnection(*server.server_address, timeout=3)
        self.addCleanup(self.client.close)

    def request(self, path, data=None, code=200, headers=None):
        self.client.request("GET" if data is None else "POST", path,
                            None if data is None else json.dumps(data),
                            {"X-Panel": "1"} if headers is None else headers)
        response = self.client.getresponse()
        self.assertEqual(response.status, code)
        body = response.read().decode("utf-8-sig")
        self.assertNotIn("private_token", body)
        return body

    def test_controls(self):
        self.assertIn("Playlist sync", self.request("/"))
        self.assertEqual(json.loads(self.request("/api/settings"))["users"], ["guest"])
        choices = {"users": ["Alex"], "playlists": ["Morning, evening"]}
        self.request("/api/settings", choices)
        self.request("/api/settings", dict(choices, users=[]), 400)
        self.assertEqual(json.loads(self.request("/api/settings")), choices)
        self.request("/api/run", {})
        self.assertTrue((self.folder / "run.request").exists())
        self.assertTrue(json.loads(self.request("/api/status"))["queued"])

    def test_boundaries(self):
        self.request("/api/run", {}, 403, {})
        self.request("/api/status", code=403, headers={"Host": "other.invalid"})
        self.request("/../web.py", code=404)
        self.assertFalse((self.folder / "run.request").exists())
        (self.folder / "status.json").write_text(json.dumps({"errors": ["private_token"]}))
        self.request("/api/status")
        with patch.object(web, "catalog", side_effect=Exception("private_token")):
            self.request("/api/catalog", code=502)

    @patch.dict(os.environ, SYNC_USER_CREATED_PLAYLIST="1", PLEX_URL="http://example.invalid")
    @patch("plexapi.server.PlexServer")
    def test_catalog(self, server):
        from types import SimpleNamespace
        plex = server.return_value
        account = plex.myPlexAccount.return_value
        account.username = "Owner"
        account.users.return_value = [SimpleNamespace(username="Guest")]
        plex.playlists.return_value = [SimpleNamespace(title="Radio")]
        plex.switchUser.return_value.playlists.return_value = [SimpleNamespace(title="Mix")]
        self.assertEqual(json.loads(self.request("/api/catalog"))["playlists"], ["Mix", "Radio"])
        plex.switchUser.side_effect = Exception("private_token")
        self.assertEqual(json.loads(self.request("/api/catalog"))["failed"], ["Guest"])
