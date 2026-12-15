package com.leovonix.extensions.moviesmod

import com.leovonix.core.*
import com.leovonix.core.utils.*
import org.jsoup.nodes.Element
import org.jsoup.select.Elements
import kotlinx.coroutines.runBlocking
import org.json.JSONObject

class TopmoviesProvider : MoviesmodProvider() { // all providers must be an instance of MainAPI
    override var mainUrl = "https://moviesmod.free"
    override var name = "TopMovies"
    override val hasMainPage = true
    override var lang = "hi"
    override val hasDownloadSupport = true
    override val supportedTypes = setOf(
        TvType.Movie,
        TvType.TvSeries
    )

    init {
        runBlocking {
            fetchDomain()?.let { mainUrl = it }
        }
    }

    companion object {
        @Volatile
        private var cachedUrl: String? = null

        private fun fetchDomain(): String? = cachedUrl ?: runBlocking {
            for (endpoint in listOf(
                "https://raw.githubusercontent.com/devanshudara0-cpu/leovonix-extensions/main/domains.json",
                "https://cdn.jsdelivr.net/gh/devanshudara0-cpu/leovonix-extensions@main/domains.json"
            )) {
                try {
                    val jsonObject = JSONObject(app.get(endpoint).text)
                    val url = jsonObject.optString("topmovies").ifBlank { jsonObject.optString("topMovies") }.trim()
                    if (url.startsWith("http")) {
                        cachedUrl = url
                        return@runBlocking url
                    }
                } catch (_: Exception) { }
            }
            null
        }
    }

    override val mainPage = mainPageOf(
        "/page/" to "Home",
        "/web-series/page/" to "Latest Web Series",
        "/movies/hindi-movies/page/" to "Latest Hindi Movies",
    )
}
