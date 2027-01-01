import java.net.URI
import java.security.MessageDigest
import java.util.Properties
import java.util.zip.ZipFile

plugins {
    id("com.android.application")
    kotlin("plugin.compose")
}

android {
    namespace = "app.homephotos"
    compileSdk {
        version = release(37) { minorApiLevel = 1 }
    }

    defaultConfig {
        applicationId = "app.homephotos"
        minSdk = 29
        targetSdk = 36      // 37 adds a separate permission for the local network, to be done together
        versionCode = 49
        versionName = "0.47"
    }
    // The signing key stays out of the repository: pass its properties file with -Pkey=/path/key.properties
    val key = providers.gradleProperty("key").orNull?.let { path ->
        Properties().apply { file(path).inputStream().use(::load) }
    }
    signingConfigs {
        if (key != null) create("own") {
            storeFile = file(key.getProperty("storeFile"))
            storePassword = key.getProperty("storePassword")
            keyAlias = key.getProperty("keyAlias")
            keyPassword = key.getProperty("keyPassword") ?: storePassword
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false      // what is installed is what the tests ran
            signingConfig = signingConfigs.findByName("own")
        }
    }
    androidResources.localeFilters += listOf("en", "cs")
    testOptions.unitTests.isIncludeAndroidResources = true
    packaging.resources.excludes += "META-INF/{AL2.0,LGPL2.1,versions/9/OSGI-INF/MANIFEST.MF}"
}

dependencies {
    implementation(project(":core"))
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.13.1")
    implementation("androidx.core:core-ktx:1.20.0")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.11.1")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.11.1")
    implementation("androidx.work:work-runtime:2.12.0")
    implementation("androidx.media3:media3-exoplayer:1.11.2")
    implementation("androidx.media3:media3-datasource-okhttp:1.11.2")
    implementation("androidx.media3:media3-ui:1.11.2")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    implementation("io.coil-kt.coil3:coil-compose:3.7.0")
    implementation("io.coil-kt.coil3:coil-network-okhttp:3.7.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18.1")
    testImplementation("androidx.test:core:1.7.0")
    testImplementation("androidx.work:work-testing:2.12.0")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}

/** The two networks that find faces (MediaPipe Face Landmarker, Apache 2.0) go from Google's storage right into the app, which itself downloads nothing. */
abstract class FaceModels : DefaultTask() {
    @get:Input abstract val from: Property<String>
    @get:Input abstract val sha256: Property<String>
    @get:OutputDirectory abstract val to: DirectoryProperty

    @TaskAction
    fun fetch() {
        val raw = URI(from.get()).toURL().openStream().use { it.readBytes() }
        check(MessageDigest.getInstance("SHA-256").digest(raw).joinToString("") { "%02x".format(it) } == sha256.get()) { "The face model is not the expected one" }
        val dir = to.get().asFile.resolve("faces").apply { mkdirs() }
        val file = temporaryDir.resolve("face_landmarker.task").apply { writeBytes(raw) }
        ZipFile(file).use { zip ->
            for (name in listOf("face_detector.tflite", "face_landmarks_detector.tflite")) dir.resolve(name).writeBytes(zip.getInputStream(zip.getEntry(name)).use { it.readBytes() })
        }
    }
}

val faceModels = tasks.register<FaceModels>("faceModels") {
    from = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
    sha256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
}
androidComponents.onVariants { it.sources.assets?.addGeneratedSourceDirectory(faceModels, FaceModels::to) }

tasks.withType<Test>().configureEach {
    maxParallelForks = 2
    forkEvery = 1       // Compose does not survive a second app in the same process
    systemProperty("repo", rootDir.parentFile.path)
    systemProperty("shots", layout.buildDirectory.dir("shots").get().asFile.path)
}
