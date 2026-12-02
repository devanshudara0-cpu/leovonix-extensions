package com.leovonix.youtube

import android.content.Context
import com.lagradost.api.Log
import com.lagradost.cloudstream3.*
import com.lagradost.cloudstream3.plugins.CloudstreamPlugin
import com.lagradost.cloudstream3.plugins.Plugin
import com.lagradost.cloudstream3.utils.ExtractorLink
import com.lagradost.cloudstream3.utils.loadExtractor
import java.net.URLEncoder

@CloudstreamPlugin
class YouTubePlugin : Plugin() {
    override fun load(context: Context) {
        registerMainAPI(YouTubeProvider())
    }
}

class YouTubeProvider : MainAPI() {
    override var mainUrl = "https://www.youtube.com"
    override var name = "YouTube"
    override var lang = "en"
    override val hasMainPage = true
    override val hasQuickSearch = true
    override val supportedTypes = setOf(TvType.Others, TvType.Live, TvType.Movie)

    override val mainPage = mainPageOf(
        "Trending+Movie+Trailers+2026" to "Trending Trailers",
        "Official+Music+Videos+2026" to "Music Videos",
        "Top+Hindi+Songs+2026" to "Top Hindi Hits",
        "Live+News+Stream" to "Live Streams"
    )

    private val ytHeaders = mapOf(
        "User-Agent" to "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language" to "en-US,en;q=0.9"
    )

    private fun decodeJsonEscape(raw: String): String =
        raw.replace("\\u0026", "&")
            .replace("\\\"", "\"")
            .replace("\\\\", "\\")
            .trim()

    private fun parseYtResults(html: String): List<SearchResponse> {
        val initialData = Regex("""var ytInitialData\s*=\s*(\{.+?\});</script>""").find(html)?.groupValues?.get(1)
            ?: html
        val list = mutableListOf<SearchResponse>()
        val seen = mutableSetOf<String>()
        val vidMatches = Regex(""""videoId"\s*:\s*"([a-zA-Z0-9_-]{11})"""").findAll(initialData)
        for (m in vidMatches) {
            val vid = m.groupValues[1]
            if (!seen.add(vid)) continue
            val start = maxOf(0, m.range.first - 300)
            val end = minOf(initialData.length, m.range.last + 700)
            val snippet = initialData.substring(start, end)
            val rawTitle = Regex(""""title"\s*:\s*\{"runs"\s*:\s*\[\{"text"\s*:\s*"([^"]+)"""").find(snippet)?.groupValues?.get(1)
                ?: Regex(""""simpleText"\s*:\s*"([^"]+)"""").find(snippet)?.groupValues?.get(1)
                ?: continue
            val title = decodeJsonEscape(rawTitle)
            if (title.isBlank()) continue
            val watchUrl = "$mainUrl/watch?v=$vid"
            list += newMovieSearchResponse(title, watchUrl, TvType.Others, fix = false) {
                posterUrl = "https://i.ytimg.com/vi/$vid/hqdefault.jpg"
            }
            if (list.size >= 16) break
        }
        return list
    }

    override suspend fun getMainPage(page: Int, request: MainPageRequest): HomePageResponse {
        val url = "$mainUrl/results?search_query=${request.data}"
        return runCatching {
            val res = app.get(url, headers = ytHeaders, timeout = 12L)
            val items = parseYtResults(res.text)
            newHomePageResponse(request.name, items, false)
        }.getOrElse {
            Log.w("YouTube", "getMainPage failed: ${it.message}")
            newHomePageResponse(request.name, emptyList(), false)
        }
    }

    override suspend fun search(query: String, page: Int): SearchResponseList? {
        if (page > 1) return newSearchResponseList(emptyList(), false)
        val encoded = URLEncoder.encode(query.trim(), "UTF-8")
        val url = "$mainUrl/results?search_query=$encoded"
        return runCatching {
            val res = app.get(url, headers = ytHeaders, timeout = 12L)
            val items = parseYtResults(res.text)
            newSearchResponseList(items, false)
        }.getOrElse {
            Log.w("YouTube", "search failed: ${it.message}")
            newSearchResponseList(emptyList(), false)
        }
    }

    override suspend fun load(url: String): LoadResponse? {
        val vid = Regex("""(?:v=|youtu\.be/|shorts/|embed/)([a-zA-Z0-9_-]{11})""").find(url)?.groupValues?.get(1)
            ?: url.takeIf { it.length == 11 }
            ?: return null
        val watchUrl = "$mainUrl/watch?v=$vid"
        var title = "YouTube Video"
        var desc: String? = null
        runCatching {
            val doc = app.get(watchUrl, headers = ytHeaders, timeout = 10L).document
            doc.selectFirst("meta[property=og:title]")?.attr("content")?.takeIf { it.isNotBlank() }?.let { title = it }
            doc.selectFirst("meta[property=og:description]")?.attr("content")?.takeIf { it.isNotBlank() }?.let { desc = it }
        }
        return newMovieLoadResponse(title, watchUrl, TvType.Others, watchUrl) {
            posterUrl = "https://i.ytimg.com/vi/$vid/hqdefault.jpg"
            backgroundPosterUrl = "https://i.ytimg.com/vi/$vid/maxresdefault.jpg"
            plot = desc
        }
    }

    override suspend fun loadLinks(
        data: String,
        isCasting: Boolean,
        subtitleCallback: (SubtitleFile) -> Unit,
        callback: (ExtractorLink) -> Unit
    ): Boolean {
        val watchUrl = if (data.startsWith("http", true)) data else "$mainUrl/watch?v=$data"
        return loadExtractor(watchUrl, mainUrl, subtitleCallback, callback)
    }
}
