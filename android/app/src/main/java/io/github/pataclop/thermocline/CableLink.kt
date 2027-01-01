package io.github.pataclop.thermocline

import android.util.Log
import java.util.concurrent.TimeUnit
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/** La liaison qu'attend Python: voir `Link` dans `thermocline/mobile.py`. */
interface Link {
    fun open()
    fun close()
    fun purge()
    fun write(data: ByteArray)

    /** Rend au plus `size` octets; rien si le delai est passe. */
    fun read(size: Int, timeoutMs: Int): ByteArray
}

/**
 * Python affiche l'exception telle quelle, pile d'appels comprise: celle-ci n'a
 * donc que sa phrase. La vraie cause part dans le journal.
 */
class CableException(message: String, cause: Throwable? = null) :
    Exception(message, null, false, false) {
    init {
        if (cause != null) Log.w("Thermocline", message, cause)
    }

    override fun toString(): String = message.orEmpty()
}

/** Ce que `CableLink` demande au port; les tests en fournissent un faux. */
interface SerialPort {
    fun open(onData: (ByteArray) -> Unit, onError: (Exception) -> Unit)
    fun write(data: ByteArray)
    fun purge()
    fun close()
}

/**
 * Garde tout ce que le cable envoie jusqu'a ce que Python le demande.
 *
 * Le port est lu en continu par un autre fil, par paquets USB entiers: les
 * petites puces n'ont que quelques octets de memoire et perdraient le debut
 * d'une reponse si l'on attendait que Python la reclame.
 */
class CableLink(private val port: SerialPort, private val text: (Int) -> String) : Link {
    private val lock = ReentrantLock()
    private val arrived = lock.newCondition()
    private var pending = ByteArray(8192)
    private var begin = 0
    private var end = 0
    private var failure: Exception? = null
    private var opened = false

    override fun open() {
        lock.withLock {
            if (opened) return
            begin = 0
            end = 0
            failure = null
        }
        try {
            port.open(::receive, ::fail)
        } catch (exc: Exception) {
            throw CableException(text(R.string.cable_open_failed), exc)
        }
        lock.withLock { opened = true }
    }

    override fun close() {
        val wasOpen = lock.withLock { opened.also { opened = false } }
        if (wasOpen) port.close()
    }

    override fun purge() {
        checkOpen()
        port.purge()
        lock.withLock {
            begin = 0
            end = 0
        }
    }

    override fun write(data: ByteArray) {
        checkOpen()
        try {
            port.write(data)
        } catch (exc: Exception) {
            throw CableException(text(R.string.cable_lost), exc)
        }
    }

    override fun read(size: Int, timeoutMs: Int): ByteArray {
        checkOpen()
        var left = TimeUnit.MILLISECONDS.toNanos(timeoutMs.toLong())
        lock.withLock {
            while (begin == end) {
                failure?.let { throw CableException(text(R.string.cable_lost), it) }
                if (left <= 0) return ByteArray(0)
                left = arrived.awaitNanos(left)
            }
            val taken = pending.copyOfRange(begin, begin + minOf(size, end - begin))
            begin += taken.size
            return taken
        }
    }

    private fun checkOpen() {
        if (!lock.withLock { opened }) throw CableException(text(R.string.cable_closed))
    }

    private fun receive(data: ByteArray) = lock.withLock {
        if (end + data.size > pending.size) {
            val kept = end - begin
            val target =
                if (kept + data.size > pending.size) ByteArray((kept + data.size) * 2) else pending
            pending.copyInto(target, 0, begin, end)
            pending = target
            begin = 0
            end = kept
        }
        data.copyInto(pending, end)
        end += data.size
        arrived.signalAll()
    }

    private fun fail(exc: Exception) = lock.withLock {
        failure = exc
        arrived.signalAll()
    }
}
