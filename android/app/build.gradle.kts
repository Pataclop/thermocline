plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

val repository = rootDir.parentFile

// Une seule version pour tout le projet: celle de pyproject.toml.
val appVersion: String = Regex("""(?m)^version\s*=\s*"(\d+\.\d+\.\d+)"""")
    .find(providers.fileContents(layout.projectDirectory.file("../../pyproject.toml")).asText.get())
    ?.groupValues?.get(1)
    ?: error("Version introuvable dans pyproject.toml (attendu : x.y.z)")

/** 1.2.3 donne 10203: le code croit toujours avec la version. */
val appVersionCode = appVersion.split(".").map(String::toInt).let { (major, minor, patch) ->
    require(minor < 100 && patch < 100) { "Version $appVersion : 99 au plus par nombre" }
    major * 10_000 + minor * 100 + patch
}

// Signature: tout vient de l'environnement, rien du depot. Sans elle, la
// version de publication se construit quand meme, non signee.
val signingVariables = listOf(
    "ANDROID_KEYSTORE_FILE", "ANDROID_KEYSTORE_PASSWORD", "ANDROID_KEY_ALIAS", "ANDROID_KEY_PASSWORD",
).associateWith { providers.environmentVariable(it).orNull.orEmpty() }
val signed = signingVariables.values.all(String::isNotEmpty)
require(signed || signingVariables.values.all(String::isEmpty)) {
    "Signature incomplète, il manque : " + signingVariables.filterValues(String::isEmpty).keys
}

android {
    namespace = "io.github.pataclop.thermocline"
    compileSdk = 36
    buildToolsVersion = "36.1.0"

    defaultConfig {
        applicationId = "io.github.pataclop.thermocline"
        minSdk = 26
        targetSdk = 36
        versionCode = appVersionCode
        versionName = appVersion
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }

    signingConfigs {
        if (signed) {
            create("release") {
                storeFile = file(signingVariables.getValue("ANDROID_KEYSTORE_FILE"))
                storePassword = signingVariables.getValue("ANDROID_KEYSTORE_PASSWORD")
                keyAlias = signingVariables.getValue("ANDROID_KEY_ALIAS")
                keyPassword = signingVariables.getValue("ANDROID_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        debug {
            // Les essais effacent leur carnet: jamais celui de l'application installee.
            applicationIdSuffix = ".debug"
        }
        release {
            // Python appelle le code Kotlin par son nom: rien n'est renomme.
            isMinifyEnabled = false
            signingConfig = signingConfigs.findByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    lint {
        abortOnError = true
        // Versions choisies, pas subies; et un APK garde toutes ses langues.
        disable += listOf("GradleDependency", "AndroidGradlePluginVersion", "OldTargetApi", "NewerVersionAvailable", "AppBundleLocaleChanges")
    }
}

// -- la page et le carnet viennent du depot, sans copie dans git -------------

/** Copie filtree, refaite a chaque construction dans build/. */
abstract class CopyFromRepository : DefaultTask() {
    @get:InputFiles
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val files: ConfigurableFileCollection

    @get:Input
    abstract val prefix: Property<String>

    @get:Input
    abstract val required: Property<String>

    @get:OutputDirectory
    abstract val output: DirectoryProperty

    @get:Inject
    abstract val system: FileSystemOperations

    @TaskAction
    fun copy() {
        system.sync {
            from(files.asFileTree)
            into(output.dir(prefix))
        }
        val expected = output.file(prefix.get() + "/" + required.get()).get().asFile
        check(expected.exists()) { "Fichier manquant : ${required.get()}" }
    }
}

/** `-Pthermocline.web=dossier` essaie une autre page. */
val webFolder = providers.gradleProperty("thermocline.web").orElse(repository.resolve("web").path)

val webAssets = tasks.register<CopyFromRepository>("webAssets") {
    files.from(fileTree(webFolder) { exclude("**/*.md", "**/.*") })
    prefix = "web"
    required = "index.html"
    output = layout.buildDirectory.dir("depot/assets")
}

val pythonCore = tasks.register<CopyFromRepository>("pythonCore") {
    files.from(fileTree(repository.resolve("thermocline")) {
        // L'interface de bureau et ses dependances restent au bureau.
        exclude("ui/**", "app.py", "cli.py", "__main__.py", "**/__pycache__/**")
        exclude("resources/*.png", "resources/*.ico", "resources/*.icns", "resources/*.iconset/**")
    })
    prefix = "thermocline"
    required = "mobile.py"
    output = layout.buildDirectory.dir("depot/python")
}

/** Le faux ordinateur des tests Python, seulement dans la version d'essai. */
val pythonTests = tasks.register<CopyFromRepository>("pythonTests") {
    files.from(fileTree(repository.resolve("tests")) { include("__init__.py", "test_protocol.py") })
    prefix = "tests"
    required = "test_protocol.py"
    output = layout.buildDirectory.dir("depot/python-essai")
}

androidComponents {
    onVariants { variant ->
        variant.sources.assets?.addGeneratedSourceDirectory(webAssets, CopyFromRepository::output)
    }
}

chaquopy {
    defaultConfig {
        version = "3.13"
    }
    sourceSets {
        getByName("main") { srcDir(layout.buildDirectory.dir("depot/python")) }
        getByName("debug") { srcDir(layout.buildDirectory.dir("depot/python-essai")) }
    }
}

// Chaquopy ne retient que les dossiers, pas la tache qui les remplit.
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("PythonSources") }.configureEach {
    dependsOn(pythonCore, pythonTests)
}

dependencies {
    implementation("androidx.activity:activity:1.13.1")
    implementation("androidx.core:core:1.18.0")
    implementation("androidx.webkit:webkit:1.18.0")
    implementation("com.github.mik3y:usb-serial-for-android:3.12.0")
    // Geometrie des cartes: Shapely, que le PC utilise, n'existe pas pour Android.
    implementation("org.locationtech.jts:jts-core:1.20.0")

    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test:core:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
}
