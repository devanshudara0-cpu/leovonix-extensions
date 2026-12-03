#!/usr/bin/env python3
"""
Rebrand every prebuilt .cs3 plugin so its internal Java package is `com.leovonix.*`
(100% code-level rebrand, top to bottom), not just the display name.

How it works per archive:
  1. Read manifest.json -> pluginClassName (e.g. com.phisher98.vegamovies.VegaMovies).
     The author prefix is the 2nd package segment (com.<author>).
  2. baksmali disassemble classes.dex -> smali/.
  3. Rewrite every `Lcom/<author>/` (and `Lcom/<author>;`) reference to `Lcom/leovonix/`,
     then move smali/com/<author>/* -> smali/com/leovonix/.
  4. smali reassemble -> classes.dex (always emits a correctly sorted DEX).
  5. Update manifest.json pluginClassName com.<author>.<rest> -> com.leovonix.<rest>.
  6. Repackage, then verify: DEX is sorted/valid AND the entry class com.leovonix.<rest> exists.

Plugins already under com.leovonix are skipped. Originals are backed up to
builds/_rebrand_backup/ on first run. Exit code is non-zero if any plugin fails.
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
BACKUP_DIR = os.path.join(DEFAULT_BUILDS, "_rebrand_backup")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_plugins import parse_dex, check_sorted, utf16_key  # noqa: E402
from repair_dex import ensure_tools  # noqa: E402


def dex_issues(dex_data):
    try:
        parsed = parse_dex(dex_data)
    except Exception as e:  # noqa: BLE001
        return ["parse error: %s" % e]
    issues = []
    for name, key in (("strings", utf16_key), ("type_ids", None),
                      ("field_ids", None), ("method_ids", None)):
        ok, bad = check_sorted(parsed[name], key=key)
        if not ok:
            issues.append("%s@%d" % (name, bad))
    return issues


def list_classes(dex_path, baksmali):
    r = subprocess.run(["java", "-jar", baksmali, "list", "classes", dex_path],
                       capture_output=True, text=True)
    return [l.strip() for l in r.stdout.splitlines() if l.strip()]


def rebrand_one(cs3_path, baksmali, smali, backup_dir):
    name = os.path.splitext(os.path.basename(cs3_path))[0]
    with zipfile.ZipFile(cs3_path) as z:
        names = z.namelist()
        data = {n: z.read(n) for n in names}
    manifest = json.loads(data["manifest.json"].decode("utf-8"))
    plugin_class = manifest.get("pluginClassName", "").strip()
    parts = plugin_class.split(".")
    if len(parts) < 3 or parts[0] != "com":
        return False, "unexpected pluginClassName: %r" % plugin_class
    author = parts[1]
    if author == "leovonix":
        return True, "already com.leovonix"
    rest = ".".join(parts[2:])          # e.g. vegamovies.VegaMovies
    new_class = "com.leovonix." + rest
    new_class_smali = new_class.replace(".", "/")

    with tempfile.TemporaryDirectory() as td:
        dex_path = os.path.join(td, "classes.dex")
        with open(dex_path, "wb") as f:
            f.write(data["classes.dex"])
        smali_out = os.path.join(td, "smali")
        r = subprocess.run(["java", "-jar", baksmali, "d", dex_path, "-o", smali_out],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return False, "baksmali failed: %s" % r.stderr.strip()[:160]

        # 3a. rewrite references Lcom/<author>/ and Lcom/<author>;
        changed = 0
        for base, _, files in os.walk(smali_out):
            for fn in files:
                if not fn.endswith(".smali"):
                    continue
                p = os.path.join(base, fn)
                with open(p, "r", encoding="utf-8") as f:
                    txt = f.read()
                new = txt.replace("Lcom/%s/" % author, "Lcom/leovonix/") \
                         .replace("Lcom/%s;" % author, "Lcom/leovonix;")
                if new != txt:
                    with open(p, "w", encoding="utf-8") as f:
                        f.write(new)
                    changed += 1

        # 3b. move smali/com/<author>/* -> smali/com/leovonix/
        src_pkg = os.path.join(smali_out, "com", author)
        dst_pkg = os.path.join(smali_out, "com", "leovonix")
        if os.path.isdir(src_pkg):
            os.makedirs(dst_pkg, exist_ok=True)
            for entry in os.listdir(src_pkg):
                s = os.path.join(src_pkg, entry)
                d = os.path.join(dst_pkg, entry)
                if os.path.isdir(s):
                    if os.path.isdir(d):
                        for sub in os.listdir(s):
                            shutil.move(os.path.join(s, sub), os.path.join(d, sub))
                        os.rmdir(s)
                    else:
                        shutil.move(s, d)
                else:
                    shutil.move(s, d)
            os.rmdir(src_pkg)

        fixed_dex = os.path.join(td, "classes_fixed.dex")
        r = subprocess.run(["java", "-jar", smali, "a", smali_out, "-o", fixed_dex],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return False, "smali failed: %s" % r.stderr.strip()[:160]
        with open(fixed_dex, "rb") as f:
            fixed_bytes = f.read()

        issues = dex_issues(fixed_bytes)
        if issues:
            return False, "still corrupt: %s" % issues
        present = [c[1:].rstrip(";") for c in list_classes(fixed_dex, baksmali)]
        if new_class_smali not in present:
            return False, "entry class %s missing after rename" % new_class

    # backup original once
    os.makedirs(backup_dir, exist_ok=True)
    bak = os.path.join(backup_dir, os.path.basename(cs3_path))
    if not os.path.exists(bak):
        shutil.copy2(cs3_path, bak)

    manifest["pluginClassName"] = new_class
    data["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    data["classes.dex"] = fixed_bytes
    tmp_out = cs3_path + ".tmp"
    with zipfile.ZipFile(tmp_out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in data.items():
            z.writestr(n, d)
    shutil.move(tmp_out, cs3_path)
    return True, "%s -> %s (%d files)" % (plugin_class, new_class, changed)


def main():
    ap = argparse.ArgumentParser(description="Rebrand .cs3 internal packages to com.leovonix.*")
    ap.add_argument("--builds", default=DEFAULT_BUILDS)
    ap.add_argument("--tools", default=TOOLS_DIR)
    ap.add_argument("--only", help="only this plugin name (substring)")
    args = ap.parse_args()

    baksmali, smali = ensure_tools(args.tools)
    cs3_files = sorted(
        os.path.join(args.builds, f)
        for f in os.listdir(args.builds) if f.endswith(".cs3")
    )
    if args.only:
        cs3_files = [p for p in cs3_files if args.only.lower() in os.path.basename(p).lower()]

    done = skipped = failed = 0
    failures = []
    for p in cs3_files:
        name = os.path.splitext(os.path.basename(p))[0]
        ok, msg = rebrand_one(p, baksmali, smali, BACKUP_DIR)
        if ok:
            if "already" in msg:
                skipped += 1
                print("[SKIP] %-26s %s" % (name, msg))
            else:
                done += 1
                print("[DONE] %-26s %s" % (name, msg))
        else:
            failed += 1
            failures.append((name, msg))
            print("[FAIL] %-26s %s" % (name, msg))

    print("\nRebranded %d, skipped %d, failed %d (of %d)" % (done, skipped, failed, len(cs3_files)))
    if failures:
        print("\nFAILURES:")
        for n, m in failures:
            print("  %s: %s" % (n, m))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())