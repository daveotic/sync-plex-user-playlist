import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from syncuserplaylist.utils.covers import sync_covers


class Playlist:
    title = "Shared"

    def __init__(self, key, data=None):
        self.ratingKey = key
        self._server = Mock(machineIdentifier="server")
        self.data = data
        self.uploads = 0

    def posters(self):
        if not self.data:
            return []
        self._server._session.get.return_value = Mock(
            status_code=200, headers={"Content-Type": "image/jpeg"}, content=self.data
        )
        return [Mock(selected=True, ratingKey="upload://poster", key="/library/metadata/1/thumb")]

    def uploadPoster(self, filepath):
        self.uploads += 1
        self.data = filepath.read()


class TestCovers(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ, SYNC_DATA_DIR=directory.name)
        env.start()
        self.addCleanup(env.stop)
        self.a, self.b = Playlist(1, b"first"), Playlist(2)
        self.group = [("Admin", self.a), ("User", self.b)]

    def test_both_directions_and_repeat(self):
        sync_covers(self.group, True)
        self.assertIsNone(self.b.data)
        sync_covers(self.group, False)
        self.assertEqual(self.b.data, b"first")
        self.b.data = b"second"
        sync_covers(self.group, False)
        self.assertEqual(self.a.data, b"second")
        sync_covers(self.group, False)
        self.assertEqual((self.a.uploads, self.b.uploads), (1, 1))

    def test_plex_default_mosaic_accepts_uploaded_cover(self):
        original = self.b.posters
        self.b.posters = lambda: original() if self.b.data else [
            Mock(selected=True, ratingKey="default://composite", key="/playlists/2/composite")
        ]
        sync_covers(self.group, False)
        self.assertEqual(self.b.data, b"first")
        self.assertEqual(self.a.uploads, 0)

    def test_conflict(self):
        sync_covers(self.group, False)
        self.a.data, self.b.data = b"a", b"b"
        with self.assertLogs(level="WARNING"):
            sync_covers(self.group, False)
        self.assertEqual((self.a.data, self.b.data), (b"a", b"b"))

    def test_denied(self):
        self.b.posters = Mock(side_effect=PermissionError("secret"))
        with self.assertLogs(level="WARNING") as logs:
            sync_covers(self.group, False)
        self.assertNotIn("secret", str(logs.output))
        self.assertIsNone(self.b.data)
