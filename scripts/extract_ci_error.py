#!/usr/bin/env python3
"""Trich xuat phan loi tu log GitHub Actions va in ra annotation.

Annotation (::error::) luu lai trong check-run va doc duoc qua API cong khai,
nen khong can dang nhap GitHub van xem duoc loi build.
"""
import glob
import os
import re
import sys

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ENVLINE = re.compile(r"^#\s+[A-Za-z_][A-Za-z0-9_]* = ")
ERR = re.compile(
    r"(Traceback \(most recent call last\)|^ERROR|Error:|error:|"
    r"FAILURE: Build failed|RuntimeError|Command failed|SystemExit|"
    r"fatal error|Cython|No such file|not found|Exception|BUILD FAILED)",
)

MAX_TOTAL = 48000
CHUNK = 6000
MAX_ANN = 9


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
    """Chon cac doan log co kha nang chua loi that."""
    blocks = []

    # 1) Vung quanh lan xuat hien cuoi cung cua loi
    last = -1
    for i, line in enumerate(lines):
        if ERR.search(line):
            last = i
    if last >= 0:
        blocks.append((max(0, last - 12), min(len(lines), last + 12)))

    # 2) Vung ngay truoc banner that bai cua buildozer
    for i in range(len(lines) - 1, -1, -1):
        if "Buildozer failed to execute" in lines[i]:
            blocks.append((max(0, i - 70), i + 1))
            break

    # 3) 120 dong cuoi
    blocks.append((max(0, len(lines) - 120), len(lines)))

    picked, seen = [], set()
    for start, end in blocks:
        for i in range(start, end):
            if i not in seen:
                seen.add(i)
                picked.append((i, lines[i]))
    picked.sort()
    return picked


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "logs"
    files = [p for p in glob.glob(os.path.join(root, "**", "*.txt"), recursive=True)]
    files.sort(key=os.path.getsize, reverse=True)
    if not files:
        print("::error title=ci-log::khong co file log trong artifact")
        return
    print("files: " + ", ".join(os.path.basename(f) for f in files))

    text = ""
    for f in files[:3]:
        with open(f, errors="replace") as fh:
            text += fh.read() + "\n"

    lines = useful_lines(text)
    print(f"tong so dong: {len(lines)}")

    picked = pick(lines)
    body = "\n".join(f"{i}: {line}" for i, line in picked)

    chunks = [body[i:i + CHUNK] for i in range(0, len(body), CHUNK)]
    chunks = chunks[-MAX_ANN:]
    for n, chunk in enumerate(chunks, 1):
        enc = (chunk.replace("%", "%25").replace("\r", "")
                   .replace("\n", "%0A"))
        print(f"::error title=ci-log phan {n}/{len(chunks)}::{enc}"[:65000])

    # Luu ca vao artifact nho de tien doi chieu
    with open("ci-error.txt", "w") as fh:
        fh.write(body)


if __name__ == "__main__":
    main()
