package com.leovonix.extensions.moviesdrive

import com.leovonix.core.plugins.LeoPlugin
import com.leovonix.core.plugins.Plugin
import android.content.Context

@LeoPlugin
class MoviesDrive: Plugin() {
    override fun load(context: Context) {
        // All providers should be added in this manner. Please don't edit the providers list directly.
        registerMainAPI(MoviesDriveProvider())
        registerExtractorAPI(HubCloud())
        registerExtractorAPI(GDLink())
        registerExtractorAPI(GDFlixApp())
        registerExtractorAPI(GdFlix1())
        registerExtractorAPI(GdFlix2())
        registerExtractorAPI(GDFlixNet())
        registerExtractorAPI(GDFlix())
    }
}
