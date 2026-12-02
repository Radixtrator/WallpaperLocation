#!/usr/bin/env python3
"""Change the GNOME wallpaper based on where you are.

Location is detected (in order) from:
  1. the connected Wi-Fi network name (SSID), via nmcli
  2. GeoClue (GNOME's location service; needs Location Services enabled)
  3. IP geolocation via ipinfo.io (can be disabled in the config)

The first rule in the config that matches wins. See config.example.toml.
"""

import argparse
import errno
import itertools
import json
import math
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

APP_ID = "wallpaper-location"
# Must match the .desktop file name; GeoClue authorizes apps by it.
DESKTOP_ID = "io.github.radixtrator.WallpaperLocation"
CONFIG_PATH = Path.home() / ".config" / APP_ID / "config.toml"
STATE_PATH = Path.home() / ".local" / "state" / APP_ID / "state.json"
TRASH_DIR = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "Trash"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".svg", ".jxl", ".avif"}
TRANSITION_SECS = 2.0
MIN_SLIDE_SECS = 5
# How far ahead a shuffled slideshow is planned, and a cap on its length.
SLIDESHOW_SPAN_SECS = 7 * 24 * 3600
SLIDESHOW_MAX_SLIDES = 5000


def log(msg):
    print(msg, file=sys.stderr)


# --- location detection -----------------------------------------------------

def detect_ssid():
    try:
        out = subprocess.run(
            ["nmcli", "-t", "-f", "active,ssid", "dev", "wifi", "list", "--rescan", "no"],
            capture_output=True, text=True, timeout=5,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.splitlines():
        active, _, ssid = line.partition(":")
        if active == "yes" and ssid:
            return ssid.replace("\\:", ":")
    return None


def detect_geoclue(timeout=10):
    try:
        import gi
        gi.require_version("Geoclue", "2.0")
        from gi.repository import Geoclue
    except (ImportError, ValueError):
        return None

    result = {}

    def worker():
        try:
            simple = Geoclue.Simple.new_sync(DESKTOP_ID, Geoclue.AccuracyLevel.CITY, None)
            loc = simple.get_location()
            result["lat"], result["lon"] = loc.get_property("latitude"), loc.get_property("longitude")
        except Exception as e:  # GLib.Error when denied/disabled
            result["error"] = str(e)

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    t.join(timeout)
    if "lat" in result:
        return {"lat": result["lat"], "lon": result["lon"], "source": "geoclue"}
    if "error" in result:
        log(f"geoclue: {result['error']}")
    return None


def detect_ip(timeout=8):
    try:
        req = urllib.request.Request("https://ipinfo.io/json", headers={"User-Agent": APP_ID})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
    except Exception as e:
        log(f"ip lookup failed: {e}")
        return None
    loc = {"city": data.get("city"), "region": data.get("region"),
           "country": data.get("country"), "source": "ip"}
    if "," in data.get("loc", ""):
        lat, lon = data["loc"].split(",")
        loc["lat"], loc["lon"] = float(lat), float(lon)
    return loc


def detect_location(cfg):
    det = cfg.get("detection", {})
    loc = {"ssid": detect_ssid()}
    if det.get("geoclue", True):
        loc.update(detect_geoclue() or {})
    # IP lookup also supplies city/country names, so run it unless disabled.
    if det.get("ip_lookup", True):
        ip = detect_ip() or {}
        for k, v in ip.items():
            loc.setdefault(k, v)
    return loc


# --- rule matching ----------------------------------------------------------

def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def as_list(v):
    return v if isinstance(v, list) else [v]


DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
LOCATION_KEYS = ("ssid", "city", "region", "country", "lat")
TIME_KEYS = ("time", "days")
PRECEDENCE = ("order", "location", "time")


def has_location(rule):
    return any(k in rule for k in LOCATION_KEYS)


def has_time(rule):
    return any(k in rule for k in TIME_KEYS)


def parse_clock(hhmm):
    h, _, m = hhmm.strip().partition(":")
    h, m = int(h), int(m or 0)
    if not (0 <= h <= 24 and 0 <= m < 60) or h * 60 + m > 1440:
        raise ValueError
    return h * 60 + m


def parse_time_range(text):
    """"07:00-18:00" -> (420, 1080), minutes since midnight. An end before the
    start runs past midnight; equal start and end mean all day."""
    try:
        start, end = text.split("-")
        return parse_clock(start), parse_clock(end)
    except (AttributeError, ValueError):
        raise ValueError(f'time must look like "07:00-18:00", not {text!r}') from None


def parse_days(value):
    days = {str(d).strip().lower()[:3] for d in as_list(value)}
    if not days or not days <= set(DAYS):
        raise ValueError(f"days must be some of {', '.join(DAYS)}, not {value!r}")
    return days


def time_checks(rule, now):
    """The results of a rule's time and days conditions at datetime now."""
    checks = []
    minute = now.hour * 60 + now.minute
    day = now.weekday()
    if "time" in rule:
        start, end = parse_time_range(rule["time"])
        if start == end:
            checks.append(True)
        elif start < end:
            checks.append(start <= minute < end)
        else:
            checks.append(minute >= start or minute < end)
            if minute < end:
                day = (day - 1) % 7  # the small hours belong to the night that started yesterday
    if "days" in rule:
        checks.append(DAYS[day] in parse_days(rule["days"]))
    return checks


def time_marks(cfg):
    """Minutes since midnight at which some rule's time conditions start or stop holding."""
    marks = set()
    for rule in cfg.get("rule", []):
        if "time" in rule:
            marks.update(m % 1440 for m in parse_time_range(rule["time"]))
        if "days" in rule:
            marks.add(0)
    return marks


def rule_matches(rule, loc, now=None):
    """A rule matches if every condition it specifies is satisfied."""
    checks = time_checks(rule, now or datetime.now())
    if "ssid" in rule:
        checks.append(loc.get("ssid") in as_list(rule["ssid"]))
    for key in ("city", "region", "country"):
        if key in rule:
            want = {s.casefold() for s in as_list(rule[key])}
            checks.append((loc.get(key) or "").casefold() in want)
    if "lat" in rule and "lon" in rule:
        if "lat" in loc:
            dist = haversine_km(rule["lat"], rule["lon"], loc["lat"], loc["lon"])
            checks.append(dist <= rule.get("radius_km", 5))
        else:
            checks.append(False)
    return bool(checks) and all(checks)


def pick_rule(cfg, loc, now=None):
    """The first matching rule, else [default]. With precedence = "location" or
    "time", rules with that kind of condition are tried first, in list order."""
    rules = cfg.get("rule", [])
    first = {"location": has_location, "time": has_time}.get(cfg.get("precedence"))
    if first:
        rules = sorted(rules, key=lambda r: not first(r))
    for rule in rules:
        if rule_matches(rule, loc, now):
            return rule
    if "default" in cfg:
        return {"name": "default", **cfg["default"]}
    return None


# --- wallpaper --------------------------------------------------------------

def list_images(folder):
    """All images in a folder, including subfolders."""
    return sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_EXTS and p.is_file())


def folder_images(path):
    images = list_images(path)
    if not images:
        raise FileNotFoundError(f"no images in {path}")
    return images


class WallpaperUnreachable(Exception):
    """The wallpaper can't be read right now, e.g. a cloud drive that isn't mounted."""


def ensure_reachable(path_str):
    # is_dir()/is_file() swallow errors, so an unmounted drive would look like a missing file
    path = Path(path_str).expanduser()
    try:
        path.stat()
    except OSError as e:
        raise WallpaperUnreachable(f"can't reach {path}: {e.strerror or e}") from e


def resolve_image(path_str):
    path = Path(path_str).expanduser()
    if path.is_dir():
        return random.choice(folder_images(path))
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def slide_seconds(value):
    """Parse a slideshow duration: a number of minutes, or "30s" / "10m" / "2h"."""
    if isinstance(value, str):
        units = {"s": 1, "m": 60, "h": 3600}
        v = value.strip().lower()
        secs = float(v[:-1]) * units[v[-1]] if v and v[-1] in units else float(v) * 60
    else:
        secs = float(value) * 60
    return max(secs, MIN_SLIDE_SECS)


def shuffled_passes(images, secs):
    """Several back-to-back shuffled passes over images.

    Each pass shows every image exactly once, and a new pass never starts with
    the image the previous one ended on, so nothing repeats back to back.
    """
    passes = max(1, min(math.ceil(SLIDESHOW_SPAN_SECS / (secs * len(images))),
                        SLIDESHOW_MAX_SLIDES // len(images)))
    order = []
    for _ in range(passes):
        p = random.sample(images, len(images))
        if order and len(p) > 1 and p[0] == order[-1]:
            j = random.randrange(1, len(p))
            p[0], p[j] = p[j], p[0]
        order += p
    # The XML loops, so the last slide must not equal the first either.
    if len(images) > 1 and order[-1] == order[0]:
        order[-1], order[-2] = order[-2], order[-1]
    return order


def write_slideshow(order, secs, start):
    """Write a GNOME background slideshow XML that loops through order from start.

    GNOME plays it natively (with a cross-fade), so no timer is needed for the
    image changes. A fresh file name each time makes GNOME notice the change.
    """
    t = time.localtime(start)
    parts = ["<background>\n  <starttime>"
             f"<year>{t.tm_year}</year><month>{t.tm_mon}</month><day>{t.tm_mday}</day>"
             f"<hour>{t.tm_hour}</hour><minute>{t.tm_min}</minute><second>{t.tm_sec}</second>"
             "</starttime>\n"]
    for img, nxt in zip(order, order[1:] + order[:1]):
        a, b = escape(str(img)), escape(str(nxt))
        parts.append(f"  <static><duration>{secs - TRANSITION_SECS}</duration><file>{a}</file></static>\n")
        if len(order) > 1:
            parts.append(f'  <transition type="overlay"><duration>{TRANSITION_SECS}</duration>'
                         f"<from>{a}</from><to>{b}</to></transition>\n")
    parts.append("</background>\n")
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    path = STATE_PATH.parent / f"slideshow-{time.time_ns()}.xml"
    path.write_text("".join(parts))
    return path


def remove_slideshows(keep=None):
    for old in STATE_PATH.parent.glob("slideshow-*.xml"):
        if old != keep:
            old.unlink(missing_ok=True)


def is_slideshow(rule):
    return bool(rule.get("slideshow")) and Path(rule["wallpaper"]).expanduser().is_dir()


def slideshow_order(rule, shuffle=None):
    """(images in play order, seconds per image) for a slideshow rule.

    shuffle overrides the rule's own shuffle setting when not None.
    """
    images = [p.resolve() for p in folder_images(Path(rule["wallpaper"]).expanduser())]
    secs = max(slide_seconds(rule["slideshow"]), TRANSITION_SECS + 1)
    if shuffle is None:
        shuffle = rule.get("shuffle", True)
    if shuffle and len(images) > 1:
        images = shuffled_passes(images, secs)
    return images, secs


def set_wallpaper(image, options=None):
    uri = image.resolve().as_uri()
    schema = "org.gnome.desktop.background"
    pairs = [("picture-uri", uri), ("picture-uri-dark", uri)]
    if options:
        pairs.append(("picture-options", options))
    for key, val in pairs:
        subprocess.run(["gsettings", "set", schema, key, val], check=True)


def reload_wallpaper():
    """Make GNOME load the wallpaper file again, e.g. after it failed to read it.

    Setting a key to the value it already has does nothing, so blank it first.
    """
    schema = "org.gnome.desktop.background"
    for key in ("picture-uri", "picture-uri-dark"):
        val = subprocess.run(["gsettings", "get", schema, key],
                             capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(["gsettings", "set", schema, key, ""], check=True)
        subprocess.run(["gsettings", "set", schema, key, val], check=True)


def gnome_wallpaper():
    """The file GNOME is currently showing (an image or a slideshow XML), or None."""
    try:
        out = subprocess.run(["gsettings", "get", "org.gnome.desktop.background", "picture-uri"],
                             capture_output=True, text=True, timeout=5).stdout.strip().strip("'")
    except (OSError, subprocess.TimeoutExpired):
        return None
    url = urllib.parse.urlparse(out)
    return Path(urllib.parse.unquote(url.path)) if url.scheme == "file" else None


def load_state():
    try:
        return json.loads(STATE_PATH.read_text())
    except (OSError, ValueError):
        return {}


def save_state(state):
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state))


# --- slideshow controls -----------------------------------------------------
#
# state.json remembers what was applied: "rule", "image" (the file handed to
# GNOME), "changed_at" (when this tool last changed the image on screen), and
# for a slideshow {"order", "secs", "start"} so the image on screen can be
# worked out from the clock. "paused" and "override" are the tray toggles.

def _is_ours(state):
    """True if the desktop still shows what this tool last set."""
    return bool(state.get("image")) and gnome_wallpaper() == Path(state["image"])


def current_slide(state):
    """Index into the slideshow order of the image on screen, or None."""
    show = state.get("slideshow")
    if not show or not show.get("order"):
        return None
    if state.get("paused"):
        return 0  # pausing rotates the order so the frozen image is first
    return int((time.time() - show["start"]) // show["secs"]) % len(show["order"])


def current_wallpaper(state=None):
    """The image currently on the desktop, or None if unknown."""
    state = load_state() if state is None else state
    if _is_ours(state):
        i = current_slide(state)
        if i is not None:
            return Path(state["slideshow"]["order"][i])
    image = gnome_wallpaper()
    return image if image and image.suffix.lower() != ".xml" else None


def last_changed(state=None):
    """Unix time the image on screen last changed, or None if unknown."""
    state = load_state() if state is None else state
    if not _is_ours(state):
        return None
    changed = state.get("changed_at")
    if changed is None:  # state written before this was recorded
        try:
            changed = STATE_PATH.stat().st_mtime
        except OSError:
            pass
    show = state.get("slideshow")
    if show and not state.get("paused"):
        # GNOME moves the slideshow on by itself; after the first slide, the
        # latest change is the start of the current slide.
        elapsed = time.time() - show["start"]
        if elapsed >= show["secs"] or changed is None:
            return show["start"] + elapsed // show["secs"] * show["secs"]
    return changed


def play(state, order, secs, options=None, changed=True):
    """Put a slideshow on the desktop (just its first image while paused) and save state.

    changed=False when the image on screen stays the same (pausing/resuming).
    """
    start = int(time.time())
    if state.get("paused") or len(order) == 1:
        image = Path(order[0])
    else:
        image = write_slideshow(order, secs, start)
    try:
        set_wallpaper(image, options)
    except Exception:
        if image.parent == STATE_PATH.parent:
            image.unlink(missing_ok=True)
        raise
    remove_slideshows(keep=image)
    state["image"] = str(image.resolve())
    state["slideshow"] = {"order": [str(p) for p in order], "secs": secs, "start": start}
    if changed:
        state["changed_at"] = start
    save_state(state)
    return image


def _rotate(order, i):
    return order[i:] + order[:i]


def next_wallpaper(cfg):
    """Skip to the next slideshow image, or another random image from a folder.

    Returns the new image, or None if the current place has nothing to skip to.
    """
    state = load_state()
    i = current_slide(state) if _is_ours(state) else None
    if i is not None:
        show = state["slideshow"]
        play(state, _rotate(show["order"], (i + 1) % len(show["order"])), show["secs"])
        return Path(state["slideshow"]["order"][0])
    rule = find_rule(cfg, state.get("rule"))
    if rule and Path(rule["wallpaper"]).expanduser().is_dir():
        current = current_wallpaper(state)
        images = folder_images(Path(rule["wallpaper"]).expanduser())
        image = random.choice([p for p in images if p.resolve() != current] or images)
        set_wallpaper(image)
        remove_slideshows()
        state.pop("slideshow", None)
        state["image"] = str(image.resolve())
        state["changed_at"] = int(time.time())
        save_state(state)
        return image
    return None


def set_paused(paused):
    """Freeze the slideshow on the image showing now, or carry on from it."""
    state = load_state()
    if bool(state.get("paused")) == paused:
        return
    i = current_slide(state) if _is_ours(state) else None  # before flipping "paused"
    if i is not None:
        state["changed_at"] = int(last_changed(state))  # GNOME's own slide changes aren't recorded
    if paused:
        state["paused"] = True
    else:
        state.pop("paused", None)
    if i is None:
        save_state(state)  # nothing playing; applies to the next slideshow
        return
    show = state["slideshow"]
    play(state, _rotate(show["order"], i), show["secs"], changed=False)


def move_to_trash(path):
    """Move a file to the user's Trash, so it can be restored from Files.

    Follows the freedesktop.org Trash spec. Always uses the home Trash: files
    on other filesystems (like a cloud-sync folder) are copied across and only
    then removed, since `gio trash` refuses many of those mounts.
    """
    path = Path(path).resolve()
    files, info = TRASH_DIR / "files", TRASH_DIR / "info"
    files.mkdir(parents=True, exist_ok=True)
    info.mkdir(parents=True, exist_ok=True)
    for n in itertools.count(1):
        name = path.name if n == 1 else f"{path.stem} ({n}){path.suffix}"
        if (files / name).exists():
            continue
        try:  # creating the .trashinfo exclusively reserves the name
            fd = os.open(info / f"{name}.trashinfo", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            break
        except FileExistsError:
            continue
    infofile, dest = info / f"{name}.trashinfo", files / name
    with os.fdopen(fd, "w") as f:
        f.write(f"[Trash Info]\nPath={urllib.parse.quote(str(path))}\n"
                f"DeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n")
    try:
        try:
            os.rename(path, dest)
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            # Not copy2: it also copies extended attributes, and cloud-sync
            # folders can carry ones too big for the target (Proton Drive's
            # 50 KB thumbnails make btrfs fail with "No space left on device").
            shutil.copyfile(path, dest)
            st = path.stat()
            os.chmod(dest, st.st_mode & 0o7777)
            os.utime(dest, ns=(st.st_atime_ns, st.st_mtime_ns))
            path.unlink()  # if this fails, the original is still there and the copy is undone
    except BaseException:
        if path.exists():
            dest.unlink(missing_ok=True)
        infofile.unlink(missing_ok=True)
        raise
    return dest


def trash_current(cfg):
    """Move the image on screen to the Trash and show the next one.

    Only images from the current place's folder can be trashed. Returns
    (trashed image, image now showing or None).
    """
    state = load_state()
    rule = find_rule(cfg, state.get("rule")) if _is_ours(state) else None
    current = current_wallpaper(state)
    folder = Path(rule["wallpaper"]).expanduser().resolve() if rule else None
    if not current or not folder or not folder.is_dir() or not current.is_relative_to(folder):
        raise ValueError("only images from the current place's folder can be moved to the Trash")
    i = current_slide(state)  # where the slideshow is, before the file goes
    move_to_trash(current)
    if i is None:
        return current, next_wallpaper(cfg)
    show = state["slideshow"]
    order = [p for p in _rotate(show["order"], i) if Path(p) != current]
    # Taking an image out can leave the same image twice in a row; drop the repeat.
    order = [p for k, p in enumerate(order) if k == 0 or p != order[k - 1]]
    if len(order) > 1 and order[-1] == order[0]:
        order.pop()
    if not order:
        return current, None
    play(state, order, show["secs"])
    return current, Path(order[0])


def find_rule(cfg, name):
    if not name:
        return None
    for rule in cfg.get("rule", []):
        if rule.get("name", rule.get("wallpaper")) == name:
            return rule
    if name == "default" and "default" in cfg:
        return {"name": "default", **cfg["default"]}
    return None


def override_rule(cfg, state=None):
    """The place picked by hand, if any (and it still exists)."""
    state = load_state() if state is None else state
    return find_rule(cfg, state.get("override"))


def set_override(cfg, name):
    """Use place `name` regardless of location; None goes back to automatic."""
    state = load_state()
    if name:
        state["override"] = name
    else:
        state.pop("override", None)
    save_state(state)
    return apply(cfg, force=True)


# --- config -----------------------------------------------------------------

def load_config(path=CONFIG_PATH):
    try:
        return tomllib.loads(Path(path).read_text())
    except FileNotFoundError:
        return {}


def _toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)  # JSON strings are valid TOML


def _toml_table(d):
    return "".join(f"{k} = {_toml_value(v)}\n" for k, v in d.items() if v not in (None, "", []))


def save_config(cfg, path=CONFIG_PATH):
    """Write the (flat) config structure this tool uses back out as TOML."""
    top = {k: v for k, v in cfg.items() if not isinstance(v, (dict, list)) or
           (isinstance(v, list) and not any(isinstance(x, dict) for x in v))}
    out = ["# wallpaper-location config (written by the GUI)\n", _toml_table(top)]
    if cfg.get("detection"):
        out.append("\n[detection]\n" + _toml_table(cfg["detection"]))
    for rule in cfg.get("rule", []):
        out.append("\n[[rule]]\n" + _toml_table(rule))
    if cfg.get("default"):
        out.append("\n[default]\n" + _toml_table(cfg["default"]))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(out))


def apply(cfg, loc=None, force=False, dry_run=False, shuffle=None):
    """Pick a rule (the manual override, else by location) and set the wallpaper.

    Location is detected unless given. shuffle=True/False overrides the matched
    slideshow's own shuffle setting.

    Returns (rule_name, image_path, changed); rule_name is None if nothing matched.
    """
    state = load_state()
    rule = override_rule(cfg, state)
    if rule is None:
        if loc is None:
            loc = detect_location(cfg)
        rule = pick_rule(cfg, loc)
    if rule is None:
        return None, None, False
    name = rule.get("name", rule.get("wallpaper"))
    if state.get("rule") == name and not force:
        return name, state.get("image"), False
    ensure_reachable(rule["wallpaper"])
    if dry_run:
        if is_slideshow(rule):
            path = Path(rule["wallpaper"]).expanduser()
            return name, f"slideshow of {len(folder_images(path))} images in {path}", True
        return name, resolve_image(rule["wallpaper"]), True
    options = rule.get("options") or cfg.get("options", "zoom")
    state["rule"] = name
    if is_slideshow(rule):
        image = play(state, *slideshow_order(rule, shuffle), options)
        return name, image, True
    if rule.get("slideshow"):
        log(f"slideshow needs a folder, {rule['wallpaper']} isn't one; using it as a single image")
    image = resolve_image(rule["wallpaper"])
    set_wallpaper(image, options)
    remove_slideshows()
    state.pop("slideshow", None)
    state["image"] = str(image.resolve())
    state["changed_at"] = int(time.time())
    save_state(state)
    return name, image, True


# --- watching for wake-up and network changes ------------------------------

SETTLE_SECS = 3             # let a new connection finish coming up before checking
RESUME_FALLBACK_SECS = 20   # check this long after waking even if the network stays the same
MOUNT_POLL_SECS = 2         # at login, how often to look for a wallpaper on a drive still mounting
MOUNT_WAIT_SECS = 600       # and how long to keep looking
TICK_SECS = 30              # how often to look for time rules starting or ending


def check(cfg, force=False, dry_run=False, shuffle=False):
    """Pick and apply the wallpaper for here, logging what happened."""
    loc = None if override_rule(cfg) else detect_location(cfg)
    try:
        name, image, changed = apply(cfg, loc, force=force or shuffle, dry_run=dry_run,
                                     shuffle=shuffle or None)
    except WallpaperUnreachable as e:
        # nothing is saved, so the next check tries this place again
        log(f"{e}; leaving wallpaper alone")
        return
    if name is None:
        log(f"no rule matched and no [default] set; location: {loc}")
    elif not changed:
        log(f"still at '{name}', leaving wallpaper alone")
    else:
        how = "manually chosen" if loc is None else "matched"
        print(f"{how} '{name}' -> {image}", flush=True)


def watch(config_path):
    """Check soon after waking from suspend and whenever the network connection changes.

    Events while going to sleep, and plain disconnects, are ignored: with no
    network nothing can be detected, and a check then would wrongly fall back
    to [default] (which the lock screen would then show).
    """
    from gi.repository import Gio, GLib

    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
    st = {"sleeping": False, "timer": 0, "running": False, "again": False, "minute": None}

    def schedule(secs, why):
        if st["timer"]:
            GLib.source_remove(st["timer"])
        st["timer"] = GLib.timeout_add_seconds(secs, fire, why)

    def fire(why):
        st["timer"] = 0
        if st["running"]:
            st["again"] = True
            return False
        st["running"] = True

        def worker():
            log(f"checking: {why}")
            try:
                check(load_config(config_path))
            except Exception as e:  # keep watching whatever happens
                log(f"check failed: {e}")
            GLib.idle_add(finished)
        threading.Thread(target=worker, daemon=True).start()
        return False

    def finished():
        st["running"] = False
        if st["again"]:
            st["again"] = False
            schedule(SETTLE_SECS, "network changed during the last check")
        return False

    def on_sleep(*args):
        going = args[-1].unpack()[0]
        st["sleeping"] = going
        if going and st["timer"]:
            GLib.source_remove(st["timer"])
            st["timer"] = 0
        elif not going:
            schedule(RESUME_FALLBACK_SECS, "woke up")

    def on_network(*args):
        _iface, changed, _ = args[-1].unpack()
        if st["sleeping"] or changed.get("PrimaryConnection", "/") == "/":
            return
        schedule(SETTLE_SECS, "network changed")

    def await_wallpaper(waited=0):
        # GNOME reads the wallpaper once at login and shows plain blue if the
        # drive holding it (e.g. Proton Drive) hasn't mounted yet; it never retries.
        image = current_wallpaper()
        if image is None or os.access(image, os.R_OK):
            if waited:
                log(f"wallpaper readable after {waited}s, reloading it")
                try:
                    reload_wallpaper()
                except (OSError, subprocess.CalledProcessError) as e:
                    log(f"reload failed: {e}")
            return False
        if not waited:
            log(f"waiting for {image} to become readable")
        if waited >= MOUNT_WAIT_SECS:
            log(f"gave up waiting for {image}")
            return False
        GLib.timeout_add_seconds(MOUNT_POLL_SECS, await_wallpaper, waited + MOUNT_POLL_SECS)
        return False

    def tick():
        # Check if a time rule started or ended since the last tick. The
        # config is reread so edits in the app count straight away.
        now = datetime.now()
        minute, last = now.hour * 60 + now.minute, st["minute"]
        st["minute"] = minute
        if last is None or minute == last or st["sleeping"]:
            return True
        try:
            marks = time_marks(load_config(config_path))
        except (OSError, ValueError, tomllib.TOMLDecodeError):
            return True
        if any((m - last - 1) % 1440 < (minute - last) % 1440 for m in marks):
            schedule(1, "a time rule started or ended")
        return True

    await_wallpaper()
    tick()
    GLib.timeout_add_seconds(TICK_SECS, tick)
    bus.signal_subscribe("org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
                         "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE, on_sleep)
    bus.signal_subscribe("org.freedesktop.NetworkManager", "org.freedesktop.DBus.Properties",
                         "PropertiesChanged", "/org/freedesktop/NetworkManager",
                         "org.freedesktop.NetworkManager", Gio.DBusSignalFlags.NONE, on_network)
    log("watching for wake-up and network changes")
    GLib.MainLoop().run()


# --- main -------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run",
                    choices=["run", "where", "shuffle", "next", "pause", "resume", "trash", "watch"],
                    help="run: apply wallpaper (default); where: just print detected location; "
                         "shuffle: re-apply with a freshly shuffled slideshow; "
                         "next: skip to the next image; pause/resume: freeze or continue the slideshow; "
                         "trash: move the image on screen to the Trash and show the next; "
                         "watch: stay running and check after waking up or changing networks")
    ap.add_argument("-c", "--config", type=Path, default=CONFIG_PATH)
    ap.add_argument("-n", "--dry-run", action="store_true", help="don't change the wallpaper")
    ap.add_argument("-f", "--force", action="store_true",
                    help="apply even if the matched rule hasn't changed since last run")
    args = ap.parse_args()

    try:
        cfg = tomllib.loads(args.config.read_text())
    except FileNotFoundError:
        if args.command != "where":
            sys.exit(f"No config at {args.config} - copy config.example.toml there.")
        cfg = {}

    if args.command == "where":
        print(json.dumps(detect_location(cfg), indent=2))
        return
    if args.command == "next":
        image = next_wallpaper(cfg)
        print(image if image else "nothing to skip to: the current place isn't a folder")
        return
    if args.command in ("pause", "resume"):
        set_paused(args.command == "pause")
        return
    if args.command == "trash":
        try:
            trashed, now = trash_current(cfg)
        except ValueError as e:
            sys.exit(str(e))
        print(f"moved {trashed} to the Trash" + (f"; now showing {now}" if now else ""))
        return
    if args.command == "watch":
        watch(args.config)
        return

    check(cfg, force=args.force, dry_run=args.dry_run, shuffle=args.command == "shuffle")


if __name__ == "__main__":
    main()
