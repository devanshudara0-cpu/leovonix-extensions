package com.lagradost.cloudstream3.plugins

import android.content.Context
import android.content.res.Resources
import com.lagradost.cloudstream3.MainAPI

@Target(AnnotationTarget.CLASS)
@Retention(AnnotationRetention.RUNTIME)
annotation class CloudstreamPlugin

abstract class BasePlugin {
    var filename: String? = null
    fun registerMainAPI(element: MainAPI) {}
    fun registerExtractorAPI(element: com.lagradost.cloudstream3.utils.ExtractorApi) {}
    open fun beforeUnload() {}
    open fun load() {}
}

abstract class Plugin : BasePlugin() {
    open fun load(context: Context) {
        load()
    }
    var resources: Resources? = null
    var openSettings: ((context: Context) -> Unit)? = null
}
