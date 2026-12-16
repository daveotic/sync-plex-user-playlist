"""Shared settings for the panel and worker. Only environment defaults allow wildcards."""
import hashlib
import json
import os
import re
import tempfile
import uuid

LEGACY_ID = "0" * 32


class InvalidGroup(ValueError):
    pass


def include_admin_default():
    return os.getenv("INCLUDE_ADMIN", "1") == "1"


def validate_names(values):
    if not isinstance(values, list) or not values or not all(
        isinstance(value, str) and value.strip() for value in values
    ):
        raise InvalidGroup("Select accounts and playlists for every group.")
    if len(set(values)) != len(values):
        raise InvalidGroup("Remove duplicate selections.")


def validate_legacy(data):
    if not isinstance(data, dict) or set(data) != {"users", "playlists"}:
        raise InvalidGroup("Invalid playlist settings.")
    for values in data.values():
        validate_names(values)


def validate_groups(groups):
    if not isinstance(groups, list):
        raise InvalidGroup("Expected a list of groups.")
    ids, names, assigned = set(), set(), {}
    for group in groups:
        if not isinstance(group, dict) or set(group) - {"cover_playlists"} != {
            "id", "name", "users", "playlists", "include_admin"
        }:
            raise InvalidGroup("Invalid group fields.")
        key = group["id"]
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key) or key in ids:
            raise InvalidGroup("Invalid or duplicate group ID.")
        ids.add(key)
        name = group["name"]
        if not isinstance(name, str) or not name.strip() or name.strip().casefold() in names:
            raise InvalidGroup("Give each group a unique name.")
        names.add(name.strip().casefold())
        admin = group["include_admin"]
        if type(admin) is not bool or (key == LEGACY_ID and not admin):
            raise InvalidGroup("Invalid admin selection.")
        validate_names(group["users"])
        validate_names(group["playlists"])
        covers = group.setdefault("cover_playlists", [])
        if covers != []:
            validate_names(covers)
            if not set(covers).issubset(group["playlists"]):
                raise InvalidGroup("Enable cover art only for selected playlists.")
        members = set(group["users"])
        if admin:
            members.add(None)
        if len(members) < 2:
            raise InvalidGroup("Select at least two participants for each group.")
        for title in group["playlists"]:
            # A physical playlist cannot belong to two independent histories.
            participants = assigned.setdefault(title.casefold(), set())
            if participants & members:
                raise InvalidGroup("The same account and playlist cannot belong to multiple groups.")
            participants.update(members)


def load_groups(folder):
    try:
        data = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {key: [s.strip() for s in os.getenv(var, "").split(",") if s.strip()]
                for key, var in (("users", "USER_LIST"), ("playlists", "PLAYLIST_LIST"))}
    else:
        if isinstance(data, dict) and set(data) == {"groups"}:
            validate_groups(data["groups"])
            return data["groups"]
        validate_legacy(data)
    admin = include_admin_default()
    # Preserve the original admin group's Feather files. User-only mode starts fresh.
    key = LEGACY_ID if admin else hashlib.sha256(
        json.dumps(sorted(data["users"])).encode()
    ).hexdigest()[:32]
    return [dict(data, id=key, name="Default group", include_admin=admin, cover_playlists=[])]


def write_settings(folder, data):
    with tempfile.NamedTemporaryFile(dir=folder, mode="w", delete=False) as temp:
        json.dump(data, temp)
    os.replace(temp.name, folder / "settings.json")


def save_groups(folder, data):
    if not isinstance(data, dict) or set(data) != {"groups"} or not isinstance(data["groups"], list):
        raise InvalidGroup("Expected a list of groups.")
    previous = {g["id"]: g for g in load_groups(folder)}
    for group in data["groups"]:
        if not isinstance(group, dict):
            raise InvalidGroup("Invalid group.")
        key = group.get("id", "")
        if not isinstance(key, str) or (key and key not in previous):
            raise InvalidGroup("Unknown group. Reload the page to get the latest settings.")
        validate_names(group.get("users"))
        if not key:
            group["id"] = uuid.uuid4().hex
        else:
            old = previous.pop(key)
            if old["include_admin"] != group.get("include_admin") or set(old["users"]) != set(group["users"]):
                # An edit from a newly added participant must not be read as a deletion.
                group["id"] = uuid.uuid4().hex
    validate_groups(data["groups"])
    write_settings(folder, data)
    return data["groups"]
