package com.codetrace.mobile

import android.app.Activity
import android.content.Context
import android.graphics.Color
import android.os.Build
import android.view.View
import android.view.WindowManager
import androidx.core.graphics.Insets
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId

/** 小工具：JSON、路径、时间、SHA-1。不依赖第三方库，便于离线构建。 */
object U {

    fun dataDir(ctx: Context): File = File(ctx.filesDir, "codetrace/data")
    fun repoDir(ctx: Context): File = File(dataDir(ctx), "submissions-repo")
    fun dbFile(ctx: Context): File = File(dataDir(ctx), "index/index.sqlite")
    fun testdataDir(ctx: Context): File = File(dataDir(ctx), "testdata")

    fun obj(vararg pairs: Pair<String, Any?>): JSONObject {
        val out = JSONObject()
        for ((k, v) in pairs) {
            when (v) {
                null -> out.put(k, JSONObject.NULL)
                (v === JSONObject.NULL) -> out.put(k, JSONObject.NULL)
                is JSONObject, is JSONArray, is String, is Number, is Boolean -> out.put(k, v)
                else -> out.put(k, v.toString())
            }
        }
        return out
    }

    fun obj(text: String?): JSONObject = try {
        if (text.isNullOrBlank()) JSONObject() else JSONObject(text)
    } catch (_: Exception) {
        JSONObject()
    }

    fun array(text: String?): JSONArray = try {
        if (text.isNullOrBlank()) JSONArray() else JSONArray(text)
    } catch (_: Exception) {
        JSONArray()
    }

    fun strings(array: JSONArray): List<String> = (0 until array.length()).map { array.optString(it) }

    fun sha1(bytes: ByteArray): ByteArray = MessageDigest.getInstance("SHA-1").digest(bytes)

    fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it) }

    fun unhex(text: String): ByteArray {
        val out = ByteArray(text.length / 2)
        for (i in out.indices) {
            out[i] = text.substring(i * 2, i * 2 + 2).toInt(16).toByte()
        }
        return out
    }

    fun parseIso(text: String?): OffsetDateTime {
        val raw = text?.trim().orEmpty()
        if (raw.isEmpty()) return OffsetDateTime.now()
        try {
            return OffsetDateTime.parse(if (raw.endsWith("Z")) raw.replace("Z", "+00:00") else raw)
        } catch (_: Exception) {
            // 常见格式：2025-01-10T12:30:00 或 2025-01-10 12:30:00
            val normalized = raw.replace(' ', 'T').substring(0, minOf(19, raw.length))
            return try {
                LocalDateTime.parse(normalized).atZone(ZoneId.systemDefault()).toOffsetDateTime()
            } catch (_: Exception) {
                OffsetDateTime.now()
            }
        }
    }

    fun iso(text: String?): String = parseIso(text).toString()

    /** Git 提交时间格式：<epoch> <+HHMM>。 */
    fun gitDate(isoText: String?): Pair<Long, String> {
        val dt = parseIso(isoText)
        val offset = dt.offset.totalSeconds
        val sign = if (offset < 0) '-' else '+'
        val abs = kotlin.math.abs(offset)
        return Pair(dt.toEpochSecond(), "%c%02d%02d".format(sign, abs / 3600, (abs % 3600) / 60))
    }

    fun nowIso(): String = OffsetDateTime.now().toString()

    fun safeName(value: String?, fallback: String = "unknown"): String {
        val cleaned = (value ?: "").trim().replace(Regex("[^\\w.\\-]+"), "_").trim(*"._-".toCharArray())
        return (if (cleaned.isEmpty()) fallback else cleaned).take(80)
    }

    fun nativeTail(id: String): String = id.substringAfterLast(':')

    fun normalizePlatform(value: String?): String = when ((value ?: "").trim().lowercase()) {
        "cf", "codeforces.com" -> "codeforces"
        "luogu.com.cn", "www.luogu.com.cn" -> "luogu"
        else -> (value ?: "").trim().lowercase()
    }

    fun canonicalId(platform: String, native: String, given: String = ""): String {
        val p = normalizePlatform(platform)
        val prefix = if (p == "codeforces") "cf" else p
        if (given.contains(":")) {
            val head = normalizePlatform(given.substringBefore(":"))
            if (head == p) return "$prefix:${given.substringAfterLast(':')}"
            return given
        }
        return "$prefix:$native"
    }
}

/**
 * 全面屏 / 打孔屏安全区适配。
 *
 * Android 15（targetSdk 35）强制开启 edge-to-edge，WebView 会铺到状态栏、挖孔和导航栏下面，
 * 导致顶部标题被状态栏/挖孔挡住、底部内容被手势条盖住。这里显式声明绘制到挖孔区域，
 * 再把 systemBars + displayCutout（以及可选输入法）的安全区作为容器内边距，保证内容完整可见。
 */
object SafeArea {
    fun apply(activity: Activity, content: View, includeIme: Boolean = false) {
        val window = activity.window
        // Android 8.0 以下没有暗色导航栏图标，保持系统默认的非全面屏布局即可。
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return

        WindowCompat.setDecorFitsSystemWindows(window, false)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            val attrs = window.attributes
            attrs.layoutInDisplayCutoutMode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
            } else {
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            }
            window.attributes = attrs
        }

        @Suppress("DEPRECATION")
        window.statusBarColor = Color.TRANSPARENT
        @Suppress("DEPRECATION")
        window.navigationBarColor = Color.TRANSPARENT

        val controller = WindowCompat.getInsetsController(window, content)
        controller.isAppearanceLightStatusBars = true
        controller.isAppearanceLightNavigationBars = true

        ViewCompat.setOnApplyWindowInsetsListener(content) { view, windowInsets ->
            val safe = windowInsets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            )
            val ime = if (includeIme) {
                windowInsets.getInsets(WindowInsetsCompat.Type.ime())
            } else {
                Insets.NONE
            }
            view.setPadding(
                maxOf(safe.left, ime.left),
                maxOf(safe.top, ime.top),
                maxOf(safe.right, ime.right),
                maxOf(safe.bottom, ime.bottom)
            )
            WindowInsetsCompat.CONSUMED
        }
        ViewCompat.requestApplyInsets(content)
    }
}

object Prefs {
    private const val NAME = "codetrace"
    fun mode(ctx: Context): String =
        ctx.getSharedPreferences(NAME, 0).getString("mode", "local") ?: "local"
    fun host(ctx: Context): String =
        ctx.getSharedPreferences(NAME, 0).getString("host", "") ?: ""
    fun save(ctx: Context, mode: String, host: String) {
        ctx.getSharedPreferences(NAME, 0).edit()
            .putString("mode", mode).putString("host", host.trim()).apply()
    }
}
