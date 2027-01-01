package io.github.pataclop.thermocline

import android.annotation.SuppressLint
import android.content.ClipboardManager
import android.util.Base64
import android.util.Log
import android.webkit.JavascriptInterface
import android.webkit.WebView
import androidx.webkit.WebViewCompat
import org.json.JSONException
import org.json.JSONObject
import org.json.JSONTokener
import java.security.SecureRandom

/**
 * `window.ThermoclineAndroid`, decrit dans web/API.md.
 *
 * Android montre les objets ajoutes a toutes les pages, sans dire laquelle
 * appelle. Chaque appel porte donc un mot de passe tire au demarrage, que seul
 * connait un petit script injecte dans la page de l'application et nulle part
 * ailleurs.
 */
class Bridge(private val view: WebView, private val activity: MainActivity, private val logbook: Logbook) {
    private val secrets = Secrets(activity)
    private val images = Images(activity)
    private val token = ByteArray(16).also(SecureRandom()::nextBytes).joinToString("") { "%02x".format(it) }

    @SuppressLint("RequiresFeature") // verifie par MainActivity avant de creer la page
    fun install() {
        view.addJavascriptInterface(this, "ThermoclineNative")
        WebViewCompat.addDocumentStartJavaScript(view, script(), setOf(WebPage.ORIGIN))
    }

    private fun script() = """
        if (window === window.top) (() => {
          const native = window.ThermoclineNative, token = "$token";
          const text = (value) => value == null ? "" : String(value);
          window.ThermoclineAndroid = Object.freeze({
            call: (id, name, json) => native.call(token, JSON.stringify(id), text(name), text(json) || "{}"),
            readComputer: (id, full) => native.readComputer(token, JSON.stringify(id), !!full),
            getSecret: (name) => native.getSecret(token, text(name)),
            setSecret: (name, value) => native.setSecret(token, text(name), text(value)),
            pasteKey: () => native.pasteKey(token),
            fullscreen: (mode) => native.fullscreen(token, text(mode)),
            deliverImage: (id, name, base64, share) =>
              native.deliverImage(token, JSON.stringify(id), text(name), text(base64), !!share),
          });
        })();
    """.trimIndent()

    private fun check(given: String?) {
        if (given != token) throw SecurityException("Appel refusé")
    }

    @JavascriptInterface
    fun call(given: String?, id: String, name: String, json: String) {
        check(given)
        logbook.call(name, json) { answer ->
            reply(id, answer)
            if (name == "settings" || name == "set_settings") activity.applySettings(answer)
        }
    }

    @JavascriptInterface
    fun readComputer(given: String?, id: String, full: Boolean) {
        check(given)
        activity.runOnUiThread { activity.readComputer(full) { answer -> reply(id, answer) } }
    }

    @JavascriptInterface
    fun getSecret(given: String?, name: String): String {
        check(given)
        return secrets.get(name)
    }

    @JavascriptInterface
    fun setSecret(given: String?, name: String, value: String) {
        check(given)
        secrets.set(name, value)
    }

    /** La cle GitHub copiee par le plongeur; rien d'autre du presse-papiers n'est rendu. */
    @JavascriptInterface
    fun pasteKey(given: String?): String {
        check(given)
        val clip = activity.getSystemService(ClipboardManager::class.java).primaryClip
        val text = clip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(activity)?.toString().orEmpty().trim()
        return if (GITHUB_KEY.matches(text)) text else ""
    }

    @JavascriptInterface
    fun fullscreen(given: String?, mode: String) {
        check(given)
        activity.runOnUiThread { activity.fullscreen(mode) }
    }

    /** Partage une image PNG, ou la range dans la galerie. */
    @JavascriptInterface
    fun deliverImage(given: String?, id: String, name: String, base64: String, share: Boolean) {
        check(given)
        try {
            val message = images.deliver(name, Base64.decode(base64, Base64.DEFAULT), share)
            val done = { text: String -> reply(id, JSONObject().put("ok", text).toString()) }
            if (message == null) done("") else logbook.text(message, done)
        } catch (exc: Exception) {
            Log.w("Thermocline", "Image", exc)
            logbook.text(R.string.image_failed) { reply(id, Logbook.error(it)) }
        }
    }

    /** `id` est rendu avec son type d'origine, nombre ou texte. */
    private fun reply(id: String, answer: String) {
        val value = try {
            JSONTokener(id).nextValue()
        } catch (_: JSONException) {
            return
        }
        send("thermoclineReply", if (value is Number) value.toString() else quote(value.toString()), quote(answer))
    }

    fun progress(text: String) = send("thermoclineProgress", quote(text))

    fun cable(plugged: Boolean) = send("thermoclineCable", plugged.toString())

    private fun quote(text: String): String = JSONObject.quote(text)

    private fun send(function: String, vararg arguments: String) = activity.runOnUiThread {
        if (!activity.isDestroyed) {
            view.evaluateJavascript("window.$function && window.$function(${arguments.joinToString()})", null)
        }
    }

    private companion object {
        val GITHUB_KEY = Regex("(github_pat|gh[a-z])_[A-Za-z0-9_]{20,}")
    }
}
