#!/usr/bin/env python3
"""
Builds Kotlin plugin sources under providers/* into builds/*.cs3 (manifest.json + classes.dex)
and regenerates plugins.json from ALL builds/*.cs3 archives with real SHA-256 hashes.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILDS_DIR = os.path.join(REPO_ROOT, "builds")
PROVIDERS_DIR = os.path.join(REPO_ROOT, "providers")
STUBS_DIR = os.path.join(REPO_ROOT, "sdk-stubs", "src")
PLUGINS_JSON = os.path.join(REPO_ROOT, "plugins.json")
BUILD_OUT = os.path.join(REPO_ROOT, ".build-out")

RAW_BASE_URL = "https://raw.githubusercontent.com/devanshudara0-cpu/leovonix-extensions/main/builds"
REPO_URL = "https://github.com/devanshudara0-cpu/leovonix-extensions"

PROVIDER_SPECS = [
    {
        "folder": "Bollyflix",
        "buildName": "Bollyflix",
        "internalName": "Bollyflix",
        "displayName": "LEOVONIX Bollyflix Server",
        "pluginClassName": "com.leovonix.bollyflix.BollyflixPlugin",
        "version": 200,
        "description": "Bollywood, Hollywood & South Hindi Dubbed Movies and Series",
        "language": "hi",
        "tvTypes": ["Movie", "TvSeries", "Anime"],
        "iconUrl": "https://raw.githubusercontent.com/phisher98/Utils/refs/heads/main/Icons/Bollyflix.png",
    },
    {
        "folder": "NetflixMirror",
        "buildName": "NetflixMirror",
        "internalName": "NetflixMirror",
        "displayName": "LEOVONIX NetflixMirror Server",
        "pluginClassName": "com.leovonix.netflixmirror.NetflixMirrorPlugin",
        "version": 200,
        "description": "OTT Mirror - Movies & Multi-Season Web Series in HD",
        "language": "en",
        "tvTypes": ["Movie", "TvSeries"],
        "iconUrl": "https://raw.githubusercontent.com/phisher98/Utils/refs/heads/main/Icons/Netflix.png",
    },
    {
        "folder": "YouTube",
        "buildName": "YouTube",
        "internalName": "YouTube",
        "displayName": "LEOVONIX YouTube Server",
        "pluginClassName": "com.leovonix.youtube.YouTubePlugin",
        "version": 200,
        "description": "Trailers, Music Videos, Movies & Live Streams from YouTube",
        "language": "en",
        "tvTypes": ["Others", "Live", "Movie"],
        "iconUrl": "https://raw.githubusercontent.com/phisher98/Utils/refs/heads/main/Icons/YouTube.png",
    },
    {
        "folder": "CineStream",
        "buildName": "CineStream",
        "internalName": "CineStream",
        "displayName": "LEOVONIX CineStream Server",
        "pluginClassName": "com.leovonix.cinestream.CineStreamPlugin",
        "version": 200,
        "description": "Multi-source Catalog & Embed Resolver (Cinemeta, VidSrc)",
        "language": "en",
        "tvTypes": ["Movie", "TvSeries", "Anime"],
        "iconUrl": "https://raw.githubusercontent.com/phisher98/Utils/refs/heads/main/Icons/Cinemeta.png",
    },
]


def find_files(root: str, suffix: str):
    out = []
    for base, _, files in os.walk(root):
        for f in sorted(files):
            if f.endswith(suffix):
                out.append(os.path.join(base, f))
    return sorted(out)


def run_kotlinc(args: list[str], kotlinc_bin: str | None, gradle_lib: str | None):
    if kotlinc_bin and os.path.exists(kotlinc_bin):
        cmd = [kotlinc_bin] + args
    elif gradle_lib and os.path.isdir(gradle_lib):
        jars = os.path.join(gradle_lib, "*")
        tmp_dir = os.path.join(BUILD_OUT, "tmp")
        os.makedirs(tmp_dir, exist_ok=True)
        cmd = [
            "java",
            f"-Djava.io.tmpdir={tmp_dir}",
            "-cp",
            jars,
            "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler",
            "-no-stdlib",
            "-no-reflect",
        ] + args
    else:
        raise RuntimeError("Neither kotlinc binary nor Gradle kotlin-compiler-embeddable found")
    print("+", " ".join(cmd[:8]), "...")
    subprocess.run(cmd, check=True)


def run_d8(d8_bin: str, android_jar: str, classpath_jars: list[str], out_dir: str, class_files: list[str]):
    os.makedirs(out_dir, exist_ok=True)
    cmd = [d8_bin, "--min-api", "26", "--lib", android_jar]
    for cp in classpath_jars:
        cmd.extend(["--classpath", cp])
    cmd.extend(["--output", out_dir])
    cmd.extend(class_files)
    print(f"+ {d8_bin} ({len(class_files)} classes) -> {out_dir}")
    subprocess.run(cmd, check=True)


def compile_providers(kotlinc_bin: str | None, gradle_lib: str | None, d8_bin: str, android_jar: str, extra_jars: list[str]):
    if os.path.exists(BUILD_OUT):
        shutil.rmtree(BUILD_OUT)
    os.makedirs(BUILD_OUT, exist_ok=True)
    os.makedirs(BUILDS_DIR, exist_ok=True)

    # 1. Compile compile-only SDK stubs
    stubs_classes = os.path.join(BUILD_OUT, "sdk-stubs-classes")
    stubs_jar = os.path.join(BUILD_OUT, "sdk-stubs.jar")
    os.makedirs(stubs_classes, exist_ok=True)
    stub_kt_files = find_files(STUBS_DIR, ".kt")
    cp_base = os.pathsep.join([android_jar] + extra_jars)
    run_kotlinc(
        ["-jvm-target", "11", "-cp", cp_base, "-d", stubs_classes] + stub_kt_files,
        kotlinc_bin,
        gradle_lib,
    )
    with zipfile.ZipFile(stubs_jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for base, _, files in os.walk(stubs_classes):
            for fname in sorted(files):
                fpath = os.path.join(base, fname)
                arcname = os.path.relpath(fpath, stubs_classes)
                zf.write(fpath, arcname)
    print(f"Built SDK stubs jar: {stubs_jar} ({os.path.getsize(stubs_jar)} bytes)")

    # 2. Compile each provider -> classes -> DEX -> .cs3
    full_cp = os.pathsep.join([stubs_jar, android_jar] + extra_jars)
    for spec in PROVIDER_SPECS:
        folder = spec["folder"]
        src_dir = os.path.join(PROVIDERS_DIR, folder)
        kt_files = find_files(src_dir, ".kt")
        if not kt_files:
            print(f"Skipping {folder}: no .kt sources")
            continue

        classes_dir = os.path.join(BUILD_OUT, folder, "classes")
        dex_dir = os.path.join(BUILD_OUT, folder, "dex")
        os.makedirs(classes_dir, exist_ok=True)
        os.makedirs(dex_dir, exist_ok=True)

        print(f"\n=== Building {folder} -> {spec['buildName']}.cs3 ===")
        run_kotlinc(
            ["-jvm-target", "11", "-cp", full_cp, "-d", classes_dir] + kt_files,
            kotlinc_bin,
            gradle_lib,
        )

        class_files = find_files(classes_dir, ".class")
        if not class_files:
            raise RuntimeError(f"No .class files produced for {folder}")
        run_d8(d8_bin, android_jar, [stubs_jar] + extra_jars, dex_dir, class_files)

        manifest = {
            "pluginClassName": spec["pluginClassName"],
            "name": spec["displayName"],
            "version": spec["version"],
            "requiresResources": False,
        }
        cs3_path = os.path.join(BUILDS_DIR, f"{spec['buildName']}.cs3")
        with zipfile.ZipFile(cs3_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
            for dex_file in sorted(os.listdir(dex_dir)):
                if dex_file.startswith("classes") and dex_file.endswith(".dex"):
                    z.write(os.path.join(dex_dir, dex_file), dex_file)
        print(f"Packaged {cs3_path} ({os.path.getsize(cs3_path)} bytes)")

    shutil.rmtree(BUILD_OUT, ignore_errors=True)


def regenerate_plugins_json():
    existing_by_file = {}
    if os.path.exists(PLUGINS_JSON):
        with open(PLUGINS_JSON, "r", encoding="utf-8") as f:
            for item in json.load(f):
                fname = os.path.basename(item.get("url", ""))
                if fname:
                    existing_by_file[fname] = item

    spec_by_file = {f"{s['buildName']}.cs3": s for s in PROVIDER_SPECS}
    cs3_files = sorted(f for f in os.listdir(BUILDS_DIR) if f.endswith(".cs3"))

    # Keep curated existing order first, then append newly added providers alphabetically
    ordered_files = [os.path.basename(item["url"]) for item in existing_by_file.values() if os.path.basename(item["url"]) in cs3_files]
    for f in cs3_files:
        if f not in ordered_files:
            ordered_files.append(f)

    plugins = []
    for fname in ordered_files:
        path = os.path.join(BUILDS_DIR, fname)
        with open(path, "rb") as fp:
            raw_bytes = fp.read()
        sha = hashlib.sha256(raw_bytes).hexdigest().lower()
        size = len(raw_bytes)

        with zipfile.ZipFile(path, "r") as z:
            names = z.namelist()
            if "manifest.json" not in names:
                raise RuntimeError(f"{fname} is missing manifest.json")
            if not any(n.startswith("classes") and n.endswith(".dex") for n in names):
                raise RuntimeError(f"{fname} is missing classes.dex")
            manifest = json.loads(z.read("manifest.json").decode("utf-8"))

        plugin_class = manifest.get("pluginClassName", "").strip()
        if not plugin_class:
            raise RuntimeError(f"{fname}/manifest.json missing pluginClassName")
        version = manifest.get("version") or 200
        manifest_name = manifest.get("name") or os.path.splitext(fname)[0]

        prev = existing_by_file.get(fname, {})
        spec = spec_by_file.get(fname, {})
        internal_name = spec.get("internalName") or prev.get("internalName") or os.path.splitext(fname)[0]
        display_name = spec.get("displayName") or prev.get("name") or manifest_name
        authors = prev.get("authors") or ["LEOVONIX", "Devanshu (@Dara_OG)"]
        description = spec.get("description") or prev.get("description") or f"Stream from {internal_name}"
        language = spec.get("language") or prev.get("language") or "en"
        tv_types = spec.get("tvTypes") or prev.get("tvTypes") or ["Movie", "TvSeries"]
        icon_url = spec.get("iconUrl") or prev.get("iconUrl") or ""

        entry = {
            "url": f"{RAW_BASE_URL}/{fname}",
            "status": 1,
            "version": version,
            "name": display_name,
            "internalName": internal_name,
            "pluginClassName": plugin_class,
            "authors": authors,
            "description": description,
            "fileSize": size,
            "repositoryUrl": REPO_URL,
            "language": language,
            "tvTypes": tv_types,
            "iconUrl": icon_url,
            "apiVersion": 1,
            "sha256": sha,
            "fileHash": f"sha256-{sha}",
        }
        plugins.append(entry)

    with open(PLUGINS_JSON, "w", encoding="utf-8") as f:
        json.dump(plugins, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"\nGenerated {PLUGINS_JSON} with {len(plugins)} plugins (all real SHA-256 checksums verified).")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest-only", action="store_true")
    parser.add_argument("--kotlinc", default=shutil.which("kotlinc"))
    parser.add_argument("--gradle-lib", default=None)
    parser.add_argument("--d8", default=shutil.which("d8"))
    parser.add_argument("--android-jar", default="/data/user/0/com.agy/files/usr/share/java/android.jar")
    parser.add_argument("--extra-jar", action="append", default=[])
    args = parser.parse_args()

    if not args.manifest_only:
        if not args.d8 or not os.path.exists(args.d8):
            raise RuntimeError(f"d8 binary not found: {args.d8}")
        if not args.android_jar or not os.path.exists(args.android_jar):
            raise RuntimeError(f"android.jar not found: {args.android_jar}")
        compile_providers(args.kotlinc, args.gradle_lib, args.d8, args.android_jar, args.extra_jar)

    regenerate_plugins_json()


if __name__ == "__main__":
    main()
