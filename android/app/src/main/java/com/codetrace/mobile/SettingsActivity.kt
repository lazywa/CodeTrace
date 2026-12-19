package com.codetrace.mobile

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import androidx.core.content.FileProvider
import android.view.Gravity
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import java.io.File
import java.io.FileOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

class SettingsActivity : Activity() {

    private lateinit var localRadio: RadioButton
    private lateinit var remoteRadio: RadioButton
    private lateinit var hostEdit: EditText
    private lateinit var statusText: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        title = "连接与数据"

        val pad = (18 * resources.displayMetrics.density).toInt()
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
        }
        val scroll = ScrollView(this).apply {
            isFillViewport = true
            setBackgroundColor(Color.WHITE)
            addView(root)
        }
        // 同样避开状态栏、挖孔、导航栏与输入法，避免设置项被遮挡。
        val wrapper = FrameLayout(this).apply {
            setBackgroundColor(Color.WHITE)
            addView(scroll, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
            ))
        }

        root.addView(TextView(this).apply {
            text = "运行模式"
            textSize = 18f
            setPadding(0, 0, 0, pad / 2)
        })
        val group = RadioGroup(this).apply { orientation = RadioGroup.VERTICAL }
        localRadio = RadioButton(this).apply { text = "手机本地（数据存在手机里，离线可用）" }
        remoteRadio = RadioButton(this).apply { text = "连接电脑（使用电脑上运行的完整后端）" }
        group.addView(localRadio)
        group.addView(remoteRadio)
        root.addView(group)

        if (Prefs.mode(this) == "remote") remoteRadio.isChecked = true else localRadio.isChecked = true

        hostEdit = EditText(this).apply {
            hint = "电脑局域网 IP，例如 192.168.1.8"
            setText(Prefs.host(this@SettingsActivity))
            isSingleLine = true
            textSize = 15f
        }
        root.addView(hostEdit)
        statusText = TextView(this).apply {
            text = "连接电脑时，电脑需运行 CodeTrace 并允许防火墙通过 8787 端口。"
            textSize = 13f
            setPadding(0, pad / 3, 0, pad / 2)
        }
        root.addView(statusText)

        root.addView(Button(this).apply {
            text = "保存并回到工作台"
            isAllCaps = false
            setOnClickListener {
                Prefs.save(this@SettingsActivity, if (remoteRadio.isChecked) "remote" else "local", hostEdit.text.toString())
                Toast.makeText(this@SettingsActivity, "设置已保存，页面即将刷新", Toast.LENGTH_SHORT).show()
                finish()
            }
        })

        root.addView(TextView(this).apply {
            text = "数据迁移（手机 ↔ 电脑）"
            textSize = 18f
            setPadding(0, pad, 0, pad / 2)
        })
        root.addView(TextView(this).apply {
            text = "导出的 zip 包含 submissions-repo、index、testdata，可直接放到电脑项目目录的 data/ 下；反之亦然。"
            textSize = 13f
            setPadding(0, 0, 0, pad / 2)
        })

        root.addView(Button(this).apply {
            text = "导出数据为 zip"
            isAllCaps = false
            setOnClickListener {
                val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                    type = "application/zip"
                    addCategory(Intent.CATEGORY_OPENABLE)
                    putExtra(Intent.EXTRA_TITLE, "codetrace-data.zip")
                }
                startActivityForResult(intent, 1001)
            }
        })
        root.addView(Button(this).apply {
            text = "快捷生成 zip（一键打包并分享）"
            isAllCaps = false
            setOnClickListener {
                Thread {
                    try {
                        val out = quickZip()
                        ui("已生成：${out.name}，正在打开分享")
                        runOnUiThread { shareFile(out) }
                    } catch (e: Exception) {
                        ui("生成失败：${e.message}")
                    }
                }.start()
            }
        })
        root.addView(Button(this).apply {
            text = "从 zip 导入数据"
            isAllCaps = false
            setOnClickListener {
                val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    type = "application/zip"
                    addCategory(Intent.CATEGORY_OPENABLE)
                }
                startActivityForResult(intent, 1002)
            }
        })
        root.addView(Button(this).apply {
            text = "返回工作台"
            isAllCaps = false
            setOnClickListener { finish() }
        })

        setContentView(wrapper)
        SafeArea.apply(this, wrapper, includeIme = true)
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        val uri = data?.data ?: return
        if (resultCode != RESULT_OK) return
        Thread {
            try {
                when (requestCode) {
                    1001 -> { zipDir(U.dataDir(this), uri); ui("数据已导出") }
                    1002 -> { importZip(uri); ui("数据已导入，请返回工作台刷新") }
                }
            } catch (e: Exception) {
                ui("操作失败：${e.message}")
            }
        }.start()
    }

    private fun ui(message: String) = runOnUiThread {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show()
        statusText.text = message
    }

    private fun zipDir(source: File, uri: Uri) {
        contentResolver.openOutputStream(uri).use { out ->
            ZipOutputStream(out).use { zip ->
                source.walkTopDown().filter { it.isFile }.forEach { file ->
                    val relative = file.relativeTo(source).path.replace('\\', '/')
                    zip.putNextEntry(ZipEntry(relative))
                    file.inputStream().use { it.copyTo(zip) }
                    zip.closeEntry()
                }
            }
        }
    }

    /** 一键把当前数据打成 zip 放到应用缓存目录，返回文件（可直接分享/上传）。 */
    private fun quickZip(): File {
        val out = File(cacheDir, "codetrace-data.zip")
        if (out.exists()) out.delete()
        FileOutputStream(out).use { fos ->
            ZipOutputStream(fos).use { zip ->
                val source = U.dataDir(this)
                if (!source.exists() || !File(source, "submissions-repo/.git").exists()) {
                    throw IllegalStateException("本地尚无数据，请先导入或同步")
                }
                source.walkTopDown().filter { it.isFile }.forEach { file ->
                    val relative = file.relativeTo(source).path.replace('\\', '/')
                    zip.putNextEntry(ZipEntry(relative))
                    file.inputStream().use { it.copyTo(zip) }
                    zip.closeEntry()
                }
            }
        }
        return out
    }

    /** 用系统分享面板把生成的 zip 发出去（保存到文件、发送到电脑等）。 */
    private fun shareFile(file: File) {
        val uri = try {
            FileProvider.getUriForFile(this, "$packageName.fileprovider", file)
        } catch (_: Exception) {
            null
        }
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "application/zip"
            putExtra(Intent.EXTRA_STREAM, uri ?: Uri.fromFile(file))
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        try {
            startActivity(Intent.createChooser(intent, "分享 CodeTrace 数据 zip"))
        } catch (_: Exception) {
            ui("zip 已生成：${file.absolutePath}")
        }
    }

    private fun importZip(uri: Uri) {
        val temp = File(cacheDir, "codetrace-import-${System.currentTimeMillis()}")
        temp.mkdirs()
        contentResolver.openInputStream(uri).use { input ->
            ZipInputStream(input).use { zip ->
                var entry = zip.nextEntry
                while (entry != null) {
                    val target = File(temp, entry.name)
                    if (!target.canonicalPath.startsWith(temp.canonicalPath)) {
                        throw IllegalArgumentException("压缩包里含有非法路径：${entry.name}")
                    }
                    if (entry.isDirectory) {
                        target.mkdirs()
                    } else {
                        target.parentFile?.mkdirs()
                        FileOutputStream(target).use { zip.copyTo(it) }
                    }
                    zip.closeEntry()
                    entry = zip.nextEntry
                }
            }
        }
        if (!File(temp, "submissions-repo/.git").exists()) {
            temp.deleteRecursively()
            throw IllegalArgumentException("压缩包里没有 submissions-repo/.git，不是 CodeTrace 数据")
        }
        val current = U.dataDir(this)
        val backup = File(cacheDir, "codetrace-backup-${System.currentTimeMillis()}")
        if (current.exists()) current.renameTo(backup)
        temp.renameTo(current)
        if (current.exists() && backup.exists()) backup.deleteRecursively()
    }
}
