package io.github.pataclop.thermocline

import android.content.ContentValues
import android.content.Intent
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import androidx.core.content.FileProvider
import java.io.File
import java.io.IOException

/** Fait sortir une fiche du carnet: vers une autre application, ou dans la galerie. */
class Images(private val activity: MainActivity) {
    /** Rend le texte a afficher, ou rien quand Android montre deja quelque chose. */
    fun deliver(name: String, content: ByteArray, share: Boolean): Int? {
        // Avant Android 10, la galerie demande un droit sur tous les fichiers:
        // le partage permet la meme chose sans lui.
        if (share || Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            share(name, content)
            return null
        }
        val values = ContentValues().apply {
            put(MediaStore.Images.Media.DISPLAY_NAME, name)
            put(MediaStore.Images.Media.MIME_TYPE, TYPE)
            put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/Thermocline")
        }
        val resolver = activity.contentResolver
        val target = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
            ?: throw IOException("Galerie indisponible")
        try {
            val stream = resolver.openOutputStream(target) ?: throw IOException("Galerie fermée")
            stream.use { it.write(content) }
        } catch (exc: IOException) {
            resolver.delete(target, null, null)
            throw exc
        }
        return R.string.image_saved
    }

    private fun share(name: String, content: ByteArray) {
        val folder = File(activity.cacheDir, "fiches").apply {
            deleteRecursively()
            mkdirs()
        }
        // Le nom vient de la page: on n'en garde que la fin, jamais un chemin.
        val file = File(folder, File(name).name).apply { writeBytes(content) }
        val address = FileProvider.getUriForFile(activity, "${activity.packageName}.fiches", file)
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = TYPE
            putExtra(Intent.EXTRA_STREAM, address)
            clipData = android.content.ClipData.newRawUri(name, address)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        activity.startActivity(Intent.createChooser(intent, null))
    }

    private companion object {
        const val TYPE = "image/png"
    }
}
