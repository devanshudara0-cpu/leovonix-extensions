#!/usr/bin/env python3
"""
Deep audit for every .cs3 plugin in builds/.

For each archive it verifies:
  1. ZIP structure (manifest.json + classes.dex present).
  2. Android DEX header sanity (magic, file_size, header_size, endian_tag).
  3. Whether string_ids / type_ids / field_ids / method_ids are in the
     strictly-sorted order Android's ART DexClassLoader requires
     (string_ids sorted by UTF-16 code-unit order; the others by their
     numeric key tuple). Flags "Out-of-order string_ids" style corruption.
  4. Extracts pluginClassName from manifest.json and scans the DEX string
     table for http(s):// base URLs (mainUrl candidates).
  5. Tests HTTP reachability of each mainUrl (6s timeout, follow redirects,
     browser User-Agent).

Finally it prints a grouped report:
  [WORKING & LIVE]
  [DEX CORRUPTED - NEEDS SMALI RE-SORT OR SOURCE REBUILD]
  [DOMAIN DEAD / CLOUDFLARE BLOCKED / TIMEOUT]

Exit code is non-zero when any plugin is corrupted or dead, so it can gate CI.
"""

import argparse
import json
import os
import struct
import sys
import urllib.request
import urllib.error
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BUILDS = os.path.join(REPO_ROOT, "builds")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
HTTP_TIMEOUT = 6.0

DEX_MAGIC = b"dex\n"


def u32(data, off):
    return struct.unpack_from("<I", data, off)[0]


def read_uleb128(data, off):
    result = 0
    shift = 0
    while True:
        b = data[off]
        off += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
    return result, off


def mutf8_to_str(data, start, utf16_len):
    """Decode a MUTF-8 string of utf16_len UTF-16 code units starting at start.

    We only need a stable, comparable representation, so we decode as much as
    is well-formed and stop at the terminating NUL. Supplementary characters
    (encoded as surrogate pairs in MUTF-8) decode to lone surrogates which is
    fine for ordering comparisons.
    """
    out = []
    i = start
    target_units = utf16_len
    units = 0
    while units < target_units:
        b = data[i]
        if b == 0:
            break
        if b < 0x80:
            out.append(chr(b))
            i += 1
            units += 1
        elif (b & 0xE0) == 0xC0:
            b2 = data[i + 1]
            out.append(chr(((b & 0x1F) << 6) | (b2 & 0x3F)))
            i += 2
            units += 1
        elif (b & 0xF0) == 0xE0:
            b2 = data[i + 1]
            b3 = data[i + 2]
            out.append(chr(((b & 0x0F) << 12) | ((b2 & 0x3F) << 6) | (b3 & 0x3F)))
            i += 3
            units += 1
        else:
            # Unexpected lead byte; bail out to avoid runaway.
            break
    return "".join(out)


def utf16_key(s):
    """Return a bytes key that orders strings by UTF-16 code-unit sequence."""
    return s.encode("utf-16-be", errors="surrogatepass")


def parse_dex(data):
    """Parse the parts of a DEX file the audit needs. Returns a dict or raises."""
    if len(data) < 0x70:
        raise ValueError("file too small to be a DEX")
    if data[:4] != DEX_MAGIC:
        raise ValueError("bad DEX magic: %r" % data[:8])

    header = {
        "file_size": u32(data, 0x20),
        "header_size": u32(data, 0x24),
        "endian_tag": u32(data, 0x28),
        "string_ids_size": u32(data, 0x38),
        "string_ids_off": u32(data, 0x3C),
        "type_ids_size": u32(data, 0x40),
        "type_ids_off": u32(data, 0x44),
        "field_ids_size": u32(data, 0x50),
        "field_ids_off": u32(data, 0x54),
        "method_ids_size": u32(data, 0x58),
        "method_ids_off": u32(data, 0x5C),
    }

    # string_ids: array of uint32 offsets into string_data_items
    str_offsets = []
    base = header["string_ids_off"]
    for i in range(header["string_ids_size"]):
        str_offsets.append(u32(data, base + 4 * i))

    strings = []
    for so in str_offsets:
        utf16_len, p = read_uleb128(data, so)
        strings.append(mutf8_to_str(data, p, utf16_len))

    # type_ids: uint32 string index
    type_ids = [u32(data, header["type_ids_off"] + 4 * i)
                for i in range(header["type_ids_size"])]

    # field_ids: 8 bytes each (class_idx u16, type_idx u16, name_idx u32)
    field_ids = []
    fb = header["field_ids_off"]
    for i in range(header["field_ids_size"]):
        o = fb + 8 * i
        class_idx = struct.unpack_from("<H", data, o)[0]
        type_idx = struct.unpack_from("<H", data, o + 2)[0]
        name_idx = u32(data, o + 4)
        field_ids.append((class_idx, name_idx, type_idx))

    # method_ids: 8 bytes each (class_idx u16, proto_idx u16, name_idx u32)
    method_ids = []
    mb = header["method_ids_off"]
    for i in range(header["method_ids_size"]):
        o = mb + 8 * i
        class_idx = struct.unpack_from("<H", data, o)[0]
        proto_idx = struct.unpack_from("<H", data, o + 2)[0]
        name_idx = u32(data, o + 4)
        method_ids.append((class_idx, name_idx, proto_idx))

    return {
        "header": header,
        "strings": strings,
        "type_ids": type_ids,
        "field_ids": field_ids,
        "method_ids": method_ids,
    }


def check_sorted(values, key=None):
    """Return (ok, first_bad_index)."""
    prev = None
    for i, v in enumerate(values):
        k = key(v) if key else v
        if prev is not None and k < prev:
            return False, i
        prev = k
    return True, -1


def extract_urls(strings):
    """Return ordered unique list of http(s) URLs found in the string table."""
    seen = set()
    urls = []
    for s in strings:
        low = s.lower()
        idx = 0
        while True:
            p = low.find("http", idx)
            if p < 0:
                break
            # find end of url token
            j = p
            while j < len(s) and not s[j].isspace() and s[j] not in "\"'<>":
                j += 1
            url = s[p:j]
            if url.startswith(("http://", "https://")) and url not in seen:
                seen.add(url)
                urls.append(url)
            idx = j if j > p else p + 4
    return urls


def derive_main_url(urls):
    """Pick the most likely mainUrl: prefer the most frequent host, then the
    shortest/earliest URL on that host."""
    if not urls:
        return None
    from collections import Counter
    from urllib.parse import urlparse
    hosts = Counter()
    host_urls = {}
    for u in urls:
        try:
            h = urlparse(u).netloc.lower()
        except Exception:
            continue
        if not h:
            continue
        hosts[h] += 1
        host_urls.setdefault(h, []).append(u)
    if not hosts:
        return urls[0]
    top_host = hosts.most_common(1)[0][0]
    candidates = host_urls[top_host]
    # shortest URL on the top host is usually the site root
    return sorted(candidates, key=lambda x: (len(x), x))[0]


def test_url(url):
    """Return (ok, status_or_error)."""
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            return True, resp.getcode()
    except urllib.error.HTTPError as e:
        # A reachable server that returns 4xx/5xx is still "live" at DNS level.
        if e.code in (401, 403, 404, 429, 500, 502, 503):
            return True, e.code
        return False, "HTTP %s" % e.code
    except urllib.error.URLError as e:
        return False, "URLError: %s" % getattr(e, "reason", e)
    except Exception as e:  # noqa: BLE001
        return False, "%s: %s" % (type(e).__name__, e)


def audit_one(cs3_path):
    name = os.path.splitext(os.path.basename(cs3_path))[0]
    result = {
        "name": name,
        "path": cs3_path,
        "zip_ok": False,
        "dex_ok": False,
        "dex_issues": [],
        "plugin_class": None,
        "main_url": None,
        "url_ok": None,
        "url_detail": None,
        "status": "UNKNOWN",
    }

    # 1. ZIP structure
    try:
        with zipfile.ZipFile(cs3_path) as z:
            names = set(z.namelist())
            has_manifest = "manifest.json" in names
            has_dex = "classes.dex" in names
            if not (has_manifest and has_dex):
                result["dex_issues"].append(
                    "ZIP missing %s" % (", ".join(
                        [n for n, ok in (("manifest.json", has_manifest),
                                         ("classes.dex", has_dex)) if not ok])))
                result["status"] = "DEX CORRUPTED"
                return result
            result["zip_ok"] = True
            manifest_raw = z.read("manifest.json")
            dex_data = z.read("classes.dex")
    except Exception as e:  # noqa: BLE001
        result["dex_issues"].append("ZIP error: %s" % e)
        result["status"] = "DEX CORRUPTED"
        return result

    # pluginClassName from manifest
    try:
        manifest = json.loads(manifest_raw.decode("utf-8", "replace"))
        result["plugin_class"] = manifest.get("pluginClassName")
    except Exception:  # noqa: BLE001
        pass

    # 2 + 3. DEX header + sorted-order checks
    try:
        parsed = parse_dex(dex_data)
        result["dex_ok"] = True
        h = parsed["header"]
        if h["header_size"] != 112:
            result["dex_issues"].append("header_size=%d (expected 112)" % h["header_size"])
        if h["endian_tag"] != 0x12345678:
            result["dex_issues"].append("endian_tag=0x%x" % h["endian_tag"])
        if h["file_size"] != len(dex_data):
            result["dex_issues"].append(
                "file_size=%d but actual=%d" % (h["file_size"], len(dex_data)))

        ok, bad = check_sorted(parsed["strings"], key=utf16_key)
        if not ok:
            result["dex_issues"].append("Out-of-order string_ids at index %d" % bad)

        ok, bad = check_sorted(parsed["type_ids"])
        if not ok:
            result["dex_issues"].append("Out-of-order type_ids at index %d" % bad)

        ok, bad = check_sorted(parsed["field_ids"])
        if not ok:
            result["dex_issues"].append("Out-of-order field_ids at index %d" % bad)

        ok, bad = check_sorted(parsed["method_ids"])
        if not ok:
            result["dex_issues"].append("Out-of-order method_ids at index %d" % bad)

        # 4. mainUrl from string table
        urls = extract_urls(parsed["strings"])
        result["main_url"] = derive_main_url(urls)
    except Exception as e:  # noqa: BLE001
        result["dex_issues"].append("DEX parse error: %s" % e)
        result["status"] = "DEX CORRUPTED"
        return result

    if result["dex_issues"]:
        result["status"] = "DEX CORRUPTED"
        return result

    # 5. reachability
    if result["main_url"]:
        ok, detail = test_url(result["main_url"])
        result["url_ok"] = ok
        result["url_detail"] = detail
        result["status"] = "WORKING" if ok else "DEAD"
    else:
        result["status"] = "WORKING"  # valid dex, no url to test
        result["url_detail"] = "no URL in DEX"

    return result


def main():
    ap = argparse.ArgumentParser(description="Audit .cs3 plugins")
    ap.add_argument("--builds", default=DEFAULT_BUILDS, help="builds/ directory")
    ap.add_argument("--workers", type=int, default=8, help="parallel URL checks")
    ap.add_argument("--json", help="write full JSON report to this path")
    args = ap.parse_args()

    cs3_files = sorted(
        os.path.join(args.builds, f)
        for f in os.listdir(args.builds) if f.endswith(".cs3")
    )
    if not cs3_files:
        print("No .cs3 files found in %s" % args.builds)
        return 2

    print("Auditing %d .cs3 plugins in %s\n" % (len(cs3_files), args.builds))

    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(audit_one, p): p for p in cs3_files}
        for fut in as_completed(futs):
            r = fut.result()
            results.append(r)
            mark = {"WORKING": "OK ", "DEAD": "DEAD", "DEX CORRUPTED": "DEX!"}.get(r["status"], "???")
            print("[%s] %-28s %s" % (mark, r["name"], r["dex_issues"][0] if r["dex_issues"] else (r["url_detail"] or "")))

    results.sort(key=lambda r: r["name"])

    working = [r for r in results if r["status"] == "WORKING"]
    corrupted = [r for r in results if r["status"] == "DEX CORRUPTED"]
    dead = [r for r in results if r["status"] == "DEAD"]

    def dump(title, rows):
        print("\n%s (%d)" % (title, len(rows)))
        print("-" * len(title))
        for r in rows:
            extra = "; ".join(r["dex_issues"]) if r["dex_issues"] else (str(r["url_detail"]) if r["url_detail"] is not None else "")
            print("  %-28s %s%s" % (r["name"], r["main_url"] or "", ("  -> " + extra) if extra else ""))

    dump("[WORKING & LIVE]", working)
    dump("[DEX CORRUPTED - NEEDS SMALI RE-SORT OR SOURCE REBUILD]", corrupted)
    dump("[DOMAIN DEAD / CLOUDFLARE BLOCKED / TIMEOUT]", dead)

    print("\nSUMMARY: %d working, %d corrupted, %d dead (of %d)" % (
        len(working), len(corrupted), len(dead), len(results)))

    if args.json:
        with open(args.json, "w") as f:
            json.dump(results, f, indent=2)
        print("JSON report written to %s" % args.json)

    return 1 if (corrupted or dead) else 0


if __name__ == "__main__":
    sys.exit(main())