package com.leovonix.bollyflix

import android.content.Context
import android.util.Base64
import com.leovonix.api.Log
import com.leovonix.core.*
import com.leovonix.core.plugins.LeoPlugin
import com.leovonix.core.plugins.Plugin
import com.leovonix.core.utils.ExtractorLink
import com.leovonix.core.utils.ExtractorLinkType
import com.leovonix.core.utils.Qualities
import com.leovonix.core.utils.loadExtractor
import com.leovonix.core.utils.newExtractorLink
import org.json.JSONArray
import org.json.JSONObject
import org.jsoup.nodes.Document
import org.jsoup.nodes.Element
import java.net.URI
import java.net.URLDecoder
import java.net.URLEncoder

@LeoPlugin
class BollyflixPlugin : Plugin() {
    override fun load(context: Context) {
        registerMainAPI(BollyflixProvider())
    }
}

class BollyflixProvider : MainAPI() {
    override var mainUrl = "https://new1.bollyflix.tours"
    override var name = "Bollyflix"
    override var lang = "hi"
    override val hasMainPage = true
    override val supportedTypes = setOf(TvType.Movie, TvType.TvSeries, TvType.Anime)

    override val mainPage = mainPageOf(
        "" to "Latest Releases",
        "movies/bollywood-movies/" to "Bollywood",
        "movies/hollywood-movies/" to "Hollywood",
        "movies/south-hindi-dubbed/" to "South Hindi Dubbed",
        "web-series/" to "Web Series",
    )

    private val domainsUrl =
        "https://raw.githubusercontent.com/devanshudara0-cpu/leovonix-extensions/main/domains.json"

    @Volatile
    private var cachedDomains: JSONObject? = null

    private val mirrors = listOf(
        "https://new1.bollyflix.tours",
        "https://bollyflix.frl",
        "https://bollyflix.diy",
        "https://bollyflix.wtf",
        "https://bollyflix.to",
        "https://bollyflix.foo",
        "https://bollyflix.org"
    )

    private val defaultHeaders = mapOf(
        "User-Agent" to "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language" to "en-US,en;q=0.9"
    )

    private suspend fun getDomain(key: String): String? {
        val existing = cachedDomains
        if (existing != null) {
            return existing.optString(key).takeIf { it.startsWith("http") }
        }
        return runCatching {
            val res = app.get(domainsUrl, timeout = 8L)
            if (res.code in 200..299 && res.text.trim().startsWith("{")) {
                val obj = JSONObject(res.text)
                cachedDomains = obj
                obj.optString(key).takeIf { it.startsWith("http") }
            } else {
                null
            }
        }.getOrNull()
    }

    private suspend fun fetchWithMirrors(path: String): Pair<String, Document>? {
        val dynamicBase = getDomain("bollyflix")
        val candidates = (listOfNotNull(dynamicBase, mainUrl) + mirrors).distinct()
        val suffix = path.trimStart('/')
        for (base in candidates) {
            val target = if (suffix.isEmpty()) "$base/" else "$base/$suffix"
            try {
                val res = app.get(target, headers = defaultHeaders, timeout = 12L)
                if (res.code in 200..399 && res.text.contains("article", ignoreCase = true)) {
                    val origin = originOf(res.url).ifBlank { base }
                    mainUrl = origin
                    return origin to res.document
                }
            } catch (_: Throwable) {
            }
        }
        return null
    }

    private fun originOf(url: String): String = runCatching {
        val uri = URI(url)
        "${uri.scheme ?: "https"}://${uri.host ?: return ""}"
    }.getOrDefault("")

    private fun cleanTitle(raw: String): String =
        raw.replace(Regex("\\s+"), " ")
            .replace(Regex("(?i)^Download\\s+"), "")
            .trim()

    private fun extractPoster(el: Element, base: String): String? {
        val img = el.selectFirst("img") ?: return null
        val src = listOf("data-src", "data-lazy-src", "data-original", "src")
            .firstNotNullOfOrNull { attr -> img.attr(attr).trim().takeIf { it.isNotBlank() && !it.startsWith("data:") } }
            ?: return null
        return if (src.startsWith("http")) src else "${base.trimEnd('/')}/${src.trimStart('/')}"
    }

    private fun Element.toCard(base: String): SearchResponse? {
        val a = selectFirst("h2.title a[href], h3 a[href], a[href]") ?: return null
        val rawHref = a.attr("href").trim()
        if (rawHref.isBlank()) return null
        val href = if (rawHref.startsWith("http")) rawHref else "${base.trimEnd('/')}/${rawHref.trimStart('/')}"
        val rawTitle = selectFirst("h2.title, h2, h3")?.text()?.takeIf { it.isNotBlank() }
            ?: a.attr("title").takeIf { it.isNotBlank() }
            ?: selectFirst("img")?.attr("alt").orEmpty()
        val title = cleanTitle(rawTitle)
        if (title.isBlank()) return null
        val poster = extractPoster(this, base)
        val isSeries = title.contains("Season", true) || title.contains("Series", true) || href.contains("season", true)
        return if (isSeries) {
            newTvSeriesSearchResponse(title, href, TvType.TvSeries) {
                posterUrl = poster
                quality = getQualityFromString(title)
            }
        } else {
            newMovieSearchResponse(title, href, TvType.Movie) {
                posterUrl = poster
                quality = getQualityFromString(title)
            }
        }
    }

    override suspend fun getMainPage(page: Int, request: MainPageRequest): HomePageResponse {
        val path = request.data.trimStart('/')
        val pagePath = when {
            path.isBlank() && page <= 1 -> ""
            path.isBlank() -> "page/$page/"
            page <= 1 -> path
            else -> "${path.trimEnd('/')}/page/$page/"
        }
        val (base, doc) = fetchWithMirrors(pagePath) ?: return newHomePageResponse(request.name, emptyList(), false)
        val items = doc.select("article.latestPost, article").mapNotNull { it.toCard(base) }
        return newHomePageResponse(request.name, items, items.isNotEmpty())
    }

    override suspend fun search(query: String, page: Int): SearchResponseList? {
        val q = URLEncoder.encode(query.trim(), "UTF-8")
        val path = if (page <= 1) "?s=$q" else "page/$page/?s=$q"
        val (base, doc) = fetchWithMirrors(path) ?: return newSearchResponseList(emptyList(), false)
        val items = doc.select("article.latestPost, article").mapNotNull { it.toCard(base) }
        return newSearchResponseList(items, items.isNotEmpty())
    }

    private suspend fun bypassSidexfee(id: String): String? {
        return runCatching {
            val res = app.get("https://web.sidexfee.com/?id=$id", headers = defaultHeaders, timeout = 10L)
            val encoded = Regex("""link":"([^"]+)""").find(res.text)?.groupValues?.getOrNull(1) ?: return null
            val cleaned = encoded.replace("\\/", "/")
            String(Base64.decode(cleaned, Base64.DEFAULT), Charsets.UTF_8).trim().takeIf { it.startsWith("http") }
        }.getOrNull()
    }

    private fun isCandidateHost(href: String, text: String = ""): Boolean {
        val l = href.lowercase()
        val t = text.lowercase()
        if (l.startsWith("#") || l.startsWith("javascript:") || t.contains("zip") || t.contains("batch")) return false
        return listOf(
            "ozolinks", "fxlinks", "linksmod", "gdflix", "gdlink", "gdshine",
            "fastdl", "hubcloud", "vcloud", "pixeldrain", "driveseed", "driveleech",
            "workers.dev", "filepress", "streamtape", "dood", "vidhide",
            "sidexfee", "?id=", ".mp4", ".mkv", ".m3u8"
        ).any { l.contains(it) }
    }

    private fun isHtmlLandingPage(link: String): Boolean {
        val l = link.lowercase()
        if (l.endsWith(".mp4") || l.endsWith(".mkv") || l.contains(".m3u8") || l.contains("?download")) return false
        return listOf(
            "gdflix.", "gdlink.", "gdshine.", "ozolinks.", "fxlinks.",
            "linksmod.", "fastdlserver.", "sidexfee.", "t.me/", "telegram."
        ).any { l.contains(it) }
    }

    override suspend fun load(url: String): LoadResponse? {
        val target = fixUrl(url)
        val res = app.get(target, headers = defaultHeaders, referer = "$mainUrl/", timeout = 14L)
        val doc = res.document
        val effectiveBase = originOf(res.url).ifBlank { mainUrl }
        val title = cleanTitle(doc.selectFirst("h1.title, h1.entry-title, h1")?.text().orEmpty())
            .ifBlank { "Bollyflix Title" }
        val content = doc.selectFirst(".thecontent, .entry-content, main") ?: doc.body()
        val poster = extractPoster(content, effectiveBase) ?: extractPoster(doc.body(), effectiveBase)
        val yearVal = Regex("""\b(19\d\d|20[0-3]\d)\b""").find(title)?.groupValues?.get(1)?.toIntOrNull()

        val epGrouped = linkedMapOf<Int, MutableList<String>>()
        for (a in content.select("a[href]")) {
            val href = a.attr("href").trim()
            if (!isCandidateHost(href, a.text())) continue
            val epNum = Regex("""(?i)(?:Episode|EP|E)\s*0*(\d+)""").find(a.text())?.groupValues?.get(1)?.toIntOrNull()
                ?: continue
            epGrouped.getOrPut(epNum) { mutableListOf() }.add(fixUrl(href))
        }

        if (epGrouped.isEmpty()) {
            val hubs = content.select("a[href]")
                .map { it.attr("href").trim() to it.text().trim() }
                .filter { (h, t) ->
                    val l = h.lowercase()
                    !t.contains("zip", true) && !t.contains("batch", true) &&
                        (l.contains("fxlinks.") || l.contains("ozolinks.") || l.contains("linksmod.") || l.contains("?id="))
                }
                .map { fixUrl(it.first) }
                .distinct()
                .take(4)

            for (rawHub in hubs) {
                runCatching {
                    val hub = if (!rawHub.contains("fastdlserver", true) && rawHub.contains("?id=")) {
                        val id = rawHub.substringAfterLast("id=").substringBefore("&")
                        bypassSidexfee(id) ?: rawHub
                    } else {
                        rawHub
                    }
                    val hubDoc = app.get(hub, headers = defaultHeaders, referer = target, timeout = 10L).document
                    for (a in hubDoc.select("h3 a[href], a[href]")) {
                        val txt = a.text().trim()
                        val href = a.attr("href").trim()
                        if (!isCandidateHost(href, txt)) continue
                        val epNum = Regex("""(?i)(?:Episode|EP|E)\s*0*(\d+)""").find(txt)?.groupValues?.get(1)?.toIntOrNull()
                            ?: continue
                        epGrouped.getOrPut(epNum) { mutableListOf() }.add(href)
                    }
                }
            }
        }

        if (epGrouped.isNotEmpty()) {
            val episodes = epGrouped.entries.sortedBy { it.key }.map { (epNum, urls) ->
                newEpisode(JSONArray(urls.distinct().take(8)).toString(), {
                    this.name = "Episode $epNum"
                    this.season = 1
                    this.episode = epNum
                    this.posterUrl = poster
                }, fix = false)
            }
            return newTvSeriesLoadResponse(title, target, TvType.TvSeries, episodes) {
                posterUrl = poster
                year = yearVal
            }
        }

        val links = content.select("a.dl[href], a.maxbutton-download-links[href], a[href]")
            .filter { isCandidateHost(it.attr("href"), it.text()) }
            .map { fixUrl(it.attr("href").trim()) }
            .distinct()
            .take(10)
        val payload = JSONObject().apply {
            put("referer", target)
            put("urls", JSONArray(links))
        }.toString()

        return newMovieLoadResponse(title, target, TvType.Movie, payload) {
            posterUrl = poster
            year = yearVal
        }
    }

    private suspend fun resolveGDFlix(
        url: String,
        referer: String,
        subtitleCallback: (SubtitleFile) -> Unit,
        callback: (ExtractorLink) -> Unit
    ): Boolean {
        var found = false
        val latestGdflix = getDomain("gdflix")
        val origBase = originOf(url)
        val targetUrl = if (!latestGdflix.isNullOrBlank() && origBase.isNotBlank() && origBase != latestGdflix) {
            url.replace(origBase, latestGdflix)
        } else {
            url
        }

        val res = app.get(targetUrl, headers = defaultHeaders, referer = referer, timeout = 12L)
        val doc = res.document
        val effectiveBase = originOf(res.url).ifBlank { originOf(targetUrl) }
        val fileName = doc.select("ul > li.list-group-item:contains(Name)").text().substringAfter("Name : ").trim()
        val fileSize = doc.select("ul > li.list-group-item:contains(Size)").text().substringAfter("Size : ").trim()
        val label = listOf(fileName, fileSize).filter { it.isNotBlank() }.joinToString(" ").ifBlank { name }
        val quality = Regex("""(\d{3,4})[pP]""").find(fileName)?.groupValues?.getOrNull(1)?.toIntOrNull()
            ?: Qualities.Unknown.value

        suspend fun emitDirect(link: String, server: String) {
            val clean = link.trim()
            if (clean.isBlank() || !clean.startsWith("http")) return
            if (isHtmlLandingPage(clean)) return
            val linkType = if (clean.contains(".m3u8", true)) ExtractorLinkType.M3U8 else ExtractorLinkType.VIDEO
            callback(
                newExtractorLink("$name $server", "$name $server [$label]", clean, linkType) {
                    // Empty referer avoids HTTP 403 (ERROR_CODE_IO_BAD_HTTP_STATUS 2004) on direct CDNs
                    this.referer = ""
                    this.quality = quality
                }
            )
            found = true
        }

        for (anchor in doc.select("div.text-center a[href]")) {
            val text = anchor.text().trim()
            val href = anchor.attr("href").trim()
            if (href.isBlank() || href.startsWith("#")) continue
            val absHref = if (href.startsWith("http")) href else "${effectiveBase.trimEnd('/')}/${href.trimStart('/')}"

            when {
                text.contains("GD Index", true) -> {
                    for (cfType in listOf(1, 2)) {
                        runCatching {
                            val sep = if (absHref.contains("?")) "&" else "?"
                            val cfDoc = app.get("${absHref}${sep}type=$cfType", headers = defaultHeaders, referer = res.url, timeout = 10L).document
                            for (btn in cfDoc.select("a.btn-success[href], a.btn-primary[href]")) {
                                emitDirect(btn.attr("href"), "CF-$cfType")
                            }
                        }
                    }
                }

                text.contains("FAST CLOUD", true) || text.contains("CLOUD DOWNLOAD", true) || absHref.contains("/zfile/", true) || absHref.contains("/wfile/", true) -> {
                    if (!isHtmlLandingPage(absHref)) {
                        emitDirect(absHref, "Cloud")
                    } else {
                        runCatching {
                            val subDoc = app.get(absHref, headers = defaultHeaders, referer = res.url, timeout = 10L).document
                            for (a in subDoc.select("div.card-body a[href], a.btn-success[href], a.btn-primary[href]")) {
                                val dlink = a.attr("href").trim()
                                emitDirect(dlink, "FastCloud")
                            }
                        }
                    }
                }

                text.contains("FSL V2", true) || text.contains("DIRECT DL", true) || text.contains("DIRECT SERVER", true) -> {
                    if (!isHtmlLandingPage(absHref)) {
                        emitDirect(absHref, "Direct")
                    } else {
                        runCatching {
                            val subRes = app.get(absHref, headers = defaultHeaders, referer = res.url, timeout = 10L)
                            if (!isHtmlLandingPage(subRes.url)) {
                                emitDirect(subRes.url, "Direct")
                            } else {
                                for (a in subRes.document.select("a.btn-success[href], div.card-body a[href]")) {
                                    emitDirect(a.attr("href"), "Direct")
                                }
                            }
                        }
                    }
                }

                text.contains("Instant DL", true) -> {
                    runCatching {
                        val subRes = app.get(absHref, headers = defaultHeaders, referer = res.url, timeout = 10L)
                        val destUrl = subRes.url
                        val extracted = if (destUrl.contains("url=")) {
                            URLDecoder.decode(destUrl.substringAfter("url=").substringBefore("&"), "UTF-8")
                        } else {
                            destUrl
                        }
                        if (!isHtmlLandingPage(extracted)) {
                            emitDirect(extracted, "Instant")
                        } else {
                            val btn = subRes.document.selectFirst("a.btn-success[href], a[href*='.mkv'], a[href*='.mp4']")?.attr("href").orEmpty()
                            emitDirect(btn, "Instant")
                        }
                    }
                }

                absHref.contains("pixeldra", true) -> {
                    val finalUrl = if (absHref.contains("download", true)) absHref
                    else "${originOf(absHref)}/api/file/${absHref.substringAfterLast("/")}?download"
                    emitDirect(finalUrl, "PixelDrain")
                }

                text.contains("GoFile", true) -> runCatching {
                    val anchors = app.get(absHref, headers = defaultHeaders, timeout = 10L).document.select(".row .row a[href], a[href*='gofile']")
                    for (a in anchors) {
                        val gf = a.attr("href").trim()
                        if (gf.contains("gofile", true) && loadExtractor(gf, absHref, subtitleCallback, callback)) found = true
                    }
                }

                else -> runCatching {
                    if (!isHtmlLandingPage(absHref) && loadExtractor(absHref, "", subtitleCallback, callback)) found = true
                }
            }
        }
        return found
    }

    override suspend fun loadLinks(
        data: String,
        isCasting: Boolean,
        subtitleCallback: (SubtitleFile) -> Unit,
        callback: (ExtractorLink) -> Unit
    ): Boolean {
        val urls = mutableListOf<String>()
        var referer = "$mainUrl/"
        when {
            data.trim().startsWith("{") -> runCatching {
                val obj = JSONObject(data)
                referer = obj.optString("referer", referer)
                val arr = obj.optJSONArray("urls")
                if (arr != null) for (i in 0 until arr.length()) urls.add(arr.optString(i))
            }
            data.trim().startsWith("[") -> runCatching {
                val arr = JSONArray(data)
                for (i in 0 until arr.length()) urls.add(arr.optString(i))
            }
            else -> urls.add(data)
        }

        var found = false
        for (item in urls.filter { it.isNotBlank() }.distinct().take(10)) {
            val raw = if (!item.contains("fastdlserver", true) && item.contains("?id=")) {
                val id = item.substringAfterLast("id=").substringBefore("&")
                bypassSidexfee(id) ?: item
            } else {
                item
            }
            val l = raw.lowercase()
            if (l.endsWith(".mp4") || l.endsWith(".mkv") || l.contains(".m3u8")) {
                val linkType = if (l.contains(".m3u8")) ExtractorLinkType.M3U8 else ExtractorLinkType.VIDEO
                callback(
                    newExtractorLink(name, name, raw, linkType) {
                        this.referer = ""
                    }
                )
                found = true
                continue
            }
            if (l.contains("fastdlserver")) {
                runCatching {
                    val res = app.get(raw, headers = defaultHeaders, referer = referer, timeout = 12L)
                    val dest = res.url
                    if (dest.contains("gdflix", true) || dest.contains("gdlink", true) || dest.contains("gdshine", true)) {
                        if (resolveGDFlix(dest, raw, subtitleCallback, callback)) found = true
                    } else if (loadExtractor(dest, "", subtitleCallback, callback)) {
                        found = true
                    }
                }.onFailure { Log.w("Bollyflix", "Fastdl failed $raw: ${it.message}") }
            } else if (l.contains("gdflix") || l.contains("gdlink") || l.contains("gdshine")) {
                runCatching {
                    if (resolveGDFlix(raw, referer, subtitleCallback, callback)) found = true
                }.onFailure { Log.w("Bollyflix", "GDFlix failed $raw: ${it.message}") }
            } else if (l.contains("ozolinks.") || l.contains("fxlinks.") || l.contains("linksmod.")) {
                runCatching {
                    val hubDoc = app.get(raw, headers = defaultHeaders, referer = referer, timeout = 10L).document
                    val nested = hubDoc.select("a[href]")
                        .map { it.attr("href").trim() }
                        .filter { isCandidateHost(it) && !it.lowercase().contains("ozolinks.") && !it.lowercase().contains("fxlinks.") && !it.lowercase().contains("linksmod.") }
                        .distinct()
                        .take(5)
                    for (sub in nested) {
                        val subLow = sub.lowercase()
                        if (subLow.contains("gdflix") || subLow.contains("gdlink") || subLow.contains("gdshine")) {
                            if (resolveGDFlix(sub, raw, subtitleCallback, callback)) found = true
                        } else if (loadExtractor(sub, "", subtitleCallback, callback)) {
                            found = true
                        }
                    }
                }.onFailure { Log.w("Bollyflix", "Hub resolve failed $raw: ${it.message}") }
            } else {
                runCatching {
                    if (loadExtractor(raw, "", subtitleCallback, callback)) found = true
                }.onFailure { Log.w("Bollyflix", "Extractor failed $raw: ${it.message}") }
            }
        }
        return found
    }
}
