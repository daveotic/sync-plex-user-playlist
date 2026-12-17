# Collaborative playlist edits

Use the same server, matching playlist titles and the same participants each run. Only regular audio playlists are supported. Ensure every participant can see all tracks before enabling writes. A hidden track can look like a deletion. Each saved group has its own history. Changing participants starts a new history. When the admin is excluded, the first selected user takes the owner's place in the ordering rules below.

The previous comparison used sets and lengths, so it missed reorders and some repeated tracks. Processing accounts one at a time could overwrite edits before the next account was read. The worker now reads all available copies before updating a playlist and verifies them before saving the shared baseline.

- On first sync, combine existing tracks. Start with the owner's order and append missing entries from other users. Missing playlists are created when at least one track is available.
- After that, a removed occurrence stays removed. A repeated track is identified by its Plex rating key and occurrence number. Identical additions from multiple users count once.
- A single editor's order is preserved. For simultaneous edits, the first explicit reorder takes priority, then other additions are appended in account order, owner first. Plex cannot reveal whether two identical additions were intentional.
- Summary edits include clearing the text. Different simultaneous edits produce a warning and preserve both summaries. Set them to the same value to resolve the conflict.
- Playlist titles identify copies. Renames and deleting whole playlists are outside this merge process. A missing copy may be recreated.

Run `python -m pytest tests/test_merge.py` from the project root. The tests use simulated Plex playlists with real temporary Feather files. For live verification, use disposable copies, add tracks from both accounts, remove one duplicate, reorder, clear a summary, and repeat the sync to check that no edits recur. Actual duplicate support depends on Plex accepting the added tracks.
