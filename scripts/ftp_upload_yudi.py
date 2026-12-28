# -*- coding: utf-8 -*-
"""
FTP Upload script for 『輿地紀勝』インタラクティブ歴史地図 (Yudi Jisheng Interactive Atlas)
Target: ftp://server177.web-hosting.com/public_html/hobby/史書/輿地紀勝
        （環境変数 FTP_HOST が設定されている場合はそちらを優先。ftp.aki-asahi.com は同一サイトの別名）

接続情報は環境変数 FTP_HOST / FTP_USER / FTP_PASS / FTP_PORT から読み込む。
秘密情報はスクリプト・ログに出力しない。
"""
import ftplib
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT_DIR = Path(__file__).resolve().parent.parent
REMOTE_BASE = "/public_html/hobby/史書/輿地紀勝"

# アップロード対象のサブディレクトリ（直下のファイルのみ）
TARGET_SUBDIRS = ["css", "js", "assets", "geojson", "data", "notebooks", "scripts"]

# 不要な中間・内部ファイル
SKIP_FILES = {
    "terrain_relief.png",
    "__pycache__",
    ".DS_Store",
    "Thumbs.db",
}


def ensure_remote_dir(ftp: ftplib.FTP, remote_path: str):
    parts = [p for p in remote_path.strip("/").split("/") if p]
    curr = ""
    for p in parts:
        curr += "/" + p
        try:
            ftp.cwd(curr)
        except ftplib.error_perm:
            try:
                ftp.mkd(curr)
            except Exception as e:  # noqa: BLE001
                print(f"  [WARN] mkd {curr}: {e}")
            ftp.cwd(curr)


def upload_file(ftp: ftplib.FTP, local_file: Path, remote_dir: str):
    ftp.cwd(remote_dir)
    size_kb = local_file.stat().st_size / 1024.0
    print(f"  Uploading {local_file.name} ({size_kb:.1f} KB) -> {remote_dir}/{local_file.name}")
    with open(local_file, "rb") as f:
        ftp.storbinary(f"STOR {local_file.name}", f, blocksize=8192)


def main():
    host = os.environ.get("FTP_HOST") or "server177.web-hosting.com"
    user = os.environ.get("FTP_USER")
    passwd = os.environ.get("FTP_PASS")
    port = int(os.environ.get("FTP_PORT", "21"))

    if not all([user, passwd]):
        print("Error: FTP_USER or FTP_PASS is missing from environment variables.")
        sys.exit(1)

    print(f"Connecting to {host}:{port}...")
    ftp = ftplib.FTP()
    ftp.encoding = "utf-8"
    ftp.connect(host, port, timeout=90)
    ftp.login(user, passwd)
    print(f"Logged in. Server welcome: {ftp.getwelcome()}")
    ftp.set_pasv(True)

    ensure_remote_dir(ftp, REMOTE_BASE)

    uploaded = []
    skipped = []

    # 1. Root index.html
    upload_file(ftp, ROOT_DIR / "index.html", REMOTE_BASE)
    uploaded.append(ROOT_DIR / "index.html")

    # 2. Web app directories
    for subdir in TARGET_SUBDIRS:
        local_sub = ROOT_DIR / subdir
        if not local_sub.exists():
            continue
        remote_sub = f"{REMOTE_BASE}/{subdir}"
        ensure_remote_dir(ftp, remote_sub)
        for item in sorted(local_sub.iterdir()):
            if not item.is_file():
                # data/raw_chapters などのサブディレクトリはアップロードしない
                skipped.append(item)
                continue
            if item.name in SKIP_FILES or item.suffix in {".pyc", ".pyo"}:
                print(f"  [SKIP] {subdir}/{item.name}")
                skipped.append(item)
                continue
            upload_file(ftp, item, remote_sub)
            uploaded.append(item)

    ftp.quit()
    total_bytes = sum(p.stat().st_size for p in uploaded)
    print(f"\nFTP Upload Complete! Uploaded {len(uploaded)} files ({total_bytes / (1024 * 1024):.2f} MB) to {REMOTE_BASE}")
    if skipped:
        print("Skipped entries:", ", ".join(p.name for p in skipped))


if __name__ == "__main__":
    main()
