package io.github.pataclop.thermocline

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/** Le carnet Python, tel qu'il tourne dans l'application. */
@RunWith(AndroidJUnit4::class)
class LogbookTest {
    @Before
    fun emptyLogbook() {
        Essais.restart(wipe = true)
    }

    private fun dives() = Essais.ok("dives") as JSONArray

    @Test
    fun demoDivesCanBeReadAndEdited() {
        assertEquals(0, (Essais.ok("info") as JSONObject).getInt("dives"))
        Essais.ok("demo")
        assertEquals(8, dives().length())

        val uid = dives().getJSONObject(0).getString("uid")
        val dive = Essais.ok("dive", JSONObject().put("uid", uid).toString()) as JSONObject
        assertEquals(12, dive.getJSONArray("cards").length())
        assertTrue(dive.getJSONObject("profile").getJSONArray("depth").length() > 100)

        val fields = JSONObject().put("site", "Épave « Ñ » \"漢字\"").put("rating", 4)
        val saved = Essais.ok("save", JSONObject().put("uid", uid).put("fields", fields).toString()) as JSONObject
        assertEquals(fields.getString("site"), saved.getString("site"))
        assertTrue((Essais.ok("overview") as JSONObject).getInt("total") == 8)
    }

    @Test
    fun everythingIsStillThereAfterARestart() {
        Essais.ok("demo")
        val uid = dives().getJSONObject(0).getString("uid")
        Essais.ok("save", """{"uid": "$uid", "fields": {"buddy": "Zoé"}}""")
        Essais.ok("set_settings", """{"values": {"tank_volume": 15, "theme": "light"}}""")

        Essais.restart()

        assertEquals(8, dives().length())
        assertEquals("Zoé", dives().getJSONObject(0).getString("buddy"))
        val settings = Essais.ok("settings") as JSONObject
        assertEquals(15.0, settings.getDouble("tank_volume"), 0.0)
        assertEquals("light", settings.getString("theme"))
    }

    @Test
    fun csvImportUsesATemporaryFolder() {
        // Un fichier sans rapport donne une phrase, pas une panne de dossier.
        val answer = Essais.answer("import_csv", """{"text": "a;b\n1;2\n"}""")
        assertTrue(answer.toString(), answer.has("error"))
        assertTrue(answer.toString(), !answer.getString("error").contains("Errno"))
    }
}
