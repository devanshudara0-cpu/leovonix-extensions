package com.leovonix.extensions.bollyflix

import com.leovonix.core.plugins.LeoPlugin
import com.leovonix.core.plugins.Plugin
import android.content.Context

@LeoPlugin
class Bollyflix: Plugin() {
    override fun load(context: Context) {
        // All providers should be added in this manner. Please don't edit the providers list directly.
        registerMainAPI(BollyflixProvider())
        registerExtractorAPI(GDLink())
        registerExtractorAPI(GDFlixApp())
        registerExtractorAPI(GdFlix1())
        registerExtractorAPI(GdFlix2())
        registerExtractorAPI(GDFlixNet())
        registerExtractorAPI(GDFlix())
        registerExtractorAPI(fastdlserver())
    }
}