package com.codetrace.mobile

import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.util.zip.DeflaterOutputStream
import java.util.zip.InflaterInputStream

/**
 * 轻量 Git 兼容层：只处理 CodeTrace 用到的松散对象（blob/tree/commit）。
 * 桌面端 data/submissions-repo 里没有 packfile，因此同一份目录可直接搬到手机上继续用。
 */
class GitRepo(private val dir: File) {

    data class Commit(
        val sha: String,
        val tree: String,
        val parent: String,
        val author: String,
        val committer: String,
        val message: String
    ) {
        val kind: String get() = meta().optString("kind", "submission")
        fun meta(): JSONObject = extractMeta(message)
    }

    private val dotGit = File(dir, ".git")
    private val objects = File(dotGit, "objects")
    private val refs = File(File(dotGit, "refs"), "heads")
    private val headFile = File(dotGit, "HEAD")

    init {
        objects.mkdirs()
        refs.mkdirs()
        if (!headFile.exists()) headFile.writeText("ref: refs/heads/master\n")
        if (head().isEmpty()) {
            val attrs = writeObject("blob", "* -text\n".toByteArray(Charsets.UTF_8))
            val tree = writeFlatTree(mapOf(".gitattributes" to attrs))
            val msg = "chore: initialize CodeTrace archive\n\n" + commitBody(
                U.obj("kind" to "bootstrap")
            ).toString()
            setHead(writeCommit(tree, "", msg, U.nowIso()))
        }
    }

    // ---------- 对象层 ----------

    private fun objectFile(sha: String): File = File(objects, sha.substring(0, 2) + "/" + sha.substring(2))

    fun objectType(sha: String): String {
        val f = objectFile(sha)
        if (!f.exists()) return ""
        return try {
            val raw = InflaterInputStream(FileInputStream(f)).readBytes()
            val nul = raw.indexOf(0)
            if (nul < 0) "" else String(raw, 0, nul, Charsets.UTF_8).substringBefore(' ')
        } catch (_: Exception) {
            ""
        }
    }

    private fun readObject(sha: String): ByteArray {
        val f = objectFile(sha)
        if (!f.exists()) throw IllegalArgumentException("Git 对象不存在：$sha")
        val raw = InflaterInputStream(FileInputStream(f)).readBytes()
        val nul = raw.indexOf(0)
        if (nul < 0) throw IllegalArgumentException("Git 对象格式错误：$sha")
        return raw.copyOfRange(nul + 1, raw.size)
    }

    fun writeObject(type: String, content: ByteArray): String {
        val header = "$type ${content.size}\u0000".toByteArray(Charsets.UTF_8)
        val full = header + content
        val sha = U.hex(U.sha1(full))
        val target = objectFile(sha)
        if (!target.exists()) {
            target.parentFile.mkdirs()
            DeflaterOutputStream(FileOutputStream(target)).use { it.write(full) }
        }
        return sha
    }

    fun blob(sha: String): String = String(readObject(sha), Charsets.UTF_8)

    // ---------- 树 ----------

    private fun readTreeRaw(sha: String): List<Triple<String, String, String>> {
        val data = readObject(sha)
        val out = mutableListOf<Triple<String, String, String>>()
        var i = 0
        while (i < data.size - 20) {
            val space = indexOfByte(data, 32.toByte(), i)
            val nul = indexOfByte(data, 0.toByte(), space + 1)
            if (space < 0 || nul < 0 || nul + 21 > data.size) break
            val mode = String(data, i, space - i, Charsets.UTF_8)
            val name = String(data, space + 1, nul - space - 1, Charsets.UTF_8)
            val child = U.hex(data.copyOfRange(nul + 1, nul + 21))
            out.add(Triple(name, mode, child))
            i = nul + 21
        }
        return out
    }

    fun flatTree(sha: String, prefix: String = ""): MutableMap<String, String> {
        val result = mutableMapOf<String, String>()
        if (sha.isEmpty()) return result
        for ((name, _, child) in readTreeRaw(sha)) {
            val path = if (prefix.isEmpty()) name else "$prefix/$name"
            if (objectType(child) == "tree") result.putAll(flatTree(child, path)) else result[path] = child
        }
        return result
    }

    fun writeFlatTree(paths: Map<String, String>): String {
        val root = mutableMapOf<String, Any>()
        for ((path, sha) in paths) {
            val parts = path.split('/').filter { it.isNotEmpty() }
            if (parts.isEmpty()) continue
            var node = root
            for (part in parts.dropLast(1)) {
                val existing = node[part]
                node = if (existing is MutableMap<*, *>) {
                    @Suppress("UNCHECKED_CAST") (existing as MutableMap<String, Any>)
                } else {
                    val created = mutableMapOf<String, Any>()
                    node[part] = created
                    created
                }
            }
            node[parts.last()] = sha
        }

        fun build(node: MutableMap<String, Any>): String {
            val entries = node.map { (name, value) ->
                val isTree = value is MutableMap<*, *>
                val child = if (isTree) {
                    @Suppress("UNCHECKED_CAST") build(value as MutableMap<String, Any>)
                } else value as String
                Triple(name, if (isTree) "40000" else "100644", child)
            }.sortedBy { it.first + if (it.second == "40000") "/" else "" }
            val buffer = ByteArrayOutputStream()
            for ((name, mode, sha) in entries) {
                buffer.write(mode.toByteArray(Charsets.UTF_8))
                buffer.write(32)
                buffer.write(name.toByteArray(Charsets.UTF_8))
                buffer.write(0)
                buffer.write(U.unhex(sha))
            }
            return writeObject("tree", buffer.toByteArray())
        }
        return build(root)
    }

    // ---------- 提交 ----------

    fun commit(sha: String): Commit? {
        if (sha.isEmpty()) return null
        val content = String(readObject(sha), Charsets.UTF_8)
        val parts = content.split("\n\n", limit = 2)
        val header = parts[0].lines()
        val message = if (parts.size > 1) parts[1] else ""
        var tree = ""
        var parent = ""
        var author = ""
        var committer = ""
        for (line in header) {
            when {
                line.startsWith("tree ") -> tree = line.removePrefix("tree ")
                line.startsWith("parent ") -> parent = line.removePrefix("parent ")
                line.startsWith("author ") -> author = line.removePrefix("author ")
                line.startsWith("committer ") -> committer = line.removePrefix("committer ")
            }
        }
        return Commit(sha, tree, parent, author, committer, message)
    }

    fun writeCommit(
        tree: String,
        parent: String,
        message: String,
        iso: String,
        authorLine: String? = null,
        committerLine: String? = null
    ): String {
        val (epoch, zone) = U.gitDate(iso)
        val identity = "CodeTrace <codetrace@local>"
        val author = authorLine ?: "$identity $epoch $zone"
        val committer = committerLine ?: "$identity $epoch $zone"
        val sb = StringBuilder()
        sb.append("tree $tree\n")
        if (parent.isNotEmpty()) sb.append("parent $parent\n")
        sb.append("author $author\n")
        sb.append("committer $committer\n\n")
        sb.append(message)
        if (!message.endsWith("\n")) sb.append('\n')
        return writeObject("commit", sb.toString().toByteArray(Charsets.UTF_8))
    }

    fun head(): String {
        val ref = headFile.readText().trim()
        val target = if (ref.startsWith("ref: ")) File(dotGit, ref.removePrefix("ref: ").trim()) else headFile
        return if (target.exists()) target.readText().trim() else ""
    }

    fun setHead(sha: String) {
        val ref = headFile.readText().trim()
        if (ref.startsWith("ref: ")) {
            val target = File(dotGit, ref.removePrefix("ref: ").trim())
            target.parentFile.mkdirs()
            target.writeText(sha + "\n")
        } else {
            headFile.writeText(sha + "\n")
        }
    }

    fun log(): List<Commit> {
        val result = mutableListOf<Commit>()
        var sha = head()
        val guard = mutableSetOf<String>()
        while (sha.isNotEmpty() && guard.add(sha)) {
            val c = commit(sha) ?: break
            result.add(c)
            sha = c.parent
        }
        return result.asReversed()
    }

    /** 提交相对父提交新增的文件路径。 */
    fun addedPaths(c: Commit): Set<String> {
        val parent = commit(c.parent)
        val before = parent?.tree?.let { flatTree(it) }?.keys ?: emptySet()
        return flatTree(c.tree).keys - before
    }

    /** 追加一个提交：changes 中 null 表示删除该文件。 */
    fun commitChanges(
        message: String,
        iso: String,
        changes: Map<String, String?>,
        parent: String = head()
    ): String {
        val paths = if (parent.isEmpty()) mutableMapOf() else flatTree(commit(parent)?.tree ?: "").toMutableMap()
        for ((path, content) in changes) {
            if (content == null) paths.remove(path) else paths[path] = writeObject("blob", content.toByteArray(Charsets.UTF_8))
        }
        return writeCommit(writeFlatTree(paths), parent, message, iso)
    }

    /** 永久删除：按保留的提交重放历史，目标提交与墓碑提交都不保留。 */
    fun rewrite(dropIds: Set<String>): String {
        val commits = log()
        val droppedPaths = mutableSetOf<String>()
        for (c in commits) {
            val meta = c.meta()
            val kind = meta.optString("kind", "submission")
            val sid = meta.optString("id")
            val origin = meta.optString("original_id")
            if (kind == "submission" && sid in dropIds || kind == "fix" && origin in dropIds || kind == "tombstone") {
                droppedPaths.addAll(addedPaths(c))
            }
        }
        var newParent = ""
        for (c in commits) {
            val meta = c.meta()
            val kind = meta.optString("kind", "submission")
            val sid = meta.optString("id")
            val origin = meta.optString("original_id")
            if (kind == "submission" && sid in dropIds || kind == "fix" && origin in dropIds || kind == "tombstone") continue
            val paths = flatTree(c.tree).filterKeys { it !in droppedPaths }
            val newTree = writeFlatTree(paths)
            newParent = writeCommit(newTree, newParent, c.message, U.nowIso(), c.author, c.committer)
        }
        setHead(newParent)
        return newParent
    }

    // ---------- 元数据 ----------

    fun commitBody(meta: JSONObject, note: String = ""): String {
        val lines = mutableListOf<String>()
        if (note.isNotBlank()) lines.add(note.trim())
        lines.add("")
        lines.add(BEGIN)
        lines.add(meta.toString())
        lines.add(END)
        lines.add("")
        return lines.joinToString("\n")
    }

    fun message(subject: String, meta: JSONObject, note: String = ""): String =
        "$subject\n\n" + commitBody(meta, note)

    private fun indexOfByte(data: ByteArray, value: Byte, from: Int): Int {
        for (i in from until data.size) if (data[i] == value) return i
        return -1
    }

    companion object {
        const val BEGIN = "---codetrace-meta---"
        const val END = "---/codetrace-meta---"
        const val BLACKLIST_FILE = ".codetrace/blacklist.json"

        fun extractMeta(message: String): JSONObject {
            if (!message.contains(BEGIN) || !message.contains(END)) return JSONObject()
            return try {
                JSONObject(message.substringAfter(BEGIN).substringBefore(END).trim())
            } catch (_: Exception) {
                JSONObject()
            }
        }
    }
}
