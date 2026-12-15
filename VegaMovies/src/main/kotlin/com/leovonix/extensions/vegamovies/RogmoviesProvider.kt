package com.leovonix.extensions.vegamovies

import com.leovonix.core.*
import com.leovonix.core.utils.*
import org.json.JSONObject
import kotlinx.coroutines.runBlocking

class RogmoviesProvider : VegaMoviesProvider() { // all providers must be an instance of MainAPI
    override var mainUrl = "https://vegamoviez.cv"
    override var name = "Rogmovies"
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
                    val url = jsonObject.optString("rogmovies").trim()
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
        "$mainUrl/page/%d/" to "Home",
        "$mainUrl/category/web-series/netflix/page/%d/" to "Netflix",
        "$mainUrl/category/web-series/disney-plus-hotstar/page/%d/" to "Disney Plus Hotstar",
        "$mainUrl/category/web-series/amazon-prime-video/page/%d/" to "Amazon Prime",
        "$mainUrl/category/web-series/mx-original/page/%d/" to "MX Original",
    )
}
