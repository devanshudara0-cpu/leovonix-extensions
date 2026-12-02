package com.lagradost.nicehttp

import okhttp3.Interceptor
import okhttp3.RequestBody
import org.jsoup.Jsoup
import org.jsoup.nodes.Document
import java.util.concurrent.TimeUnit
import kotlin.reflect.KClass

interface ResponseParser {
    fun <T : Any> parse(text: String, kClass: KClass<T>): T
    fun <T : Any> parseSafe(text: String, kClass: KClass<T>): T?
    fun writeValueAsString(obj: Any): String
}

class NiceResponse(
    val code: Int = 200,
    val text: String = "",
    val url: String = "",
    val cookies: Map<String, String> = emptyMap(),
    val parser: ResponseParser? = null
) {
    val document: Document
        get() = Jsoup.parse(text, url)
}

open class Requests(
    var baseClient: Any? = null,
    var responseParser: ResponseParser? = null,
    var defaultHeaders: Map<String, String> = emptyMap(),
    var defaultTimeOut: Long = 0L
) {
    suspend fun get(
        url: String,
        headers: Map<String, String> = mapOf(),
        referer: String? = null,
        params: Map<String, String> = mapOf(),
        cookies: Map<String, String> = mapOf(),
        allowRedirects: Boolean = true,
        cacheTime: Int = 0,
        cacheUnit: TimeUnit = TimeUnit.MINUTES,
        timeout: Long = defaultTimeOut,
        interceptor: Interceptor? = null,
        verify: Boolean = true,
        responseParser: ResponseParser? = this.responseParser,
    ): NiceResponse = NiceResponse()

    suspend fun post(
        url: String,
        headers: Map<String, String> = mapOf(),
        referer: String? = null,
        params: Map<String, String> = mapOf(),
        cookies: Map<String, String> = mapOf(),
        data: Map<String, String> = mapOf(),
        files: List<Any> = listOf(),
        json: Any? = null,
        requestBody: RequestBody? = null,
        allowRedirects: Boolean = true,
        cacheTime: Int = 0,
        cacheUnit: TimeUnit = TimeUnit.MINUTES,
        timeout: Long = defaultTimeOut,
        interceptor: Interceptor? = null,
        verify: Boolean = true,
        responseParser: ResponseParser? = this.responseParser,
    ): NiceResponse = NiceResponse()
}
