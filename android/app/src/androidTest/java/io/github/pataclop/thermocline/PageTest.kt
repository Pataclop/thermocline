package io.github.pataclop.thermocline

import android.app.Activity
import android.app.Instrumentation
import android.content.ClipData
import android.content.ClipboardManager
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
        // La page pose son canal de reponse apres coup: plus tot, elle ecraserait le notre.
        until("document.readyState === 'complete' && !!window.ThermoclineAndroid && !!window.thermoclineReply")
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

    /** La fiche est dessinee par la page, avec une carte calculee par JTS. */
    @Test
    fun aDiveBecomesAnImageWithItsMap() {
        call("demo")
        val uid = call("dives").getJSONArray("ok").getJSONObject(0).getString("uid")
        call("save", JSONObject().put("uid", uid).put("fields", JSONObject().put("site", "Calanque")))
        call("set_position", JSONObject().put("site", "Calanque").put("lat", 43.01).put("lon", 5.0))
        // Une cote, un lac perce d'une ile et un nom: de quoi passer par tous les calculs.
        fun ring(r: Double) = listOf(0 to 0, 1 to 0, 1 to 1, 0 to 1, 0 to 0)
            .joinToString(",", "[", "]") { (x, y) ->
                """{"lat":${43.03 + r * (y - .5)},"lon":${5.0 + r * (x - .5)}}"""
            }
        val zone = """{"elements":[
            {"type":"way","tags":{"natural":"coastline"},"geometry":[{"lat":43.0,"lon":4.0},{"lat":43.0,"lon":6.0}]},
            {"type":"relation","tags":{"natural":"water"},"members":[
              {"role":"outer","geometry":${ring(.02)}},{"role":"inner","geometry":${ring(.005)}}]},
            {"type":"way","tags":{"natural":"wood"},"geometry":${ring(.05)}},
            {"type":"way","tags":{"highway":"primary"},"geometry":[{"lat":43.02,"lon":4.9},{"lat":43.05,"lon":5.1}]},
            {"type":"node","tags":{"place":"town","name":"Le Port"},"lat":43.04,"lon":5.03}]}"""
        call("save_zone", JSONObject().put("lat", 43.01).put("lon", 5.0).put("content", zone))
        js("""
            window.fiche = null;
            (async () => {
              const { call } = await import(location.origin + '/js/store.js');
              const { paint, widths } = await import(location.origin + '/js/sheet.js');
              const all = [];
              for (const [design] of await call('designs')) {
                const sheet = await call('draw_sheet',
                  { uid: '$uid', design, speed: true, map: true, widths: await widths() });
                const image = paint(sheet, 4);
                const text = JSON.stringify(sheet.marks);
                all.push(text.includes('OpenStreetMap') && text.includes('Le Port')
                  && image.width === 528 && image.toDataURL().length > 20000);
              }
              window.fiche = all.join();
            })().catch((error) => { window.fiche = String(error); }); 0
        """)
        until("window.fiche")
        assertEquals(List(6) { "true" }.joinToString(","), js("window.fiche"))
    }

    /** Couche, le telephone montre la courbe seule; redresse, il revient a la plongee. */
    @Test
    fun onlyAGitHubKeyLeavesTheClipboard() {
        val key = "github_pat_" + "a1_".repeat(12)
        for ((copied, given) in listOf("mot de passe" to "", " $key\n" to key)) {
            scenario.onActivity {
                it.getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText("", copied))
            }
            assertEquals(given, js("ThermoclineAndroid.pasteKey()"))
        }
    }

    /** Une doublure de GitHub, qui s'arrete une fois le depot trouve et relie. */
    @Test
    fun aPastedKeyFindsTheLogbook() {
        js("localStorage.setItem('thermocline:etape', 'key'); history.replaceState({depth:0}, '', '#/sync'); location.reload(); 0")
        until("document.querySelector('.guide')")
        js("""
            (() => {
              const real = window.fetch;
              const answer = (status, body) => new Response(JSON.stringify(body), { status });
              window.fetch = async (url, options) => {
                if (!String(url).startsWith("https://api.github.com/")) return real(url, options);
                if (url.includes("/user/repos")) {
                  return answer(200, [{ full_name: "moi/thermocline-carnet", private: true }]);
                }
                if (options.method === "POST") return answer(201, {});
                return url.endsWith("/thermocline-carnet") ? answer(200, { private: true }) : answer(500, {});
              };
            })(); 0
        """)
        scenario.onActivity {
            it.getSystemService(ClipboardManager::class.java)
                .setPrimaryClip(ClipData.newPlainText("", "github_pat_" + "a1_".repeat(12)))
        }
        js("[...document.querySelectorAll('main button.primary')].at(-1).click(); 0")
        until("ThermoclineAndroid.getSecret('repository') === 'moi/thermocline-carnet'")
        js("ThermoclineAndroid.setSecret('repository', ''); ThermoclineAndroid.setSecret('github_token', ''); 0")
    }

    @Test
    fun turningThePhoneShowsTheCurve() {
        call("demo")
        val uid = call("dives").getJSONArray("ok").getJSONObject(0).getString("uid")
        scenario.onActivity { it.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_PORTRAIT }
        until("innerHeight > innerWidth")
        js("history.replaceState({depth:0}, '', '#/dive/$uid'); location.reload(); 0")
        until("document.querySelector('.chart-tools')")
        scenario.onActivity { it.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE }
        until("document.querySelector('dialog[open] .chart.zoom canvas')?.width > innerHeight")
        Thread.sleep(1500)
        until("document.querySelector('dialog[open] .chart.zoom canvas')")
        scenario.onActivity { it.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_PORTRAIT }
        until("!document.querySelector('dialog[open]')")
        scenario.onActivity { it.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED }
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
