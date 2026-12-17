"""Global worker options shared by the panel and the scheduler."""
import json
import math
import os
import tempfile
import sys


def resolve(overrides):
    if not isinstance(overrides, dict) or set(overrides) != {"test", "interval"}:
        raise ValueError("Invalid run settings")
    test, interval = overrides["test"], overrides["interval"]
    if test is not None and type(test) is not bool:
        raise ValueError("Invalid run mode")
    if interval is not None and (type(interval) not in (float, int) or
                                 not 0 <= interval <= sys.float_info.max):
        raise ValueError("Invalid interval")
    mode = os.getenv("RUN_AS_TEST", "1")
    seconds = float(os.getenv("TIME_BETWEEN_RUNS", "300"))
    if mode not in ("0", "1") or not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Invalid environment defaults")
    defaults = {"test": mode == "1", "interval": seconds}
    effective = {k: defaults[k] if v is None else v for k, v in overrides.items()}
    return dict(overrides=overrides, defaults=defaults, **effective)


def load(folder):
    try:
        data = json.loads((folder / "runtime.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {"test": None, "interval": None}
    return resolve(data)


def save(folder, overrides):
    options = resolve(overrides)
    with tempfile.NamedTemporaryFile(dir=folder, mode="w", delete=False) as temp:
        json.dump(overrides, temp)
    os.replace(temp.name, folder / "runtime.json")
    return options
