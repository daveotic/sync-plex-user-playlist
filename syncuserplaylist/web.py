"""Local control panel. Run independently of the sync worker."""
import ipaddress
import json
import re
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __package__:
    from . import groups, runtime, reviews
else:
    import groups, runtime, reviews

SETTINGS_LOCK = threading.Lock()
DATA = Path(os.getenv("SYNC_DATA_DIR") or Path(__file__).parent / "utils" / ".cache")
STATIC = Path(__file__).with_name("static")
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"),
          "/favicon-transparent.png": ("favicon.png", "image/png"),
          "/favicon.png": ("favicon.png", "image/png")}
FIELDS = ("users", "playlists")


def catalog():
    from plexapi.server import PlexServer
    plex = PlexServer(os.environ["PLEX_URL"], os.environ["PLEX_TOKEN"], timeout=10)
    account = plex.myPlexAccount()
    users = sorted({u.username or u.title for u in account.users()})
    playlists = {p.title for p in plex.playlists()}
    failed = []
    for name in users:
        try:
            playlists.update(p.title for p in plex.switchUser(name).playlists())
        except Exception:
            failed.append(name)
    return {"owner": account.username or account.title, "users": users,
            "playlists": sorted(playlists), "failed": failed}


def read_data(name, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def settings():
    defaults = {key: [s.strip() for s in os.getenv(var, "").split(",") if s.strip()]
                for key, var in zip(FIELDS, ("USER_LIST", "PLAYLIST_LIST"))}
    return read_data("settings.json", defaults)


def save(data):
    groups.validate_legacy(data)
    if "groups" in settings():
        raise groups.InvalidGroup("Use the group editor to change existing groups.")
    groups.write_settings(DATA, data)


def current_status():
    status = read_data("status.json", {"state": "idle"})
    if status.get("conflicts"):
        enabled = {(g["id"], title) for g in groups.load_groups(DATA) for title in g["cover_playlists"]}
        status["conflicts"] = [c for c in status["conflicts"]
                               if (c.get("group_id"), c["title"]) in enabled]
    return status


def group_response(items):
    return {"groups": items, "default_include_admin": groups.include_admin_default()}


LAN_NETWORKS = tuple(ipaddress.ip_network(cidr) for cidr in
                     ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))


def host_allowed(authority):
    """Match the HTTP destination, independently of the published Docker port."""
    match = re.fullmatch(r"(?:\[([0-9a-fA-F:]+)\]|([a-zA-Z0-9._-]+))(?::([0-9]{1,5}))?", authority)
    if not match or (match[3] and not 1 <= int(match[3]) <= 65535):
        return False
    host = (match[1] or match[2]).lower()
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if match[1]:
            return False
        address = None

    override = os.getenv("ALLOWED_HOSTS", "").strip()
    if override:
        for entry in override.lower().split(","):
            entry = entry.strip()
            if entry.startswith("[") and entry.endswith("]"):
                entry = entry[1:-1]
            if host == entry:
                return True
            if address and ":" in entry:
                try:
                    if address == ipaddress.ip_address(entry):
                        return True
                except ValueError:
                    continue
        return False
    return host == "localhost" or (address is not None and (
        address.is_loopback or any(address in network for network in LAN_NETWORKS)
    ))


class Panel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Never log query strings or headers.
        pass

    def reply(self, code, body, mime="application/json"):
        if mime == "application/json":
            body = json.dumps(body, ensure_ascii=False)
            token = os.getenv("PLEX_TOKEN")
            if token:
                body = body.replace(json.dumps(token, ensure_ascii=False)[1:-1], "[redacted]")
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", mime if mime.startswith("image/") else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        hosts = self.headers.get_all("Host", [])
        return len(hosts) == 1 and host_allowed(hosts[0])

    def do_GET(self):
        if not self.allowed():
            return self.reply(403, {"error": "Host not allowed. Check ALLOWED_HOSTS."})
        if self.path in ASSETS:
            name, mime = ASSETS[self.path]
            return self.reply(200, (STATIC / name).read_bytes(), mime)
        if self.path == "/api/catalog":
            try:
                result = catalog()
            except Exception:
                return self.reply(502, {"error": "Cannot load Plex. Check the server URL and credentials."})
            return self.reply(200, result)
        try:
            if self.path == "/api/groups":
                return self.reply(200, group_response(groups.load_groups(DATA)))
            if self.path == "/api/settings":
                return self.reply(200, settings())
            if self.path == "/api/runtime":
                return self.reply(200, runtime.load(DATA))
            if self.path.startswith("/api/covers/"):
                image = reviews.picture(DATA, current_status(), self.path.split("/api/covers/", 1)[1])
                if image:
                    return self.reply(200, *image)
                return self.reply(404, {})
            if self.path == "/api/status":
                result = current_status()
                for conflict in result.get("conflicts", []):
                    conflict["selected"] = reviews.choice(DATA, conflict)
                result["queued"] = (DATA / "run.request").exists()
                result.setdefault("test", os.getenv("RUN_AS_TEST", "1") == "1")
                return self.reply(200, result)
        except (OSError, ValueError, TypeError):
            return self.reply(500, {"error": "Cannot read sync data."})
        self.reply(404, {})

    def do_POST(self):
        # Custom header forces a preflight from other origins. No CORS allowed.
        if not self.allowed() or self.headers.get("X-Panel") != "1":
            return self.reply(403, {})
        try:
            DATA.mkdir(parents=True, exist_ok=True)
            if self.path in ("/api/settings", "/api/groups", "/api/runtime", "/api/covers"):
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536:
                    raise ValueError
                data = json.loads(self.rfile.read(size))
                with SETTINGS_LOCK:
                    if self.path == "/api/covers":
                        if not reviews.select(DATA, current_status(), data):
                            return self.reply(409, {"error": "Run in progress or covers changed. Check again after sync."})
                    elif self.path == "/api/runtime":
                        saved = runtime.save(DATA, data)
                    elif self.path == "/api/groups":
                        saved = groups.save_groups(DATA, data)
                    else:
                        save(data)
                if self.path == "/api/runtime":
                    return self.reply(200, saved)
                if self.path == "/api/groups":
                    return self.reply(200, group_response(saved))
            elif self.path == "/api/run":
                (DATA / "run.request").touch()
            else:
                return self.reply(404, {})
        except groups.InvalidGroup as exc:
            return self.reply(400, {"error": str(exc)})
        except ValueError:
            return self.reply(400, {"error": "Invalid settings request."})
        except OSError:
            return self.reply(500, {"error": "Cannot write to the sync data folder."})
        self.reply(200, {"ok": True})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Panel).serve_forever()
