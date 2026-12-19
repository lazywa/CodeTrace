package com.codetrace.mobile

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.net.http.SslError
import android.os.Bundle
import android.webkit.SslErrorHandler
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import java.io.File
import java.io.FileOutputStream
import java.net.ServerSocket
import java.util.zip.ZipInputStream

class MainActivity : Activity() {

    private lateinit var web: WebView
    private var server: LocalServer? = null
    private var port = 8787

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        ensureData()
        U.testdataDir(this).mkdirs()
        port = freePort()
        server = LocalServer(this, assets, port)
        server?.start()

        web = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#f8fafc"))
            settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                databaseEnabled = true
                allowFileAccess = true
                allowContentAccess = true
                cacheMode = WebSettings.LOAD_NO_CACHE
                javaScriptCanOpenWindowsAutomatically = false
                mediaPlaybackRequiresUserGesture = true
                userAgentString = "$userAgentString CodeTraceMobile/0.1.0"
            }
            addJavascriptInterface(Bridge(this@MainActivity), "AndroidBridge")
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                    val url = request?.url?.toString() ?: return false
                    if (url.startsWith("http://127.0.0.1:$port/")) return false
                    return try {
                        startActivity(Intent(Intent.ACTION_VIEW, android.net.Uri.parse(url)))
                        true
                    } catch (_: Exception) { true }
                }

                override fun onReceivedSslError(view: WebView?, handler: SslErrorHandler?, error: SslError?) {
                    handler?.cancel()
                }
            }
            webChromeClient = WebChromeClient()
        }
        setContentView(web)
        web.loadUrl("http://127.0.0.1:$port/")
    }

    /** 首次安装时把桌面端整理好的数据解到应用私有目录，之后只认这里的数据。 */
    private fun ensureData() {
        val dir = U.dataDir(this)
        if (File(dir, "submissions-repo/.git").exists()) return
        dir.mkdirs()
        try {
            assets.open("initial-data.zip").use { input ->
                ZipInputStream(input).use { zip ->
                    var entry = zip.nextEntry
                    while (entry != null) {
                        val target = File(dir, entry.name)
                        if (target.canonicalPath.startsWith(dir.canonicalPath)) {
                            if (entry.isDirectory) {
                                target.mkdirs()
                            } else {
                                target.parentFile?.mkdirs()
                                FileOutputStream(target).use { zip.copyTo(it) }
                            }
                        }
                        zip.closeEntry()
                        entry = zip.nextEntry
                    }
                }
            }
        } catch (_: Exception) { }
    }

    private fun freePort(): Int {
        for (candidate in 8787..8792) {
            try {
                ServerSocket(candidate, 1, java.net.InetAddress.getByName("127.0.0.1")).use { return candidate }
            } catch (_: Exception) { }
        }
        return 8787
    }

    fun openSettings() {
        startActivity(Intent(this, SettingsActivity::class.java))
    }

    fun reloadPage() {
        web.loadUrl("http://127.0.0.1:$port/")
    }

    override fun onBackPressed() {
        if (web.canGoBack()) web.goBack() else super.onBackPressed()
    }

    override fun onDestroy() {
        server?.stopServer()
        super.onDestroy()
    }
}
