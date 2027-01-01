package io.github.pataclop.thermocline

import android.app.Activity
import android.app.Instrumentation
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import android.view.ViewGroup
import android.webkit.WebView
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/** La vraie page, dans la vraie fenetre, avec son pont. */
@RunWith(AndroidJUnit4::class)
class PageTest {
    private lateinit var scenario: ActivityScenario<MainActivity>

    @Before
    fun open() {
        Essais.restart(wipe = true)
        scenario = ActivityScenario.launch(MainActivity::class.java)
        until("document.readyState === 'complete' && !!window.ThermoclineAndroid")
    }

    @After
    fun close() = scenario.close()

    private fun page(activity: MainActivity): WebView =
        (activity.findViewById<ViewGroup>(android.R.id.content).getChildAt(0) as ViewGroup).getChildAt(0) as WebView

    /** Valeur JavaScript, relue depuis le JSON que rend la page. */
    private fun js(script: String): Any? = JSONArray("[" + Essais.wait { done ->
        scenario.onActivity { page(it).evaluateJavascript(script) { value -> done.complete(value) } }
    } + "]").get(0)

    private fun until(condition: String) {
        repeat(300) {
            if (js("!!($condition)") == true) return
            Thread.sleep(100)
        }
        throw AssertionError("Jamais vrai : $condition — ${js("document.body && document.body.innerText")}")
    }

    /** Passe par le pont, sans gener les reponses qu'attend la page. */
    private fun call(name: String, parameters: JSONObject = JSONObject()): JSONObject {
        js("""
            window.essai = null;
            window.avant ??= window.thermoclineReply;
            window.thermoclineReply = (id, json) => id === "essai" ? window.essai = json : window.avant?.(id, json);
            ThermoclineAndroid.call("essai", "$name", ${JSONObject.quote(parameters.toString())}); 0
        """)
        until("window.essai")
        return JSONObject(js("window.essai") as String)
    }

    @Test
    fun thePageShowsTheLogbook() = until("document.querySelector('nav') && document.body.innerText.trim().length > 20")

    @Test
    fun textCrossesTheBridgeUntouched() {
        call("demo")
        val uid = call("dives").getJSONArray("ok").getJSONObject(0).getString("uid")
        val site = "</script>'\"\\\u2028\n« épave » \uD83D\uDC20 \${1}"
        val saved = call("save", JSONObject().put("uid", uid).put("fields", JSONObject().put("notes", site)))
        assertEquals(site, saved.getJSONObject("ok").getString("notes"))
    }

    @Test
    fun secretsAreKeptEncrypted() {
        js("ThermoclineAndroid.setSecret('essai', 'github_pat_é123'); 0")
        assertEquals("github_pat_é123", js("ThermoclineAndroid.getSecret('essai')"))
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        assertEquals("github_pat_é123", Secrets(context).get("essai"))
        val kept = context.getSharedPreferences("secrets", Context.MODE_PRIVATE).all.toString()
        assertTrue(kept.contains("essai") && !kept.contains("github_pat"))
        js("ThermoclineAndroid.setSecret('essai', ''); 0")
        assertEquals("", js("ThermoclineAndroid.getSecret('essai')"))
    }

    @Test
    fun onlyThePageMayCallTheLogbook() {
        assertEquals("refus", js("try { ThermoclineNative.getSecret('faux', 'x') } catch { 'refus' }"))

        // Un lien exterieur part vers le navigateur, et la page reste.
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val links = IntentFilter(Intent.ACTION_VIEW).apply {
            addDataScheme("https")
            addCategory(Intent.CATEGORY_BROWSABLE)
        }
        val monitor = Instrumentation.ActivityMonitor(
            links, Instrumentation.ActivityResult(Activity.RESULT_OK, null), true)
        instrumentation.addMonitor(monitor)
        js("location.href = 'https://example.com/'; 0")
        repeat(50) { if (monitor.hits == 0) Thread.sleep(100) }
        instrumentation.removeMonitor(monitor)
        assertEquals(1, monitor.hits)
        assertEquals(WebPage.ORIGIN, js("location.origin"))
    }

    @Test
    fun anUnpluggedCableIsReportedToThePage() {
        js("""
            window.essai = null; window.avant ??= window.thermoclineReply;
            window.thermoclineReply = (id, json) => id === 7 ? window.essai = json : window.avant?.(id, json);
            ThermoclineAndroid.readComputer(7, false); 0
        """)
        until("window.essai")
        assertTrue(JSONObject(js("window.essai") as String).getString("error").contains("câble"))
    }

    /** Tout le parcours du plongeur, depuis le bouton de la page jusqu'au carnet. */
    @Test
    fun thePageReadsTheComputer() {
        val quad = FakeQuad(Essais.flash())
        scenario.onActivity { it.findPort = { done -> done(quad, 0) } }
        js("""
            window.essai = null; window.etapes = []; window.avant ??= window.thermoclineReply;
            window.thermoclineReply = (id, json) => id === 8 ? window.essai = json : window.avant?.(id, json);
            window.thermoclineProgress = (text) => window.etapes.push(text);
            ThermoclineAndroid.readComputer(8, false); 0
        """)
        until("window.essai")
        val answer = JSONObject(js("window.essai") as String)
        assertEquals(answer.toString(), 3, answer.optJSONObject("ok")?.getInt("added"))
        assertTrue(js("window.etapes.length") as Int > 3)
        assertTrue(quad.closed)
        assertEquals(3, call("dives").getJSONArray("ok").length())
    }

    @Test
    fun rotationKeepsThePage() {
        js("window.repere = 42; 0")
        scenario.onActivity { it.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE }
        var wide = false
        repeat(50) {
            scenario.onActivity { wide = it.resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE }
            if (!wide) Thread.sleep(100)
        }
        assertTrue(wide)
        assertEquals(42, js("window.repere"))
        scenario.onActivity { it.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED }
    }

    @Test
    fun filesOfThePhoneStayOutOfReach() {
        scenario.onActivity {
            assertFalse(page(it).settings.allowFileAccess)
            assertFalse(page(it).settings.allowContentAccess)
        }
    }
}
