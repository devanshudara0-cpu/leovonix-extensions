package com.lagradost.api

object Log {
    fun d(tag: String, message: String) {}
    fun i(tag: String, message: String) {}
    fun w(tag: String, message: String) {}
    fun e(tag: String, message: String) {}
    fun e(tag: String, message: String, throwable: Throwable) {}
}
