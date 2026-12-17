# Sync Plex user playlists

Keep regular audio playlists in sync within independent groups of accounts on one Plex server, with optional admin participation. Participants can change tracks, order and summaries. Cover art is off by default. Check **Sync cover** beside a playlist to share its uploaded cover. The worker matches playlists by title. Renaming or deleting an entire playlist does not propagate.

## Start with Docker Compose

If upgrading, **copy your old cache before recreating containers**. See [Moving existing data](#moving-existing-data).

1. Copy [.env.example](.env.example) to `.env` beside `docker-compose.yml`. Enter the server URL reachable from Docker and the [owner's Plex token](https://support.plex.tv/articles/204059436-finding-an-authentication-token-x-plex-token/). Keep this file private.
2. Set `USER_LIST` to a shared account and `PLAYLIST_LIST` to a disposable audio playlist. Leave `RUN_AS_TEST=1` for preview. Verify both accounts can see all the tracks. **A hidden track can look like a deletion.**
3. Run `docker compose pull` and then `docker compose up -d`. Open [Playlist sync](http://127.0.0.1:8080) on the Docker host. The panel has no login. Keep it on loopback.
4. Choose accounts and playlists for each [sync group](docs/web.md). Uncheck **Include admin** for user-only syncing and select at least two shared accounts. Click **Save groups** and **Sync all groups**. Review warnings in the panel and track counts with `docker compose logs syncuserplaylist`. Preview updates status without writing playlists or sync history.
5. Open **Run settings** to adjust the delay and choose **No · Write to Plex** when ready. Click **Save run settings** and confirm. The worker syncs immediately on startup. Test both directions on disposable playlists before selecting your main playlists.

For worker-only use, run `docker compose up -d syncuserplaylist` from a stopped project. To stop just the panel, run `docker compose stop web`. Saved selections still apply.

Both services use the same [Docker Hub image](https://hub.docker.com/r/daveotic/syncuserplaylist). This branch uses the `playlist-groups-web` tag. To update, run `docker compose pull` followed by `docker compose up -d`.

For local development, run `docker build -f dockerfile -t syncuserplaylist:local .` and set `SYNC_IMAGE=syncuserplaylist:local` in `.env`. Run `docker compose up -d --pull never` after rebuilding.

## Configuration

| Variable | Meaning |
| --- | --- |
| `SYNC_IMAGE` | Optional image reference for both services. |
| `SYNC_DATA_PATH` | Host folder for history, cover fingerprints, selections and status. Defaults to `./data`. An absolute path such as `D:/Plex/PlaylistSync` also works. |
| `USER_LIST`, `PLAYLIST_LIST` | Comma-separated defaults. **Blank means all** for that list. Saved groups override both lists. |
| `INCLUDE_ADMIN` | Defaults to 1. Set to 0 for user-only sync. Saved groups have individual admin settings. |
| `SYNC_USER_CREATED_PLAYLIST` | For groups including the admin only. Set to 1 to include titles found only on shared accounts, or 0 to limit titles to those already on the owner account. |
| `RUN_AS_TEST` | Compose defaults to 1 for preview. Set to 0 for live writes. |
| `TIME_BETWEEN_RUNS` | Seconds after a run finishes. Compose defaults to 300. Zero repeats immediately. Manual requests wake the worker early. |
| `WEB_PORT` | Local panel port, default 8080. |

Both run variables are optional defaults. The panel saves overrides independently in `runtime.json`. See [run settings](docs/web.md#run-settings) for details.

## Moving existing data

Stop the old worker without removing its container. For the original Docker setup, run the following before replacing it, substituting the actual old container name if needed.

```sh
docker stop syncuserplaylist
mkdir data
docker cp syncuserplaylist:/app/syncuserplaylist/utils/.cache/. ./data/
```

For a local installation copy the contents of `syncuserplaylist/utils/.cache` instead. To relocate an existing bind mount, stop both services and copy the entire folder, including hidden files, to the new location. Set `SYNC_DATA_PATH` to that folder and run `docker compose up -d`. Confirm the original Feather files and any saved selections are present before enabling writes. Keep a backup and use a separate folder per server.

Both containers mount the directory at `/data` via `SYNC_DATA_DIR`. Outside Docker the scripts use the original cache location unless this variable is set. Direct Python runs also default to preview and a 300-second interval.

## Behavior and verification

- [Sync groups, admin participation and saved selections](docs/web.md)
- [Track order, duplicate tracks and conflicting edits](docs/merge.md)
- [Uploaded cover support and live checks](docs/covers.md)

Run `python -m pip install -r requirements.txt pytest` and `python -m pytest -q` from the repository root. Tests use simulated accounts and temporary data. Live checks require a Plex server that supports switching users and accessing their playlist posters.
