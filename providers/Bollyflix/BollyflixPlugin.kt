package com.leovonix.bollyflix

import android.content.Context
import com.lagradost.api.Log
import com.lagradost.cloudstream3.*
import com.lagradost.cloudstream3.plugins.CloudstreamPlugin
import com.lagradost.cloudstream3.plugins.Plugin
import com.lagradost.cloudstream3.utils.ExtractorLink
import com.lagradost.cloudstream3.utils.loadExtractor
import com.lagradost.cloudstream3.utils.newExtractorLink
import org.json.JSONArray
import org.json.JSONObject
import org.jsoup.nodes.Document
import org.jsoup.nodes.Element
import java.net.URI
import java.net.URLEncoder

@CloudstreamPlugin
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

    private val mirrors = listOf(
        "https://new1.bollyflix.tours",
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

    private suspend fun fetchWithMirrors(path: String): Pair<String, Document>? {
        val candidates = (listOf(mainUrl) + mirrors).distinct()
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

    private fun isCandidateHost(href: String, text: String = ""): Boolean {
        val l = href.lowercase()
        val t = text.lowercase()
        if (l.startsWith("#") || l.startsWith("javascript:") || t.contains("zip") || t.contains("batch")) return false
        return listOf(
            "ozolinks", "fxlinks", "gdflix", "fastdl", "hubcloud",
            "vcloud", "gdshine", "pixeldrain", "driveseed", "workers.dev",
            "filepress", "streamtape", "dood", "vidhide", ".mp4", ".mkv", ".m3u8"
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
                        (l.contains("fxlinks.") || l.contains("ozolinks.") || l.contains("linksmod."))
                }
                .map { fixUrl(it.first) }
                .distinct()
                .take(4)

            for (hub in hubs) {
                runCatching {
                    val hubDoc = app.get(hub, headers = defaultHeaders, referer = target, timeout = 10L).document
                    for (a in hubDoc.select("a[href]")) {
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

        val links = content.select("a[href]")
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
        for (raw in urls.filter { it.isNotBlank() }.distinct().take(10)) {
            val l = raw.lowercase()
            if (l.endsWith(".mp4") || l.endsWith(".mkv") || l.contains(".m3u8")) {
                callback(
                    newExtractorLink(name, name, raw) {
                        this.referer = referer
                    }
                )
                found = true
                continue
            }
            if (l.contains("ozolinks.") || l.contains("fxlinks.") || l.contains("linksmod.")) {
                runCatching {
                    val hubDoc = app.get(raw, headers = defaultHeaders, referer = referer, timeout = 10L).document
                    val nested = hubDoc.select("a[href]")
                        .map { it.attr("href").trim() }
                        .filter { isCandidateHost(it) && !it.lowercase().contains("ozolinks.") && !it.lowercase().contains("fxlinks.") }
                        .distinct()
                        .take(5)
                    for (sub in nested) {
                        if (loadExtractor(sub, raw, subtitleCallback, callback)) found = true
                    }
                }.onFailure { Log.w("Bollyflix", "Hub resolve failed $raw: ${it.message}") }
            } else {
                runCatching {
                    if (loadExtractor(raw, referer, subtitleCallback, callback)) found = true
                }.onFailure { Log.w("Bollyflix", "Extractor failed $raw: ${it.message}") }
            }
        }
        return found
    }
}
