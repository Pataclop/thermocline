package io.github.pataclop.thermocline

import android.content.Context
import android.content.res.Configuration
import android.system.Os
import android.util.Log
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import java.util.Locale
import java.util.concurrent.Executors

/** Recoit l'avancement; une seule methode, pour que Python l'appelle comme une fonction. */
fun interface Progress {
    fun report(text: String)
}

/**
 * Le carnet, ecrit en Python (`thermocline/mobile.py`).
 *
 * Python demarre, importe et s'execute sur un seul et meme fil: la connexion
 * SQLite l'exige. Les reponses sont rendues sur ce fil; a l'appelant d'en changer.
 */
class Logbook(private val context: Context) {
    private val thread = Executors.newSingleThreadExecutor { Thread(it, "carnet") }
    private val python by lazy(LazyThreadSafetyMode.NONE, ::start)
    private val mobile: PyObject by lazy(LazyThreadSafetyMode.NONE) { python.getModule("thermocline.mobile") }

    private fun start(): Python {
        val home = context.filesDir
        // Une base vide, creee d'avance, evite de chercher un ancien carnet.
        File(home, "dives.sqlite").createNewFile()
        // Avant le demarrage: Python ne lit l'environnement qu'une fois.
        Os.setenv("THERMOCLINE_HOME", home.path, true)
        Os.setenv("THERMOCLINE_LANG", Locale.getDefault().language, true)
        if (!Python.isStarted()) Python.start(AndroidPlatform(context))
        return Python.getInstance()
    }

    /** Execute `action` sur le fil du carnet et rend son JSON, ou l'erreur a afficher. */
    private fun answer(done: (String) -> Unit, action: () -> String) {
        thread.execute {
            val json = try {
                action()
            } catch (exc: Throwable) {
                Log.e(TAG, "Carnet inutilisable", exc)
                error(context.getString(R.string.logbook_failed, exc.message))
            }
            done(json)
        }
    }

    fun call(name: String, json: String, done: (String) -> Unit) =
        answer(done) { mobile.callAttr("call", name, json).toString() }

    fun readComputer(link: Link, full: Boolean, progress: (String) -> Unit, done: (String) -> Unit) {
        // Une lambda ou une reference Kotlin a parfois deux interfaces, et Python
        // refuse alors de l'appeler: cet objet n'en a qu'une.
        val report = object : Progress {
            override fun report(text: String) = progress(text)
        }
        answer(done) { mobile.callAttr("read_computer", link, full, report).toString() }
    }

    /** Execute autre chose sur le fil du carnet, ou Python est demarre. */
    internal fun run(action: (Python) -> Unit) = thread.execute { action(python) }

    /** Une phrase dans la langue du carnet, qui n'est pas toujours celle du telephone. */
    fun text(id: Int, done: (String) -> Unit) = thread.execute { done(text(id)) }

    /** A appeler sur le fil du carnet. */
    fun text(id: Int): String =
        runCatching { localized().getString(id) }.getOrElse { context.getString(id) }

    private fun localized(): Context {
        val language = python.getModule("thermocline.i18n").callAttr("language").toString()
        val configuration = Configuration(context.resources.configuration)
        configuration.setLocale(Locale.forLanguageTag(language))
        return context.createConfigurationContext(configuration)
    }

    companion object {
        private const val TAG = "Thermocline"

        /** Meme emballage que `mobile._answer`. */
        fun error(message: String): String = JSONObject().put("error", message).toString()
    }
}
