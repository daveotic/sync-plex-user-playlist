"""Synchronize regular audio playlists on one Plex server."""

import logging
from pathlib import Path
from uuid import UUID
from . import cacheplaylist
from collections import Counter

from .cacheplaylist import check_for_playlist_cache, load_playlist_from_cache, extract_playlist_info, save_playlist_to_cache
from .covers import sync_covers


def occurrences(keys):
    counts = Counter()
    for key in keys:
        counts[key] += 1
        yield key, counts[key]


def merge_tracks(base, versions):
    """Merge changes against one common baseline, preserving repeated tracks."""
    original = list(occurrences(base))
    sequences = [list(occurrences(version)) for version in versions]
    retained = set(original).intersection(*sequences)
    removed = set(original) - retained
    prior_order = [item for item in original if item in retained]
    changed = [seq for seq in sequences if seq != original]
    reordered = [seq for seq in changed if [i for i in seq if i in retained] != prior_order]
    # Prefer an explicit reorder, otherwise use the first editor's insertion positions.
    ordered = reordered + changed + sequences
    seen = set(removed)
    merged = []
    for seq in ordered:
        for item in seq:
            if item not in seen:
                seen.add(item)
                merged.append(item[0])
    return merged


def snapshot(playlist):
    return [item.ratingKey for item in playlist.items()], playlist.summary or ""


def reconcile(server, playlist, desired, tracks):
    """Address individual occurrences because PlexAPI matches only the first ratingKey."""
    current = list(playlist.items())
    wanted = list(occurrences(desired))
    present = set(occurrences(item.ratingKey for item in current))
    additions = [tracks[key] for key, index in wanted if (key, index) not in present]
    if additions:
        playlist.addItems(additions)
        playlist = server.playlist(playlist.title)
        current = list(playlist.items())
    positions = dict(zip(occurrences(item.ratingKey for item in current), current))
    if not positions.keys() >= set(wanted):
        raise ValueError("Plex did not accept all additions")
    # The PlexAPI moveItem and removeItems helpers cannot distinguish duplicates.
    endpoint = f"{playlist.key}/items"
    for extra in positions.keys() - set(wanted):
        server.query(f"{endpoint}/{positions[extra].playlistItemID}", method=server._session.delete)
    desired_ids = [positions[item].playlistItemID for item in wanted]
    keep = set(desired_ids)
    ids = [item.playlistItemID for item in current if item.playlistItemID in keep]
    for index, item_id in enumerate(desired_ids):
        if ids[index] != item_id:
            suffix = f"?after={ids[index - 1]}" if index else ""
            server.query(f"{endpoint}/{item_id}/move{suffix}", method=server._session.put)
            ids.insert(index, ids.pop(ids.index(item_id)))


def sync_title(title, members, test, directory=None, review=None, group=None):
    existing = [catalog[title] for _, _, catalog in members if title in catalog]
    if any(p.smart or not p.isAudio for p in existing):
        logging.warning("Skipping smart or non-audio playlist %s", title)
        return
    source = existing[0]
    versions = [snapshot(p) for p in existing]
    base, summary = [], ""
    cached = check_for_playlist_cache(source, directory)
    if cached:
        history = load_playlist_from_cache(source, False, False, directory)
        if not history or history["title"] != title:
            logging.error("Invalid or conflicting playlist history for %s", title)
            return
        base = [track["ratingKey"] for track in history["items"]]
        summary = history["summary"] or ""
    desired = merge_tracks(base, [items for items, _ in versions])
    previous_summary = summary
    edits = {text for _, text in versions if text != summary}
    if len(edits) == 1:
        summary = edits.pop()
    elif edits:
        logging.warning("Conflicting summaries for %s. Preserving each copy.", title)
    tracks = {item.ratingKey: item for p in existing for item in p.items()}
    copy_art = group is not None and title in group.get("cover_playlists", ())
    if test:
        logging.info("Preview %s with %d tracks for %d accounts", title, len(desired), len(members))
        if copy_art:
            copies = [(name, catalog[title]) for name, _, catalog in members if title in catalog]
            sync_covers(copies, True, directory, review, group)
        return
    verified = []
    for name, server, catalog in members:
        try:
            playlist = catalog.get(title)
            if playlist is None:
                if not desired:
                    logging.warning("Cannot create empty playlist %s for %s", title, name)
                    continue
                playlist = server.createPlaylist(title, items=[tracks[key] for key in desired])
            keys, text = snapshot(playlist)
            if keys != desired:
                reconcile(server, playlist, desired, tracks)
            if not edits and text != summary:
                playlist.editSummary(summary)
            if keys != desired or (not edits and text != summary):
                playlist = server.playlist(title)
            keys, text = snapshot(playlist)
            if keys != desired or (not edits and text != summary):
                raise ValueError("Plex did not retain playlist changes")
            verified.append((name, playlist))
        except Exception as error:
            logging.error("Failed to sync %s for %s (%s)", title, name, type(error).__name__)
            return
    if not cached or desired != base or summary != previous_summary:
        info = extract_playlist_info(verified[0][1])
        info["summary"] = summary
        save_playlist_to_cache(info, verified[0][1], directory)
    if copy_art:
        sync_covers(verified, test, directory, review, group)


def sync_playlists(plex, playlist_list, user_list, sync_user_created_playlist, run_as_test,
                   include_admin=True, group_id=None, review=None, group=None):
    directory = None
    if group_id is not None:
        directory = Path(cacheplaylist.cache_directory) / "groups" / UUID(group_id).hex

    account = plex.myPlexAccount()
    users = {user.username or user.title: user for user in account.users()}
    names = list(dict.fromkeys(user_list or users))
    for name in names:
        if name not in users:
            logging.error("Unknown Plex user %s. Skipping group.", name)
            return
    if len(names) + int(include_admin) < 2:
        logging.warning("At least two participants are required. Skipping group.")
        return

    members = []
    if include_admin:
        members.append((account.username or account.title, plex, {p.title: p for p in plex.playlists()}))
    for name in names:
        try:
            server = plex.switchUser(name)
            members.append((name, server, {p.title: p for p in server.playlists()}))
        except Exception as error:
            logging.error("Could not load playlists for %s (%s)", name, type(error).__name__)
            return

    # With no owner copy, any selected user can originate a playlist.
    sources = members if sync_user_created_playlist or not include_admin else members[:1]
    titles = {title for _, _, catalog in sources for title in catalog}
    for title in sorted(set(playlist_list or titles)):
        if title not in titles:
            logging.warning("Playlist unavailable for sync %s", title)
            continue
        try:
            sync_title(title, members, run_as_test, directory, review, group)
        except Exception as error:
            logging.error("Failed to sync %s (%s)", title, type(error).__name__)
