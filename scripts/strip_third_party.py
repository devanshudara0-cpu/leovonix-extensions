#!/usr/bin/env python3
"""
Strip remaining third-party branding strings from builds/*.cs3 so the app/extensions
are 100% LEOVONIX-branded (no "Phisher", "CloudStream", "Goal Achieved", etc.).

Rewrites classes.dex via baksmali -> smali string replace -> smali, then repackages.
Keeps functional URLs that must resolve (com.lagradost.nicehttp jar refs, icon CDNs),
but repoints domains.json to the LEOVONIX repo and removes donation popups.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BUILDS = os.path.join(REPO_ROOT, "builds")
TOOLS_DIR = os.path.join(REPO_ROOT, "scripts", "tools")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_plugins import parse_dex, check_sorted, utf16_key  # noqa: E402
from repair_dex import ensure_tools  # noqa: E402

REPLACEMENTS = [
    # Donation / popup strings -> LEOVONIX
    ("Goal Achieved for Phisher Repo!", "LEOVONIX"),
    ("Goal Achieved", "LEOVONIX"),
    ("Help Keep Phisher Repo Alive", "LEOVONIX"),
    ("Phisher Repo", "LEOVONIX"),
    ("Phisher", "LEOVONIX"),
    # CloudStream branding -> Leo
    ("CloudStreamPluginApi", "LeoPluginApi"),
    ("CloudStreamApp", "LeoApp"),
    ("CloudStream", "Leo"),
    ("Cloudstream", "Leo"),
    ("cloudstream", "leo"),
    # domains.json -> LEOVONIX repo (functional, must resolve)
    ("raw.githubusercontent.com/phisher98/Utils/refs/heads/main/domains.json",
     "raw.githubusercontent.com/devanshudara0-cpu/leovonix-extensions/main/domains.json"),
]


def dex_ok(data):
    try:
        p = parse_dex(data)
    except Exception as e:  # noqa: BLE001
        return False
    for name, key in (("strings", utf16_key), ("type_ids", None),
                      ("field_ids", None), ("method_ids", None)):
        ok, _ = check_sorted(p[name], key=key)
        if not ok:
            return False
    return True


def strip_one(cs3_path, baksmali, smali):
    name = os.path.splitext(os.path.basename(cs3_path))[0]
    with zipfile.ZipFile(cs3_path) as z:
        data = {n: z.read(n) for n in z.namelist()}
    with tempfile.TemporaryDirectory() as td:
        dex_path = os.path.join(td, "classes.dex")
        with open(dex_path, "wb") as f:
            f.write(data["classes.dex"])
        smali_out = os.path.join(td, "smali")
        r = subprocess.run(["java", "-jar", baksmali, "d", dex_path, "-o", smali_out],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return False, "baksmali: %s" % r.stderr.strip()[:120]
        changed = 0
        for base, _, files in os.walk(smali_out):
            for fn in files:
                if not fn.endswith(".smali"):
                    continue
                p = os.path.join(base, fn)
                with open(p, "r", encoding="utf-8") as f:
                    txt = f.read()
                new = txt
                for a, b in REPLACEMENTS:
                    new = new.replace(a, b)
                if new != txt:
                    with open(p, "w", encoding="utf-8") as f:
                        f.write(new)
                    changed += 1
        if changed == 0:
            return True, "clean"
        fixed = os.path.join(td, "classes.dex")
        r = subprocess.run(["java", "-jar", smali, "a", smali_out, "-o", fixed],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return False, "smali: %s" % r.stderr.strip()[:120]
        with open(fixed, "rb") as f:
            fixed_bytes = f.read()
    if not dex_ok(fixed_bytes):
        return False, "corrupt after strip"
    data["classes.dex"] = fixed_bytes
    tmp_out = cs3_path + ".tmp"
    with zipfile.ZipFile(tmp_out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in data.items():
            z.writestr(n, d)
    shutil.move(tmp_out, cs3_path)
    return True, "%d files" % changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--builds", default=DEFAULT_BUILDS)
    ap.add_argument("--tools", default=TOOLS_DIR)
    args = ap.parse_args()
    baksmali, smali = ensure_tools(args.tools)
    files = sorted(os.path.join(args.builds, f) for f in os.listdir(args.builds) if f.endswith(".cs3"))
    done = fail = 0
    for p in files:
        nm = os.path.splitext(os.path.basename(p))[0]
        ok, msg = strip_one(p, baksmali, smali)
        if ok:
            done += 1
        else:
            fail += 1
            print("[FAIL] %-24s %s" % (nm, msg))
    print("\nStripped %d, failed %d (of %d)" % (done, fail, len(files)))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())