package io.github.pataclop.thermocline

import android.app.Application

class ThermoclineApp : Application() {
    /** Le carnet vit aussi longtemps que l'application, pas que l'ecran. */
    lateinit var logbook: Logbook
        private set

    override fun onCreate() {
        super.onCreate()
        logbook = Logbook(this)
    }
}
