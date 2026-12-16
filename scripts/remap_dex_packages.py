#!/usr/bin/env python3
"""
Remaps any legacy plugin DEX descriptors, type strings, debug SMAP entries,
and reflection strings in builds/*.cs3 from:
  - com/lagradost/cloudstream3/CloudStreamApp -> com/leovonix/core/LeoApp
  - com/lagradost/cloudstream3/plugins/CloudstreamPlugin -> com/leovonix/core/plugins/LeoPlugin
  - com/lagradost/cloudstream3/ -> com/leovonix/core/
  - com/lagradost/api/ -> com/leovonix/api/
  - Partially migrated com/leovonix/core/CloudStreamApp & CloudstreamPlugin
  - Neutralizes DonationManager.checkAndShow(...) popups
using baksmali & smali while preserving com/lagradost/nicehttp.
"""

import argparse
import os
import re
import shutil
import subprocess
import tempfile
import zipfile

LEGACY_MARKERS = (
    b"com/lagradost/cloudstream3",
    b"com/lagradost/api",
    b"com.lagradost.cloudstream3",
    b"com.lagradost.api",
    b"CloudStreamApp",
    b"CloudstreamPlugin",
    b"com.phisher98.donation",
    b"com.cncverse.donation",
    b"phisher98/Utils",
    b"$stable",
    b"/sdcard/Cloudstream3",
    b"toonhub4u.co",
    b"yogesh-hacker",
    b"github.com/phisher98",
)

SETTINGS_CREDITS_REPLACEMENTS = [
    ('"phisher98"', '"LEOVONIX Core"'),
    ('"For multi-source plugin inspiration"', '"Multi-source catalog engine"'),
    ('"github.com/phisher98"', '"t.me/LEOVONIX"'),
    ('"yogesh-hacker"', '"LEOVONIX Official"'),
    ('"For providing reference"', '"Official updates & support"'),
    ('"github.com/yogesh-hacker"', '"leovonix.vercel.app"'),
    ('"GitHub"', '"Open"'),
]

REPLACEMENTS = [
    ("Lcom/lagradost/cloudstream3/CloudStreamApp", "Lcom/leovonix/core/LeoApp"),
    ("Lcom/lagradost/cloudstream3/plugins/CloudstreamPlugin;", "Lcom/leovonix/core/plugins/LeoPlugin;"),
    ("Lcom/lagradost/cloudstream3/", "Lcom/leovonix/core/"),
    ("Lcom/lagradost/api/", "Lcom/leovonix/api/"),
    ("com/lagradost/cloudstream3/CloudStreamApp", "com/leovonix/core/LeoApp"),
    ("com/lagradost/cloudstream3/plugins/CloudstreamPlugin", "com/leovonix/core/plugins/LeoPlugin"),
    ("com/lagradost/cloudstream3/", "com/leovonix/core/"),
    ("com/lagradost/api/", "com/leovonix/api/"),
    ("com.lagradost.cloudstream3", "com.leovonix.core"),
    ("com.lagradost.api", "com.leovonix.api"),
    ("Lcom/leovonix/core/CloudStreamApp", "Lcom/leovonix/core/LeoApp"),
    ("Lcom/leovonix/core/plugins/CloudstreamPlugin", "Lcom/leovonix/core/plugins/LeoPlugin"),
    ("com/leovonix/core/CloudStreamApp", "com/leovonix/core/LeoApp"),
    ("com/leovonix/core/plugins/CloudstreamPlugin", "com/leovonix/core/plugins/LeoPlugin"),
    ("com.leovonix.core.CloudStreamApp", "com.leovonix.core.LeoApp"),
    ("com.leovonix.core.plugins.CloudstreamPlugin", "com.leovonix.core.plugins.LeoPlugin"),
    ("com.phisher98.donation", "com.leovonix.donation"),
    ("com.cncverse.donation", "com.leovonix.donation"),
    ("https://cdn.jsdelivr.net/gh/phisher98/Utils@main/domains.json", "https://raw.githubusercontent.com/devanshudara0-cpu/leovonix-extensions/main/domains.json"),
    ("https://raw.githubusercontent.com/phisher98/Utils/main/domains.json", "https://raw.githubusercontent.com/devanshudara0-cpu/leovonix-extensions/main/domains.json"),
    ("/sdcard/Cloudstream3", "/sdcard/LEOVONIX"),
    ("https://toonhub4u.co", "https://toonhub4u.com"),
]

DONATION_CHECK_RE = re.compile(
    r"\.method public final checkAndShow\(Ljava/lang/String;\)V.*?\.end method",
    re.DOTALL,
)
DONATION_STUB = (
    ".method public final checkAndShow(Ljava/lang/String;)V\n"
    "    .registers 2\n"
    "    return-void\n"
    ".end method"
)
STABLE_SGET_RE = re.compile(
    r"^[ \t]*sget\s+([vp]\d+),\s+Lcom/leovonix/(?:core|api)/[^;\s]+;->\$stable:I\s*$",
    re.MULTILINE,
)


def needs_remap(cs3_path: str) -> bool:
    with zipfile.ZipFile(cs3_path, "r") as z:
        for name in z.namelist():
            if name.startswith("classes") and name.endswith(".dex"):
                data = z.read(name)
                if any(marker in data for marker in LEGACY_MARKERS):
                    return True
                if b"DonationManager" in data and b"isLaunching" in data:
                    return True
    return False


def remap_cs3(cs3_path: str, baksmali_jar: str, smali_jar: str) -> bool:
    if not needs_remap(cs3_path):
        return False

    tmp_dir = tempfile.mkdtemp(prefix="lvx_remap_")
    try:
        extract_dir = os.path.join(tmp_dir, "unz")
        os.makedirs(extract_dir, exist_ok=True)
        with zipfile.ZipFile(cs3_path, "r") as z:
            z.extractall(extract_dir)

        dex_files = sorted(
            f for f in os.listdir(extract_dir)
            if f.startswith("classes") and f.endswith(".dex")
        )
        file_modified = False
        credits_updated = False
        for dex_name in dex_files:
            dex_path = os.path.join(extract_dir, dex_name)
            with open(dex_path, "rb") as fp:
                raw = fp.read()
            if not any(marker in raw for marker in LEGACY_MARKERS) and not (b"DonationManager" in raw and b"isLaunching" in raw):
                continue

            smali_dir = os.path.join(tmp_dir, f"smali_{dex_name}")
            subprocess.run(
                ["java", "-jar", baksmali_jar, "disassemble", "--api", "26", dex_path, "-o", smali_dir],
                check=True,
                stdout=subprocess.DEVNULL,
            )

            smali_changed = False
            for base, _, files in os.walk(smali_dir):
                for fname in files:
                    if not fname.endswith(".smali"):
                        continue
                    spath = os.path.join(base, fname)
                    with open(spath, "r", encoding="utf-8", errors="ignore") as f:
                        src = f.read()
                    out = src
                    for old, new in REPLACEMENTS:
                        out = out.replace(old, new)
                    if fname == "SettingsDialog.smali" or fname.startswith("SettingsDialog$"):
                        before_credits = out
                        for old, new in SETTINGS_CREDITS_REPLACEMENTS:
                            out = out.replace(old, new)
                        if out != before_credits:
                            credits_updated = True
                    if fname == "DonationManager.smali":
                        out = DONATION_CHECK_RE.sub(DONATION_STUB, out)
                    out = STABLE_SGET_RE.sub(r"    const \1, 0x8", out)
                    if out != src:
                        with open(spath, "w", encoding="utf-8") as f:
                            f.write(out)
                        smali_changed = True

            if not smali_changed:
                continue
            file_modified = True
            rebuilt_dex = os.path.join(tmp_dir, f"new_{dex_name}")
            subprocess.run(
                ["java", "-jar", smali_jar, "assemble", "--api", "26", smali_dir, "-o", rebuilt_dex],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            shutil.move(rebuilt_dex, dex_path)

        if not file_modified:
            return False

        if credits_updated:
            import json as _json
            mpath = os.path.join(extract_dir, "manifest.json")
            if os.path.exists(mpath):
                with open(mpath, "r", encoding="utf-8") as mf:
                    mdata = _json.load(mf)
                mdata["version"] = int(mdata.get("version", 487)) + 1
                with open(mpath, "w", encoding="utf-8") as mf:
                    _json.dump(mdata, mf, indent=2)

        repacked = os.path.join(tmp_dir, "out.cs3")
        with zipfile.ZipFile(repacked, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for base, _, files in os.walk(extract_dir):
                for fname in sorted(files):
                    fpath = os.path.join(base, fname)
                    arcname = os.path.relpath(fpath, extract_dir)
                    zout.write(fpath, arcname)
        shutil.move(repacked, cs3_path)
        return True
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--builds-dir", default="builds")
    parser.add_argument("--baksmali-jar", required=True)
    parser.add_argument("--smali-jar", required=True)
    args = parser.parse_args()

    cs3_files = sorted(f for f in os.listdir(args.builds_dir) if f.endswith(".cs3"))
    migrated = 0
    for fname in cs3_files:
        fpath = os.path.join(args.builds_dir, fname)
        if remap_cs3(fpath, args.baksmali_jar, args.smali_jar):
            migrated += 1
            print(f"Migrated DEX -> com.leovonix.core: {fname}")
    print(f"DEX migration complete: {migrated} updated / {len(cs3_files)} total .cs3 archives")


if __name__ == "__main__":
    main()
