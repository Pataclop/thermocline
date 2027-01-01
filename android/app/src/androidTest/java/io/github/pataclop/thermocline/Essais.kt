package io.github.pataclop.thermocline

import androidx.test.platform.app.InstrumentationRegistry
import com.chaquo.python.Python
import org.json.JSONObject
import org.junit.Assert.assertTrue
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit

/** Raccourcis partages par les essais. */
object Essais {
    private val app: ThermoclineApp
        get() = InstrumentationRegistry.getInstrumentation().targetContext.applicationContext as ThermoclineApp
    val logbook get() = app.logbook

    fun <T> wait(start: (CompletableFuture<T>) -> Unit): T =
        CompletableFuture<T>().also(start).get(60, TimeUnit.SECONDS)

    fun <T> python(action: (Python) -> T): T = wait { done ->
        logbook.run { python ->
            try {
                done.complete(action(python))
            } catch (exc: Throwable) {
                done.completeExceptionally(exc)
            }
        }
    }

    /** Memoire d'un Quad qui contient trois plongees. */
    fun flash(): ByteArray =
        python { it.getModule("essai").callAttr("flash").toJava(ByteArray::class.java) }

    fun restart(wipe: Boolean = false) = python { it.getModule("essai").callAttr("restart", wipe) }

    fun answer(name: String, parameters: String = "{}"): JSONObject =
        JSONObject(wait<String> { done -> logbook.call(name, parameters) { done.complete(it) } })

    fun ok(name: String, parameters: String = "{}"): Any {
        val answer = answer(name, parameters)
        assertTrue("$name : $answer", answer.has("ok"))
        return answer.get("ok")
    }

    fun read(port: SerialPort, full: Boolean = false, steps: MutableList<String> = mutableListOf()): JSONObject {
        val link = CableLink(port, logbook::text)
        return JSONObject(wait<String> { done -> logbook.readComputer(link, full, { steps += it }) { done.complete(it) } })
    }
}
