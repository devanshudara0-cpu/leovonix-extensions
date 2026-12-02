package com.leovonix.netflixmirror

import android.content.Context
import com.lagradost.api.Log
import com.lagradost.cloudstream3.*
import com.lagradost.cloudstream3.plugins.CloudstreamPlugin
import com.lagradost.cloudstream3.plugins.Plugin
import com.lagradost.cloudstream3.utils.ExtractorLink
import com.lagradost.cloudstream3.utils.ExtractorLinkType
import com.lagradost.cloudstream3.utils.Qualities
import com.lagradost.cloudstream3.utils.newExtractorLink
import org.json.JSONArray
import org.json.JSONObject
import java.net.URLEncoder

@CloudstreamPlugin
class NetflixMirrorPlugin : Plugin() {
    override fun load(context: Context) {
        registerMainAPI(NetflixMirrorProvider())
    }
}

class NetflixMirrorProvider : MainAPI() {
    override var mainUrl = "https://netfree.cc"
    override var name = "NetflixMirror"
    override var lang = "en"
    override val hasMainPage = true
    override val supportedTypes = setOf(TvType.Movie, TvType.TvSeries)

    override val mainPage = mainPageOf(
        "Popular" to "Trending Now",
        "Action" to "Action & Thriller",
        "Drama" to "Drama Series"
    )

    private val mirrors = listOf(
        "https://netfree.cc",
        "https://net20.cc",
        "https://netmirror.app"
    )

    private val sessionCookies = mutableMapOf<String, String>()

    private suspend fun ensureSession(base: String): Map<String, String> {
        if (sessionCookies["t_hash_t"].isNullOrBlank()) {
            runCatching {
                val postRes = app.post(
                    "$base/tv/p.php",
                    headers = mapOf(
                        "Referer" to "$base/home",
                        "Origin" to base,
                        "X-Requested-With" to "XMLHttpRequest"
                    ),
                    timeout = 10L
                )
                sessionCookies.putAll(postRes.cookies)
            }
            if (sessionCookies["t_hash_t"].isNullOrBlank()) {
                runCatching {
                    val homeRes = app.get("$base/home", referer = "$base/", timeout = 10L)
                    sessionCookies.putAll(homeRes.cookies)
                }
            }
        }
        return sessionCookies.toMap()
    }

    private suspend fun searchDomain(query: String): List<SearchResponse> {
        val term = query.trim().ifBlank { "a" }
        val ts = System.currentTimeMillis() / 1000
        for (base in (listOf(mainUrl) + mirrors).distinct()) {
            try {
                val cookies = ensureSession(base)
                val url = "$base/tv/search.php?s=${URLEncoder.encode(term, "UTF-8")}&t=$ts"
                val res = app.get(
                    url,
                    headers = mapOf("Origin" to base, "X-Requested-With" to "XMLHttpRequest"),
                    referer = "$base/home",
                    cookies = cookies,
                    timeout = 12L
                )
                val root = JSONObject(res.text)
                val arr = root.optJSONArray("searchResult") ?: continue
                mainUrl = base
                val list = mutableListOf<SearchResponse>()
                for (i in 0 until arr.length()) {
                    val obj = arr.optJSONObject(i) ?: continue
                    val id = obj.optString("id").trim()
                    val title = obj.optString("t").trim()
                    if (id.isBlank() || title.isBlank()) continue
                    val poster = "https://imgcdn.media/poster/v/$id.jpg"
                    val itemUrl = "$base/watch/$id"
                    list += newMovieSearchResponse(title, itemUrl, TvType.Movie, fix = false) {
                        posterUrl = poster
                    }
                }
                if (list.isNotEmpty()) return list
            } catch (t: Throwable) {
                Log.w("NetflixMirror", "Mirror $base search failed: ${t.message}")
            }
        }
        return emptyList()
    }

    override suspend fun getMainPage(page: Int, request: MainPageRequest): HomePageResponse {
        val seed = when (request.data) {
            "Action" -> "Mission"
            "Drama" -> "Breaking"
            else -> "Stranger"
        }
        val items = searchDomain(seed)
        return newHomePageResponse(request.name, items, false)
    }

    override suspend fun search(query: String, page: Int): SearchResponseList? {
        if (page > 1) return newSearchResponseList(emptyList(), false)
        val items = searchDomain(query)
        return newSearchResponseList(items, false)
    }

    override suspend fun load(url: String): LoadResponse? {
        val base = mainUrl
        val contentId = url.substringAfterLast("/").substringBefore("|").trim()
        if (contentId.isBlank()) return null

        val cookies = ensureSession(base)
        val ts = System.currentTimeMillis() / 1000
        val res = app.get(
            "$base/tv/post.php?id=$contentId&t=$ts",
            headers = mapOf("X-Requested-With" to "XMLHttpRequest"),
            referer = "$base/home",
            cookies = cookies,
            timeout = 12L
        )
        val root = JSONObject(res.text)
        val title = root.optString("title").ifBlank { "NetflixMirror Title" }
        val desc = root.optString("desc").ifBlank { null }
        val year = root.optString("year").toIntOrNull()
        val poster = "https://imgcdn.media/poster/v/$contentId.jpg"
        val backdrop = "https://imgcdn.media/poster/h/$contentId.jpg"
        val epArray = root.optJSONArray("episodes")

        if (epArray != null && epArray.length() > 0) {
            val eps = mutableListOf<Episode>()
            for (i in 0 until epArray.length()) {
                val ep = epArray.optJSONObject(i) ?: continue
                val epId = ep.optString("id").trim()
                if (epId.isBlank()) continue
                val epTitle = ep.optString("t").trim().ifBlank { "Episode ${i + 1}" }
                val sNum = Regex("""\d+""").find(ep.optString("s"))?.value?.toIntOrNull() ?: 1
                val eNum = Regex("""\d+""").find(ep.optString("ep"))?.value?.toIntOrNull() ?: (i + 1)
                eps += newEpisode("$base|$epId|$epTitle", {
                    this.name = epTitle
                    this.season = sNum
                    this.episode = eNum
                }, fix = false)
            }
            if (eps.isNotEmpty()) {
                return newTvSeriesLoadResponse(title, url, TvType.TvSeries, eps) {
                    posterUrl = poster
                    backgroundPosterUrl = backdrop
                    plot = desc
                    this.year = year
                }
            }
        }

        return newMovieLoadResponse(title, url, TvType.Movie, "$base|$contentId|$title") {
            posterUrl = poster
            backgroundPosterUrl = backdrop
            plot = desc
            this.year = year
        }
    }

    override suspend fun loadLinks(
        data: String,
        isCasting: Boolean,
        subtitleCallback: (SubtitleFile) -> Unit,
        callback: (ExtractorLink) -> Unit
    ): Boolean {
        val parts = data.split("|")
        val base = parts.getOrNull(0)?.takeIf { it.startsWith("http") } ?: mainUrl
        val id = parts.getOrNull(1)?.trim().orEmpty()
        val title = parts.getOrNull(2)?.trim().orEmpty()
        if (id.isBlank()) return false

        val cookies = ensureSession(base)
        val ts = System.currentTimeMillis() / 1000
        val res = app.get(
            "$base/tv/playlist.php?id=$id&t=${URLEncoder.encode(title, "UTF-8")}&tm=$ts",
            headers = mapOf("Origin" to base, "X-Requested-With" to "XMLHttpRequest"),
            referer = "$base/home",
            cookies = cookies,
            timeout = 12L
        )
        val arr = JSONArray(res.text)
        val sources = arr.optJSONObject(0)?.optJSONArray("sources") ?: return false
        var count = 0
        for (i in 0 until sources.length()) {
            val srcObj = sources.optJSONObject(i) ?: continue
            val rawFile = srcObj.optString("file").trim()
            if (rawFile.isBlank()) continue
            val streamUrl = if (rawFile.startsWith("http")) rawFile else "${base.trimEnd('/')}/${rawFile.trimStart('/')}"
            val label = srcObj.optString("label", "Auto").trim()
            val qualityInt = when {
                label.contains("2160") || label.contains("4k", true) -> Qualities.P2160.value
                label.contains("1080") -> Qualities.P1080.value
                label.contains("720") -> Qualities.P720.value
                label.contains("480") -> Qualities.P480.value
                else -> Qualities.P1080.value
            }
            val linkType = if (streamUrl.contains(".m3u8", true)) ExtractorLinkType.M3U8 else ExtractorLinkType.VIDEO
            callback(
                newExtractorLink(name, "NetflixMirror $label", streamUrl, linkType) {
                    this.referer = "$base/"
                    this.quality = qualityInt
                    this.headers = mapOf("Referer" to "$base/", "Origin" to base)
                }
            )
            count++
        }
        return count > 0
    }
}
