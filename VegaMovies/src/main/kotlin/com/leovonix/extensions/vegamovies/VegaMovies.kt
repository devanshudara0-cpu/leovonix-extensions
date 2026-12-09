package com.leovonix.extensions.vegamovies

import com.leovonix.core.plugins.LeoPlugin
import com.leovonix.core.plugins.Plugin
import android.content.Context

@LeoPlugin
class VegaMovies: Plugin() {
    override fun load(context: Context) {
        // All providers should be added in this manner. Please don't edit the providers list directly.
        registerMainAPI(VegaMoviesProvider())
        registerMainAPI(RogmoviesProvider())
        registerExtractorAPI(VCloud())
    }
}
