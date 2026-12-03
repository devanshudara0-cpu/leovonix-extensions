package com.leovonix.core.plugins

import android.content.Context
import android.content.res.Resources
import com.leovonix.core.MainAPI

@Target(AnnotationTarget.CLASS)
@Retention(AnnotationRetention.RUNTIME)
annotation class LeoPlugin

abstract class BasePlugin {
    var filename: String? = null
    fun registerMainAPI(element: MainAPI) {}
    fun registerExtractorAPI(element: com.leovonix.core.utils.ExtractorApi) {}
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
