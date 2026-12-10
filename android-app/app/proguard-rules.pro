# Retrofit/Gson DTOs use explicit SerializedName annotations.
-keepattributes Signature
-keepattributes *Annotation*
-keep class com.hushguard.android.data.api.** { *; }

# JNA and Vosk offline speech recognition native bindings.
-keep class com.sun.jna.** { *; }
-keepclassmembers class * extends com.sun.jna.** {
    public *;
}
-keep class org.vosk.** { *; }
-keepclassmembers class org.vosk.** { *; }
