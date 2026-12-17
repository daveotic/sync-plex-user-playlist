"""Synchronize uploaded Plex posters without treating generated mosaics as edits."""

import hashlib
import io
import json
import logging
import os
from pathlib import Path
from . import cacheplaylist


def _read(playlist):
    # Playlist.thumb aliases composite, including automatically generated images.
    poster = next((p for p in playlist.posters() if p.selected), None)
    if poster is None or (poster.ratingKey or "").startswith("default://"):
        return None
    if not (poster.ratingKey or "").startswith("upload://"):
        raise ValueError("Unrecognized selected poster")
    server = playlist._server
    path = poster.key or poster.thumb
    if not path.startswith("/library/metadata/"):
        raise ValueError("Unexpected poster path")
    response = server._session.get(
        server.url(path), headers=server._headers(), timeout=30, allow_redirects=False
    )
    response.raise_for_status()
    if response.status_code != 200 or not response.headers.get("Content-Type", "").startswith("image/") or not response.content:
        raise ValueError("Expected image data")
    return response.content


def _digest(data):
    return hashlib.sha256(data).hexdigest() if data else None


def sync_covers(playlists, is_test, directory=None, review=None, group=None):
    """Compare each user's image to its last synced version, including Plex re-encoding."""
    if len(playlists) < 2:
        return
    user, first = playlists[0]
    try:
        identity = [first._server.machineIdentifier, first.ratingKey]
        directory = Path(directory or os.environ.get("SYNC_DATA_DIR") or cacheplaylist.cache_directory) / "covers"
        path = directory / (_digest(json.dumps(identity).encode()) + ".json")
        previous = json.loads(path.read_text()) if path.exists() else {}
        images = {}
        targets = {}
        for user, playlist in playlists:
            key = str(playlist.ratingKey)
            images[key] = _read(playlist)
            targets[key] = (user, playlist)
        current = {k: _digest(data) for k, data in images.items()}
        changed = {v for k, v in current.items() if v != previous.get(k)}
        if previous and any(k not in previous for k in current):
            # New copies have no baseline. Never let a newcomer replace an
            # existing cover without first checking for disagreement.
            changed.update(v for v in current.values() if v)
        if not changed:
            return
        conflict = len(changed) > 1 or None in changed
        if conflict:
            if not review or not any(current.values()):
                logging.warning("Conflicting or removed covers for %s. Keeping all copies.", first.title)
                return
            source = review.compare(group, first, current, targets, images)
            if not source:
                logging.warning("Choose a cover for %s in the web panel.", first.title)
                return
        else:
            source = changed.pop()
        data = next(images[k] for k, value in current.items() if value == source)
        if is_test:
            logging.info("Would sync cover for %s", first.title)
            return
        directory.mkdir(parents=True, exist_ok=True)
        for key, (user, playlist) in targets.items():
            if current[key] != source:
                playlist.uploadPoster(filepath=io.BytesIO(data))
                current[key] = _digest(_read(playlist))
                if not current[key] or current[key] == _digest(images[key]):
                    raise ValueError("Upload not visible")
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(current))
        temporary.replace(path)
        if conflict:
            review.conflicts.pop()
    except Exception as exc:
        # Request exceptions can contain authenticated URLs.
        logging.warning("Cover sync unavailable for %s (%s): %s", first.title, user, type(exc).__name__)
