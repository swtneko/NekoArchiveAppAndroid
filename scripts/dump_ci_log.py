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
MAX_TOTAL = 35000
CHUNK = 6900
MAX_ANN = 5

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT[0-9:.]+Z ")
ENVLINE = re.compile(r"^(#\s+[A-Za-z_][A-Za-z0-9_]* = |export [A-Za-z_][A-Za-z0-9_]*=)")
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
        line = STAMP.sub("", line).rstrip()
        if ENVLINE.match(line):
            continue
        stripped = line.strip()
        # Bo cac dong tien trinh dang "........" va dong qua dai
        if stripped and stripped.count(".") * 2 > len(stripped):
            continue
        out.append(line[:400])
    return out


def pick(lines):
    """Uu tien vung ngay truoc khi buildozer bao that bai (chua loi that)."""
    failed_at = None
    for i in range(len(lines) - 1, -1, -1):
        if "Buildozer failed to execute" in lines[i]:
            failed_at = i
            break
    if failed_at is None:
        failed_at = len(lines)

    start = max(0, failed_at - 300)
    return [(i, lines[i]) for i in range(start, failed_at + 1)]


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

    text = zf.read(names[0]).decode("utf-8", "replace")

    lines = useful_lines(text)
    emit("notice", "ci-log info", f"tong so dong: {len(lines)}")

    picked = pick(lines)
    body = "\n".join(line for _, line in picked)[-MAX_TOTAL:]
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
