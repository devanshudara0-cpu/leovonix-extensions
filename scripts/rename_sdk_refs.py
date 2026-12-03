#!/usr/bin/env python3
"""
Rename the Cloudstream SDK references inside every prebuilt .cs3 so they match the
app's renamed framework:
  Lcom/lagradost/cloudstream3/  -> Lcom/leovonix/core/
  Lcom/lagradost/api/           -> Lcom/leovonix/api/
  CloudstreamPlugin            -> LeoPlugin   (annotation)
  Lcom/lagradost/nicehttp/      -> KEPT (external NiceHttp jar, cannot rename)

Plugins already rebuilt from source reference com.leovonix.core and are left unchanged
(no lagradost refs). Originals are backed up to builds/_sdk_rename_backup/ once.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BUILDS = os.path.join(REPO_ROOT, "builds")
TOOLS_DIR = os.path.join(REPO_ROOT, "scripts", "tools")
BACKUP_DIR = os.path.join(DEFAULT_BUILDS, "_sdk_rename_backup")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_plugins import parse_dex, check_sorted, utf16_key  # noqa: E402
from repair_dex import ensure_tools  # noqa: E402


def dex_ok(dex_data):
    try:
        p = parse_dex(dex_data)
    except Exception as e:  # noqa: BLE001
        return False, "parse: %s" % e
    for name, key in (("strings", utf16_key), ("type_ids", None),
                      ("field_ids", None), ("method_ids", None)):
        ok, bad = check_sorted(p[name], key=key)
        if not ok:
            return False, "%s@%d" % (name, bad)
    return True, ""


def rename_one(cs3_path, baksmali, smali):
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
                new = txt.replace("Lcom/lagradost/cloudstream3/", "Lcom/leovonix/core/") \
                         .replace("Lcom/lagradost/api/", "Lcom/leovonix/api/") \
                         .replace("CloudstreamPlugin", "LeoPlugin") \
                         .replace("CloudStream", "Leo")
                if new != txt:
                    with open(p, "w", encoding="utf-8") as f:
                        f.write(new)
                    changed += 1
        if changed == 0:
            return True, "no lagradost refs (already renamed)"
        fixed = os.path.join(td, "classes.dex")
        r = subprocess.run(["java", "-jar", smali, "a", smali_out, "-o", fixed],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return False, "smali: %s" % r.stderr.strip()[:120]
        with open(fixed, "rb") as f:
            fixed_bytes = f.read()

    ok, msg = dex_ok(fixed_bytes)
    if not ok:
        return False, "corrupt: %s" % msg

    os.makedirs(BACKUP_DIR, exist_ok=True)
    bak = os.path.join(BACKUP_DIR, os.path.basename(cs3_path))
    if not os.path.exists(bak):
        shutil.copy2(cs3_path, bak)

    data["classes.dex"] = fixed_bytes
    tmp_out = cs3_path + ".tmp"
    with zipfile.ZipFile(tmp_out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in data.items():
            z.writestr(n, d)
    shutil.move(tmp_out, cs3_path)
    return True, "%d files updated" % changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--builds", default=DEFAULT_BUILDS)
    ap.add_argument("--tools", default=TOOLS_DIR)
    ap.add_argument("--only")
    args = ap.parse_args()
    baksmali, smali = ensure_tools(args.tools)
    files = sorted(os.path.join(args.builds, f) for f in os.listdir(args.builds)
                   if f.endswith(".cs3"))
    if args.only:
        files = [p for p in files if args.only.lower() in os.path.basename(p).lower()]
    done = skip = fail = 0
    fails = []
    for p in files:
        nm = os.path.splitext(os.path.basename(p))[0]
        ok, msg = rename_one(p, baksmali, smali)
        if ok:
            if "no lagradost" in msg:
                skip += 1
            else:
                done += 1
                print("[DONE] %-26s %s" % (nm, msg))
        else:
            fail += 1
            fails.append((nm, msg))
            print("[FAIL] %-26s %s" % (nm, msg))
    print("\nUpdated %d, unchanged %d, failed %d (of %d)" % (done, skip, fail, len(files)))
    for n, m in fails:
        print("  FAIL %s: %s" % (n, m))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())