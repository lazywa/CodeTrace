package com.codetrace.mobile

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * 本地模式 API：与桌面 FastAPI 路由一一对应，返回相同形状的 JSON。
 * 连接电脑模式由 LocalServer 直接代理，不经过这里。
 */
class LocalApi(private val ctx: Context) {

    data class Resp(val status: Int, val body: String, val contentType: String = "application/json; charset=utf-8")
    class ApiError(val code: Int, message: String) : Exception(message)

    private val repo = GitRepo(U.repoDir(ctx))
    private val db = IndexDb(ctx)
    private val lock = Any()

    fun dispatch(method: String, path: String, query: Map<String, String>, body: String): Resp = synchronized(lock) {
        try {
            route(method, path, query, if (body.isBlank()) "{}" else body)
        } catch (e: ApiError) {
            Resp(e.code, U.obj("detail" to e.message).toString())
        } catch (e: Exception) {
            Resp(500, U.obj("detail" to (e.message ?: "本地服务内部错误")).toString())
        }
    }

    private fun route(method: String, path: String, q: Map<String, String>, body: String): Resp {
        val payload = U.obj(body)
        return when {
            path == "/api/health" && method == "GET" ->
                ok(U.obj("ok" to true, "name" to "CodeTrace", "version" to "0.1.0"))

            path == "/api/env" && method == "GET" -> ok(env())

            path == "/api/overview" && method == "GET" -> ok(overview())

            path == "/api/submissions" && method == "GET" -> {
                val items = db.list(q["verdict"], q["platform"], q["q"] ?: q["query"], q["tag"], (q["limit"] ?: "200").toIntOrNull() ?: 200)
                val arr = JSONArray(); items.forEach { arr.put(it) }
                ok(U.obj("items" to arr, "total" to items.size))
            }

            path == "/api/tags" && method == "GET" -> {
                val arr = JSONArray(); db.allTags().forEach { arr.put(it) }
                ok(U.obj("items" to arr, "total" to arr.length()))
            }

            path == "/api/submissions/delete" && method == "POST" -> ok(deleteSubmissions(payload))

            path == "/api/trash" && method == "GET" -> {
                val arr = JSONArray(); db.trash().forEach { arr.put(it) }
                ok(U.obj("items" to arr, "total" to arr.length()))
            }

            path == "/api/trash/restore" && method == "POST" -> ok(restoreTrash(payload))

            path == "/api/trash/purge" && method == "POST" -> ok(purgeTrash(payload))

            path == "/api/blacklist" && method == "GET" -> {
                val arr = JSONArray(); db.blacklist().forEach { arr.put(it) }
                ok(U.obj("items" to arr, "total" to arr.length()))
            }

            path == "/api/blacklist" && method == "POST" -> ok(addBlacklist(payload))

            path == "/api/blacklist/remove" && method == "POST" -> ok(removeBlacklist(payload))

            path == "/api/sync" && method == "POST" -> ok(syncCodeforces(payload))

            path == "/api/import" && method == "POST" -> ok(importPayload(payload))

            path == "/api/extract" && method == "POST" -> ok(extract(payload))

            path == "/api/demo/seed" && method == "POST" -> ok(seedDemo())

            path == "/api/reindex" && method == "POST" -> ok(reindex())

            path == "/api/settings" && method == "GET" -> ok(settingsView())

            path == "/api/settings" && method == "POST" -> ok(saveSettings(payload))

            path.startsWith("/api/testdata/") && method == "GET" -> {
                val parts = path.trim('/').split('/')
                val platform = parts.getOrNull(2) ?: ""
                val problem = parts.getOrNull(3) ?: ""
                ok(testdataGet(platform, problem))
            }

            path.startsWith("/api/testdata/") && method == "POST" -> {
                val parts = path.trim('/').split('/')
                val platform = parts.getOrNull(2) ?: ""
                val problem = parts.getOrNull(3) ?: ""
                ok(testdataSave(platform, problem, payload))
            }

            path == "/api/review/" && method == "POST" -> ok(U.obj())

            path.startsWith("/api/review/") && method == "GET" && path.endsWith("/report.md") -> {
                val id = path.substringAfter("/api/review/").substringBefore("/report.md")
                Resp(200, reportMarkdown(id), "text/markdown; charset=utf-8")
            }

            path.startsWith("/api/review/") && method == "GET" && path.endsWith("/report") -> {
                val id = path.substringAfter("/api/review/").substringBefore("/report")
                Resp(200, reportHtml(id), "text/html; charset=utf-8")
            }

            path.startsWith("/api/review/") && method == "GET" -> ok(reviewState(path.substringAfter("/api/review/")))

            path.startsWith("/api/review/") && method == "POST" && path.endsWith("/analyze") ->
                ok(analyze(path.substringAfter("/api/review/").substringBefore("/analyze")))

            path.startsWith("/api/review/") && method == "POST" && path.endsWith("/patch") ->
                ok(patch(path.substringAfter("/api/review/").substringBefore("/patch"), payload))

            path.startsWith("/api/review/") && method == "POST" && path.endsWith("/sandbox") ->
                ok(sandbox(path.substringAfter("/api/review/").substringBefore("/sandbox")))

            path.startsWith("/api/review/") && method == "POST" && path.endsWith("/apply") ->
                ok(U.obj("error" to "本地模式不自动应用代码补丁；请切换到「连接电脑」模式", "applied" to false))

            path.startsWith("/api/submissions/") && method == "GET" -> {
                val id = java.net.URLDecoder.decode(path.substringAfter("/api/submissions/"), "UTF-8")
                val data = detail(id) ?: throw ApiError(404, "提交不存在：$id")
                ok(data)
            }

            path.startsWith("/api/submissions/") && method == "POST" && path.endsWith("/time") -> {
                val id = java.net.URLDecoder.decode(path.substringAfter("/api/submissions/").substringBefore("/time"), "UTF-8")
                ok(updateTime(id, payload))
            }

            path.startsWith("/api/submissions/") && method == "POST" && path.endsWith("/tags") -> {
                val id = java.net.URLDecoder.decode(path.substringAfter("/api/submissions/").substringBefore("/tags"), "UTF-8")
                ok(updateTags(id, payload))
            }

            else -> throw ApiError(404, "本地模式没有这个接口：$path")
        }
    }

    private fun ok(value: JSONObject): Resp = Resp(200, value.toString())
    private fun ok(value: JSONArray): Resp = Resp(200, value.toString())

    // ---------- 基础信息 ----------

    private fun env(): JSONObject {
        val exe = U.repoDir(ctx)
        return U.obj(
            "frozen" to false,
            "data_dir" to U.dataDir(ctx).absolutePath,
            "portable_data" to true,
            "python_version" to "Android local",
            "git" to U.obj("available" to true, "version" to "内置 Git 兼容存储（松散对象）"),
            "docker" to U.obj("available" to false, "version" to "Android 本地模式无 Docker"),
            "python" to U.obj("available" to false, "path" to ""),
            "node" to U.obj("available" to false, "version" to ""),
            "gpp" to U.obj("available" to false, "version" to ""),
            "websocket" to true,
            "repo_exists" to exe.exists()
        )
    }

    private fun overview(): JSONObject {
        val commits = repo.log().size
        val stats = db.stats()
        stats.put("total_submissions", db.count())
        return U.obj(
            "repo_path" to U.repoDir(ctx).absolutePath,
            "index_path" to U.dbFile(ctx).absolutePath,
            "commit_count" to commits,
            "indexed_submissions" to db.count(),
            "deleted_submissions" to db.trash().size,
            "blacklisted_problems" to db.blacklist().size,
            "stats" to stats,
            "sandbox" to U.obj(
                "docker_available" to false,
                "active" to "none",
                "isolation" to "Android 本地模式未启用代码沙箱",
                "note" to "连接电脑模式可使用完整 Docker / 本地沙箱"
            ),
            "env" to env()
        )
    }

    // ---------- 归档 ----------

    private fun extensionFor(language: String): String {
        val text = language.lowercase()
        return when {
            "python" in text || "pypy" in text -> "py"
            "c++" in text || "g++" in text || "clang" in text -> "cpp"
            "java" in text -> "java"
            "kotlin" in text -> "kt"
            "go" in text -> "go"
            "rust" in text -> "rs"
            "javascript" in text || "node" in text -> "js"
            else -> "txt"
        }
    }

    private fun metaFor(s: JSONObject, sourcePath: String): JSONObject = U.obj(
        "kind" to "submission",
        "id" to s.optString("id"),
        "platform" to s.optString("platform"),
        "problem_id" to s.optString("problem_id"),
        "problem_name" to s.optString("problem_name"),
        "language" to s.optString("language"),
        "verdict" to s.optString("verdict"),
        "raw_verdict" to s.optString("raw_verdict", s.optString("verdict")),
        "submitted_at" to U.iso(s.optString("submitted_at")),
        "tags" to (s.optJSONArray("tags") ?: JSONArray()),
        "custom_tags" to (s.optJSONArray("custom_tags") ?: JSONArray()),
        "source_path" to sourcePath,
        "source_available" to s.optString("source_code").isNotBlank(),
        "duration_ms" to s.optInt("duration_ms", 0),
        "memory_bytes" to s.optInt("memory_bytes", 0),
        "import_hash" to s.optString("import_hash"),
        "stats" to (s.optJSONObject("stats") ?: JSONObject())
    )

    private fun archive(s: JSONObject, dedupe: String = "id"): JSONObject {
        val platform = s.optString("platform")
        val problem = s.optString("problem_id")
        if (db.isBlacklisted(platform, problem)) return U.obj(
            "status" to "skipped", "id" to s.optString("id"),
            "reason" to "该题目在黑名单中，永久不进入时间线；如需收录请先移除黑名单"
        )
        if (db.trash().any { it.optString("id") == s.optString("id") }) return U.obj(
            "status" to "skipped", "id" to s.optString("id"),
            "reason" to "该提交在回收站中；如需重新收录请先恢复"
        )
        val existing = if (dedupe == "id") db.get(s.optString("id")) else db.findByHash(s.optString("import_hash"))
        if (existing != null) {
            val oldSource = existing.optString("source_code")
            if (dedupe == "id" && oldSource.isBlank() && s.optString("source_code").isNotBlank()) {
                s.put("submitted_at", existing.optString("submitted_at"))
                val sha = writeSubmissionCommit(s, "source")
                s.put("git_commit", sha)
                db.upsert(s)
                return U.obj("status" to "upgraded", "id" to s.optString("id"), "git_commit" to sha,
                    "reason" to "已补齐源码（保留原提交时间）")
            }
            return U.obj("status" to "skipped", "id" to existing.optString("id"), "reason" to "该提交已归档")
        }
        val sha = writeSubmissionCommit(s, "")
        s.put("git_commit", sha)
        db.upsert(s)
        return U.obj("status" to "archived", "id" to s.optString("id"), "git_commit" to sha,
            "problem_id" to problem, "verdict" to s.optString("verdict"))
    }

    private fun writeSubmissionCommit(s: JSONObject, suffix: String, removePath: String = ""): String {
        val iso = U.iso(s.optString("submitted_at"))
        val local = U.parseIso(iso).atZoneSameInstant(ZoneId.systemDefault())
        val stamp = local.format(DateTimeFormatter.ofPattern("yyyy-MM-dd_HHmmss"))
        val tail = U.safeName(U.nativeTail(s.optString("id")), "submission")
        val name = if (suffix.isEmpty()) "${stamp}_$tail" else "${stamp}_${tail}_$suffix"
        val source = s.optString("source_code")
        val ext = if (source.isNotBlank()) extensionFor(s.optString("language")) else "meta.json"
        val path = "${s.optString("platform")}/${U.safeName(s.optString("problem_id"))}/$name.$ext"
        val content = if (source.isNotBlank()) source else s.toString(2)
        val raw = s.optJSONObject("raw") ?: JSONObject()
        raw.put("source_path", path)
        raw.put("source_available", source.isNotBlank())
        s.put("raw", raw)
        val meta = metaFor(s, path)
        val subject = "${s.optString("platform")}/${s.optString("problem_id")}: ${s.optString("verdict")} · ${s.optString("problem_name")}"
        val changes = mutableMapOf<String, String?>(path to content)
        if (removePath.isNotBlank() && removePath != path) changes[removePath] = null
        return repo.commitChanges(repo.message(subject, meta), iso, changes)
    }

    fun importPayload(payload: JSONObject): JSONObject {
        val body = payload.optJSONObject("submission") ?: payload
        val source = body.optString("source_code")
        if (source.isBlank() && !body.optBoolean("allow_no_source")) {
            throw ApiError(400, "source_code 不能为空；不归档占位代码")
        }
        val problem = body.optString("problem_id").trim()
        if (problem.isEmpty()) throw ApiError(400, "缺少 problem_id")
        val platform = U.normalizePlatform(
            if (payload.has("submission")) payload.optString("platform") else body.optString("platform").ifBlank { "manual" }
        )
        val given = body.optString("id").ifBlank { body.optString("submission_id") }
        val native = body.optString("submission_id").ifBlank { U.nativeTail(given).ifBlank { source.hashCode().toString() } }
        val id = U.canonicalId(platform, native, given)
        val submitted = U.iso(body.optString("submitted_at").ifBlank { U.nowIso() })
        val raw = body.optJSONObject("raw") ?: JSONObject()
        raw.put("native_id", native)
        raw.put("source", body.optString("source").ifBlank { "manual" })
        raw.put("time_source", if (body.has("submitted_at")) "manual" else "fetch")
        body.put("samples", body.optJSONArray("samples") ?: JSONArray())
        val submission = U.obj(
            "id" to id, "platform" to platform, "problem_id" to problem,
            "problem_name" to body.optString("problem_name").ifBlank { problem },
            "language" to body.optString("language").ifBlank { "C++17" },
            "source_code" to source,
            "verdict" to db.normalizeVerdict(body.optString("verdict", "UNKNOWN")),
            "submitted_at" to submitted,
            "tags" to (body.optJSONArray("tags") ?: JSONArray()),
            "raw_verdict" to body.optString("verdict"),
            "duration_ms" to body.optInt("duration_ms", 0),
            "memory_bytes" to body.optInt("memory_bytes", 0),
            "raw" to raw,
            "import_hash" to sha256(source),
            "stats" to (body.optJSONObject("stats") ?: JSONObject())
        )
        val result = archive(submission, if (body.has("submission_id") || given.isNotBlank()) "id" else "hash")
        val samples = body.optJSONArray("samples")
        if (result.optString("status") == "archived" && samples != null && samples.length() > 0) {
            val file = File(U.testdataDir(ctx), "${U.safeName(platform)}__${U.safeName(problem)}.json")
            file.parentFile.mkdirs()
            file.writeText(U.obj("samples" to samples).toString(), Charsets.UTF_8)
            result.put("samples_saved", samples.length())
        }
        return result
    }

    private fun sha256(text: String): String {
        val bytes = java.security.MessageDigest.getInstance("SHA-256").digest(text.replace("\r\n", "\n").toByteArray(Charsets.UTF_8))
        return bytes.joinToString("") { "%02x".format(it) }
    }

    private fun extract(payload: JSONObject): JSONObject {
        val imported = importPayload(payload)
        val sid = imported.optString("id")
        val analysis = if (imported.optString("status") == "skipped") null else {
            try { analyze(sid) } catch (_: Exception) { null }
        }
        return U.obj(
            "import" to imported,
            "submission_id" to sid,
            "analysis" to (analysis ?: JSONObject.NULL),
            "note" to if (analysis != null) "已归档并生成复盘分析" else imported.optString("reason", "未生成分析"),
            "review_url" to "#/s/${sid}/analysis"
        )
    }

    private fun seedDemo(): JSONObject {
        val samples = listOf(
            Triple("4001", "A+B Problem", "AC") to "#include <iostream>\nint main(){int a,b;std::cin>>a>>b;std::cout<<a+b;}\n",
            Triple("4002", "Wrong Sum", "WA") to "#include <iostream>\nint main(){int a,b;std::cin>>a>>b;std::cout<<a-b;}\n",
            Triple("4003", "Loop Bug", "RE") to "#include <iostream>\nint main(){int a[3];std::cin>>a[3];std::cout<<a[0];}\n",
            Triple("4004", "Python Sum", "AC") to "a, b = map(int, input().split())\nprint(a + b)\n",
            Triple("4005", "Python Diff", "WA") to "a, b = map(int, input().split())\nprint(a - b)\n",
            Triple("4006", "Tag Pressure", "TLE") to "for i in range(10**8):\n    pass\n"
        )
        var archived = 0
        var skipped = 0
        samples.forEachIndexed { index, (meta, code) ->
            val payload = U.obj(
                "platform" to "codeforces", "submission_id" to meta.first,
                "problem_id" to "DEMO${index + 1}", "problem_name" to meta.second,
                "language" to if (code.startsWith("#include")) "GNU C++17" else "Python 3",
                "source_code" to code, "verdict" to meta.third,
                "submitted_at" to "2025-01-${(index + 1).toString().padStart(2, '0')}T10:00:00+08:00",
                "tags" to JSONArray().put("implementation")
            )
            if (importPayload(payload).optString("status") == "archived") archived++ else skipped++
        }
        return U.obj("requested" to samples.size, "archived" to archived, "skipped" to skipped)
    }

    private fun reindex(): JSONObject {
        val hashes = JSONArray()
        val commits = repo.log()
        for (c in commits) {
            val meta = c.meta()
            if (meta.optString("kind") != "submission") continue
            val path = meta.optString("source_path")
            val flat = repo.flatTree(c.tree)
            val blob = flat[path]?.let { repo.blob(it) } ?: ""
            val s = submissionFromMeta(meta, blob, c.sha)
            hashes.put(s)
        }
        db.clearAll()
        for (i in 0 until hashes.length()) db.upsert(hashes.getJSONObject(i))
        val trashIds = db.trash().map { it.optString("id") }.toSet()
        if (trashIds.isNotEmpty()) db.remove(trashIds)
        db.syncBlacklist(db.blacklist())
        return U.obj("commits_scanned" to commits.size, "submissions_rebuilt" to hashes.length(), "hidden_deleted" to trashIds.size)
    }

    private fun submissionFromMeta(meta: JSONObject, source: String, sha: String): JSONObject {
        val raw = U.obj("source_path" to meta.optString("source_path"), "source_available" to source.isNotBlank())
        return U.obj(
            "id" to meta.optString("id"), "platform" to meta.optString("platform"),
            "problem_id" to meta.optString("problem_id"), "problem_name" to meta.optString("problem_name"),
            "language" to meta.optString("language"), "source_code" to source,
            "verdict" to db.normalizeVerdict(meta.optString("verdict")),
            "submitted_at" to U.iso(meta.optString("submitted_at")),
            "tags" to (meta.optJSONArray("tags") ?: JSONArray()),
            "custom_tags" to (meta.optJSONArray("custom_tags") ?: JSONArray()),
            "git_commit" to sha, "raw_verdict" to meta.optString("raw_verdict", ""),
            "duration_ms" to meta.optInt("duration_ms", 0), "memory_bytes" to meta.optInt("memory_bytes", 0),
            "raw" to raw, "import_hash" to sha256(source),
            "stats" to (meta.optJSONObject("stats") ?: JSONObject())
        )
    }

    // ---------- 读取 ----------

    private fun detail(id: String): JSONObject? {
        val s = db.get(id) ?: return null
        if (db.isBlacklisted(s.optString("platform"), s.optString("problem_id"))) return null
        val history = db.allForProblem(s.optString("platform"), s.optString("problem_id"))
        val previous = history.filter {
            U.parseIso(it.optString("submitted_at")).isBefore(U.parseIso(s.optString("submitted_at")))
        }.maxByOrNull { U.iso(it.optString("submitted_at")) }
        val chain = JSONArray()
        history.forEach { chain.put(U.obj(
            "id" to it.optString("id"), "verdict" to it.optString("verdict"),
            "submitted_at" to it.optString("submitted_at"), "git_commit" to it.optString("git_commit")
        )) }
        s.put("source_path", s.optJSONObject("raw")?.optString("source_path") ?: "")
        s.put("source_note", s.optJSONObject("raw")?.optString("source_note") ?: "")
        s.put("time_source", s.optJSONObject("raw")?.optString("time_source") ?: "unknown")
        s.put("previous_id", previous?.optString("id") ?: JSONObject.NULL)
        s.put("attempt_index", (history.indexOfFirst { it.optString("id") == id } + 1))
        s.put("history", chain)
        s.put("diff", if (previous != null) simpleDiff(previous.optString("source_code"), s.optString("source_code")) else "")
        return s
    }

    private fun simpleDiff(before: String, after: String): String {
        val a = before.lines()
        val b = after.lines()
        var prefix = 0
        while (prefix < a.size && prefix < b.size && a[prefix] == b[prefix]) prefix++
        var suffix = 0
        while (suffix < a.size - prefix && suffix < b.size - prefix && a[a.size - 1 - suffix] == b[b.size - 1 - suffix]) suffix++
        val sb = StringBuilder("--- before\n+++ after\n")
        for (i in prefix until a.size - suffix) sb.append("-").append(a[i]).append('\n')
        for (i in prefix until b.size - suffix) sb.append("+").append(b[i]).append('\n')
        return if (sb.lines().size <= 3) "" else sb.toString()
    }

    // ---------- 删除 / 回收站 / 黑名单 ----------

    private fun deleteSubmissions(payload: JSONObject): JSONObject {
        val ids = payload.optJSONArray("ids")?.let { U.strings(it) } ?: emptyList()
        val targets = if (payload.optBoolean("all_matching")) {
            db.list(verdict = payload.optString("verdict").ifBlank { null },
                platform = payload.optString("platform").ifBlank { null },
                query = payload.optString("q").ifBlank { null },
                tag = payload.optString("tag").ifBlank { null }, limit = 2000).map { it.optString("id") }
        } else ids
        val unique = targets.distinct().filter { it.isNotBlank() }
        if (unique.isEmpty()) throw ApiError(400, "没有选中任何提交")
        if (unique.size > 500) throw ApiError(400, "单次最多删除 500 条")
        val found = unique.mapNotNull { db.get(it) }
        if (found.isEmpty()) throw ApiError(400, "选中的提交都不在索引中")
        val now = U.nowIso()
        val note = payload.optString("note")
        for (s in found) {
            val item = U.obj(
                "id" to s.optString("id"), "platform" to s.optString("platform"),
                "problem_id" to s.optString("problem_id"), "problem_name" to s.optString("problem_name"),
                "verdict" to s.optString("verdict"), "language" to s.optString("language"),
                "submitted_at" to s.optString("submitted_at"), "source_available" to s.optString("source_code").isNotBlank()
            )
            db.addTrash(item, now, note)
        }
        val meta = U.obj("kind" to "tombstone", "action" to "delete", "count" to found.size, "ids" to JSONArray().let {
            arr -> found.forEach { arr.put(it.optString("id")) }; arr
        })
        repo.commitChanges(repo.message("delete: 批量删除 ${found.size} 条提交", meta, note), now, emptyMap())
        db.remove(found.map { it.optString("id") })
        return U.obj("deleted" to found.size, "ids" to JSONArray().let { arr -> found.forEach { arr.put(it.optString("id")) }; arr },
            "missing" to JSONArray(), "commit" to repo.head(), "recoverable" to true, "total_after" to db.count())
    }

    private fun restoreTrash(payload: JSONObject): JSONObject {
        val ids = U.strings(payload.optJSONArray("ids") ?: JSONArray()).distinct()
        if (ids.isEmpty()) throw ApiError(400, "没有选中任何提交")
        val trashIds = db.trash().map { it.optString("id") }.toSet()
        val restore = ids.filter { it in trashIds }
        if (restore.isEmpty()) throw ApiError(400, "选中的提交不在回收站中")
        val commits = repo.log().mapNotNull { c ->
            val id = c.meta().optString("id"); if (id in restore) id to c else null
        }.toMap()
        var count = 0
        for (id in restore) {
            val c = commits[id] ?: continue
            val meta = c.meta()
            val path = meta.optString("source_path")
            val source = repo.flatTree(c.tree)[path]?.let { repo.blob(it) } ?: ""
            db.upsert(submissionFromMeta(meta, source, c.sha))
            count++
        }
        db.removeTrash(restore)
        return U.obj("restored" to count, "ids" to restore, "missing" to (ids - restore), "commit" to repo.head())
    }

    private fun purgeTrash(payload: JSONObject): JSONObject {
        val ids = U.strings(payload.optJSONArray("ids") ?: JSONArray()).distinct()
        if (ids.isEmpty()) throw ApiError(400, "没有选中任何提交")
        val before = repo.log().size
        val remaining = db.trash().filterNot { it.optString("id") in ids }
        repo.rewrite(ids.toSet())
        if (remaining.isNotEmpty()) {
            val meta = U.obj("kind" to "tombstone", "action" to "delete", "count" to remaining.size)
            repo.commitChanges(repo.message("delete: 批量删除 ${remaining.size} 条提交", meta, payload.optString("note")), U.nowIso(), emptyMap())
        }
        db.clearTrash()
        remaining.forEach { db.addTrash(it, it.optString("deleted_at"), it.optString("note")) }
        val rebuilt = reindex()
        return U.obj("purged" to ids.size, "ids" to ids, "missing" to JSONArray(),
            "rewrite" to U.obj("rewritten" to true, "commits_before" to before, "commits_after" to repo.log().size),
            "recovered_to_trash" to remaining.size, "index" to rebuilt, "reimport_allowed" to true)
    }

    private fun addBlacklist(payload: JSONObject): JSONObject {
        val ids = U.strings(payload.optJSONArray("ids") ?: JSONArray())
        val entries = db.blacklist().associateBy { it.optString("platform") to it.optString("problem_id") }.toMutableMap()
        var added = 0
        fun add(platform: String, problem: String, name: String) {
            val key = platform to problem
            if (platform.isBlank() || problem.isBlank() || key in entries) return
            entries[key] = U.obj("platform" to platform, "problem_id" to problem, "problem_name" to name,
                "note" to payload.optString("note"), "added_at" to U.nowIso())
            added++
        }
        ids.forEach { db.get(it)?.let { s -> add(s.optString("platform"), s.optString("problem_id"), s.optString("problem_name")) } }
        val platform = U.normalizePlatform(payload.optString("platform"))
        val problem = payload.optString("problem_id")
        if (platform.isNotBlank() && problem.isNotBlank()) {
            val known = db.allForProblem(platform, problem).lastOrNull()?.optString("problem_name") ?: ""
            add(platform, problem, payload.optString("problem_name").ifBlank { known })
        }
        if (added == 0) throw ApiError(400, "该题目已在黑名单中，或缺少题号")
        saveBlacklist(entries.values.toList(), payload.optString("note"))
        return U.obj("added" to added, "total" to db.blacklist().size, "blacklist" to JSONArray().let {
            arr -> db.blacklist().forEach { item -> arr.put(item) }; arr
        })
    }

    private fun removeBlacklist(payload: JSONObject): JSONObject {
        val entries = db.blacklist().associateBy { it.optString("platform") to it.optString("problem_id") }.toMutableMap()
        val targets = mutableSetOf<Pair<String, String>>()
        payload.optJSONArray("items")?.let { arr ->
            for (i in 0 until arr.length()) {
                val item = arr.optJSONObject(i) ?: continue
                targets.add(U.normalizePlatform(item.optString("platform")) to item.optString("problem_id"))
            }
        }
        U.strings(payload.optJSONArray("ids") ?: JSONArray()).forEach { id ->
            db.get(id)?.let { s -> targets.add(s.optString("platform") to s.optString("problem_id")) }
        }
        val removed = targets.filter { it in entries }
        if (removed.isEmpty()) throw ApiError(400, "选中的题目不在黑名单中")
        removed.forEach { entries.remove(it) }
        saveBlacklist(entries.values.toList(), payload.optString("note"))
        return U.obj("removed" to removed.size, "total" to entries.size)
    }

    private fun saveBlacklist(items: List<JSONObject>, note: String) {
        val meta = U.obj("kind" to "blacklist", "count" to items.size)
        val arr = JSONArray(); items.forEach { arr.put(it) }
        val body = U.obj("kind" to "blacklist", "items" to arr).toString(2)
        repo.commitChanges(repo.message("blacklist: 更新黑名单 ${items.size} 项", meta, note), U.nowIso(),
            mapOf(GitRepo.BLACKLIST_FILE to body))
        db.syncBlacklist(items)
    }

    private fun updateTime(id: String, payload: JSONObject): JSONObject {
        val s = db.get(id) ?: throw ApiError(404, "提交不存在：$id")
        val value = payload.optString("submitted_at")
        if (value.isBlank()) throw ApiError(400, "请提供提交时间")
        val target = U.parseIso(value)
        if (target.isAfter(OffsetDateTime.now().plusDays(1))) throw ApiError(400, "提交时间不能晚于当前时间")
        val oldPath = s.optJSONObject("raw")?.optString("source_path") ?: ""
        val oldTime = U.iso(s.optString("submitted_at"))
        s.put("submitted_at", target.toString())
        val raw = s.optJSONObject("raw") ?: JSONObject()
        raw.put("time_source", "manual")
        raw.put("retimed_from", oldTime)
        s.put("raw", raw)
        val sha = writeSubmissionCommit(s, "retime", oldPath)
        s.put("git_commit", sha)
        db.upsert(s)
        return U.obj("changed" to true, "id" to id, "submitted_at" to target.toString(), "git_commit" to sha, "time_source" to "manual")
    }

    private fun updateTags(id: String, payload: JSONObject): JSONObject {
        val s = db.get(id) ?: throw ApiError(404, "提交不存在：$id")
        val current = U.strings(s.optJSONArray("custom_tags") ?: JSONArray()).toMutableList()
        if (payload.has("tags") && !payload.isNull("tags")) {
            current.clear()
            U.strings(payload.optJSONArray("tags")).forEach { current.add(it.trim()) }
        } else {
            U.strings(payload.optJSONArray("add")).forEach { t ->
                val name = t.trim()
                if (name.isNotEmpty() && name !in current) current.add(name)
            }
            val remove = U.strings(payload.optJSONArray("remove")).map { it.trim() }.toSet()
            current.removeAll { it in remove }
        }
        val seen = mutableSetOf<String>()
        val cleaned = mutableListOf<String>()
        current.forEach { if (it.isNotEmpty() && seen.add(it)) cleaned.add(it.take(40)) }
        val finalTags = cleaned.take(20)
        val old = U.strings(s.optJSONArray("custom_tags") ?: JSONArray())
        if (finalTags == old) {
            return U.obj("changed" to false, "id" to id, "custom_tags" to JSONArray().apply { finalTags.forEach { put(it) } }, "reason" to "标签未变化")
        }
        val oldPath = s.optJSONObject("raw")?.optString("source_path") ?: ""
        s.put("custom_tags", JSONArray().apply { finalTags.forEach { put(it) } })
        val token = java.time.LocalDateTime.now().format(java.time.format.DateTimeFormatter.ofPattern("yyyyMMddHHmmssSSS"))
        val sha = writeSubmissionCommit(s, "tags_$token", oldPath)
        s.put("git_commit", sha)
        db.upsert(s)
        val verdict = s.optString("verdict")
        val all = IndexDb.mergeTags(U.strings(s.optJSONArray("tags")), finalTags, verdict)
        return U.obj(
            "changed" to true, "id" to id, "git_commit" to sha,
            "custom_tags" to JSONArray().apply { finalTags.forEach { put(it) } },
            "verdict_tags" to JSONArray().apply { IndexDb.verdictTags(verdict).forEach { put(it) } },
            "all_tags" to JSONArray().apply { all.forEach { put(it) } }
        )
    }

    // ---------- 复盘 ----------

    private fun analyze(id: String): JSONObject {
        val s = db.get(id) ?: throw ApiError(404, "提交不存在：$id")
        val history = db.allForProblem(s.optString("platform"), s.optString("problem_id"))
        val chain = JSONArray()
        history.forEach { h -> chain.put(U.obj(
            "verdict" to h.optString("verdict"), "submitted_at" to h.optString("submitted_at"), "id" to h.optString("id")
        )) }
        val suspects = JSONArray()
        val source = s.optString("source_code")
        source.lines().forEachIndexed { index, line ->
            val lower = line.lowercase()
            if ("while(true" in lower || "range(10" in lower || "for(;;" in lower) {
                suspects.put(U.obj("line" to (index + 1), "reason" to "可能存在死循环或超大循环", "confidence" to 0.6))
            }
            if ("[" in line && "]" in line && ("++" in line || "--" in line)) {
                suspects.put(U.obj("line" to (index + 1), "reason" to "检查数组下标是否越界", "confidence" to 0.4))
            }
        }
        val result = U.obj(
            "kind" to "full",
            "verdict_cluster" to U.obj("chain" to chain, "problem_id" to s.optString("problem_id")),
            "suspect_result" to U.obj("available" to true, "suspect_regions" to suspects),
            "tag_pressure" to db.stats().opt("tag_stats")
        )
        val aid = db.addAnalysis(id, "full", result)
        result.put("analysis_id", aid)
        return result
    }

    private fun reviewState(id: String): JSONObject {
        val s = detail(id) ?: throw ApiError(404, "提交不存在：$id")
        val samples = testdataGet(s.optString("platform"), s.optString("problem_id"))
        return U.obj(
            "submission" to s,
            "analysis" to (db.latestAnalysis(id) ?: JSONObject()),
            "samples" to U.obj("count" to samples.optInt("count"), "path" to samples.optString("path")),
            "sandbox" to U.obj("docker_available" to false, "active" to "none",
                "isolation" to "Android 本地模式未启用沙箱", "note" to "连接电脑模式可用完整沙箱"),
            "settings" to settingsView(),
            "can_export" to (db.latestAnalysis(id) != null)
        )
    }

    private fun patch(id: String, payload: JSONObject): JSONObject {
        val s = db.get(id) ?: throw ApiError(404, "提交不存在：$id")
        val provider = payload.optString("provider", "history")
        if (provider == "openai") return U.obj("provider" to provider, "error" to "本地模式不调用云端模型；请切换到连接电脑模式", "patch" to "")
        val better = db.allForProblem(s.optString("platform"), s.optString("problem_id"))
            .lastOrNull { it.optString("verdict") == "AC" && it.optString("id") != id }
        val patch = if (better != null) simpleDiff(s.optString("source_code"), better.optString("source_code")) else ""
        return U.obj("provider" to "history", "format" to "unified", "patch" to patch,
            "validated" to false, "warnings" to JSONArray().put("本地模式只做静态对照，未执行 git apply 预验证"),
            "error" to if (patch.isEmpty()) "找不到同题的 AC 版本作为补丁来源" else "")
    }

    private fun sandbox(id: String): JSONObject {
        val s = db.get(id) ?: throw ApiError(404, "提交不存在：$id")
        val samples = testdataGet(s.optString("platform"), s.optString("problem_id"))
        return U.obj("runner" to "none", "isolation" to "Android 本地模式未启用代码沙箱",
            "sample_count" to samples.optInt("count"), "verified_full" to false,
            "before" to U.obj("verdict" to s.optString("verdict")),
            "after" to U.obj("verdict" to s.optString("verdict")),
            "improved" to false, "note" to "连接电脑模式可运行 Docker / 本地沙箱对照")
    }

    private fun reportMarkdown(id: String): String {
        val s = db.get(id) ?: return "# 复盘报告\n\n提交不存在：$id\n"
        val analysis = db.latestAnalysis(id)
        return buildString {
            append("# CodeTrace 复盘报告\n\n")
            append("## 概览\n\n- 提交：`${s.optString("id")}`\n- 题目：${s.optString("platform")} / ${s.optString("problem_id")} ${s.optString("problem_name")}\n")
            append("- 提交时间：${s.optString("submitted_at")}\n- Verdict：${s.optString("verdict")}\n\n")
            append("## 结论摘要\n\n本地模式生成的基础分析；连接电脑模式可获得完整嫌疑定位与沙箱对照。\n\n")
            append("## 尝试链与标签压力\n\n")
            db.allForProblem(s.optString("platform"), s.optString("problem_id")).forEach {
                append("- ${it.optString("submitted_at")} ${it.optString("verdict")} `${it.optString("id")}`\n")
            }
            append("\n## 嫌疑区间\n\n")
            (analysis?.optJSONObject("suspect_result")?.optJSONArray("suspect_regions") ?: JSONArray()).let { arr ->
                for (i in 0 until arr.length()) append("- ${arr.optJSONObject(i)?.optString("reason")}\n")
            }
            append("\n## 原始代码\n\n```\n${s.optString("source_code")}\n```\n")
        }
    }

    private fun reportHtml(id: String): String =
        "<!doctype html><html lang='zh'><meta charset='utf-8'><title>复盘报告</title>" +
            "<body style='font-family:system-ui;padding:24px;max-width:900px;margin:auto'>" +
            "<pre style='white-space:pre-wrap'>" + escHtml(reportMarkdown(id)) + "</pre></body></html>"

    private fun escHtml(text: String): String = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    // ---------- 设置 / 样例 / 同步 ----------

    private fun settingsView(): JSONObject {
        val key = db.setting("api_key", "")
        return U.obj(
            "provider" to db.setting("llm_provider", "openai"),
            "base_url" to db.setting("llm_base_url", ""),
            "model" to db.setting("llm_model", ""),
            "api_key_masked" to if (key.isEmpty()) "" else key.take(4) + "…" + key.takeLast(4),
            "configured" to key.isNotEmpty()
        )
    }

    private fun saveSettings(payload: JSONObject): JSONObject {
        val mapping = mapOf("provider" to "llm_provider", "base_url" to "llm_base_url",
            "model" to "llm_model", "api_key" to "api_key", "max_tokens" to "max_tokens")
        mapping.forEach { (from, to) ->
            if (payload.has(from)) {
                val value = payload.optString(from)
                if (!(from == "api_key" && "…" in value)) db.setSetting(to, value)
            }
        }
        return settingsView()
    }

    private fun testdataFile(platform: String, problem: String): File =
        File(U.testdataDir(ctx), "${U.safeName(platform)}__${U.safeName(problem)}.json")

    private fun testdataGet(platform: String, problem: String): JSONObject {
        val file = testdataFile(platform, problem)
        val samples = if (file.exists()) U.obj(file.readText(Charsets.UTF_8)).optJSONArray("samples") ?: JSONArray() else JSONArray()
        return U.obj("platform" to platform, "problem_id" to problem, "samples" to samples,
            "count" to samples.length(), "path" to file.absolutePath)
    }

    private fun testdataSave(platform: String, problem: String, payload: JSONObject): JSONObject {
        val samples = payload.optJSONArray("samples") ?: throw ApiError(400, "缺少 samples 数组")
        for (i in 0 until samples.length()) {
            val item = samples.optJSONObject(i) ?: throw ApiError(400, "样例必须是对象")
            if (!item.has("input") || !item.has("output")) throw ApiError(400, "每个样例都要有 input 与 output")
        }
        val file = testdataFile(platform, problem)
        file.parentFile.mkdirs()
        file.writeText(U.obj("samples" to samples).toString(), Charsets.UTF_8)
        return U.obj("platform" to platform, "problem_id" to problem, "samples" to samples, "count" to samples.length(), "path" to file.absolutePath)
    }

    private fun syncCodeforces(payload: JSONObject): JSONObject {
        val handle = payload.optString("handle").trim()
        if (handle.isEmpty()) throw ApiError(400, "请填写 Codeforces handle")
        val limit = payload.optInt("limit", 100).coerceIn(1, 500)
        val url = URL("https://codeforces.com/api/user.status?handle=$handle&from=1&count=$limit")
        val conn = url.openConnection() as HttpURLConnection
        conn.connectTimeout = 20000
        conn.readTimeout = 60000
        val text = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        val root = U.obj(text)
        if (root.optString("status") != "OK") throw ApiError(502, root.optString("comment", "Codeforces 调用失败"))
        val items = root.optJSONArray("result") ?: JSONArray()
        var archived = 0
        var skipped = 0
        for (i in 0 until items.length()) {
            val item = items.optJSONObject(i) ?: continue
            val verdictRaw = item.optString("verdict")
            if (verdictRaw in setOf("", "TESTING", "PENDING")) continue
            val problem = item.optJSONObject("problem") ?: JSONObject()
            val pid = "${problem.optInt("contestId")}${problem.optString("index")}".ifBlank { problem.optString("index") }
            val native = item.optLong("id", 0L).toString()
            val result = importPayload(U.obj(
                "platform" to "codeforces", "submission_id" to native, "problem_id" to pid,
                "problem_name" to problem.optString("name"),
                "language" to item.optString("language"),
                "allow_no_source" to true,
                "source_code" to "",
                "verdict" to verdictRaw,
                "submitted_at" to item.optLong("creationTime", 0L).let {
                    if (it > 0) java.time.Instant.ofEpochSecond(it).toString() else U.nowIso()
                },
                "tags" to (problem.optJSONArray("tags") ?: JSONArray()),
                "raw" to U.obj("time_source" to "oj")
            ))
            if (result.optString("status") == "archived") archived++ else skipped++
        }
        return U.obj("platform" to "codeforces", "handle" to handle, "fetched" to items.length(),
            "archived" to archived, "skipped" to skipped, "with_source" to false, "errors" to JSONArray())
    }
}
