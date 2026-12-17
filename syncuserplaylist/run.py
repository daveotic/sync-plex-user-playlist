"""Scheduled Plex worker. The optional web process communicates via the data folder."""
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic, sleep

from plexapi.server import PlexServer

if __package__:
    from . import runtime, reviews
    from .groups import LEGACY_ID, load_groups
    from .utils.cacheplaylist import cache_directory
    from .utils.plexsyncplaylist import sync_playlists
else:
    import runtime, reviews
    from groups import LEGACY_ID, load_groups
    from utils.cacheplaylist import cache_directory
    from utils.plexsyncplaylist import sync_playlists


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class RunLog(logging.Handler):
    def __init__(self, folder):
        super().__init__()
        self.folder = folder
        self.group = None
        self.status = dict(state="running", started_at=timestamp(), finished_at=None,
                           warnings=[], errors=[])

    def emit(self, record):
        if record.name != "root":
            return
        message = record.getMessage()
        if self.group:
            message = f"[{self.group}] {message}"
        token = os.getenv("PLEX_TOKEN")
        if token:
            message = message.replace(token, "[redacted]")
        print(f"{record.levelname} {message}", flush=True)
        if record.levelno >= logging.WARNING:
            key = "errors" if record.levelno >= logging.ERROR else "warnings"
            self.status[key].append(message)

    def publish(self):
        temp = self.folder / "status.tmp"
        temp.write_text(json.dumps(self.status), encoding="utf-8")
        temp.replace(self.folder / "status.json")


def run_once(folder):
    log = RunLog(folder)
    review = reviews.Reviews(folder)
    log.status['conflicts'] = review.conflicts
    root = logging.getLogger()
    root.addHandler(log)
    try:
        try:
            log.status["test"] = runtime.load(folder)["test"]
        except (ValueError, OSError):
            logging.error("Invalid run settings. Check runtime.json and environment defaults.")
            return
        log.publish()
        url, token = os.getenv("PLEX_URL"), os.getenv("PLEX_TOKEN")
        try:
            groups = load_groups(folder)
        except (ValueError, KeyError, TypeError, OSError):
            logging.error("Cannot read saved selections. Check settings.json.")
            return
        if not groups:
            logging.info("No sync groups configured.")
            return
        if not url or not token:
            logging.error("Set PLEX_URL and PLEX_TOKEN before syncing.")
            return
        plex = PlexServer(url, token)
        for group in groups:
            log.group = group["name"]
            try:
                logging.info("Starting sync")
                options = {} if group["id"] == LEGACY_ID else {
                    "include_admin": group["include_admin"], "group_id": group["id"]
                }
                sync_playlists(plex, group["playlists"], group["users"],
                               os.getenv("SYNC_USER_CREATED_PLAYLIST", "1") == "1",
                               log.status["test"], review=review, group=group, **options)
            except Exception as error:
                logging.error("Group sync failed (%s).", type(error).__name__)
    except Exception as error:
        # Plex exceptions can contain a token-bearing URL.
        logging.error("Plex sync failed (%s). Check server access and credentials.",
                      type(error).__name__)
    finally:
        root.removeHandler(log)
        status = log.status
        status["state"] = "error" if status["errors"] else "warning" if status["warnings"] else "success"
        status["finished_at"] = timestamp()
        log.publish()
        try:
            review.cleanup()
        except OSError:
            logging.warning("Unable to clean up old cover previews.")


def main():
    folder = Path(cache_directory)
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(logging.INFO)
    request = folder / "run.request"
    while True:
        request.unlink(missing_ok=True)
        run_once(folder)
        wait_for_next_run(folder)


def wait_for_next_run(folder):
    finished = monotonic()
    while not (folder / "run.request").exists():
        try:
            interval = runtime.load(folder)["interval"]
        except (ValueError, OSError):
            interval = 30  # Retry invalid settings without starting a tight loop.
        remaining = interval - (monotonic() - finished)
        if remaining <= 0:
            return
        sleep(min(1, remaining))


if __name__ == "__main__":
    main()
