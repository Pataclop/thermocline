package io.github.pataclop.thermocline

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.IOException
import java.util.concurrent.Executors

/**
 * Un Mares Quad au bout d'un faux cable. Il repond depuis un autre fil et par
 * morceaux irreguliers, comme un vrai convertisseur USB.
 */
class FakeQuad(private val flash: ByteArray, private val breaksAfter: Int = Int.MAX_VALUE) : SerialPort {
    private val usb = Executors.newSingleThreadExecutor()
    private lateinit var onData: (ByteArray) -> Unit
    private lateinit var onError: (Exception) -> Unit
    private var awaitingAddress = false
    private var commands = 0
    var closed = false

    override fun open(onData: (ByteArray) -> Unit, onError: (Exception) -> Unit) {
        this.onData = onData
        this.onError = onError
    }

    override fun write(data: ByteArray) {
        if (awaitingAddress) {
            awaitingAddress = false
            val address = number(data, 0)
            send(flash.copyOfRange(address, address + number(data, 4)) + END)
            return
        }
        assertEquals("octet de contrôle", data[0].toInt() xor 0xA5.toByte().toInt(), data[1].toInt())
        if (++commands > breaksAfter) {
            usb.execute { onError(IOException("USB arraché")) }
            return
        }
        when (data[0]) {
            0xC2.toByte() -> {
                val version = ByteArray(140)
                "Quad".toByteArray().copyInto(version, 0x46)
                send(byteArrayOf(ACK) + version + END)
            }
            0xB3.toByte() -> send(byteArrayOf(ACK, 0, 0, 0x10, 0, END))
            0xE7.toByte() -> {
                awaitingAddress = true
                send(byteArrayOf(ACK))
            }
            else -> throw AssertionError("commande inattendue ${data[0]}")
        }
    }

    private fun send(data: ByteArray) = usb.execute {
        var start = 0
        var size = 1
        while (start < data.size) {
            val end = minOf(start + size, data.size)
            onData(data.copyOfRange(start, end))
            start = end
            size = size % 32 + 13
        }
    }

    private fun number(data: ByteArray, at: Int): Int =
        (3 downTo 0).fold(0) { value, index -> value shl 8 or (data[at + index].toInt() and 0xFF) }

    override fun purge() = Unit

    override fun close() {
        closed = true
        usb.shutdown()
    }

    private companion object {
        const val ACK = 0xAA.toByte()
        const val END = 0xEA.toByte()
    }
}

/** Renvoie ce qu'on lui envoie. */
private class Echo : SerialPort {
    lateinit var onData: (ByteArray) -> Unit
    override fun open(onData: (ByteArray) -> Unit, onError: (Exception) -> Unit) {
        this.onData = onData
    }
    override fun write(data: ByteArray) = onData(data)
    override fun purge() = Unit
    override fun close() = Unit
}

@RunWith(AndroidJUnit4::class)
class CableTest {
    @Before
    fun emptyLogbook() {
        Essais.restart(wipe = true)
    }

    private val flash: ByteArray by lazy {
        Essais.python { it.getModule("essai").callAttr("flash").toJava(ByteArray::class.java) }
    }

    @Test
    fun aWholeComputerIsRead() {
        val quad = FakeQuad(flash)
        val steps = mutableListOf<String>()
        val result = Essais.read(quad, steps = steps).getJSONObject("ok")
        assertEquals(result.toString(), 3, result.getInt("added"))
        assertEquals(result.toString(), 0, result.getJSONArray("errors").length())
        assertTrue(steps.toString(), steps.size > 3)
        assertTrue(quad.closed)

        val dives = Essais.ok("dives") as JSONArray
        // Ce que tests/test_protocol.py a mis en memoire: des plongees a 20, 25 et 30 m.
        assertEquals(listOf("2025-06-03T09:30", "2025-06-02T09:30", "2025-06-01T09:30"),
            List(3) { dives.getJSONObject(it).getString("started_at") })
        assertEquals(30.0, dives.getJSONObject(0).getDouble("max_depth"), 2.0)

        // La seconde lecture s'arrete a la plongee deja connue.
        assertEquals(0, Essais.read(FakeQuad(flash)).getJSONObject("ok").getInt("added"))
        assertEquals(0, Essais.read(FakeQuad(flash), full = true).getJSONObject("ok").getInt("added"))
    }

    @Test
    fun everyByteSurvivesBothWays() {
        val link = CableLink(Echo(), Essais.logbook::text)
        assertEquals("", Essais.python { it.getModule("essai").callAttr("echo", link).toString() })
    }

    @Test
    fun anUnpluggedCableIsExplained() {
        val quad = FakeQuad(flash, breaksAfter = 5)
        val error = Essais.read(quad).getString("error")
        assertTrue(error, error.contains("débranché") && error.lines().size == 1)
        assertTrue(quad.closed)
    }

    @Test
    fun aSilentComputerIsExplained() {
        val silent = object : SerialPort {
            override fun open(onData: (ByteArray) -> Unit, onError: (Exception) -> Unit) = Unit
            override fun write(data: ByteArray) = Unit
            override fun purge() = Unit
            override fun close() = Unit
        }
        val error = Essais.read(silent).getString("error")
        assertTrue(error, error.contains("ne répond pas"))
    }

    @Test
    fun nothingIsLostBetweenReads() {
        val port = Echo()
        val link = CableLink(port) { "" }
        link.open()
        val sent = ByteArray(20_000) { it.toByte() }
        sent.asIterable().chunked(64).forEach { port.onData(it.toByteArray()) }
        var received = ByteArray(0)
        while (received.size < sent.size) received += link.read(7, 100)
        assertArrayEquals(sent, received)

        port.onData(byteArrayOf(1, 2, 3))
        link.purge()
        assertEquals(0, link.read(1, 20).size)
    }
}
