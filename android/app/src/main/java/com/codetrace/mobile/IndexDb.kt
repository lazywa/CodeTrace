package com.codetrace.mobile

import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import org.json.JSONArray
import org.json.JSONObject

/** SQLite 索引：手机上与桌面端 index.sqlite 同结构，可直接沿用。 */
class IndexDb(ctx: Context) {

    private val db: SQLiteDatabase

    init {
        val file = U.dbFile(ctx)
        file.parentFile.mkdirs()
        db = SQLiteDatabase.openOrCreateDatabase(file, null)
        db.execSQL(
            """CREATE TABLE IF NOT EXISTS submissions (
                id TEXT PRIMARY KEY, platform TEXT NOT NULL, problem_id TEXT NOT NULL,
                problem_name TEXT NOT NULL, language TEXT NOT NULL,
                source_code TEXT NOT NULL DEFAULT '', verdict TEXT NOT NULL,
                submitted_at TEXT NOT NULL, tags TEXT NOT NULL DEFAULT '[]',
                custom_tags TEXT NOT NULL DEFAULT '[]',
                git_commit TEXT NOT NULL DEFAULT '', raw_verdict TEXT,
                duration_ms INTEGER, memory_bytes INTEGER,
                raw TEXT NOT NULL DEFAULT '{}', import_hash TEXT NOT NULL DEFAULT '',
                stats TEXT NOT NULL DEFAULT '{}')"""
        )
        val cols = db.rawQuery("PRAGMA table_info(submissions)", null).use { c ->
            val set = mutableSetOf<String>()
            while (c.moveToNext()) set.add(c.getString(c.getColumnIndexOrThrow("name")))
            set
        }
        if ("custom_tags" !in cols) {
            db.execSQL("ALTER TABLE submissions ADD COLUMN custom_tags TEXT NOT NULL DEFAULT '[]'")
        }
        if ("stats" !in cols) {
            db.execSQL("ALTER TABLE submissions ADD COLUMN stats TEXT NOT NULL DEFAULT '{}'")
        }
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_sub_problem ON submissions(platform, problem_id, submitted_at)")
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_sub_verdict ON submissions(verdict)")
        db.execSQL(
            """CREATE TABLE IF NOT EXISTS analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id TEXT NOT NULL,
                created_at TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL DEFAULT '{}')"""
        )
        db.execSQL("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execSQL(
            """CREATE TABLE IF NOT EXISTS blacklist (
                platform TEXT NOT NULL, problem_id TEXT NOT NULL, problem_name TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '', added_at TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (platform, problem_id))"""
        )
        db.execSQL(
            """CREATE TABLE IF NOT EXISTS trash (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL DEFAULT '{}',
                deleted_at TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '')"""
        )
    }

    private val visible = "NOT EXISTS (SELECT 1 FROM blacklist b WHERE b.platform=submissions.platform AND b.problem_id=submissions.problem_id)"

    companion object {
        val VERDICT_LABELS = mapOf(
            "AC" to "通过", "WA" to "答案错误", "RE" to "运行错误", "CE" to "编译错误",
            "PE" to "格式错误", "TLE" to "超时", "MLE" to "内存超限",
            "OLE" to "输出超限", "PARTIAL" to "部分通过", "UNKNOWN" to "未知结果"
        )
        // 每个判题结果只派生一个中文标签（TLE 只打「超时」等，不再重复英文缩写）
        val AUTO_VERDICT_TAGS: Map<String, List<String>> = mapOf(
            "AC" to emptyList(), "WA" to listOf("答案错误"),
            "RE" to listOf("运行错误"), "CE" to listOf("编译错误"),
            "PE" to listOf("格式错误"), "TLE" to listOf("超时"),
            "MLE" to listOf("内存超限"), "OLE" to listOf("输出超限"),
            "PARTIAL" to listOf("部分通过"), "UNKNOWN" to emptyList()
        )
        fun verdictTags(verdict: String): List<String> =
            AUTO_VERDICT_TAGS[verdict.trim().uppercase()] ?: emptyList()

        fun mergeTags(problem: List<String>, custom: List<String>, verdict: String): List<String> {
            val seen = mutableSetOf<String>()
            val out = mutableListOf<String>()
            for (group in listOf(problem, custom, verdictTags(verdict))) {
                for (raw in group) {
                    val t = raw.trim()
                    if (t.isNotEmpty() && seen.add(t)) out.add(t)
                }
            }
            return out
        }
    }

    private fun colText(c: Cursor, name: String): String =
        if (c.columnNames.contains(name)) c.getString(c.getColumnIndexOrThrow(name)) else "[]"

    private fun rowToJson(c: Cursor): JSONObject {
        val verdict = c.getString(c.getColumnIndexOrThrow("verdict"))
        val tags = U.strings(U.array(c.getString(c.getColumnIndexOrThrow("tags"))))
        val custom = U.strings(U.array(colText(c, "custom_tags")))
        val vTags = verdictTags(verdict)
        val out = U.obj(
            "id" to c.getString(c.getColumnIndexOrThrow("id")),
            "platform" to c.getString(c.getColumnIndexOrThrow("platform")),
            "problem_id" to c.getString(c.getColumnIndexOrThrow("problem_id")),
            "problem_name" to c.getString(c.getColumnIndexOrThrow("problem_name")),
            "language" to c.getString(c.getColumnIndexOrThrow("language")),
            "source_code" to c.getString(c.getColumnIndexOrThrow("source_code")),
            "verdict" to verdict,
            "verdict_label" to (VERDICT_LABELS[verdict.uppercase()] ?: verdict),
            "verdict_tags" to JSONArray().apply { vTags.forEach { put(it) } },
            "submitted_at" to c.getString(c.getColumnIndexOrThrow("submitted_at")),
            "tags" to JSONArray().apply { tags.forEach { put(it) } },
            "custom_tags" to JSONArray().apply { custom.forEach { put(it) } },
            "all_tags" to JSONArray().apply { mergeTags(tags, custom, verdict).forEach { put(it) } },
            "git_commit" to c.getString(c.getColumnIndexOrThrow("git_commit")),
            "raw_verdict" to c.getString(c.getColumnIndexOrThrow("raw_verdict")),
            "duration_ms" to c.getInt(c.getColumnIndexOrThrow("duration_ms")),
            "memory_bytes" to c.getInt(c.getColumnIndexOrThrow("memory_bytes")),
            "raw" to U.obj(c.getString(c.getColumnIndexOrThrow("raw"))),
            "import_hash" to c.getString(c.getColumnIndexOrThrow("import_hash")),
            "stats" to U.obj(colText(c, "stats"))
        )
        return out
    }

    fun upsert(s: JSONObject) {
        val values = android.content.ContentValues().apply {
            put("id", s.optString("id"))
            put("platform", s.optString("platform"))
            put("problem_id", s.optString("problem_id"))
            put("problem_name", s.optString("problem_name"))
            put("language", s.optString("language"))
            put("source_code", s.optString("source_code"))
            put("verdict", normalizeVerdict(s.optString("verdict")))
            put("submitted_at", U.iso(s.optString("submitted_at")))
            put("tags", JSONArray().let { arr ->
                val tags = s.optJSONArray("tags")
                if (tags != null) for (i in 0 until tags.length()) arr.put(tags.optString(i))
                arr.toString()
            })
            put("custom_tags", JSONArray().let { arr ->
                val tags = s.optJSONArray("custom_tags")
                if (tags != null) for (i in 0 until tags.length()) arr.put(tags.optString(i))
                arr.toString()
            })
            put("git_commit", s.optString("git_commit"))
            put("raw_verdict", s.optString("raw_verdict", ""))
            put("duration_ms", s.optInt("duration_ms", 0))
            put("memory_bytes", s.optInt("memory_bytes", 0))
            put("raw", s.optJSONObject("raw")?.toString() ?: "{}")
            put("import_hash", s.optString("import_hash"))
            put("stats", s.optJSONObject("stats")?.toString() ?: "{}")
        }
        db.insertWithOnConflict("submissions", null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun normalizeVerdict(v: String): String {
        val map = mapOf(
            "OK" to "AC", "ACCEPTED" to "AC", "WRONG_ANSWER" to "WA",
            "RUNTIME_ERROR" to "RE", "COMPILATION_ERROR" to "CE",
            "PRESENTATION_ERROR" to "PE", "TIME_LIMIT_EXCEEDED" to "TLE",
            "MEMORY_LIMIT_EXCEEDED" to "MLE", "OUTPUT_LIMIT_EXCEEDED" to "OLE",
            "CHALLENGED" to "WA", "PARTIAL" to "PARTIAL",
            "通过" to "AC", "已通过" to "AC", "答案错误" to "WA", "错误" to "WA",
            "编译错误" to "CE", "编译失败" to "CE", "编译出错" to "CE",
            "运行错误" to "RE", "运行时错误" to "RE", "格式错误" to "PE",
            "时间超限" to "TLE", "超时" to "TLE", "内存超限" to "MLE",
            "内存超出" to "MLE", "输出超限" to "OLE", "部分通过" to "PARTIAL"
        )
        val upper = v.trim().uppercase()
        return map[upper] ?: if (upper in setOf("AC", "WA", "RE", "CE", "PE", "TLE", "MLE", "OLE", "PARTIAL", "UNKNOWN")) upper else "UNKNOWN"
    }

    fun get(id: String): JSONObject? {
        db.rawQuery("SELECT * FROM submissions WHERE id=?", arrayOf(id)).use { c ->
            return if (c.moveToFirst()) rowToJson(c) else null
        }
    }

    private fun tagClause(tag: String): Pair<String, List<String>> {
        val needle = tag.trim()
        val like = "%\"$needle\"%"
        val parts = mutableListOf("tags LIKE ?", "custom_tags LIKE ?")
        val args = mutableListOf(like, like)
        val hits = AUTO_VERDICT_TAGS.filter { (_, tags) -> needle in tags }.keys.sorted()
        if (hits.isNotEmpty()) {
            parts.add("verdict IN (${hits.joinToString(",") { "?" }})")
            args.addAll(hits)
        }
        return "(${parts.joinToString(" OR ")})" to args
    }

    fun list(verdict: String? = null, platform: String? = null, query: String? = null, tag: String? = null, limit: Int = 200): List<JSONObject> {
        val clauses = mutableListOf(visible)
        val args = mutableListOf<String>()
        if (!verdict.isNullOrEmpty()) { clauses.add("verdict=?"); args.add(verdict.uppercase()) }
        if (!platform.isNullOrEmpty()) { clauses.add("platform=?"); args.add(platform) }
        if (!query.isNullOrEmpty()) {
            clauses.add("(problem_id LIKE ? OR problem_name LIKE ? OR id LIKE ?)")
            val like = "%$query%"
            args.addAll(listOf(like, like, like))
        }
        if (!tag.isNullOrBlank()) {
            val (clause, targs) = tagClause(tag)
            clauses.add(clause); args.addAll(targs)
        }
        val sql = "SELECT * FROM submissions WHERE ${clauses.joinToString(" AND ")} ORDER BY submitted_at DESC LIMIT ?"
        args.add(limit.coerceIn(1, 2000).toString())
        db.rawQuery(sql, args.toTypedArray()).use { c ->
            val out = mutableListOf<JSONObject>()
            while (c.moveToNext()) out.add(rowToJson(c))
            return out
        }
    }

    fun allTags(): List<JSONObject> {
        val counts = linkedMapOf<String, MutableMap<String, Any>>()
        fun bump(name: String, kind: String) {
            val item = counts.getOrPut(name) { mutableMapOf("tag" to name, "count" to 0, "kinds" to mutableListOf<String>()) }
            item["count"] = (item["count"] as Int) + 1
            @Suppress("UNCHECKED_CAST")
            val kinds = item["kinds"] as MutableList<String>
            if (kind !in kinds) kinds.add(kind)
        }
        allRows().forEach { row ->
            U.strings(row.optJSONArray("tags") ?: JSONArray()).forEach { bump(it, "problem") }
            U.strings(row.optJSONArray("custom_tags") ?: JSONArray()).forEach { bump(it, "custom") }
            verdictTags(row.optString("verdict")).forEach { bump(it, "verdict") }
        }
        return counts.values.sortedWith(
            compareByDescending<MutableMap<String, Any>> { it["count"] as Int }.thenBy { it["tag"] as String }
        ).map { U.obj("tag" to it["tag"], "count" to it["count"], "kinds" to it["kinds"]) }
    }

    fun allForProblem(platform: String, problemId: String): List<JSONObject> {
        db.rawQuery(
            "SELECT * FROM submissions WHERE platform=? AND problem_id=? AND $visible ORDER BY submitted_at ASC, id ASC",
            arrayOf(platform, problemId)
        ).use { c ->
            val out = mutableListOf<JSONObject>()
            while (c.moveToNext()) out.add(rowToJson(c))
            return out
        }
    }

    fun allRows(): List<JSONObject> {
        db.rawQuery("SELECT * FROM submissions WHERE $visible ORDER BY submitted_at DESC", null).use { c ->
            val out = mutableListOf<JSONObject>()
            while (c.moveToNext()) out.add(rowToJson(c))
            return out
        }
    }

    fun count(): Int = db.rawQuery("SELECT COUNT(*) FROM submissions WHERE $visible", null).use {
        if (it.moveToFirst()) it.getInt(0) else 0
    }

    fun findByHash(hash: String): JSONObject? {
        db.rawQuery("SELECT * FROM submissions WHERE import_hash=? ORDER BY submitted_at DESC LIMIT 1", arrayOf(hash)).use { c ->
            return if (c.moveToFirst()) rowToJson(c) else null
        }
    }

    fun remove(ids: Collection<String>) {
        if (ids.isEmpty()) return
        ids.chunked(300).forEach { chunk ->
            db.execSQL("DELETE FROM submissions WHERE id IN (${chunk.joinToString(",") { "?" }})", chunk.toTypedArray())
            db.execSQL("DELETE FROM analyses WHERE submission_id IN (${chunk.joinToString(",") { "?" }})", chunk.toTypedArray())
        }
    }

    fun clearAll() {
        db.execSQL("DELETE FROM submissions")
        db.execSQL("DELETE FROM analyses")
    }

    fun stats(): JSONObject {
        val rows = allRows()
        val verdicts = JSONObject()
        val platforms = JSONObject()
        val monthly = mutableMapOf<String, Int>()
        val tags = mutableMapOf<String, MutableMap<String, Int>>()
        val solved = mutableSetOf<Pair<String, String>>()
        val attempted = mutableSetOf<Pair<String, String>>()
        val unsolved = mutableMapOf<Pair<String, String>, JSONObject>()
        // 收藏前记录的界面统计按提交（id 唯一）聚合一次，避免重复统计或漏统。
        val testpointStats = JSONObject()
        var testpointTotal = 0
        var statsCovered = 0
        var accepted = 0
        for (row in rows) {
            val snap = row.optJSONObject("stats")
            val counts = snap?.optJSONObject("testpoints")?.optJSONObject("counts")
            if (counts != null) {
                statsCovered++
                val keys = counts.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    val n = counts.optInt(k, 0)
                    if (n > 0) {
                        val upper = k.uppercase()
                        testpointStats.put(upper, testpointStats.optInt(upper) + n)
                        testpointTotal += n
                    }
                }
            }
            val verdict = row.optString("verdict")
            val platform = row.optString("platform")
            val problem = row.optString("problem_id")
            verdicts.put(verdict, verdicts.optInt(verdict) + 1)
            platforms.put(platform, platforms.optInt(platform) + 1)
            val key = platform to problem
            attempted.add(key)
            if (verdict == "AC") { accepted++; solved.add(key) }
            val month = U.iso(row.optString("submitted_at")).take(7)
            monthly[month] = (monthly[month] ?: 0) + 1
            val at = row.optString("submitted_at")
            val old = unsolved[key]?.optString("last_at") ?: ""
            if (at > old) unsolved[key] = U.obj(
                "platform" to platform, "problem_id" to problem,
                "problem_name" to row.optString("problem_name"), "verdict" to verdict, "last_at" to at
            )
            val tagArray = row.optJSONArray("all_tags") ?: row.optJSONArray("tags") ?: JSONArray()
            for (i in 0 until tagArray.length()) {
                val tag = tagArray.optString(i)
                val counter = tags.getOrPut(tag) { mutableMapOf() }
                counter["total"] = (counter["total"] ?: 0) + 1
                counter[verdict] = (counter[verdict] ?: 0) + 1
            }
        }
        val tagRows = JSONArray()
        tags.forEach { (tag, counter) ->
            val total = counter["total"] ?: 0
            val failed = total - (counter["AC"] ?: 0)
            tagRows.put(U.obj(
                "tag" to tag, "total" to total, "accepted" to (counter["AC"] ?: 0),
                "failed" to failed, "fail_rate" to if (total > 0) failed.toDouble() / total else 0.0
            ))
        }
        val monthRows = JSONArray()
        monthly.toSortedMap().forEach { (month, count) -> monthRows.put(U.obj("month" to month, "count" to count)) }
        val unsolvedRows = JSONArray()
        unsolved.filterKeys { it !in solved }.values
            .sortedByDescending { it.optString("last_at") }.take(30).forEach { unsolvedRows.put(it) }
        return U.obj(
            "total_submissions" to rows.size,
            "accepted_submissions" to accepted,
            "acceptance_rate" to if (rows.isEmpty()) 0.0 else accepted.toDouble() / rows.size,
            "solved_problems" to solved.size,
            "attempted_problems" to attempted.size,
            "verdict_distribution" to verdicts,
            "monthly" to monthRows,
            "tag_stats" to tagRows,
            "unsolved" to unsolvedRows,
            "platforms" to platforms,
            "testpoint_stats" to testpointStats,
            "testpoint_total" to testpointTotal,
            "stats_covered_submissions" to statsCovered
        )
    }

    // ---------- 黑名单 ----------

    fun blacklist(): List<JSONObject> {
        db.rawQuery("SELECT platform, problem_id, problem_name, note, added_at FROM blacklist ORDER BY added_at DESC", null).use { c ->
            val out = mutableListOf<JSONObject>()
            while (c.moveToNext()) out.add(U.obj(
                "platform" to c.getString(0), "problem_id" to c.getString(1),
                "problem_name" to c.getString(2), "note" to c.getString(3), "added_at" to c.getString(4)
            ))
            return out
        }
    }

    fun isBlacklisted(platform: String, problemId: String): Boolean {
        db.rawQuery("SELECT 1 FROM blacklist WHERE platform=? AND problem_id=?", arrayOf(platform, problemId)).use {
            return it.moveToFirst()
        }
    }

    fun syncBlacklist(items: List<JSONObject>) {
        db.execSQL("DELETE FROM blacklist")
        items.forEach {
            val values = android.content.ContentValues().apply {
                put("platform", it.optString("platform"))
                put("problem_id", it.optString("problem_id"))
                put("problem_name", it.optString("problem_name"))
                put("note", it.optString("note"))
                put("added_at", it.optString("added_at"))
            }
            db.insertWithOnConflict("blacklist", null, values, SQLiteDatabase.CONFLICT_REPLACE)
        }
    }

    // ---------- 回收站 ----------

    fun addTrash(item: JSONObject, deletedAt: String, note: String) {
        val values = android.content.ContentValues().apply {
            put("id", item.optString("id"))
            put("payload", item.toString())
            put("deleted_at", deletedAt)
            put("note", note)
        }
        db.insertWithOnConflict("trash", null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun trash(): List<JSONObject> {
        db.rawQuery("SELECT payload, deleted_at, note FROM trash ORDER BY deleted_at DESC", null).use { c ->
            val out = mutableListOf<JSONObject>()
            while (c.moveToNext()) {
                val item = U.obj(c.getString(0))
                item.put("deleted_at", c.getString(1))
                item.put("note", c.getString(2))
                out.add(item)
            }
            return out
        }
    }

    fun removeTrash(ids: Collection<String>) {
        if (ids.isEmpty()) return
        ids.chunked(300).forEach { chunk ->
            db.execSQL("DELETE FROM trash WHERE id IN (${chunk.joinToString(",") { "?" }})", chunk.toTypedArray())
        }
    }

    fun clearTrash() = db.execSQL("DELETE FROM trash")

    // ---------- 设置 / 分析 ----------

    fun setting(key: String, default: String = ""): String {
        db.rawQuery("SELECT value FROM settings WHERE key=?", arrayOf(key)).use {
            return if (it.moveToFirst()) it.getString(0) else default
        }
    }

    fun setSetting(key: String, value: String) {
        val values = android.content.ContentValues().apply { put("key", key); put("value", value) }
        db.insertWithOnConflict("settings", null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun addAnalysis(submissionId: String, kind: String, payload: JSONObject): Int {
        val values = android.content.ContentValues().apply {
            put("submission_id", submissionId)
            put("created_at", U.nowIso())
            put("kind", kind)
            put("payload", payload.toString())
        }
        return db.insert("analyses", null, values).toInt()
    }

    fun latestAnalysis(submissionId: String): JSONObject? {
        db.rawQuery("SELECT id, payload FROM analyses WHERE submission_id=? ORDER BY id DESC LIMIT 1", arrayOf(submissionId)).use { c ->
            if (!c.moveToFirst()) return null
            val payload = U.obj(c.getString(1))
            payload.put("analysis_id", c.getInt(0))
            return payload
        }
    }
}
