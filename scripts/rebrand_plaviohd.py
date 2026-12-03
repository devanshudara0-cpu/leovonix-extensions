#!/usr/bin/env python3
"""
Rebrand PlavioHD .cs3 plugins (com.kotlinsyd.plaviohd.*) to 100% LEOVONIX:
  package  com/kotlinsyd/plaviohd  -> com/leovonix/plaviohd
  classes  PlavioHDPlugin -> LeoPlugin, PlavioHDProvider -> LeoProvider
  strings  kotlinsyd/PlavioHD/Kotlinsyd -> leovonix/Leo/LEOVONIX
  manifest pluginClassName -> com.leovonix.plaviohd.LeoPlugin
  manifest name -> "LEOVONIX <Source> Server"

Reads from a source dir, writes rebranded .cs3 to an output dir. Verifies each
DEX is sorted and the entry class exists. Resource files (res/, resources.arsc)
are copied through unchanged (file names are not user-visible).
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
TOOLS_DIR = os.path.join(REPO_ROOT, "scripts", "tools")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_plugins import parse_dex, check_sorted, utf16_key  # noqa: E402
from repair_dex import ensure_tools  # noqa: E402

CLASS_MAP = [
    ("PlavioHDPlugin", "LeoPlugin"),
    ("PlavioHDProvider", "LeoProvider"),
    ("PlavioHD", "Leo"),
    ("Plavio", "Leo"),
    ("plaviohd", "plugin"),
    ("kotlinsyd", "leovonix"),
    ("Kotlinsyd", "LEOVONIX"),
    ("KOTLINSYD", "LEOVONIX"),
]


def dex_ok(data):
    try:
        p = parse_dex(data)
    except Exception as e:  # noqa: BLE001
        return False, "parse: %s" % e
    for name, key in (("strings", utf16_key), ("type_ids", None),
                      ("field_ids", None), ("method_ids", None)):
        ok, bad = check_sorted(p[name], key=key)
        if not ok:
            return False, "%s@%d" % (name, bad)
    return True, ""


def list_classes(dex_path, baksmali):
    r = subprocess.run(["java", "-jar", baksmali, "list", "classes", dex_path],
                       capture_output=True, text=True)
    return [l.strip() for l in r.stdout.splitlines() if l.strip()]


def rebrand_one(src, out_dir, baksmali, smali):
    name = os.path.splitext(os.path.basename(src))[0]
    with zipfile.ZipFile(src) as z:
        data = {n: z.read(n) for n in z.namelist()}
    manifest = json.loads(data["manifest.json"].decode("utf-8"))
    orig_class = manifest.get("pluginClassName", "")
    if "kotlinsyd" not in orig_class:
        return False, "not a kotlinsyd plugin: %r" % orig_class
    new_class = "com.leovonix.plugin.LeoPlugin"
    new_class_smali = new_class.replace(".", "/")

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
                new = txt.replace("com/kotlinsyd/plaviohd", "com/leovonix/plugin") \
                         .replace("com.kotlinsyd.plaviohd", "com.leovonix.plugin")
                for a, b in CLASS_MAP:
                    new = new.replace(a, b)
                if new != txt:
                    with open(p, "w", encoding="utf-8") as f:
                        f.write(new)
                    changed += 1
        # move package dir: com/kotlinsyd/plaviohd -> com/leovonix/plugin
        src_pkg = os.path.join(smali_out, "com", "kotlinsyd", "plaviohd")
        dst_pkg = os.path.join(smali_out, "com", "leovonix", "plugin")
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
    # entry class check via a temp file
    with tempfile.NamedTemporaryFile(suffix=".dex", delete=False) as tf:
        tf.write(fixed_bytes)
        tfp = tf.name
    present = [c[1:].rstrip(";") for c in list_classes(tfp, baksmali)]
    os.unlink(tfp)
    if new_class_smali not in present:
        return False, "entry class %s missing" % new_class

    manifest["pluginClassName"] = new_class
    src_name = manifest.get("name", name)
    manifest["name"] = "LEOVONIX %s Server" % src_name
    data["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    data["classes.dex"] = fixed_bytes

    out = os.path.join(out_dir, os.path.basename(src))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in data.items():
            z.writestr(n, d)
    return True, "%s -> %s (%d files)" % (orig_class, new_class, changed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="source dir with .cs3")
    ap.add_argument("--out", required=True, help="output dir")
    ap.add_argument("--tools", default=TOOLS_DIR)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    baksmali, smali = ensure_tools(args.tools)
    files = sorted(os.path.join(args.src, f) for f in os.listdir(args.src) if f.endswith(".cs3"))
    done = fail = 0
    fails = []
    for p in files:
        nm = os.path.splitext(os.path.basename(p))[0]
        ok, msg = rebrand_one(p, args.out, baksmali, smali)
        if ok:
            done += 1
        else:
            fail += 1
            fails.append((nm, msg))
            print("[FAIL] %-18s %s" % (nm, msg))
    print("\nRebranded %d, failed %d (of %d)" % (done, fail, len(files)))
    for n, m in fails:
        print("  FAIL %s: %s" % (n, m))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())