#!/usr/bin/env python3
"""Tai log cua run "Build APK" loi gan nhat va in phan loi ra annotation.

Annotation (::error::) nam trong check-run va doc duoc qua GitHub API cong khai,
nen xem duoc loi build ma khong can dang nhap.
"""
import io
import json
import os
import re
import sys
import traceback
import urllib.error
import urllib.request
import zipfile

API = "https://api.github.com"
MAX_TOTAL = 48000
CHUNK = 6000
MAX_ANN = 9

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ENVLINE = re.compile(r"^#\s+[A-Za-z_][A-Za-z0-9_]* = ")
ERR = re.compile(
    r"(Traceback \(most recent call last\)|^ERROR|Error:|error:|"
    r"FAILURE: Build failed|RuntimeError|Command failed|SystemExit|"
    r"fatal error|Cython|No such file|not found|Exception|BUILD FAILED)",
)


def esc(text):
    return text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")


def emit(level, title, text):
    print(f"::{level} title={title}::{esc(text)}"[:65000])


class NoAuthRedirect(urllib.request.HTTPRedirectHandler):
    """Khong gui Authorization sang host khac (blob storage cua GitHub)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            new.remove_header("Authorization")
        return new


import urllib.parse  # noqa: E402  (dung trong NoAuthRedirect)

OPENER = urllib.request.build_opener(NoAuthRedirect)


def api_get(url, token, raw=False):
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "ci-log-dumper",
    })
    with OPENER.open(req, timeout=120) as resp:
        data = resp.read()
    return data if raw else json.loads(data)


def clean(text):
    return ANSI.sub("", text)


def useful_lines(text):
    out = []
    for line in clean(text).splitlines():
        if ENVLINE.match(line):
            continue
        out.append(line.rstrip())
    return out


def pick(lines):
    blocks = []
    last = -1
    for i, line in enumerate(lines):
        if ERR.search(line):
            last = i
    if last >= 0:
        blocks.append((max(0, last - 15), min(len(lines), last + 15)))
    for i in range(len(lines) - 1, -1, -1):
        if "Buildozer failed to execute" in lines[i]:
            blocks.append((max(0, i - 80), i + 1))
            break
    blocks.append((max(0, len(lines) - 140), len(lines)))

    picked, seen = [], set()
    for start, end in blocks:
        for i in range(start, end):
            if i not in seen:
                seen.add(i)
                picked.append((i, lines[i]))
    picked.sort()
    return picked


def main():
    token = os.environ.get("GH_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not token:
        emit("error", "ci-log", "Khong co secret GH_TOKEN")
        return
    if not repo:
        emit("error", "ci-log", "Khong co GITHUB_REPOSITORY")
        return

    runs = api_get(f"{API}/repos/{repo}/actions/runs?per_page=40&status=failure", token)
    target = None
    for run in runs.get("workflow_runs", []):
        if run.get("name") == "Build APK":
            target = run
            break
    if not target:
        emit("error", "ci-log", "Khong tim thay run Build APK bi loi")
        return
    emit("notice", "ci-log info", f"run {target['id']} sha {target['head_sha'][:7]} ket thuc {target['updated_at']}")

    blob = api_get(f"{API}/repos/{repo}/actions/runs/{target['id']}/logs", token, raw=True)
    if not blob.startswith(b"PK"):
        emit("error", "ci-log", "Du lieu tai ve khong phai file zip: " + blob[:200].decode("utf-8", "replace"))
        return

    zf = zipfile.ZipFile(io.BytesIO(blob))
    names = [n for n in zf.namelist() if n.lower().endswith(".txt")]
    names.sort(key=lambda n: zf.getinfo(n).file_size, reverse=True)
    emit("notice", "ci-log info", "files: " + ", ".join(names[:5]))
    if not names:
        emit("error", "ci-log", "zip log rong")
        return

    text = ""
    for name in names[:3]:
        text += zf.read(name).decode("utf-8", "replace") + "\n"

    lines = useful_lines(text)
    emit("notice", "ci-log info", f"tong so dong: {len(lines)}")

    body = "\n".join(f"{i}: {line}" for i, line in pick(lines))[:MAX_TOTAL]
    chunks = [body[i:i + CHUNK] for i in range(0, len(body), CHUNK)][-MAX_ANN:]
    for n, chunk in enumerate(chunks, 1):
        emit("error", f"ci-log {n}/{len(chunks)}", chunk)

    with open("ci-error.txt", "w") as fh:
        fh.write(body)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        emit("error", "ci-log traceback", traceback.format_exc()[-8000:])
        sys.exit(0)
