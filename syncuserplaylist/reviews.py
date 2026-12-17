"""Temporary local cover comparisons. The worker alone reads and writes Plex."""
import hashlib
import io
import json
import os
import re
import tempfile

from PIL import Image, ImageOps


def image_ids(conflicts):
    return {option["image"] for conflict in conflicts for option in conflict["options"]
            if option["image"]}


def choice(folder, conflict):
    path = folder / "cover-review" / (conflict["id"] + ".choice")
    try:
        selected = path.read_text(encoding="ascii")
    except FileNotFoundError:
        return None
    return selected if selected in image_ids([conflict]) else None


def select(folder, status, data):
    if not isinstance(data, dict) or set(data) != {"id", "image"}:
        raise ValueError
    conflict = next((c for c in status.get("conflicts", []) if c["id"] == data["id"]), None)
    if not conflict or status.get("state") == "running":
        return False
    image = data["image"]
    directory = folder / "cover-review"
    path = directory / (conflict["id"] + ".choice")
    if image is None:
        path.unlink(missing_ok=True)
    else:
        if not isinstance(image, str) or image not in image_ids([conflict]):
            raise ValueError
        with tempfile.NamedTemporaryFile(dir=directory, mode="w", delete=False) as temp:
            temp.write(image)
        os.replace(temp.name, path)
    return True


def picture(folder, status, digest):
    if not re.fullmatch("[a-f0-9]{64}", digest) or digest not in image_ids(status.get("conflicts", [])):
        return None
    return (folder / "cover-review" / (digest + ".webp")).read_bytes(), "image/webp"


def thumbnail(data, path):
    with Image.open(io.BytesIO(data)) as image:
        image.thumbnail((420, 420), Image.Resampling.LANCZOS)
        temp = path.with_suffix(".tmp")
        ImageOps.exif_transpose(image).save(temp, format="WEBP", quality=88, exif=b"")
        temp.replace(path)


class Reviews:
    def __init__(self, folder):
        self.folder = folder
        self.directory = folder / "cover-review"
        self.conflicts = []

    def compare(self, group, first, current, targets, images):
        options = [{"user": targets[k][0], "image": digest} for k, digest in current.items()]
        version = [group["id"], first._server.machineIdentifier, first.title,
                   sorted((k, targets[k][0], digest) for k, digest in current.items())]
        key = hashlib.sha256(json.dumps(version).encode()).hexdigest()
        conflict = dict(id=key, group=group["name"], group_id=group["id"],
                        title=first.title, options=options)
        self.directory.mkdir(exist_ok=True)
        for k, digest in current.items():
            if digest:
                path = self.directory / (digest + ".webp")
                if not path.exists():
                    thumbnail(images[k], path)
        self.conflicts.append(conflict)
        return choice(self.folder, conflict)

    def cleanup(self):
        keep = image_ids(self.conflicts) | {c["id"] for c in self.conflicts}
        for path in self.directory.glob("*"):
            if re.fullmatch(r"[a-f0-9]{64}\.(img|webp|choice)", path.name) and (
                path.suffix == ".img" or path.stem not in keep
            ):
                path.unlink(missing_ok=True)
