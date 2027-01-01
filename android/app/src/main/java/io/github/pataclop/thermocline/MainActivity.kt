package io.github.pataclop.thermocline

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.WindowManager
import android.webkit.GeolocationPermissions
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.edit
import androidx.core.graphics.toColorInt
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.webkit.WebViewFeature
import org.json.JSONObject

/** Un seul ecran: la page de `web/`, servie depuis l'application. */
class MainActivity : ComponentActivity() {
    private lateinit var root: FrameLayout
    private lateinit var view: WebView
    private lateinit var bridge: Bridge
    private lateinit var cable: Cable
    private val logbook get() = (application as ThermoclineApp).logbook
    private val look by lazy { getSharedPreferences("apparence", MODE_PRIVATE) }

    private var reading = false

    /** Donne le port du cable; les essais y branchent un faux ordinateur. */
    internal var findPort: ((SerialPort?, Int) -> Unit) -> Unit = { done -> cable.request(done) }
    private var chosenFile: ValueCallback<Array<Uri>>? = null
    private var location: ((Boolean) -> Unit)? = null

    private val pickFile = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        chosenFile?.onReceiveValue(uri?.let { arrayOf(it) })
        chosenFile = null
    }
    private val askLocation =
        registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
            // La position approximative suffit si le plongeur prefere.
            location?.invoke(granted.values.any { it })
            location = null
        }
    private val goBack = object : OnBackPressedCallback(false) {
        override fun handleOnBackPressed() = view.goBack()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        root = FrameLayout(this)
        setContentView(root)
        applyTheme(look.getString("theme", "dark") != "light")
        // La page occupe l'ecran moins les barres, l'encoche et le clavier.
        ViewCompat.setOnApplyWindowInsetsListener(root) { container, insets ->
            val edges = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or
                    WindowInsetsCompat.Type.ime()
            )
            container.setPadding(edges.left, edges.top, edges.right, edges.bottom)
            WindowInsetsCompat.CONSUMED
        }

        if (!WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
            root.addView(TextView(this).apply {
                setText(R.string.webview_outdated)
                gravity = Gravity.CENTER
            }, MATCH_PARENT, MATCH_PARENT)
            return
        }

        createPage()
        cable = Cable(this) { plugged -> bridge.cable(plugged) }
        cable.watch()
        onBackPressedDispatcher.addCallback(this, goBack)
        if (savedInstanceState == null || view.restoreState(savedInstanceState) == null) {
            view.loadUrl(WebPage.HOME)
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (::view.isInitialized) view.saveState(outState)
    }

    override fun onDestroy() {
        if (::cable.isInitialized) cable.unwatch()
        if (::view.isInitialized) {
            root.removeView(view)
            view.destroy()
        }
        super.onDestroy()
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        applyTheme(look.getString("theme", "dark") != "light")
    }

    // -- page ---------------------------------------------------------------

    @SuppressLint("SetJavaScriptEnabled") // c'est notre page, et elle seule
    private fun createPage() {
        WebView.setWebContentsDebuggingEnabled(applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0)
        view = WebView(this)
        view.setBackgroundColor(Color.TRANSPARENT)
        view.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            setGeolocationEnabled(true)
            setSupportMultipleWindows(false)
        }
        view.webViewClient = Client()
        view.webChromeClient = Chrome()
        bridge = Bridge(view, this, logbook)
        bridge.install()
        root.addView(view, MATCH_PARENT, MATCH_PARENT)
    }

    private inner class Client : WebViewClient() {
        private val loader = WebPage.loader(this@MainActivity)

        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
            loader.shouldInterceptRequest(request.url)

        /** Tout ce qui n'est pas la page s'ouvre ailleurs. */
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            val url = request.url
            if ("${url.scheme}://${url.authority}" == WebPage.ORIGIN) return false
            if (request.isForMainFrame && url.scheme in EXTERNAL_SCHEMES) openOutside(url)
            return true
        }

        override fun doUpdateVisitedHistory(view: WebView, url: String, isReload: Boolean) {
            goBack.isEnabled = view.canGoBack()
        }

        override fun onPageFinished(view: WebView, url: String) {
            if (cable.plugged) bridge.cable(true)
        }

        /** Android a repris la memoire de la page: on la recharge au lieu de s'arreter. */
        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            recreate()
            return true
        }
    }

    private fun openOutside(url: Uri) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, url).addCategory(Intent.CATEGORY_BROWSABLE))
        } catch (_: ActivityNotFoundException) {
            Toast.makeText(this, R.string.no_app_for_link, Toast.LENGTH_LONG).show()
        }
    }

    private inner class Chrome : WebChromeClient() {
        override fun onShowFileChooser(
            webView: WebView, callback: ValueCallback<Array<Uri>>, parameters: FileChooserParams,
        ): Boolean {
            chosenFile?.onReceiveValue(null)
            chosenFile = callback
            return try {
                // Les CSV changent de type d'un telephone a l'autre: on ne filtre pas.
                pickFile.launch(arrayOf("*/*"))
                true
            } catch (_: ActivityNotFoundException) {
                chosenFile = null
                false
            }
        }

        override fun onGeolocationPermissionsShowPrompt(origin: String, callback: GeolocationPermissions.Callback) {
            val answer = { allowed: Boolean -> callback.invoke(origin, allowed, false) }
            val permissions = arrayOf(
                Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.ACCESS_FINE_LOCATION,
            )
            when {
                origin.trimEnd('/') != WebPage.ORIGIN -> answer(false)
                permissions.any { checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED } -> answer(true)
                else -> {
                    location?.invoke(false)
                    location = answer
                    askLocation.launch(permissions)
                }
            }
        }
    }

    // -- apparence ----------------------------------------------------------

    /** Les barres du telephone suivent le theme choisi dans le carnet. */
    fun applySettings(answer: String) {
        val theme = JSONObject(answer).optJSONObject("ok")?.optString("theme") ?: return
        look.edit { putString("theme", theme) }
        runOnUiThread { applyTheme(theme != "light") }
    }

    private fun applyTheme(dark: Boolean) {
        val bars = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT) { dark }
        enableEdgeToEdge(bars, bars)
        root.setBackgroundColor((if (dark) DARK else LIGHT).toColorInt())
    }

    // -- ordinateur de plongee ----------------------------------------------

    /** Sur le fil de l'ecran. `done` recoit le JSON a rendre a la page. */
    fun readComputer(full: Boolean, done: (String) -> Unit) {
        val refuse = { problem: Int -> logbook.text(problem) { done(Logbook.error(it)) } }
        if (reading) return refuse(R.string.cable_busy)
        reading = true
        findPort { port, problem ->
            if (port == null) {
                reading = false
                refuse(problem)
                return@findPort
            }
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            logbook.readComputer(CableLink(port, logbook::text), full, bridge::progress) { answer ->
                done(answer)
                runOnUiThread {
                    reading = false
                    window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                }
            }
        }
    }

    /** `landscape` couche aussi l'ecran; `immersive` le laisse comme il est; vide, tout redevient normal. */
    fun fullscreen(mode: String) {
        when (mode) {
            "landscape" -> requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
            "" -> requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
        WindowCompat.getInsetsController(window, root).apply {
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            val bars = WindowInsetsCompat.Type.systemBars()
            if (mode.isEmpty()) show(bars) else hide(bars)
        }
    }

    private companion object {
        val EXTERNAL_SCHEMES = setOf("https", "http", "mailto", "geo")
        const val DARK = "#0F141B"
        const val LIGHT = "#F5F7FA"
    }
}
