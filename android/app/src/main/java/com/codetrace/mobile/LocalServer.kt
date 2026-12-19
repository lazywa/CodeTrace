package com.codetrace.mobile

import android.content.Context
import android.content.res.AssetManager
import java.io.ByteArrayOutputStream
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.ServerSocket
import java.net.URL
import java.net.URLDecoder
import java.util.concurrent.atomic.AtomicBoolean

/**
 * 应用内本地 HTTP 服务：WebView 仍访问 127.0.0.1:8787，前端代码一行不用改。
 * 连接电脑模式下 api 路径直接代理到电脑；本地模式下交给 LocalApi 处理。
 */
class LocalServer(
    private val ctx: Context,
    private val assets: AssetManager,
    private val port: Int
) : Thread("codetrace-http") {

    private val api = LocalApi(ctx)
    private val running = AtomicBoolean(true)
    private var server: ServerSocket? = null

    fun stopServer() {
        running.set(false)
        try { server?.close() } catch (_: Exception) { }
    }

    override fun run() {
        try {
            server = ServerSocket(port, 32, InetAddress.getByName("127.0.0.1"))
            while (running.get()) {
                val socket = try { server!!.accept() } catch (_: Exception) { break }
                Thread { handle(socket) }.start()
            }
        } catch (_: Exception) { }
    }

    private data class Request(val method: String, val path: String, val query: Map<String, String>, val body: String)

    private fun handle(socket: java.net.Socket) {
        try {
            val input = socket.getInputStream()
            // 逐字节读取请求头，避免 BufferedReader 预读把 POST body 吞掉。
            val headerBytes = ByteArrayOutputStream()
            var tail = 0
            var seen = 0
            while (true) {
                val one = input.read()
                if (one < 0) return
                headerBytes.write(one)
                tail = ((tail shl 8) or one) and 0xffffffff.toInt()
                seen++
                if (seen >= 4 && tail == 0x0d0a0d0a) break
            }
            val lines = String(headerBytes.toByteArray(), Charsets.UTF_8).split("\r\n")
            val first = lines.firstOrNull() ?: return
            val parts = first.split(" ")
            if (parts.size < 2) return
            val method = parts[0]
            val uri = parts[1]
            var length = 0
            for (line in lines.drop(1)) {
                if (line.startsWith("Content-Length:", true)) {
                    length = line.substringAfter(':').trim().toIntOrNull() ?: 0
                }
            }
            val body = if (length > 0) {
                val buffer = ByteArray(length)
                var read = 0
                while (read < length) {
                    val n = socket.getInputStream().read(buffer, read, length - read)
                    if (n <= 0) break
                    read += n
                }
                String(buffer, 0, read, Charsets.UTF_8)
            } else ""

            val rawPath = uri.substringBefore('?')
            val query = mutableMapOf<String, String>()
            if ('?' in uri) {
                uri.substringAfter('?').split('&').forEach { pair ->
                    if (pair.isEmpty()) return@forEach
                    val k = URLDecoder.decode(pair.substringBefore('='), "UTF-8")
                    val v = URLDecoder.decode(pair.substringAfter('=', ""), "UTF-8")
                    query[k] = v
                }
            }
            val request = Request(method, rawPath, query, body)
            val response: Resp = when {
                method == "OPTIONS" -> Resp(204, "", "text/plain; charset=utf-8")
                rawPath.startsWith("/api/") -> {
                    val r = if (Prefs.mode(ctx) == "remote" && Prefs.host(ctx).isNotBlank()) {
                        proxy(request)
                    } else {
                        val local = api.dispatch(method, rawPath, query, body)
                        Resp(local.status, local.body, local.contentType)
                    }
                    r
                }
                else -> static(rawPath)
            }
            send(socket, response)
        } catch (e: Exception) {
            try {
                send(socket, Resp(500, U.obj("detail" to (e.message ?: "本地服务错误")).toString()))
            } catch (_: Exception) { }
        } finally {
            try { socket.close() } catch (_: Exception) { }
        }
    }

    private data class Resp(
        val status: Int,
        val body: String,
        val contentType: String = "application/json; charset=utf-8"
    )

    private fun static(path: String): Resp {
        val clean = path.trimStart('/').ifEmpty { "index.html" }
        if (clean.contains("..")) return Resp(403, "forbidden", "text/plain; charset=utf-8")
        val asset = "www/$clean"
        return try {
            val bytes = assets.open(asset).use { it.readBytes() }
            val type = when (clean.substringAfterLast('.', "").lowercase()) {
                "html" -> "text/html; charset=utf-8"
                "js" -> "application/javascript; charset=utf-8"
                "css" -> "text/css; charset=utf-8"
                "json" -> "application/json; charset=utf-8"
                else -> "application/octet-stream"
            }
            Resp(200, String(bytes, Charsets.UTF_8), type)
        } catch (_: Exception) {
            Resp(404, "not found", "text/plain; charset=utf-8")
        }
    }

    private fun proxy(req: Request): Resp {
        var host = Prefs.host(ctx).trim()
        if (host.isEmpty()) throw IllegalStateException("未配置电脑地址")
        if (!host.contains(':')) host += ":8787"
        val query = req.query.entries.joinToString("&") { (k, v) -> "$k=$v" }
        val target = "http://$host${req.path}" + (if (query.isEmpty()) "" else "?$query")
        val conn = URL(target).openConnection() as HttpURLConnection
        conn.requestMethod = req.method
        conn.connectTimeout = 15000
        conn.readTimeout = 300000
        conn.doInput = true
        if (req.method in setOf("POST", "PUT", "PATCH")) {
            conn.doOutput = true
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
            conn.outputStream.use { it.write(req.body.toByteArray(Charsets.UTF_8)) }
        }
        val status = conn.responseCode
        val stream = if (status in 200..299) conn.inputStream else conn.errorStream
        val bytes = stream?.readBytes() ?: ByteArray(0)
        val type = conn.contentType ?: "application/json; charset=utf-8"
        return Resp(status, String(bytes, Charsets.UTF_8), type)
    }

    private fun send(socket: java.net.Socket, response: Resp) {
        val body = response.body.toByteArray(Charsets.UTF_8)
        val reason = when (response.status) {
            200 -> "OK"; 204 -> "No Content"; 400 -> "Bad Request"
            403 -> "Forbidden"; 404 -> "Not Found"; 500 -> "Internal Server Error"
            502 -> "Bad Gateway"; 503 -> "Service Unavailable"
            else -> "OK"
        }
        val headers = buildString {
            append("HTTP/1.1 ${response.status} $reason\r\n")
            append("Content-Type: ${response.contentType}\r\n")
            append("Content-Length: ${body.size}\r\n")
            append("Cache-Control: no-store\r\n")
            append("Access-Control-Allow-Origin: *\r\n")
            append("Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n")
            append("Access-Control-Allow-Headers: Content-Type, Access-Control-Request-Private-Network\r\n")
            append("Access-Control-Allow-Private-Network: true\r\n")
            append("Connection: close\r\n\r\n")
        }
        socket.getOutputStream().apply {
            write(headers.toByteArray(Charsets.UTF_8))
            write(body)
            flush()
        }
    }
}
