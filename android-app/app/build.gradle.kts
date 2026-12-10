import java.io.File
import java.net.URI
import java.security.MessageDigest
import java.util.zip.ZipInputStream

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.kapt")
}

val configuredApiBaseUrl = providers.gradleProperty("hushguardApiBaseUrl").orNull
val releaseBuildRequested = gradle.startParameter.taskNames.any { it.contains("release", ignoreCase = true) }
fun quotedBuildConfig(value: String) = "\"${value.replace("\\", "\\\\").replace("\"", "\\\"")}\""

android {
    namespace = "com.hushguard.android"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.hushguard.android"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "1.0.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        vectorDrawables.useSupportLibrary = true
    }

    buildTypes {
        debug {
            val url = configuredApiBaseUrl ?: "http://localhost:8000/"
            require(url.endsWith("/")) { "hushguardApiBaseUrl must end with /" }
            val parsedUrl = runCatching { URI(url) }.getOrNull()
            val localDebugUrl = parsedUrl?.scheme == "http" && parsedUrl.host in setOf("10.0.2.2", "localhost")
            require(parsedUrl?.scheme == "https" || localDebugUrl) {
                "Use HTTPS, except for the local Android emulator backend."
            }
            buildConfigField("String", "API_BASE_URL", quotedBuildConfig(url))
        }
        release {
            val url = configuredApiBaseUrl.orEmpty()
            require(!releaseBuildRequested || (url.isNotBlank() && url.startsWith("https://"))) {
                "Release builds require -PhushguardApiBaseUrl=https://your-backend/."
            }
            require(url.isBlank() || url.endsWith("/")) { "hushguardApiBaseUrl must end with /" }
            buildConfigField("String", "API_BASE_URL", quotedBuildConfig(url))
            isMinifyEnabled = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlin {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
        }
    }

    packaging {
        resources.excludes += setOf("/META-INF/{AL2.0,LGPL2.1}")
    }

    sourceSets {
        getByName("main").assets.srcDir(layout.buildDirectory.dir("generated/vosk-assets"))
    }
}

val voskModelName = "vosk-model-small-en-us-0.15"
val voskModelUrl = "https://alphacephei.com/vosk/models/$voskModelName.zip"
val voskModelSha256 = "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"
val voskCacheZip = rootProject.layout.projectDirectory.file(".gradle/vosk-cache/$voskModelName.zip").asFile
val voskAssetsOutputDir = layout.buildDirectory.dir("generated/vosk-assets").get().asFile

fun sha256Hex(file: File): String {
    val digest = MessageDigest.getInstance("SHA-256")
    file.inputStream().use { input ->
        val buffer = ByteArray(8192)
        while (true) {
            val read = input.read(buffer)
            if (read <= 0) break
            digest.update(buffer, 0, read)
        }
    }
    return digest.digest().joinToString("") { "%02x".format(it) }
}

val prepareVoskModel by tasks.registering {
    description = "Downloads, verifies, and unpacks the offline Vosk small English model into generated assets."
    outputs.dir(File(voskAssetsOutputDir, voskModelName))
    doLast {
        val marker = File(voskAssetsOutputDir, "$voskModelName/.ready")
        if (marker.exists() && marker.readText().trim() == voskModelSha256) {
            return@doLast
        }
        voskCacheZip.parentFile.mkdirs()
        if (!voskCacheZip.exists() || sha256Hex(voskCacheZip) != voskModelSha256) {
            voskCacheZip.delete()
            logger.lifecycle("Downloading $voskModelName from $voskModelUrl ...")
            URI(voskModelUrl).toURL().openStream().use { input ->
                voskCacheZip.outputStream().use { output -> input.copyTo(output) }
            }
            val actualHash = sha256Hex(voskCacheZip)
            check(actualHash == voskModelSha256) {
                voskCacheZip.delete()
                "Downloaded Vosk model SHA-256 mismatch: expected $voskModelSha256, got $actualHash"
            }
        }
        val targetModelDir = File(voskAssetsOutputDir, voskModelName)
        targetModelDir.deleteRecursively()
        voskAssetsOutputDir.mkdirs()
        ZipInputStream(voskCacheZip.inputStream().buffered()).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                val outFile = File(voskAssetsOutputDir, entry.name)
                check(outFile.canonicalPath.startsWith(voskAssetsOutputDir.canonicalPath + File.separator)) {
                    "Unexpected zip entry path: ${entry.name}"
                }
                if (entry.isDirectory) {
                    outFile.mkdirs()
                } else {
                    outFile.parentFile?.mkdirs()
                    outFile.outputStream().use { out -> zip.copyTo(out) }
                }
                zip.closeEntry()
            }
        }
        check(File(targetModelDir, "am/final.mdl").exists()) {
            "Unpacked Vosk model is missing am/final.mdl"
        }
        marker.writeText(voskModelSha256)
    }
}

tasks.named("preBuild") {
    dependsOn(prepareVoskModel)
}

tasks.configureEach {
    if ((name.startsWith("merge") && name.endsWith("Assets")) ||
        (name.startsWith("generate") && name.endsWith("LintReportModel")) ||
        name.startsWith("lintAnalyze")
    ) {
        dependsOn(prepareVoskModel)
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2025.08.01"))
    implementation("androidx.core:core-ktx:1.17.0")
    implementation("androidx.activity:activity-compose:1.12.2")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.9.4")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.4")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.4")
    implementation("androidx.navigation:navigation-compose:2.9.6")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    debugImplementation("androidx.compose.ui:ui-tooling")
    debugImplementation("androidx.compose.ui:ui-test-manifest")

    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-play-services:1.10.2")
    implementation("com.squareup.retrofit2:retrofit:2.12.0")
    implementation("com.squareup.retrofit2:converter-gson:2.12.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.google.code.gson:gson:2.13.2")

    implementation("androidx.room:room-runtime:2.8.5")
    implementation("androidx.room:room-ktx:2.8.5")
    kapt("androidx.room:room-compiler:2.8.5")
    implementation("androidx.sqlite:sqlite:2.7.1")
    implementation("net.zetetic:sqlcipher-android:4.20.0@aar")

    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.32.0")
    implementation("net.java.dev.jna:jna:5.18.1@aar")
    implementation("com.alphacephei:vosk-android:0.3.75@aar")
    implementation("com.google.android.gms:play-services-location:21.4.0")
    implementation("com.googlecode.libphonenumber:libphonenumber:9.0.45")
    implementation(platform("com.google.firebase:firebase-bom:35.2.0"))
    implementation("com.google.firebase:firebase-messaging")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.10.2")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test:core:1.6.1")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test.espresso:espresso-core:3.6.1")
    androidTestImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
    androidTestImplementation(platform("androidx.compose:compose-bom:2025.08.01"))
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
}

kapt {
    arguments {
        arg("room.schemaLocation", "$projectDir/schemas")
    }
}

if (file("google-services.json").exists()) {
    apply(plugin = "com.google.gms.google-services")
}
