# -*- coding: utf-8 -*-
"""
FTP Upload script for 『輿地紀勝』インタラクティブ歴史地図 (Yudi Jisheng Interactive Atlas)
Target: ftp://server177.web-hosting.com/public_html/hobby/史書/輿地紀勝
        （環境変数 FTP_HOST が設定されている場合はそちらを優先。ftp.aki-asahi.com は同一サイトの別名）

ホワイトリスト方式で公開用Web資産のみアップロードする（scripts/・notebooks/・
data/translation_cache_ja.json・data/yudi_translations_ja.json・data/yudi_prefectures.json・
data/yudi_frontmatter.json・data/catalog.json・data/raw_chapters/ は公開対象外）。

接続情報は環境変数 FTP_HOST / FTP_USER / FTP_PASS / FTP_PORT から読み込む。
秘密情報はスクリプト・ログに出力しない。
"""
import argparse
import ftplib
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT_DIR = Path(__file__).resolve().parent.parent
REMOTE_BASE = "/public_html/hobby/史書/輿地紀勝"

# アップロード対象のサブディレクトリ（scripts/ と notebooks/ は除外）
TARGET_SUBDIRS = ["css", "js", "assets", "geojson", "data"]

# サブディレクトリ別ホワイトリスト
PUBLISH_CSS_FILES = {
    "style.css",
    "guide.css",
}
PUBLISH_JS_FILES = {
    "app.js",
    "china_geo_data.js",
    "search_norm.js",
    "yudi_atlas_data.js",
    "yudi_atlas_texts.js",
    "yudi_atlas_ja.js",
    "yudi_geo_layers.js",
    "yudi_themes_data.js",
}
PUBLISH_ASSETS_FILES = {
    "favicon.svg",
    "terrain_relief.webp",
}
PUBLISH_GEOJSON_FILES = {
    "route_regions.geojson",
    "prefectures.geojson",
    "missing_prefectures.geojson",
    "buque_sites.geojson",
}
PUBLISH_DATA_FILES = {
    "yudi_prefectures.csv",
    "yudi_buque.csv",
    "yudi_buque.json",
    "yudi_daos.json",
    "yudi_missing.json",
    "yudi_geo_layers.json",
    "yudi_themes.json",
}

ALLOWLIST_BY_SUBDIR = {
    "css": PUBLISH_CSS_FILES,
    "js": PUBLISH_JS_FILES,
    "assets": PUBLISH_ASSETS_FILES,
    "geojson": PUBLISH_GEOJSON_FILES,
    "data": PUBLISH_DATA_FILES,
}

# 過去に公開されていた作業用・内部ファイル（--cleanup-legacy 指定時のみリモート削除を試行）
LEGACY_REMOTE_FILES = [
    f"{REMOTE_BASE}/data/translation_cache_ja.json",
    f"{REMOTE_BASE}/data/yudi_translations_ja.json",
    f"{REMOTE_BASE}/data/yudi_prefectures.json",
    f"{REMOTE_BASE}/data/yudi_frontmatter.json",
    f"{REMOTE_BASE}/data/catalog.json",
    f"{REMOTE_BASE}/scripts/01_fetch_texts.py",
    f"{REMOTE_BASE}/scripts/02_build_dataset.py",
    f"{REMOTE_BASE}/scripts/03_translate_to_japanese.py",
    f"{REMOTE_BASE}/scripts/04_build_map_layers.py",
    f"{REMOTE_BASE}/scripts/yudi_config.py",
    f"{REMOTE_BASE}/scripts/ftp_upload_yudi.py",
]


def collect_upload_items():
    """ホワイトリストに一致するアップロード対象 (local_file, remote_dir) の一覧を返す。"""
    items = []
    skipped = []

    index_path = ROOT_DIR / "index.html"
    if index_path.is_file():
        items.append((index_path, REMOTE_BASE))

    guide_path = ROOT_DIR / "guide.html"
    if guide_path.is_file():
        items.append((guide_path, REMOTE_BASE))

    for subdir in TARGET_SUBDIRS:
        local_sub = ROOT_DIR / subdir
        if not local_sub.exists():
            continue
        allow = ALLOWLIST_BY_SUBDIR[subdir]
        remote_sub = f"{REMOTE_BASE}/{subdir}"
        for entry in sorted(local_sub.iterdir()):
            if not entry.is_file():
                skipped.append(f"{subdir}/{entry.name}/")
                continue
            if entry.name not in allow:
                skipped.append(f"{subdir}/{entry.name}")
                continue
            items.append((entry, remote_sub))
    return items, skipped


def get_ftp_credentials():
    host = os.environ.get("FTP_HOST") or "server177.web-hosting.com"
    user = os.environ.get("FTP_USER")
    passwd = os.environ.get("FTP_PASS")
    port = int(os.environ.get("FTP_PORT", "21"))
    if not all([user, passwd]):
        print("Error: FTP_USER or FTP_PASS is missing from environment variables.")
        sys.exit(1)
    return host, port, user, passwd


def connect_ftp(host: str, port: int, user: str, passwd: str) -> ftplib.FTP:
    ftp = ftplib.FTP()
    ftp.encoding = "utf-8"
    ftp.connect(host, port, timeout=90)
    ftp.login(user, passwd)
    ftp.set_pasv(True)
    return ftp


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
    ensure_remote_dir(ftp, remote_dir)
    ftp.cwd(remote_dir)
    size_kb = local_file.stat().st_size / 1024.0
    print(f"  Uploading {local_file.name} ({size_kb:.1f} KB) -> {remote_dir}/{local_file.name}")
    with open(local_file, "rb") as f:
        ftp.storbinary(f"STOR {local_file.name}", f, blocksize=8192)


def verify_remote_sizes(ftp: ftplib.FTP, items) -> bool:
    print("\nVerifying remote file sizes...")
    try:
        ftp.voidcmd("TYPE I")
    except Exception:
        pass
    all_ok = True
    for local_file, remote_dir in items:
        remote_path = f"{remote_dir}/{local_file.name}"
        local_size = local_file.stat().st_size
        try:
            remote_size = ftp.size(remote_path)
        except Exception as e:  # noqa: BLE001
            print(f"  [NG] {remote_path}: size check failed ({e})")
            all_ok = False
            continue
        if remote_size == local_size:
            print(f"  [OK] {remote_path} ({local_size} bytes)")
        else:
            print(f"  [NG] {remote_path}: local={local_size} vs remote={remote_size}")
            all_ok = False
    return all_ok


def main():
    parser = argparse.ArgumentParser(description="Upload 『輿地紀勝』 WebGIS to FTP server (whitelist mode).")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show upload allowlist and skipped files without connecting to FTP.",
    )
    parser.add_argument(
        "--cleanup-legacy",
        action="store_true",
        help="Attempt to delete legacy non-public remote files after upload.",
    )
    args = parser.parse_args()

    items, skipped = collect_upload_items()
    total_bytes = sum(p.stat().st_size for p, _ in items)

    if args.dry_run:
        print(f"[DRY RUN] Target: {REMOTE_BASE}")
        print(f"[DRY RUN] TARGET_SUBDIRS: {TARGET_SUBDIRS}")
        print(f"[DRY RUN] Files to upload ({len(items)}, {total_bytes / (1024 * 1024):.2f} MB):")
        for local_file, remote_dir in items:
            print(f"  + {remote_dir}/{local_file.name} ({local_file.stat().st_size / 1024.0:.1f} KB)")
        if skipped:
            print(f"[DRY RUN] Skipped entries ({len(skipped)}):")
            for s in skipped:
                print(f"  - {s}")
        print("[DRY RUN] Legacy remote cleanup candidates (--cleanup-legacy):")
        for lp in LEGACY_REMOTE_FILES:
            print(f"  ! {lp}")
        return

    host, port, user, passwd = get_ftp_credentials()
    print(f"Connecting to {host}:{port}...")
    ftp = connect_ftp(host, port, user, passwd)
    print(f"Logged in. Server welcome: {ftp.getwelcome()}")

    try:
        ensure_remote_dir(ftp, REMOTE_BASE)
        for s in skipped:
            print(f"  [SKIP] {s} (not in publish allowlist)")
        for local_file, remote_dir in items:
            upload_file(ftp, local_file, remote_dir)

        if args.cleanup_legacy:
            for legacy_path in LEGACY_REMOTE_FILES:
                try:
                    ftp.delete(legacy_path)
                    print(f"  [DEL] Removed legacy remote file: {legacy_path}")
                except Exception:
                    pass

        ok = verify_remote_sizes(ftp, items)
        print(
            f"\nFTP Upload Complete! Uploaded {len(items)} files ({total_bytes / (1024 * 1024):.2f} MB) to {REMOTE_BASE}"
        )
        if not ok:
            print("ERROR: One or more remote size checks failed.")
            sys.exit(1)
        print("All remote size checks passed!")
    finally:
        try:
            ftp.quit()
        except Exception:
            try:
                ftp.close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
