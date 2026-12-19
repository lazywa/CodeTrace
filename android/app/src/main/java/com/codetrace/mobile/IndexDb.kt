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
                git_commit TEXT NOT NULL DEFAULT '', raw_verdict TEXT,
                duration_ms INTEGER, memory_bytes INTEGER,
                raw TEXT NOT NULL DEFAULT '{}', import_hash TEXT NOT NULL DEFAULT '')"""
        )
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

    private fun rowToJson(c: Cursor): JSONObject = U.obj(
        "id" to c.getString(c.getColumnIndexOrThrow("id")),
        "platform" to c.getString(c.getColumnIndexOrThrow("platform")),
        "problem_id" to c.getString(c.getColumnIndexOrThrow("problem_id")),
        "problem_name" to c.getString(c.getColumnIndexOrThrow("problem_name")),
        "language" to c.getString(c.getColumnIndexOrThrow("language")),
        "source_code" to c.getString(c.getColumnIndexOrThrow("source_code")),
        "verdict" to c.getString(c.getColumnIndexOrThrow("verdict")),
        "submitted_at" to c.getString(c.getColumnIndexOrThrow("submitted_at")),
        "tags" to U.array(c.getString(c.getColumnIndexOrThrow("tags"))),
        "git_commit" to c.getString(c.getColumnIndexOrThrow("git_commit")),
        "raw_verdict" to c.getString(c.getColumnIndexOrThrow("raw_verdict")),
        "duration_ms" to c.getInt(c.getColumnIndexOrThrow("duration_ms")),
        "memory_bytes" to c.getInt(c.getColumnIndexOrThrow("memory_bytes")),
        "raw" to U.obj(c.getString(c.getColumnIndexOrThrow("raw"))),
        "import_hash" to c.getString(c.getColumnIndexOrThrow("import_hash"))
    )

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
            put("git_commit", s.optString("git_commit"))
            put("raw_verdict", s.optString("raw_verdict", ""))
            put("duration_ms", s.optInt("duration_ms", 0))
            put("memory_bytes", s.optInt("memory_bytes", 0))
            put("raw", s.optJSONObject("raw")?.toString() ?: "{}")
            put("import_hash", s.optString("import_hash"))
        }
        db.insertWithOnConflict("submissions", null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun normalizeVerdict(v: String): String {
        val map = mapOf(
            "OK" to "AC", "ACCEPTED" to "AC", "WRONG_ANSWER" to "WA",
            "RUNTIME_ERROR" to "RE", "COMPILATION_ERROR" to "CE",
            "PRESENTATION_ERROR" to "PE", "TIME_LIMIT_EXCEEDED" to "TLE",
            "MEMORY_LIMIT_EXCEEDED" to "MLE", "OUTPUT_LIMIT_EXCEEDED" to "OLE",
            "CHALLENGED" to "WA", "PARTIAL" to "PARTIAL"
        )
        val upper = v.trim().uppercase()
        return map[upper] ?: if (upper in setOf("AC", "WA", "RE", "CE", "PE", "TLE", "MLE", "OLE", "PARTIAL", "UNKNOWN")) upper else "UNKNOWN"
    }

    fun get(id: String): JSONObject? {
        db.rawQuery("SELECT * FROM submissions WHERE id=?", arrayOf(id)).use { c ->
            return if (c.moveToFirst()) rowToJson(c) else null
        }
    }

    fun list(verdict: String? = null, platform: String? = null, query: String? = null, limit: Int = 200): List<JSONObject> {
        val clauses = mutableListOf(visible)
        val args = mutableListOf<String>()
        if (!verdict.isNullOrEmpty()) { clauses.add("verdict=?"); args.add(verdict.uppercase()) }
        if (!platform.isNullOrEmpty()) { clauses.add("platform=?"); args.add(platform) }
        if (!query.isNullOrEmpty()) {
            clauses.add("(problem_id LIKE ? OR problem_name LIKE ? OR id LIKE ?)")
            val like = "%$query%"
            args.addAll(listOf(like, like, like))
        }
        val sql = "SELECT * FROM submissions WHERE ${clauses.joinToString(" AND ")} ORDER BY submitted_at DESC LIMIT ?"
        args.add(limit.coerceIn(1, 2000).toString())
        db.rawQuery(sql, args.toTypedArray()).use { c ->
            val out = mutableListOf<JSONObject>()
            while (c.moveToNext()) out.add(rowToJson(c))
            return out
        }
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
        var accepted = 0
        for (row in rows) {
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
            val tagArray = row.optJSONArray("tags") ?: JSONArray()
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
            "platforms" to platforms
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
