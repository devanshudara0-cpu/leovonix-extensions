package com.leovonix.cinestream

import android.content.Context
import com.lagradost.api.Log
import com.lagradost.cloudstream3.*
import com.lagradost.cloudstream3.plugins.CloudstreamPlugin
import com.lagradost.cloudstream3.plugins.Plugin
import com.lagradost.cloudstream3.utils.ExtractorLink
import com.lagradost.cloudstream3.utils.loadExtractor
import com.lagradost.cloudstream3.utils.newExtractorLink
import org.json.JSONObject
import java.net.URLEncoder

@CloudstreamPlugin
class CineStreamPlugin : Plugin() {
    override fun load(context: Context) {
        registerMainAPI(CineStreamProvider())
    }
}

class CineStreamProvider : MainAPI() {
    override var mainUrl = "https://v3-cinemeta.strem.io"
    override var name = "CineStream"
    override var lang = "en"
    override val hasMainPage = true
    override val supportedTypes = setOf(TvType.Movie, TvType.TvSeries, TvType.Anime)

    override val mainPage = mainPageOf(
        "movie/top" to "Trending Movies",
        "series/top" to "Trending Series"
    )

    private fun parseCatalog(json: String, type: String): List<SearchResponse> {
        val root = JSONObject(json)
        val metas = root.optJSONArray("metas") ?: return emptyList()
        val list = mutableListOf<SearchResponse>()
        for (i in 0 until metas.length()) {
            val meta = metas.optJSONObject(i) ?: continue
            val id = meta.optString("id").trim()
            val title = meta.optString("name").trim()
            if (id.isBlank() || title.isBlank()) continue
            val poster = meta.optString("poster").trim().ifBlank { null }
            val rating = meta.optString("imdbRating").toDoubleOrNull()
            val year = Regex("""\b(19\d\d|20\d\d)\b""").find(meta.optString("releaseInfo"))?.value?.toIntOrNull()
            val detailUrl = "$mainUrl/meta/$type/$id.json"
            if (type == "series") {
                list += newTvSeriesSearchResponse(title, detailUrl, TvType.TvSeries, fix = false) {
                    posterUrl = poster
                    this.year = year
                    this.score = Score.from10(rating)
                }
            } else {
                list += newMovieSearchResponse(title, detailUrl, TvType.Movie, fix = false) {
                    posterUrl = poster
                    this.year = year
                    this.score = Score.from10(rating)
                }
            }
        }
        return list
    }

    override suspend fun getMainPage(page: Int, request: MainPageRequest): HomePageResponse {
        val type = request.data.substringBefore("/")
        val url = "$mainUrl/catalog/${request.data}.json"
        return runCatching {
            val res = app.get(url, timeout = 10L)
            val items = parseCatalog(res.text, type)
            newHomePageResponse(request.name, items, false)
        }.getOrElse {
            newHomePageResponse(request.name, emptyList(), false)
        }
    }

    override suspend fun search(query: String, page: Int): SearchResponseList? {
        if (page > 1) return newSearchResponseList(emptyList(), false)
        val q = URLEncoder.encode(query.trim(), "UTF-8")
        val combined = mutableListOf<SearchResponse>()
        for (type in listOf("movie", "series")) {
            runCatching {
                val res = app.get("$mainUrl/catalog/$type/top/search=$q.json", timeout = 10L)
                combined += parseCatalog(res.text, type)
            }.onFailure { Log.w("CineStream", "Catalog $type search failed: ${it.message}") }
        }
        return newSearchResponseList(combined, false)
    }

    override suspend fun load(url: String): LoadResponse? {
        val metaUrl = if (url.startsWith("http")) url else "$mainUrl/meta/movie/$url.json"
        val res = app.get(metaUrl, timeout = 10L)
        val meta = JSONObject(res.text).optJSONObject("meta") ?: return null
        val id = meta.optString("id").trim()
        val type = meta.optString("type", "movie")
        val title = meta.optString("name", "CineStream Title")
        val poster = meta.optString("poster").ifBlank { null }
        val backdrop = meta.optString("background").ifBlank { poster }
        val desc = meta.optString("description").ifBlank { null }
        val rating = meta.optString("imdbRating").toDoubleOrNull()
        val year = Regex("""\b(19\d\d|20\d\d)\b""").find(meta.optString("releaseInfo"))?.value?.toIntOrNull()
        val genres = mutableListOf<String>()
        meta.optJSONArray("genres")?.let { arr ->
            for (i in 0 until arr.length()) genres.add(arr.optString(i))
        }

        if (type == "series") {
            val videos = meta.optJSONArray("videos")
            val episodes = mutableListOf<Episode>()
            if (videos != null) {
                for (i in 0 until videos.length()) {
                    val v = videos.optJSONObject(i) ?: continue
                    val season = v.optInt("season", 1)
                    val ep = v.optInt("episode", i + 1)
                    if (season <= 0) continue
                    val epTitle = v.optString("title").ifBlank { v.optString("name") }.ifBlank { "Episode $ep" }
                    val thumb = v.optString("thumbnail").ifBlank { null }
                    episodes += newEpisode("series|$id|$season|$ep", {
                        this.name = epTitle
                        this.season = season
                        this.episode = ep
                        this.posterUrl = thumb
                    }, fix = false)
                }
            }
            return newTvSeriesLoadResponse(title, metaUrl, TvType.TvSeries, episodes) {
                posterUrl = poster
                backgroundPosterUrl = backdrop
                plot = desc
                this.year = year
                this.score = Score.from10(rating)
                this.tags = genres
            }
        }

        return newMovieLoadResponse(title, metaUrl, TvType.Movie, "movie|$id") {
            posterUrl = poster
            backgroundPosterUrl = backdrop
            plot = desc
            this.year = year
            this.score = Score.from10(rating)
            this.tags = genres
        }
    }

    override suspend fun loadLinks(
        data: String,
        isCasting: Boolean,
        subtitleCallback: (SubtitleFile) -> Unit,
        callback: (ExtractorLink) -> Unit
    ): Boolean {
        val parts = data.split("|")
        val type = parts.getOrNull(0) ?: "movie"
        val id = parts.getOrNull(1)?.takeIf { it.isNotBlank() } ?: return false
        val season = parts.getOrNull(2)?.toIntOrNull() ?: 1
        val ep = parts.getOrNull(3)?.toIntOrNull() ?: 1

        val embeds = if (type == "series") {
            listOf(
                "https://vidsrc.cc/v2/embed/tv/$id/$season/$ep",
                "https://vidsrc.to/embed/tv/$id/$season/$ep",
                "https://multiembed.mov/?video_id=$id&s=$season&e=$ep"
            )
        } else {
            listOf(
                "https://vidsrc.cc/v2/embed/movie/$id",
                "https://vidsrc.to/embed/movie/$id",
                "https://multiembed.mov/?video_id=$id"
            )
        }

        var found = false
        for (embed in embeds) {
            runCatching {
                if (loadExtractor(embed, embed, subtitleCallback, callback)) found = true
                val doc = app.get(embed, referer = embed, timeout = 10L).document
                for (iframe in doc.select("iframe[src]")) {
                    val src = iframe.attr("src").trim()
                    if (src.startsWith("http") && loadExtractor(src, embed, subtitleCallback, callback)) {
                        found = true
                    }
                }
                val direct = Regex("""["'](https?://[^"']+\.(?:m3u8|mp4)[^"']*)["']""").find(doc.html())?.groupValues?.get(1)
                if (!direct.isNullOrBlank()) {
                    callback(newExtractorLink(name, name, direct) { this.referer = embed })
                    found = true
                }
            }
        }
        return found
    }
}
