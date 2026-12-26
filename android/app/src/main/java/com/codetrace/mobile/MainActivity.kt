package com.codetrace.mobile

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Color
import android.net.http.SslError
import android.os.Bundle
import android.view.ViewGroup
import android.webkit.SslErrorHandler
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import androidx.core.view.ViewCompat
import java.io.File
import java.io.FileOutputStream
import java.net.ServerSocket
import java.util.zip.ZipInputStream

class MainActivity : Activity() {

    private lateinit var web: WebView
    private lateinit var root: FrameLayout
    private var server: LocalServer? = null
    private var port = 8787

    companion object {
        private const val VERSION_NAME = "1.0.2"

        /**
         * 1.0.0 安装包误把个人数据快照打进了 assets/initial-data.zip。
         * 仅当本地仓库仍是那份快照的原封 HEAD 时才清理，用户已同步/修改过的数据不会被删。
         */
        private const val LEGACY_BUNDLED_HEAD = "df995190433d080b58f488017cccac4f472f0e09"
    }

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
                userAgentString = "$userAgentString CodeTraceMobile/$VERSION_NAME"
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
        // 白底容器承接状态栏/挖孔/导航栏区域，WebView 只占安全区，避免打孔屏遮挡内容。
        root = FrameLayout(this).apply {
            setBackgroundColor(Color.WHITE)
            addView(web, FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            ))
        }
        setContentView(root)
        SafeArea.apply(this, root)
        web.loadUrl("http://127.0.0.1:$port/")
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        // 横竖屏切换时挖孔位置会变，重新分发一次安全区。
        if (::root.isInitialized) ViewCompat.requestApplyInsets(root)
    }

    /** 清理 1.0.0 升级上来的旧内置快照（仅在本地仓库原封未动时生效）。 */
    private fun dropLegacyBundledSnapshot(dir: File) {
        if (!dir.exists()) return
        val gitDir = File(dir, "submissions-repo/.git")
        val refFile = File(gitDir, "refs/heads/master")
        val packedFile = File(gitDir, "packed-refs")
        val head = when {
            refFile.exists() -> refFile.readText().trim()
            packedFile.exists() -> packedFile.readLines()
                .firstOrNull { it.endsWith(" refs/heads/master") }
                ?.substringBefore(' ')?.trim()
            else -> null
        }
        if (head == LEGACY_BUNDLED_HEAD) {
            try { dir.deleteRecursively() } catch (_: Exception) { }
        }
    }

    /** 首次安装时只解出空仓库骨架；历史提交由用户同步或导入 zip 获得。 */
    private fun ensureData() {
        val dir = U.dataDir(this)
        dropLegacyBundledSnapshot(dir)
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
