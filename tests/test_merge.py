from datetime import datetime
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from syncuserplaylist.utils import plexsyncplaylist as sync
from syncuserplaylist.utils import cacheplaylist as cache
from tempfile import TemporaryDirectory


class Playlist:
    title = "Mix"
    playlistType = "audio"
    isAudio = True
    smart = False
    updatedAt = datetime.now()
    key = "/playlists/1"
    _session = SimpleNamespace(delete="delete", put="put")

    def __init__(self, keys, summary=""):
        self.summary = summary
        self.rows = []
        self.next_id = 0
        for key in keys:
            self.append(key)

    def append(self, key):
        self.next_id += 1
        self.rows.append(SimpleNamespace(
            ratingKey=key, playlistItemID=self.next_id, title=str(key),
            type="track", artist=lambda: self, librarySectionID=1))

    def playlist(self, title):
        return self

    def items(self):
        return list(self.rows)

    def addItems(self, items):
        for item in items:
            self.append(item.ratingKey)

    def editSummary(self, text):
        self.summary = text

    def query(self, url, method):
        item, _, after = url.split("items/")[1].partition("/move")
        row = next(r for r in self.rows if r.playlistItemID == int(item))
        self.rows.remove(row)
        if method == "put":
            pos = next((i + 1 for i, r in enumerate(self.rows)
                        if after == f"?after={r.playlistItemID}"), 0)
            self.rows.insert(pos, row)


class MergeTests(TestCase):
    def test_membership_and_order(self):
        cases = [
            ([1], [[1, 2], [1]], [1, 2]),
            ([1, 2], [[1, 2], [2]], [2]),
            ([1, 2], [[1, 2], [2, 1]], [2, 1]),
            ([1, 2], [[1, 1], [1, 2]], [1, 1]),
            ([1, 2], [[1, 3], [1, 2, 4]], [1, 3, 4]),
            ([], [[1, 1], [1, 2]], [1, 1, 2]),
        ]
        for base, versions, result in cases:
            with self.subTest(versions=versions):
                self.assertEqual(sync.merge_tracks(base, versions), result)

    @patch.object(sync, "sync_covers")
    def test_roundtrip(self, covers):
        a, b = Playlist([1, 2, 1], "old"), Playlist([1, 2, 1], "old")
        members = [("A", a, {"Mix": a}), ("B", b, {"Mix": b})]
        with TemporaryDirectory() as folder, patch.object(cache, "cache_directory", folder):
            sync.sync_title("Mix", members, False)
            a.rows.pop()
            b.rows.reverse()
            b.append(3)
            b.summary = ""
            sync.sync_title("Mix", members, False)
            for p in (a, b):
                self.assertEqual(sync.snapshot(p), ([1, 2, 3], ""))
            b.rows.reverse()
            a.summary, b.summary = "a", "b"
            with self.assertLogs(level="WARNING"):
                sync.sync_title("Mix", members, False)
            self.assertEqual(sync.snapshot(a), ([3, 2, 1], "a"))
            self.assertEqual(sync.snapshot(b), ([3, 2, 1], "b"))
            b.summary = "a"
            sync.sync_title("Mix", members, False)
            with patch.object(sync, "save_playlist_to_cache") as save:
                sync.sync_title("Mix", members, False)
                save.assert_not_called()

    def test_denied_cover_does_not_block_track_and_summary_updates(self):
        a, b = Playlist([1], "starting"), Playlist([1], "starting")
        for index, playlist in enumerate([a, b]):
            playlist._server = SimpleNamespace(machineIdentifier="test-server")
            playlist.ratingKey = index
            playlist.posters = lambda: []
        members = [("A", a, {"Mix": a}), ("B", b, {"Mix": b})]
        with TemporaryDirectory() as folder, patch.object(cache, "cache_directory", folder):
            sync.sync_title("Mix", members, False)
            a.append(2)
            b.summary = "edited"
            with patch.object(b, "posters", side_effect=PermissionError):
                with self.assertLogs(level="WARNING") as logs:
                    sync.sync_title("Mix", members, False, group={"cover_playlists": ["Mix"]})
            self.assertIn("Cover sync unavailable for Mix (B)", str(logs.output))
            for playlist in (a, b):
                self.assertEqual(sync.snapshot(playlist), ([1, 2], "edited"))

    def test_disjoint_groups_keep_same_title_and_cover_histories_separate(self):
        from pathlib import Path
        from unittest.mock import Mock

        with TemporaryDirectory() as folder, patch.object(cache, "cache_directory", folder):
            server = Mock()
            names = ["A", "B", "C", "D"]
            server.myPlexAccount.return_value.users.return_value = [
                SimpleNamespace(username=name) for name in names]
            copies = {name: Playlist([1, 2]) for name in names}
            for index, playlist in enumerate(copies.values()):
                playlist._server = SimpleNamespace(machineIdentifier="server")
                playlist.ratingKey = index
                playlist.posters = lambda: []
                playlist.playlists = lambda p=playlist: [p]
            server.switchUser.side_effect = copies.__getitem__

            def run(start):
                sync.sync_playlists(server, ["Mix"], names[start:start+2], False, False,
                                    include_admin=False, group_id=str(start) * 32,
                                    group={"cover_playlists": ["Mix"]})

            with patch("syncuserplaylist.utils.covers._read", return_value=b"image"):
                run(0)
                run(2)
                copies["B"].rows.pop()
                run(0)
                run(2)
            self.assertEqual(sync.snapshot(copies["A"])[0], [1])
            self.assertEqual(sync.snapshot(copies["C"])[0], [1, 2])
            server.playlists.assert_not_called()
            server.createPlaylist.assert_not_called()
            self.assertEqual(len(list(Path(folder).glob("groups/*/covers/*.json"))), 2)
            self.assertEqual(len(list(Path(folder).glob("groups/*/*_items"))), 2)
