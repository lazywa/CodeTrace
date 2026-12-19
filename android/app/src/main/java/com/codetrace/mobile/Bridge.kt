package com.codetrace.mobile

import android.webkit.JavascriptInterface

/** 供前端小工具调用的桥：只暴露连接设置，不碰业务数据。 */
class Bridge(private val activity: MainActivity) {

    @JavascriptInterface
    fun openSettings() = activity.runOnUiThread { activity.openSettings() }

    @JavascriptInterface
    fun getMode(): String = Prefs.mode(activity)

    @JavascriptInterface
    fun getHost(): String = Prefs.host(activity)

    @JavascriptInterface
    fun version(): String = "0.1.0"

    @JavascriptInterface
    fun reload() = activity.runOnUiThread { activity.reloadPage() }
}
