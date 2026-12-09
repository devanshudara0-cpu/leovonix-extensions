package com.leovonix.core

import android.content.Context

class LeoApp {
    companion object {
        var context: Context? = null
        fun <T> setKey(path: String, value: T) {}
        fun <T> setKey(folder: String, path: String, value: T) {}
        fun <T : Any> getKey(path: String): T? = null
        fun <T : Any> getKey(path: String, defVal: T?): T? = defVal
        fun <T : Any> getKey(folder: String, path: String): T? = null
        fun <T : Any> getKey(folder: String, path: String, defVal: T?): T? = defVal
        fun removeKey(path: String) {}
        fun removeKey(folder: String, path: String) {}
    }
}
