# LEOVONIX private test extensions v2

Five Android .cs3 files, each with a [TEST] display name and an LVX5Test file name. Use the private test app on an isolated Android user or emulator. A local plug-in directory can be shared by two installed apps under the same Android user.

## Install the update

1. Extract the plug-in ZIP. Open the builds folder. In the source ZIP the same folder is under test-scrapers/dist/.
2. In the isolated profile, back up any older LVX5Test files outside the loader folder. Copy only the five matching .cs3 files into the private loader's plug-in folder. The usual owner-profile path is /storage/emulated/0/LEOVONIX/plugins/. Use your test profile's equivalent if different.
3. Restart the private app. Confirm the five [TEST] names and version 2. Select the provider explicitly. Reopen a title from a fresh search or home card, since a saved v1 episode can contain an empty link list.
4. To roll back, remove only these five files and restore the five previous copies. Leave production files and indexes alone.

## What to measure

Record the provider, title, episode, approximate time from Play to first link, time to first frame, and any error class. For a useful comparison, repeat on the same network with the same title and separate cold from warm runs. When a screen opens a website, record whether it happened on the title, the Play button or a specific mirror.

Signed queries are deliberately preserved in the private payload. They can expire and the app may persist them. Do not share raw payloads, stream URLs, cookies, request headers or full player logs. Reopen the title to refresh an expired link.

## Rebuild from the source ZIP

Use a Linux or macOS development machine with Java 21, Python 3.10+, curl and a shell. From the extracted test-scrapers folder run the following commands.

```sh
sh gradlew --console plain build
python3 tools/check.py
```

The wrapper uses Gradle 9.3.1. On the first run tools/bootstrap.py fills the .toolchain directory using SHA-256-pinned dependencies. LVX_TOOLS can point to a populated cache. The Gradle build invokes Kotlin, D8, the archive validator and the offline tests. The stub SDK is compile-only.

- domains.json supplies the ordered catalog origins and approved hosts for each module. Changes require a rebuild.
- providers/ holds site-specific selectors and search routes. shared/ holds catalog parsing, metadata, transport and link resolution.
- PrefixDiagnostics is opt-in for a test harness with its own coroutine scope. The installed sources leave it disabled. It has no settings or dependencies in the host player.
- The portable indexes repo.test.json and plugins.test.json use relative paths. Local file installation needs neither. For private hosting, tools/private_index.py creates a separate copy with absolute URLs in build/lvx5-test/ using a dedicated HTTPS base ending in /lvx5-test/. It performs no upload.

See V2-CHECKS.md for test scope, host-specific gaps and device checks.
