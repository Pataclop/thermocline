package io.github.pataclop.thermocline

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbManager
import android.os.Build
import android.util.Log
import androidx.core.content.ContextCompat
import com.hoho.android.usbserial.driver.Ch34xSerialDriver
import com.hoho.android.usbserial.driver.UsbSerialDriver
import com.hoho.android.usbserial.driver.UsbSerialPort
import com.hoho.android.usbserial.driver.UsbSerialProber
import com.hoho.android.usbserial.util.SerialInputOutputManager
import java.io.IOException

/** Trouve le cable USB, demande le droit de s'en servir, signale ses branchements. */
class Cable(private val context: Context, private val onPlugged: (Boolean) -> Unit) {
    private val manager = context.getSystemService(Context.USB_SERVICE) as UsbManager
    private val prober = UsbSerialProber(
        // Le CH340 rare de thermocline/transport.py, absent de la bibliotheque.
        UsbSerialProber.getDefaultProbeTable()
            .addProduct(0x1A86, 0x7522, Ch34xSerialDriver::class.java)
    )
    private var waiting: ((Boolean) -> Unit)? = null

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                PERMISSION -> answerPermission()
                UsbManager.ACTION_USB_DEVICE_ATTACHED -> onPlugged(plugged)
                UsbManager.ACTION_USB_DEVICE_DETACHED -> {
                    onPlugged(plugged)
                    // Debranche pendant la question: Android ne repondra plus.
                    answerPermission()
                }
            }
        }
    }

    private fun answerPermission() {
        val answer = waiting ?: return
        waiting = null
        answer(driver()?.let { manager.hasPermission(it.device) } == true)
    }

    val plugged: Boolean get() = driver() != null

    fun watch() {
        val filter = IntentFilter(PERMISSION).apply {
            addAction(UsbManager.ACTION_USB_DEVICE_ATTACHED)
            addAction(UsbManager.ACTION_USB_DEVICE_DETACHED)
        }
        ContextCompat.registerReceiver(context, receiver, filter, ContextCompat.RECEIVER_NOT_EXPORTED)
    }

    fun unwatch() = context.unregisterReceiver(receiver)

    /** Le premier convertisseur USB-serie branche, ceux des cables connus d'abord. */
    private fun driver(): UsbSerialDriver? =
        prober.findAllDrivers(manager).minByOrNull { if (it.device.vendorId in KNOWN_VENDORS) 0 else 1 }

    /**
     * Rend le port pret a ouvrir, apres accord du plongeur si besoin.
     * `done` recoit le port, ou le texte qui dit pourquoi il n'y en a pas.
     */
    fun request(done: (port: SerialPort?, problem: Int) -> Unit) {
        val driver = driver() ?: return done(null, R.string.cable_missing)
        val ready = { done(UsbPort(manager, driver), 0) }
        if (manager.hasPermission(driver.device)) return ready()

        waiting = { granted -> if (granted) ready() else done(null, R.string.cable_refused) }
        // Android complete l'intention avec sa reponse: elle doit etre modifiable,
        // et donc nommer explicitement son destinataire.
        val mutable = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
        val answer = Intent(PERMISSION).setPackage(context.packageName)
        manager.requestPermission(
            driver.device,
            PendingIntent.getBroadcast(context, 0, answer, PendingIntent.FLAG_UPDATE_CURRENT or mutable),
        )
    }

    private companion object {
        const val PERMISSION = "io.github.pataclop.thermocline.USB_PERMISSION"

        /** `KNOWN_VENDORS` de thermocline/transport.py. */
        val KNOWN_VENDORS = setOf(0x0403, 0x10C4, 0x067B, 0x1A86)
    }
}

/** Le vrai port: 115200 bauds, 8 bits, parite paire, 1 stop, DTR et RTS relaches. */
private class UsbPort(private val manager: UsbManager, private val driver: UsbSerialDriver) : SerialPort {
    private val port: UsbSerialPort = driver.ports.first()
    private var reader: SerialInputOutputManager? = null

    override fun open(onData: (ByteArray) -> Unit, onError: (Exception) -> Unit) {
        val connection = manager.openDevice(driver.device) ?: throw IOException("openDevice")
        try {
            port.open(connection)
        } catch (exc: Exception) {
            connection.close()
            throw exc
        }
        try {
            port.setParameters(115_200, UsbSerialPort.DATABITS_8, UsbSerialPort.STOPBITS_1, UsbSerialPort.PARITY_EVEN)
            quietly { port.dtr = false }
            quietly { port.rts = false }
            reader = SerialInputOutputManager(port, object : SerialInputOutputManager.Listener {
                override fun onNewData(data: ByteArray) = onData(data)
                override fun onRunError(e: Exception) = onError(e)
            }).apply {
                // Plusieurs demandes en file: la puce n'attend jamais le telephone.
                setReadQueue(4)
                start()
            }
        } catch (exc: Exception) {
            close()
            throw exc
        }
    }

    override fun write(data: ByteArray) = port.write(data, WRITE_TIMEOUT_MS)

    override fun purge() = quietly { port.purgeHwBuffers(true, true) }

    override fun close() {
        reader?.apply {
            listener = null
            stop()
        }
        reader = null
        quietly { port.close() }
    }

    /** Certaines puces ne savent pas tout faire, et un cable arrache ne sait plus rien. */
    private fun quietly(action: () -> Unit) {
        try {
            action()
        } catch (exc: UnsupportedOperationException) {
            Log.d("Thermocline", "Sans objet pour cette puce", exc)
        } catch (exc: IOException) {
            Log.w("Thermocline", "Port USB", exc)
        }
    }

    private companion object {
        const val WRITE_TIMEOUT_MS = 3000
    }
}
