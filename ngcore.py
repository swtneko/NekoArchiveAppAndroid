# -*- coding: utf-8 -*-
"""
ngcore.py — lõi NW Auto Live cho Android
-----------------------------------------
Cùng logic với bản PC (theo dõi TikTok -> tạo broadcast YouTube -> đẩy stream -> end),
nhưng:
  * YouTube gọi thẳng REST bằng requests (đọc lại file token OAuth cũ)
  * Link stream TikTok lấy bằng bộ đọc riêng (không cần streamlink)
  * Python đọc luồng rồi pipe vào ffmpeg (bản arm64 đóng kèm trong APK)
  * Engine chạy trong foreground service; UI điều khiển qua file (thư mục ipc/)
"""

import copy
import glob
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests

# ============================================================
# ĐƯỜNG DẪN
# ============================================================


def _home():
    h = os.environ.get("NWLIVE_HOME")
    if h:
        base = h
    elif os.environ.get("ANDROID_PRIVATE"):
        base = os.path.join(os.environ["ANDROID_PRIVATE"], "nwlive")
    else:
        base = os.path.join(os.path.expanduser("~"), ".nwautolive")
    os.makedirs(base, exist_ok=True)
    return base


HOME = _home()
APP_DIR = os.path.dirname(os.path.abspath(__file__))
TOKENS_DIR = os.path.join(HOME, "tokens")
THUMBS_DIR = os.path.join(HOME, "thumbs")
IPC_DIR = os.path.join(HOME, "ipc")
BIN_DIR = os.path.join(HOME, "bin")
for _d in (TOKENS_DIR, THUMBS_DIR, IPC_DIR, BIN_DIR):
    os.makedirs(_d, exist_ok=True)

CONFIG_PATH = os.path.join(HOME, "config.json")
LOG_FILE = os.path.join(HOME, "ngdep.log")
STATUS_FILE = os.path.join(IPC_DIR, "status.json")
STATE_FILE = os.path.join(HOME, "broadcast_state.json")
RUN_FILE = os.path.join(HOME, "run_state.json")

STATE_STOPPED = "STOPPED"
STATE_STARTING = "STARTING"
STATE_OFFLINE = "OFFLINE"
STATE_LIVE = "LIVE"
STATE_ERROR = "ERROR"
VALID_PRIVACY = ("public", "unlisted", "private")

UA_DEFAULT = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36")

# ============================================================
# CẤU HÌNH
# ============================================================

DEFAULT_SETTINGS = {
    "default_privacy_on_create": "public",
    "default_privacy_on_end": "public",        # public/unlisted/private/keep
    "default_quality": "uhd",
    "default_resolution": "1440p",
    "default_framerate": "60fps",
    "default_category": "24",
    "default_description": "{hashtag} #newworld #newworldofficial #idollive",
    "date_format": "%d/%m/%Y",
    "poll_interval": 60,
    "poll_jitter": 30,
    "stagger_delay": 3,
    "retry_interval": 15,
    "retry_count": 5,
    "check_timeout": 30,
    "stall_timeout": 60,
    "ffmpeg_opts": "-c:v copy -c:a aac -b:a 128k -aac_coder fast -af aresample=async=1",
    "rtmp_url": "rtmp://a.rtmp.youtube.com/live2",
    "max_thumbnail_mb": 2,
    "tiktok_cookie": "",
    "tiktok_user_agent": UA_DEFAULT,
    "auto_start": False,
}

GROUP_DEFAULTS = {
    "enabled": True, "name": "", "tiktok_username": "", "token_file": "",
    "title_template": "《{date}》 {name}", "description": "", "quality": "default",
    "thumbnail": "", "playlist_id": "", "add_to_playlist": True, "stream_name": "",
    "privacy_on_create": "default", "privacy_on_end": "default",
    "stream_resolution": "default", "stream_framerate": "default", "category_id": "default",
}

_SEED = [
    ("V-WORLD 019", "new.world.019", "CuongBaKhi.json"),
    ("T-WORLD 015", "new.world.015", "CuongBaKhi.json"),
    ("U-WORLD 505", "new.world.505", "CuongBaKhi.json"),
    ("M-WORLD 009", "new.world_009", "MW.json"),
    ("A-WORLD 101", "new.a.world.101", "AW.json"),
    ("X-WORLD 404", "new_world_404", "XW.json"),
    ("E-WORLD 777", "new_world_777", "CuongBaKhi.json"),
]


def new_id():
    return uuid.uuid4().hex[:8]


def make_group(**kw):
    g = copy.deepcopy(GROUP_DEFAULTS)
    g.update(kw)
    g.setdefault("id", new_id())
    return g


def default_config():
    groups = [make_group(name=n, tiktok_username=u, token_file=t,
                         title_template="《{date}》 " + n, quality="uhd") for n, u, t in _SEED]
    return {"version": 1, "settings": copy.deepcopy(DEFAULT_SETTINGS), "groups": groups}


def load_config():
    cfg = None
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            try:
                os.replace(CONFIG_PATH, CONFIG_PATH + ".broken")
            except Exception:
                pass
    if not isinstance(cfg, dict):
        cfg = default_config()
        save_config(cfg)
        return cfg
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    settings.update(cfg.get("settings") or {})
    groups = []
    for g in cfg.get("groups") or []:
        ng = copy.deepcopy(GROUP_DEFAULTS)
        ng.update(g)
        if not ng.get("id"):
            ng["id"] = new_id()
        groups.append(ng)
    return {"version": 1, "settings": settings, "groups": groups}


def save_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


def token_path(name):
    """Tên file token (hoặc đường dẫn tuyệt đối) -> đường dẫn thật."""
    if not name:
        return ""
    return name if os.path.isabs(name) else os.path.join(TOKENS_DIR, name)


def thumb_path(name):
    if not name:
        return ""
    return name if os.path.isabs(name) else os.path.join(THUMBS_DIR, name)


def list_tokens():
    try:
        return sorted(f for f in os.listdir(TOKENS_DIR) if f.lower().endswith(".json"))
    except Exception:
        return []


# ============================================================
# LOG (ghi file JSON-lines, UI đọc đuôi file)
# ============================================================

_log_lock = threading.Lock()
_throttle = {}


def _guess_level(msg):
    m = msg.lower()
    if "lỗi" in m or "thất bại" in m or "exception" in m:
        return "error"
    if "cảnh báo" in m or "miss" in m or "bỏ qua" in m or "revoked" in m or "ffmpeg:" in m:
        return "warn"
    if " ok" in m or m.startswith("ok") or "đã end" in m or "đã tạo" in m:
        return "ok"
    return "info"


def log(tag, msg, level=None):
    rec = {"t": datetime.now().strftime("%H:%M:%S"), "g": tag, "l": level or _guess_level(msg), "m": msg}
    try:
        with _log_lock, open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def log_throttled(key, tag, msg, secs=600, level=None):
    now = time.time()
    if now - _throttle.get(key, 0) >= secs:
        _throttle[key] = now
        log(tag, msg, level)


def trim_log(max_bytes=2 * 1024 * 1024):
    try:
        if os.path.getsize(LOG_FILE) > max_bytes:
            with open(LOG_FILE, "rb") as f:
                f.seek(-max_bytes // 2, os.SEEK_END)
                f.readline()
                tail = f.read()
            with open(LOG_FILE, "wb") as f:
                f.write(tail)
    except Exception:
        pass


# ============================================================
# TIỆN ÍCH
# ============================================================


def make_hashtag(name):
    return "#" + name.lower().replace(" ", "").replace("-", "")


def render_template(t, name, username, date_fmt="%d/%m/%Y"):
    now = datetime.now()
    try:
        d = now.strftime(date_fmt)
    except Exception:
        d = now.strftime("%d/%m/%Y")
    for k, v in {"{date}": d, "{time}": now.strftime("%H:%M"), "{name}": name,
                 "{user}": username, "{hashtag}": make_hashtag(name)}.items():
        t = t.replace(k, v)
    return t


def parse_username(s):
    s = (s or "").strip()
    if "tiktok.com/" in s:
        s = s.split("tiktok.com/", 1)[1]
    s = s.split("?", 1)[0].split("/live", 1)[0].strip("/")
    return s.lstrip("@").strip()


def _dflt(v):
    return v in (None, "", "default")


def stream_cdn_values(c):
    res, fps = c["stream_resolution"], c["stream_framerate"]
    if (res == "variable") != (fps == "variable"):
        return "variable", "variable"
    return res, fps


# ============================================================
# YOUTUBE (REST)
# ============================================================


class YTError(Exception):
    def __init__(self, status, msg, reason=""):
        super().__init__(f"[{status}] {reason + ': ' if reason else ''}{msg}")
        self.status, self.reason = status, reason


class YT:
    API = "https://www.googleapis.com/youtube/v3"
    UPLOAD = "https://www.googleapis.com/upload/youtube/v3"

    def __init__(self, token_file):
        with open(token_file, "r", encoding="utf-8") as f:
            self.d = json.load(f)
        self.token, self.exp = None, 0
        self.lock = threading.Lock()
        self.s = requests.Session()

    def _refresh(self):
        d = self.d
        if not d.get("refresh_token"):
            if d.get("token"):
                self.token, self.exp = d["token"], time.time() + 300
                return
            raise YTError(0, "file token thiếu refresh_token")
        r = self.s.post(d.get("token_uri") or "https://oauth2.googleapis.com/token", data={
            "client_id": d.get("client_id"), "client_secret": d.get("client_secret"),
            "refresh_token": d["refresh_token"], "grant_type": "refresh_token"}, timeout=20)
        try:
            j = r.json()
        except Exception:
            j = {}
        if r.status_code != 200:
            raise YTError(r.status_code, j.get("error_description") or j.get("error") or r.text[:200], "oauth")
        self.token = j["access_token"]
        self.exp = time.time() + int(j.get("expires_in", 3600))

    def _headers(self):
        with self.lock:
            if not self.token or time.time() > self.exp - 120:
                self._refresh()
            return {"Authorization": "Bearer " + self.token}

    def call(self, method, path, params=None, body=None, upload=None, retries=3):
        url = path if path.startswith("http") else self.API + path
        for attempt in range(1, retries + 1):
            try:
                h = self._headers()
                if upload:
                    h["Content-Type"] = upload[1]
                    r = self.s.request(method, url, params=params, data=upload[0], headers=h, timeout=60)
                else:
                    r = self.s.request(method, url, params=params, json=body, headers=h, timeout=30)
            except requests.RequestException as e:
                if attempt < retries:
                    time.sleep(3 * attempt)
                    continue
                raise YTError(0, f"lỗi mạng: {e}")
            if r.status_code == 401 and attempt < retries:
                with self.lock:
                    self.token = None
                continue
            if r.status_code in (500, 502, 503, 504) and attempt < retries:
                time.sleep(5 * attempt)
                continue
            if r.status_code >= 400:
                reason, msg = "", r.text[:300]
                try:
                    e = r.json().get("error", {})
                    msg = e.get("message", msg)
                    errs = e.get("errors") or []
                    reason = errs[0].get("reason", "") if errs else e.get("status", "")
                except Exception:
                    pass
                raise YTError(r.status_code, msg, reason)
            if r.status_code == 204 or not r.content:
                return {}
            return r.json()

    def get(self, path, **params):
        return self.call("GET", path, params=params)


def test_token(name):
    yt = YT(token_path(name))
    items = yt.get("/channels", part="snippet", mine="true").get("items", [])
    return items[0]["snippet"]["title"] if items else "(token hợp lệ nhưng không có kênh)"


def resolve_stream(yt, c, tag):
    want = (c.get("stream_name") or c["name"]).strip()
    page = None
    while True:
        resp = yt.get("/liveStreams", part="id,snippet,cdn", mine="true", maxResults=50, pageToken=page)
        for it in resp.get("items", []):
            if it.get("snippet", {}).get("title", "").lower() == want.lower():
                key = it.get("cdn", {}).get("ingestionInfo", {}).get("streamName", "")
                log(tag, f"OK stream key: '{it['snippet']['title']}' (...{key[-6:]})")
                return it["id"], key
        page = resp.get("nextPageToken")
        if not page:
            break
    res, fps = stream_cdn_values(c)
    log(tag, f"MISS stream '{want}' -> tạo stream key mới [{res} / {fps}]")
    new = yt.call("POST", "/liveStreams", params={"part": "snippet,cdn"}, body={
        "snippet": {"title": want},
        "cdn": {"frameRate": fps, "ingestionType": "rtmp", "resolution": res}})
    key = new["cdn"]["ingestionInfo"]["streamName"]
    log(tag, f"Đã tạo stream mới {new['id']} (...{key[-6:]})")
    return new["id"], key


def resolve_playlist(yt, c, S, tag):
    if (c.get("playlist_id") or "").strip():
        return c["playlist_id"].strip()
    name, page = c["name"], None
    while True:
        resp = yt.get("/playlists", part="id,snippet", mine="true", maxResults=50, pageToken=page)
        for it in resp.get("items", []):
            if it["snippet"]["title"].lower() == name.lower():
                log(tag, f"Playlist OK: {it['id']}")
                return it["id"]
        page = resp.get("nextPageToken")
        if not page:
            break
    desc = render_template(S["default_description"], name, c["tiktok_username"], S["date_format"])
    new = yt.call("POST", "/playlists", params={"part": "snippet,status"}, body={
        "snippet": {"title": name, "description": desc}, "status": {"privacyStatus": "public"}})
    log(tag, f"Playlist mới: {new['id']}")
    return new["id"]


def find_thumbnail(c, tag):
    p = (c.get("thumbnail") or "").strip()
    if p:
        full = thumb_path(p)
        if os.path.isfile(full):
            return full
        log(tag, f"Cảnh báo: không thấy thumbnail '{p}' -> bỏ qua")
        return None
    for ext in ("jpg", "jpeg", "png", "webp"):
        full = os.path.join(THUMBS_DIR, f"{c['name']}.{ext}")
        if os.path.isfile(full):
            return full
    return None


def upload_thumbnail(yt, video_id, path, S, tag):
    try:
        data = open(path, "rb").read()
        limit = float(S.get("max_thumbnail_mb", 2)) * 1024 * 1024
        if len(data) > limit:
            log(tag, f"Cảnh báo: thumbnail {len(data) // 1024}KB vượt giới hạn -> bỏ qua")
            return
        low = path.lower()
        mime = "image/png" if low.endswith(".png") else ("image/webp" if low.endswith(".webp") else "image/jpeg")
        yt.call("POST", yt.UPLOAD + "/thumbnails/set",
                params={"videoId": video_id, "uploadType": "media"}, upload=(data, mime))
        log(tag, f"Thumbnail OK: {os.path.basename(path)}")
    except Exception as e:
        log(tag, f"Lỗi upload thumbnail: {e}")


def set_video_category(yt, video_id, category_id, tag):
    try:
        items = yt.get("/videos", part="snippet", id=video_id).get("items", [])
        if not items:
            return
        sn = items[0]["snippet"]
        if sn.get("categoryId") == category_id:
            return
        body = {"id": video_id, "snippet": {"title": sn["title"], "description": sn.get("description", ""),
                                            "categoryId": category_id}}
        if sn.get("tags"):
            body["snippet"]["tags"] = sn["tags"]
        yt.call("PUT", "/videos", params={"part": "snippet"}, body=body)
    except Exception as e:
        log(tag, f"Lỗi đặt danh mục: {e}")


def create_and_bind_broadcast(yt, c, S, stream_id, playlist_id):
    tag = c["name"]
    title = render_template(c["title_template"], c["name"], c["tiktok_username"], S["date_format"])[:100]
    desc = render_template(c["description"] or S["default_description"], c["name"], c["tiktok_username"], S["date_format"])
    b = yt.call("POST", "/liveBroadcasts", params={"part": "snippet,status,contentDetails"}, body={
        "snippet": {"title": title, "description": desc,
                    "scheduledStartTime": datetime.now(timezone.utc).isoformat()},
        "status": {"privacyStatus": c["privacy_on_create"], "selfDeclaredMadeForKids": False},
        "contentDetails": {"enableAutoStart": True, "enableAutoStop": False}})
    bid = b["id"]
    yt.call("POST", "/liveBroadcasts/bind", params={"id": bid, "part": "id", "streamId": stream_id})
    set_video_category(yt, bid, c["category_id"], tag)
    thumb = find_thumbnail(c, tag)
    if thumb:
        upload_thumbnail(yt, bid, thumb, S, tag)
    if c.get("add_to_playlist", True) and playlist_id:
        try:
            yt.call("POST", "/playlistItems", params={"part": "snippet"}, body={"snippet": {
                "playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": bid}}})
        except Exception as e:
            log(tag, f"Lỗi thêm playlist: {e}")
    log(tag, f"Đã tạo broadcast: {bid} | '{title}' | {c['privacy_on_create']}")
    return bid


def end_broadcast(yt, bid, tag, privacy=None, retries=3, delay=5):
    if privacy:
        try:
            yt.call("PUT", "/liveBroadcasts", params={"part": "status"}, body={
                "id": bid, "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}})
            log(tag, f"Đã đổi broadcast {bid} sang {privacy}")
        except Exception as e:
            log(tag, f"Lỗi đổi {privacy} {bid}: {e} (bỏ qua)")
    for attempt in range(1, retries + 1):
        try:
            yt.call("POST", "/liveBroadcasts/transition", params={"broadcastStatus": "complete", "id": bid, "part": "id"})
            log(tag, f"Đã end broadcast {bid}")
            return
        except Exception as e:
            err = str(e)
            if "invalidTransition" in err or "Invalid transition" in err:
                log(tag, f"Broadcast {bid} chưa live -> xoá")
                try:
                    yt.call("DELETE", "/liveBroadcasts", params={"id": bid})
                    log(tag, f"Đã xoá broadcast {bid}")
                except Exception as e2:
                    log(tag, f"Lỗi xoá broadcast {bid}: {e2}")
                return
            elif attempt < retries:
                log(tag, f"Lỗi end broadcast (lần {attempt}/{retries}): {e} — thử lại sau {delay}s")
                time.sleep(delay)
            else:
                log(tag, f"Lỗi end broadcast sau {retries} lần: {e}")


def get_broadcast_status(yt, bid):
    try:
        items = yt.get("/liveBroadcasts", part="status", id=bid).get("items", [])
        return items[0].get("status", {}).get("lifeCycleStatus") if items else None
    except Exception:
        return None


# ============================================================
# TIKTOK: lấy link stream
# ============================================================

QUALITY_ORDER = ["origin", "uhd_60", "uhd", "hd_60", "hd", "md", "sd", "ld"]
LEGACY_Q = {"FULL_HD1": "origin", "HD1": "hd", "SD2": "sd", "SD1": "ld"}
_TT_CACHE, _TT_LOCK = {}, threading.Lock()


def _deep_find(obj, key, depth=0):
    if depth > 40:
        return
    if isinstance(obj, dict):
        if key in obj:
            yield obj[key]
        for v in obj.values():
            yield from _deep_find(v, key, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            yield from _deep_find(v, key, depth + 1)


def _json_scripts(html):
    out = []
    for m in re.finditer(r'<script[^>]*id="(?:SIGI_STATE|__UNIVERSAL_DATA_FOR_REHYDRATION__)"[^>]*>(.*?)</script>',
                         html, re.S):
        try:
            out.append(json.loads(m.group(1)))
        except Exception:
            pass
    return out


def _parse_stream_data(sd):
    if isinstance(sd, str):
        try:
            sd = json.loads(sd)
        except Exception:
            return {}
    if not isinstance(sd, dict):
        return {}
    data = sd.get("data", sd)
    streams = {}
    if isinstance(data, dict):
        for q, v in data.items():
            main = v.get("main") if isinstance(v, dict) else None
            if not isinstance(main, dict):
                continue
            e = {k: main[k] for k in ("flv", "hls") if main.get(k)}
            if e:
                streams[q] = e
    return streams


def _parse_legacy(obj):
    streams = {}
    for key, kind in (("flv_pull_url", "flv"), ("hls_pull_url_map", "hls")):
        for m in _deep_find(obj, key):
            if isinstance(m, dict):
                for name, url in m.items():
                    if isinstance(url, str) and url.startswith("http"):
                        streams.setdefault(LEGACY_Q.get(name, name.lower()), {})[kind] = url
    return streams


def parse_tiktok_payload(obj):
    """Từ JSON của trang/API -> (streams, room_status)."""
    streams = {}
    for sd in _deep_find(obj, "stream_data"):
        streams.update(_parse_stream_data(sd))
    if not streams:
        streams = _parse_legacy(obj)
    status = None
    for lr in _deep_find(obj, "liveRoom"):
        if isinstance(lr, dict) and "status" in lr:
            status = lr["status"]
    return streams, status


def _tiktok_fetch(username, S):
    headers = {"User-Agent": S.get("tiktok_user_agent") or UA_DEFAULT,
               "Accept-Language": "en-US,en;q=0.9", "Referer": "https://www.tiktok.com/"}
    if (S.get("tiktok_cookie") or "").strip():
        headers["Cookie"] = S["tiktok_cookie"].strip()
    tmo = int(S.get("check_timeout", 30))
    tries = [("page", f"https://www.tiktok.com/@{username}/live"),
             ("api", f"https://www.tiktok.com/api-live/user/room/?aid=1988&sourceType=54&uniqueId={username}")]
    last_err = ""
    for kind, url in tries:
        try:
            r = requests.get(url, headers=headers, timeout=(8, tmo))
            if r.status_code != 200:
                last_err = f"HTTP {r.status_code} ({kind})"
                continue
            objs = _json_scripts(r.text) if kind == "page" else [r.json()]
            for obj in objs:
                streams, st = parse_tiktok_payload(obj)
                if streams and st in (None, 2):
                    return streams
        except Exception as e:
            last_err = f"{kind}: {e}"
    if last_err:
        log_throttled(("tt", username), username, f"Cảnh báo: TikTok phản hồi bất thường — {last_err}", 900)
    return {}


def tiktok_streams(username, S, use_cache=True):
    now = time.time()
    with _TT_LOCK:
        c = _TT_CACHE.get(username)
        if use_cache and c and now - c[0] < 12 and c[1]:
            return c[1]
    streams = _tiktok_fetch(username, S)
    with _TT_LOCK:
        _TT_CACHE[username] = (time.time(), streams)
    return streams


def check_tiktok_live(username, S):
    return bool(tiktok_streams(username, S, use_cache=False))


def pick_quality(streams, want):
    keys = [k for k in QUALITY_ORDER if k in streams] + [k for k in streams if k not in QUALITY_ORDER]
    if not keys:
        return None
    if want == "worst":
        return keys[-1]
    if want in streams:
        return want
    if want in QUALITY_ORDER:
        for k in QUALITY_ORDER[QUALITY_ORDER.index(want) + 1:]:
            if k in streams:
                return k
    return keys[0]


# ============================================================
# NGUỒN BYTE (FLV / HLS) -> ffmpeg
# ============================================================


def flv_source(url, headers):
    def gen(stop):
        with requests.get(url, headers=headers, stream=True, timeout=(10, 25)) as r:
            r.raise_for_status()
            for chunk in r.iter_content(chunk_size=32768):
                if stop.is_set():
                    return
                if chunk:
                    yield chunk
    return gen


def hls_source(url, headers):
    def gen(stop):
        s = requests.Session()
        seen, order, cur, first = set(), [], url, True
        while not stop.is_set():
            text = s.get(cur, headers=headers, timeout=15).text
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            if any(l.startswith("#EXT-X-STREAM-INF") for l in lines):
                best, bw = None, -1
                for i, l in enumerate(lines):
                    if l.startswith("#EXT-X-STREAM-INF"):
                        m = re.search(r"BANDWIDTH=(\d+)", l)
                        b = int(m.group(1)) if m else 0
                        if b > bw and i + 1 < len(lines):
                            bw, best = b, lines[i + 1]
                if best:
                    cur = urljoin(cur, best)
                continue
            segs = [urljoin(cur, l) for l in lines if not l.startswith("#")]
            if first:
                segs, first = segs[-3:], False
            for sg in segs:
                if sg in seen:
                    continue
                seen.add(sg)
                order.append(sg)
                if len(order) > 500:
                    seen.discard(order.pop(0))
                yield s.get(sg, headers=headers, timeout=20).content
                if stop.is_set():
                    return
            if any(l.startswith("#EXT-X-ENDLIST") for l in lines):
                return
            stop.wait(1.5)
    return gen


# ============================================================
# FFMPEG + TIẾN TRÌNH STREAM
# ============================================================


def ensure_ffmpeg():
    dst = os.path.join(BIN_DIR, "ffmpeg")
    src = os.path.join(APP_DIR, "ffmpeg_arm64.bin")
    if os.path.isfile(src):
        if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(src):
            shutil.copyfile(src, dst)
        os.chmod(dst, 0o755)
    elif not os.path.isfile(dst):
        w = shutil.which("ffmpeg")
        if w:
            return w
        raise RuntimeError("không thấy ffmpeg (ffmpeg_arm64.bin chưa được đóng vào APK)")
    return dst


def ffmpeg_version():
    p = subprocess.run([ensure_ffmpeg(), "-version"], capture_output=True, text=True, errors="replace", timeout=20)
    out = (p.stdout or p.stderr or "").strip().splitlines()
    if p.returncode != 0 or not out:
        raise RuntimeError(f"ffmpeg không chạy được (mã {p.returncode}): {(p.stderr or '')[:200]}")
    return out[0]


def build_ffmpeg_cmd(S, stream_key):
    return ([ensure_ffmpeg(), "-hide_banner", "-loglevel", "error", "-threads", "2", "-i", "pipe:0"]
            + shlex.split(S["ffmpeg_opts"]) + ["-f", "flv", S["rtmp_url"].rstrip("/") + "/" + stream_key])


class FailedProc:
    """Thay cho tiến trình khi không khởi động được -> worker coi như proc đã chết."""
    pid, returncode = 0, 1

    def poll(self):
        return 1

    def stop(self):
        pass


class StreamProc:
    def __init__(self, cmd, source, tag, stall=60):
        self.tag, self.stall = tag, stall
        self.stop_evt = threading.Event()
        self.src = source
        self.last_ok = time.time()
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.PIPE, bufsize=0)
        self.pid = self.p.pid
        threading.Thread(target=self._pump, daemon=True).start()
        threading.Thread(target=self._err, daemon=True).start()

    @property
    def returncode(self):
        return self.p.returncode

    def _pump(self):
        try:
            for chunk in self.src(self.stop_evt):
                if self.stop_evt.is_set():
                    break
                self.p.stdin.write(chunk)
                self.last_ok = time.time()
        except (BrokenPipeError, OSError):
            pass
        except Exception as e:
            log(self.tag, f"Nguồn TikTok ngắt: {e}", "warn")
        finally:
            try:
                self.p.stdin.close()
            except Exception:
                pass

    def _err(self):
        n = 0
        try:
            for line in iter(self.p.stderr.readline, b""):
                n += 1
                if n <= 40:
                    log(self.tag, "ffmpeg: " + line.decode("utf-8", "replace").strip(), "warn")
        except Exception:
            pass

    def poll(self):
        rc = self.p.poll()
        if rc is None and time.time() - self.last_ok > self.stall:
            log(self.tag, f"Cảnh báo: stream đứng {self.stall}s không có dữ liệu -> khởi động lại", "warn")
            self.stop()
            return self.p.poll() if self.p.poll() is not None else 1
        return rc

    def stop(self):
        self.stop_evt.set()
        try:
            self.p.terminate()
            self.p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                self.p.kill()
            except Exception:
                pass
        except Exception:
            pass


def stop_stream_script(proc, tag):
    if proc is None or proc.poll() is not None:
        return
    log(tag, f"Dừng stream PID={getattr(proc, 'pid', '?')}")
    try:
        proc.stop()
    except Exception as e:
        log(tag, f"Lỗi stop: {e}")


class StateStore:
    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _write(self, data):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def save(self, username, name, bid):
        with self.lock:
            d = self._load()
            d[username] = {"name": name, "bid": bid, "since": datetime.now().strftime("%H:%M:%S")}
            self._write(d)

    def clear(self, username):
        with self.lock:
            d = self._load()
            d.pop(username, None)
            self._write(d)

    def bid(self, username):
        e = self._load().get(username)
        return e.get("bid") if isinstance(e, dict) else e


# ============================================================
# WORKER
# ============================================================


class Worker(threading.Thread):
    def __init__(self, engine, gid):
        super().__init__(daemon=True, name=f"worker-{gid}")
        self.engine, self.gid = engine, gid
        self.stop_evt, self.wake = threading.Event(), threading.Event()
        self.proc = self.bid = self.yt = None
        self.stream_id = self.stream_key = self.playlist_id = None

    def c(self):
        return self.engine.eff(self.gid)

    @property
    def S(self):
        return self.engine.cfg["settings"]

    def say(self, msg, level=None):
        log(self.c()["name"], msg, level)

    def status(self, state, msg="", **kw):
        self.engine.set_status(self.gid, state, msg, **kw)

    def sleep(self, secs):
        self.wake.wait(secs)
        self.wake.clear()

    def request_stop(self):
        self.stop_evt.set()
        self.wake.set()

    def prepare(self):
        c = self.c()
        tok = token_path(c["token_file"])
        if not os.path.isfile(tok):
            raise RuntimeError(f"chưa nhập file token '{c['token_file']}'")
        self.yt = YT(tok)
        self.stream_id, self.stream_key = resolve_stream(self.yt, c, c["name"])
        self.playlist_id = None
        if c.get("add_to_playlist", True):
            try:
                self.playlist_id = resolve_playlist(self.yt, c, self.S, c["name"])
            except Exception as e:
                self.say(f"Playlist bỏ qua — lỗi: {e}", "warn")

    def start_stream(self):
        c, S = self.c(), self.S
        try:
            streams = tiktok_streams(c["tiktok_username"], S)
            q = pick_quality(streams, c["quality"])
            if not q:
                self.say("Không lấy được link stream TikTok", "warn")
                return FailedProc()
            ent = streams[q]
            kind = "flv" if "flv" in ent else "hls"
            headers = {"User-Agent": S.get("tiktok_user_agent") or UA_DEFAULT, "Referer": "https://www.tiktok.com/"}
            src = (flv_source if kind == "flv" else hls_source)(ent[kind], headers)
            proc = StreamProc(build_ffmpeg_cmd(S, self.stream_key), src, c["name"], int(S.get("stall_timeout", 60)))
            self.say(f"Bắt đầu đẩy stream [{q}/{kind}] PID={proc.pid}")
            return proc
        except Exception as e:
            self.say(f"Lỗi khởi động stream: {e}", "error")
            return FailedProc()

    def _watch_proc(self):
        while not self.stop_evt.is_set():
            p = self.proc
            if p is not None and p.poll() is not None:
                self.wake.set()
            self.stop_evt.wait(2)

    def run(self):
        try:
            self._run()
        except Exception as e:
            self.say(f"Worker lỗi: {e}", "error")
            self.status(STATE_ERROR, f"Lỗi: {e}", bid=None, since=None)

    def _run(self):
        self.status(STATE_STARTING, "Đang lấy stream key / playlist...", bid=None, since=None)
        try:
            self.prepare()
        except Exception as e:
            self.say(f"Chuẩn bị thất bại: {e}", "error")
            self.status(STATE_ERROR, f"Chuẩn bị thất bại: {e}", bid=None, since=None)
            return
        if self.stop_evt.is_set():
            return
        c, store = self.c(), self.engine.store
        username, name = c["tiktok_username"], c["name"]
        self.say(f"Bắt đầu theo dõi | token={c['token_file']} | tạo={c['privacy_on_create']} "
                 f"| hết live={c['privacy_on_end'] or 'giữ nguyên'}")
        state = STATE_OFFLINE
        self.status(STATE_OFFLINE, "Đang chờ TikTok live...", bid=None, since=None)

        saved = store.bid(username)
        if saved:
            st = get_broadcast_status(self.yt, saved)
            if st in ("live", "liveStarting", "ready"):
                self.say(f"Recover broadcast cũ: {saved} (status={st})")
                self.bid, state = saved, STATE_LIVE
                self.proc = self.start_stream()
                self.status(STATE_LIVE, "Đang phát (recover)", bid=self.bid, since=time.time())
            else:
                self.say(f"Broadcast cũ {saved} status={st} -> bỏ qua")
                store.clear(username)

        threading.Thread(target=self._watch_proc, daemon=True).start()

        while not self.stop_evt.is_set():
            c, S = self.c(), self.S
            poll = float(S["poll_interval"])

            def jitter():
                return random.uniform(0, float(S["poll_jitter"]))

            if state == STATE_OFFLINE:
                try:
                    is_live = check_tiktok_live(c["tiktok_username"], S)
                except Exception as e:
                    self.say(f"check_live exception: {e}", "error")
                    self.sleep(poll + jitter())
                    continue
                if not is_live:
                    self.sleep(poll + jitter())
                    continue
                self.say("LIVE phát hiện -> tạo broadcast...")
                self.status(STATE_STARTING, "Phát hiện live -> tạo broadcast...")
                try:
                    self.bid = create_and_bind_broadcast(self.yt, c, S, self.stream_id, self.playlist_id)
                except Exception as e:
                    self.say(f"Lỗi tạo broadcast: {e} -> thử lại sau", "error")
                    self.status(STATE_OFFLINE, f"Lỗi tạo broadcast: {e}")
                    self.sleep(poll + jitter())
                    continue
                self.proc = self.start_stream()
                self.stop_evt.wait(5)
                self.wake.clear()
                if self.stop_evt.is_set():
                    break
                store.save(c["tiktok_username"], c["name"], self.bid)
                state = STATE_LIVE
                self.status(STATE_LIVE, "Đang phát", bid=self.bid, since=time.time())

            elif state == STATE_LIVE:
                self.wake.wait(poll)
                if self.stop_evt.is_set():
                    break
                p = self.proc
                if p is None or p.poll() is None:
                    self.wake.clear()
                    continue
                self.wake.clear()
                self.say(f"Stream thoát (exit={p.returncode}) -> kiểm tra TikTok "
                         f"(tối đa {S['retry_count']} lần x {S['retry_interval']}s)...")
                self.status(STATE_LIVE, "Stream rớt -> đang kiểm tra TikTok...")
                still_live, n = False, int(S["retry_count"])
                for attempt in range(1, n + 1):
                    try:
                        if check_tiktok_live(c["tiktok_username"], S):
                            still_live = True
                            break
                        self.say(f"  lần {attempt}/{n}: offline, chờ {S['retry_interval']}s...")
                    except Exception as e:
                        self.say(f"  lần {attempt}/{n} lỗi: {e}", "error")
                    if attempt < n and self.stop_evt.wait(float(S["retry_interval"])):
                        break
                if self.stop_evt.is_set():
                    break
                if still_live:
                    self.say("Vẫn live -> restart stream (giữ broadcast cũ)")
                    self.proc = self.start_stream()
                    store.save(c["tiktok_username"], c["name"], self.bid)
                    self.status(STATE_LIVE, "Đang phát (đã restart stream)", bid=self.bid)
                else:
                    self.say("Đã offline -> kiểm tra trạng thái broadcast")
                    if self.bid:
                        try:
                            st = get_broadcast_status(self.yt, self.bid)
                            if st == "revoked":
                                self.say("Broadcast bị revoked -> giữ nguyên, không end", "warn")
                            else:
                                self.say(f"Broadcast status={st} -> end")
                                end_broadcast(self.yt, self.bid, c["name"], privacy=c["privacy_on_end"])
                        except Exception as e:
                            self.say(f"Lỗi xử lý broadcast: {e}", "error")
                    store.clear(c["tiktok_username"])
                    self.proc, self.bid, state = None, None, STATE_OFFLINE
                    self.status(STATE_OFFLINE, "Đang chờ TikTok live...", bid=None, since=None)


# ============================================================
# ENGINE
# ============================================================


class Engine:
    def __init__(self, cfg):
        self.cfg = cfg
        self.workers, self.status = {}, {}
        self.lock = threading.RLock()
        self.store = StateStore(STATE_FILE)
        self.shutdown_evt = threading.Event()

    def group(self, gid):
        return next((g for g in self.cfg["groups"] if g["id"] == gid), None)

    def eff(self, gid):
        g = self.group(gid)
        if g is None:
            raise KeyError(gid)
        S = self.cfg["settings"]
        e = dict(g)
        pc = S["default_privacy_on_create"] if _dflt(g.get("privacy_on_create")) else g["privacy_on_create"]
        e["privacy_on_create"] = pc if pc in VALID_PRIVACY else "public"
        pe = S["default_privacy_on_end"] if _dflt(g.get("privacy_on_end")) else g["privacy_on_end"]
        e["privacy_on_end"] = None if pe == "keep" else (pe if pe in VALID_PRIVACY else "public")
        for k, dk in (("quality", "default_quality"), ("category_id", "default_category"),
                      ("stream_resolution", "default_resolution"), ("stream_framerate", "default_framerate")):
            e[k] = S[dk] if _dflt(g.get(k)) else g[k]
        return e

    def validate(self, gid):
        g = self.group(gid)
        if not (g.get("name") or "").strip():
            return "Thiếu tên nhóm"
        if not (g.get("tiktok_username") or "").strip():
            return "Thiếu TikTok username"
        if not (g.get("token_file") or "").strip():
            return "Chưa chọn file token"
        if not os.path.isfile(token_path(g["token_file"])):
            return f"Chưa nhập file token '{g['token_file']}'"
        return None

    # ---- trạng thái ----
    def set_status(self, gid, state, msg="", **kw):
        with self.lock:
            s = self.status.setdefault(gid, {"bid": None, "since": None})
            s["state"], s["msg"] = state, msg
            s.update(kw)

    def snapshot(self):
        with self.lock:
            return {k: dict(v) for k, v in self.status.items()}

    def state_of(self, gid):
        with self.lock:
            return self.status.get(gid, {}).get("state", STATE_STOPPED)

    def is_running(self, gid):
        w = self.workers.get(gid)
        return bool(w and w.is_alive())

    def write_status(self):
        snap = self.snapshot()
        for gid in snap:
            snap[gid]["running"] = self.is_running(gid)
        data = {"ts": time.time(), "pid": os.getpid(), "groups": snap}
        tmp = STATUS_FILE + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, STATUS_FILE)
        except Exception:
            pass

    # ---- danh sách nhóm cần chạy (để tự chạy lại nếu Android kill dịch vụ) ----
    def _desired(self):
        try:
            with open(RUN_FILE, encoding="utf-8") as f:
                return list(json.load(f))
        except Exception:
            return []

    def _set_desired(self, gid, on):
        with self.lock:
            cur = self._desired()
            if on and gid not in cur:
                cur.append(gid)
            if not on and gid in cur:
                cur.remove(gid)
            try:
                with open(RUN_FILE, "w", encoding="utf-8") as f:
                    json.dump(cur, f)
            except Exception:
                pass

    # ---- điều khiển ----
    def start_group(self, gid):
        with self.lock:
            if self.is_running(gid):
                return False
            g = self.group(gid)
            if g is None:
                return False
            err = self.validate(gid)
            if err:
                log(g.get("name") or "?", f"Không chạy được: {err}", "error")
                self.set_status(gid, STATE_ERROR, err, bid=None, since=None)
                return False
            w = Worker(self, gid)
            self.workers[gid] = w
            self.set_status(gid, STATE_STARTING, "Đang khởi động...", bid=None, since=None)
            self._set_desired(gid, True)
            w.start()
            return True

    def start_all(self):
        for g in list(self.cfg["groups"]):
            if g.get("enabled", True) and not self.is_running(g["id"]):
                if self.start_group(g["id"]):
                    time.sleep(float(self.cfg["settings"]["stagger_delay"]))

    def resume(self):
        """Gọi lúc dịch vụ khởi động."""
        if self.cfg["settings"].get("auto_start"):
            self.start_all()
            return
        for gid in self._desired():
            if self.group(gid) and self.start_group(gid):
                time.sleep(float(self.cfg["settings"]["stagger_delay"]))

    def _stop(self, items, kill):
        for gid, w in items:
            self._set_desired(gid, False)
            w.request_stop()
        if kill:
            for _, w in items:
                if w.proc is not None:
                    stop_stream_script(w.proc, w.c()["name"] if self.group(w.gid) else "?")
        for gid, w in items:
            w.join(timeout=2)
            self.set_status(gid, STATE_STOPPED,
                            "Đã dừng (đã tắt stream)" if kill else "Đã dừng giám sát",
                            bid=None, since=None)

    def stop_group(self, gid, kill=False):
        w = self.workers.get(gid)
        if w and w.is_alive():
            self._stop([(gid, w)], kill)
        else:
            self._set_desired(gid, False)
            self.set_status(gid, STATE_STOPPED, "Đã dừng", bid=None, since=None)

    def stop_all(self, kill=False):
        self._stop([(g, w) for g, w in self.workers.items() if w.is_alive()], kill)


# ============================================================
# IPC UI <-> SERVICE
# ============================================================


def send_cmd(op, **kw):
    fn = os.path.join(IPC_DIR, f"cmd_{int(time.time() * 1000)}_{uuid.uuid4().hex[:4]}.json")
    tmp = fn + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dict(kw, op=op), f)
    os.replace(tmp, fn)


def read_status():
    try:
        with open(STATUS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def service_alive(st=None):
    st = st if st is not None else read_status()
    return bool(st and time.time() - st.get("ts", 0) < 6)


def reload_cfg(eng):
    """Nạp lại config.json mà không làm worker đang chạy thấy dữ liệu rỗng."""
    new = load_config()
    eng.cfg["settings"].update(new["settings"])
    old = {g["id"]: g for g in eng.cfg["groups"]}
    groups = []
    for g in new["groups"]:
        if g["id"] in old:
            old[g["id"]].update(g)
            groups.append(old[g["id"]])
        else:
            groups.append(g)
    eng.cfg["groups"][:] = groups


def _bg(fn, *a):
    threading.Thread(target=fn, args=a, daemon=True).start()


def handle_cmd(eng, cmd):
    op = cmd.get("op")
    if op == "reload":
        reload_cfg(eng)
    elif op == "start":
        _bg(eng.start_group, cmd["gid"])
    elif op == "start_all":
        _bg(eng.start_all)
    elif op == "stop":
        _bg(eng.stop_group, cmd["gid"], bool(cmd.get("kill")))
    elif op == "stop_all":
        _bg(eng.stop_all, bool(cmd.get("kill")))
    elif op == "shutdown":
        eng.stop_all(bool(cmd.get("kill", True)))
        eng.shutdown_evt.set()


def service_main():
    trim_log()
    for f in glob.glob(os.path.join(IPC_DIR, "cmd_*.json")):   # bỏ lệnh cũ (lệnh mới < 20s vẫn giữ)
        try:
            if time.time() - os.path.getmtime(f) > 20:
                os.remove(f)
        except Exception:
            pass
    cfg = load_config()
    eng = Engine(cfg)
    log("dịch vụ", "Dịch vụ nền khởi động")
    try:
        log("dịch vụ", "ffmpeg OK: " + ffmpeg_version())
    except Exception as e:
        log("dịch vụ", f"Lỗi ffmpeg: {e}", "error")
    _bg(eng.resume)
    last = 0.0
    while not eng.shutdown_evt.is_set():
        for fn in sorted(glob.glob(os.path.join(IPC_DIR, "cmd_*.json"))):
            try:
                with open(fn, encoding="utf-8") as f:
                    cmd = json.load(f)
                os.remove(fn)
                handle_cmd(eng, cmd)
            except Exception as e:
                log("dịch vụ", f"Lỗi xử lý lệnh: {e}", "error")
                try:
                    os.remove(fn)
                except Exception:
                    pass
        if time.time() - last >= 1:
            eng.write_status()
            last = time.time()
        time.sleep(0.3)
    eng.write_status()
    log("dịch vụ", "Dịch vụ nền đã tắt")
    return eng
