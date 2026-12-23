# LEOVONIX v2 verification

23 December 2026 • private test-scrapers build • five Android extensions

## Playback handoff

A recognized direct MP4, MKV or HLS URL, approved object or supported file reference goes to the link callback immediately. Already-resolved input skips mirror traversal. If HTML has to be resolved, the first eligible file is emitted as soon as it is found. Other workers have up to 400 ms after that first result to contribute alternatives. A host that waits for loadLinks to finish may see this additional time.

The normal path schedules **zero 128 KiB prefix requests**. The optional diagnostic runs after the first callback in a harness-owned scope. A timeout, short header or missing duration cannot veto an emitted file. ExoPlayer determines actual dimensions and tracks. Labels come from visible page hints or file names, with Auto for unknowns. A mixed-quality heading alone does not set a specific resolution.

HTML resolution is limited to 5 concurrent workers, 18 page visits and a 26.5 s overall deadline. Each network operation has a 9.6 s outer limit. Visible challenges, HTML error pages, unsupported hosts, archives and torrent links are rejected. Direct URLs are intentionally unprobed, so an expired token, inaccessible object or HTML disguised as a media URL can still fail at playback. The mobile Chrome user-agent cannot ensure that a host accepts a request.

## Observations by source

Catalog numbers below are replays of saved public HTML. A callback proves the parser found a candidate. Only a device play test can verify the first frame.

| Test source | Domain and role | Results and gaps |
|---|---|---|
| FourKHDHub | 4khdhub.lol · UHD catalog | Local parser fixture passed. A previous datacenter request received 403. The tester reported that home worked on Indian mobile data. No fresh device playback check here. |
| Bollyflix | new.bollyflix.ng · Hindi films and series | 18 home cards and 6 episodes in one series. FXLinks and LinksMod pages parsed. One GDFlix sample gave a 403 challenge. No playable file confirmed on that sample. |
| MoviesDrive | new7.moviesdrive.cyou · multiple encodes | 26 cards. The saved mdrive.lol, HubCloud and gamerxyt pages yielded Pixeldrain and R2 candidates. |
| VegaMovies | vegamoviez.im · dubbed and episodic content | 17 cards. NexDrive provided episode routes. VCloud and FileBee samples required browser logic, and a VegaDrive page returned a challenge. No playback confirmation for those fallback routes. |
| HDhub4u | new18.hdhub4u.cl · multiple languages | 88 cards. HubDrive and HubCloud led to Pixeldrain and R2 candidates on a movie. Search returned 403 in this environment. The local search fallback only covers the first catalog page. |

## Title checks

- Ten saved detail pages across four providers returned a non-empty plot and poster URL. The test did not download images or exercise the Android Continue Watching UI.
- Off Campus season 1 produced episodes 1 through 8. Replay of the first episode followed the saved HubDrive and HubCloud chain to a 720p-labeled candidate with Hindi and English tags. A real intermediate request had first returned 504 and the retry took about 11.9 seconds. A slow landing page can still exceed the in-app timeout.
- Game of Thrones season 8 produced episodes 1 through 6 from E01-style headings. This is a separate title from The Last Watch. No matching last-watch slug appeared among 14,606 public post sitemap entries examined. The standalone documentary passed a synthetic missing-H1 fixture only.

## Build and test evidence

- Gradle 9.3.1 ran the offline build with cached dependencies. The five Kotlin modules compiled for JVM 11 and D8 generated Android DEX with minimum API 24. Each .cs3 contains only manifest.json and classes.dex. The validator checks the entry point, namespace, class methods, DEX integrity, size, SHA-256, [TEST] name and mobile user-agent.
- Offline tests checked query encoding, repeated keys, legacy payloads, short metadata, stalled diagnostics, HLS, cancellation, duplicate handling, blocked inputs, posters, plot extraction and eight static mirror combinations for VegaMovies and Bollyflix.
- The cancellation test ran 10,240 local races with 64 workers. All 10,240 stalled jobs were cancelled. No live stress traffic was generated.
- No Android playback, APK install or Indian-network timing run was performed here. The requested 2–4 s first-link target remains unmeasured.
- The build is isolated locally. The supplied production plugins.json retained SHA-256 6b55073b0ca15efe64311a835826f17760e27071b10ffee6fb67a3e29b37eb6a. No production files, remote branches or hosted indexes were updated.
