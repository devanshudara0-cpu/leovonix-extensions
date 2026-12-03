#!/usr/bin/env python3
"""
Repair DEX files inside builds/*.cs3 that fail Android ART verification with
"Out-of-order string_ids" (and the sibling type_ids/field_ids/method_ids
ordering failures).

Root cause: a previous binary string replacement edited classes.dex without
re-sorting the string_ids table into UTF-16 lexicographical order.

Fix: for every affected archive we do a baksmali -> smali round-trip:
  classes.dex --(baksmali)--> smali/*.smali --(smali)--> classes.dex
The smali assembler always emits a correctly sorted DEX, so the repaired
archive loads on Android 14-16 DexClassLoader.

baksmali/smali standalone jars are auto-downloaded to a local tools/ dir when
missing (Java is the only prerequisite). Repaired archives are written back to
builds/ and the whole set is re-audited with audit_plugins.py.

Exit code is non-zero if any archive could not be repaired.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BUILDS = os.path.join(REPO_ROOT, "builds")
TOOLS_DIR = os.path.join(REPO_ROOT, "scripts", "tools")

BAKSMALI_URL = "https://bitbucket.org/JesusFreke/smali/downloads/baksmali-2.5.2.jar"
SMALI_URL = "https://bitbucket.org/JesusFreke/smali/downloads/smali-2.5.2.jar"

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_plugins import audit_one, parse_dex, check_sorted, utf16_key  # noqa: E402


def ensure_tools(tools_dir):
    os.makedirs(tools_dir, exist_ok=True)
    baksmali = os.path.join(tools_dir, "baksmali-2.5.2.jar")
    smali = os.path.join(tools_dir, "smali-2.5.2.jar")
    for url, dest in ((BAKSMALI_URL, baksmali), (SMALI_URL, smali)):
        if os.path.exists(dest) and os.path.getsize(dest) > 100000:
            continue
        print("Downloading %s ..." % os.path.basename(dest))
        urllib.request.urlretrieve(url, dest)
    return baksmali, smali


def dex_is_corrupt(dex_data):
    """Return list of ordering problems (empty == sorted/valid)."""
    try:
        parsed = parse_dex(dex_data)
    except Exception as e:  # noqa: BLE001
        return ["parse error: %s" % e]
    issues = []
    ok, bad = check_sorted(parsed["strings"], key=utf16_key)
    if not ok:
        issues.append("string_ids@%d" % bad)
    ok, bad = check_sorted(parsed["type_ids"])
    if not ok:
        issues.append("type_ids@%d" % bad)
    ok, bad = check_sorted(parsed["field_ids"])
    if not ok:
        issues.append("field_ids@%d" % bad)
    ok, bad = check_sorted(parsed["method_ids"])
    if not ok:
        issues.append("method_ids@%d" % bad)
    return issues


def repair_cs3(cs3_path, baksmali, smali):
    """Return (ok, message). Repairs in place."""
    with zipfile.ZipFile(cs3_path) as z:
        names = z.namelist()
        if "classes.dex" not in names:
            return False, "no classes.dex"
        dex_data = z.read("classes.dex")
        other = [(n, z.read(n)) for n in names if n != "classes.dex"]

    issues = dex_is_corrupt(dex_data)
    if not issues:
        return True, "already valid"

    with tempfile.TemporaryDirectory() as td:
        dex_path = os.path.join(td, "classes.dex")
        with open(dex_path, "wb") as f:
            f.write(dex_data)
        smali_out = os.path.join(td, "smali")
        r = subprocess.run(["java", "-jar", baksmali, "d", dex_path, "-o", smali_out],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return False, "baksmali failed: %s" % (r.stderr.strip()[:200])
        fixed_dex = os.path.join(td, "classes_fixed.dex")
        r = subprocess.run(["java", "-jar", smali, "a", smali_out, "-o", fixed_dex],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return False, "smali failed: %s" % (r.stderr.strip()[:200])
        with open(fixed_dex, "rb") as f:
            fixed_bytes = f.read()

    # verify the fixed dex is now sorted
    remaining = dex_is_corrupt(fixed_bytes)
    if remaining:
        return False, "still corrupt after repair: %s" % remaining

    # rewrite the archive atomically
    tmp_out = cs3_path + ".tmp"
    with zipfile.ZipFile(tmp_out, "w", zipfile.ZIP_DEFLATED) as zout:
        for name, data in other:
            zout.writestr(name, data)
        zout.writestr("classes.dex", fixed_bytes)
    shutil.move(tmp_out, cs3_path)
    return True, "repaired (was: %s)" % ", ".join(issues)


def main():
    ap = argparse.ArgumentParser(description="Repair corrupted DEX in .cs3 files")
    ap.add_argument("--builds", default=DEFAULT_BUILDS)
    ap.add_argument("--tools", default=TOOLS_DIR)
    ap.add_argument("--only", help="repair only this plugin name (substring)")
    args = ap.parse_args()

    baksmali, smali = ensure_tools(args.tools)

    cs3_files = sorted(
        os.path.join(args.builds, f)
        for f in os.listdir(args.builds) if f.endswith(".cs3")
    )
    if args.only:
        cs3_files = [p for p in cs3_files if args.only.lower() in os.path.basename(p).lower()]

    repaired = skipped = failed = 0
    failures = []
    for p in cs3_files:
        name = os.path.splitext(os.path.basename(p))[0]
        ok, msg = repair_cs3(p, baksmali, smali)
        if ok:
            if msg == "already valid":
                skipped += 1
                print("[SKIP] %-26s %s" % (name, msg))
            else:
                repaired += 1
                print("[FIX ] %-26s %s" % (name, msg))
        else:
            failed += 1
            failures.append((name, msg))
            print("[FAIL] %-26s %s" % (name, msg))

    print("\nRepaired %d, already-valid %d, failed %d (of %d)" % (
        repaired, skipped, failed, len(cs3_files)))
    if failures:
        print("\nFAILURES:")
        for n, m in failures:
            print("  %s: %s" % (n, m))

    # re-audit everything
    print("\nRe-auditing builds/ ...")
    from audit_plugins import main as audit_main
    sys.argv = ["audit_plugins.py", "--builds", args.builds]
    audit_rc = audit_main()

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())