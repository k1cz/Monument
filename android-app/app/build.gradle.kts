import java.util.Properties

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
        versionCode = 12
        versionName = "0.10.1"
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

tasks.withType<Test>().configureEach {
    maxParallelForks = 2
    forkEvery = 1       // Compose does not survive a second app in the same process
    systemProperty("repo", rootDir.parentFile.path)
    systemProperty("shots", layout.buildDirectory.dir("shots").get().asFile.path)
}
