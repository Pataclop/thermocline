package io.github.pataclop.thermocline

import android.content.Context
import android.webkit.WebResourceResponse
import androidx.webkit.WebViewAssetLoader
import java.io.IOException

/** Sert le dossier `web/` du depot sous une adresse https reservee a cet usage. */
object WebPage {
    const val ORIGIN = "https://${WebViewAssetLoader.DEFAULT_DOMAIN}"
    const val HOME = "$ORIGIN/index.html"

    private val TYPES = mapOf(
        "html" to "text/html", "css" to "text/css", "js" to "text/javascript",
        "mjs" to "text/javascript", "json" to "application/json",
        "webmanifest" to "application/manifest+json", "svg" to "image/svg+xml",
        "png" to "image/png", "jpg" to "image/jpeg", "webp" to "image/webp",
        "ico" to "image/x-icon", "woff2" to "font/woff2", "wasm" to "application/wasm",
        "txt" to "text/plain",
    )

    /** Aucun cadre: le pont ne doit jamais se trouver a cote d'une page etrangere. */
    private val HEADERS = mapOf(
        "Content-Security-Policy" to "frame-src 'none'; object-src 'none'; base-uri 'none'",
        "X-Content-Type-Options" to "nosniff",
        "Cache-Control" to "no-store",
    )

    fun loader(context: Context): WebViewAssetLoader =
        WebViewAssetLoader.Builder().addPathHandler("/") { path -> open(context, path) }.build()

    private fun open(context: Context, path: String): WebResourceResponse {
        val file = path.ifEmpty { "index.html" }
        val extension = file.substringAfterLast('.', "")
        return try {
            val type = TYPES[extension] ?: "application/octet-stream"
            val charset = if (type.startsWith("text/") || extension == "json") "utf-8" else null
            WebResourceResponse(type, charset, 200, "OK", HEADERS, context.assets.open("web/$file"))
        } catch (_: IOException) {
            WebResourceResponse("text/plain", "utf-8", 404, "Not Found", HEADERS, "".byteInputStream())
        }
    }
}
