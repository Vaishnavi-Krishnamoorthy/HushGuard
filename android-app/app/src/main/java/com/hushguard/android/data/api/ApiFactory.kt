package com.hushguard.android.data.api

import com.google.gson.Gson
import com.google.gson.GsonBuilder
import com.hushguard.android.BuildConfig
import com.hushguard.android.data.security.SecureStore
import okhttp3.Authenticator
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.concurrent.TimeUnit

object ApiFactory {
    fun create(secureStore: SecureStore): HushGuardApi {
        val baseUrl = BuildConfig.API_BASE_URL
        check(baseUrl.isNotBlank()) { "Backend URL is not configured for this build." }
        require(baseUrl.endsWith('/')) { "Backend URL must end with /." }
        val gson = GsonBuilder().create()
        val refreshClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .build()
        val authenticator = Authenticator { _, response ->
            if (responseCount(response) > 1) return@Authenticator null
            synchronized(REFRESH_LOCK) {
                val refresh = secureStore.get(SecureStore.REFRESH_TOKEN) ?: return@synchronized null
                val current = secureStore.get(SecureStore.ACCESS_TOKEN)
                if (response.request.header("Authorization") != null &&
                    response.request.header("Authorization") != "Bearer $current") {
                    return@synchronized response.request.newBuilder()
                        .header("Authorization", "Bearer $current")
                        .build()
                }
                val body = gson.toJson(RefreshRequest(refresh)).toRequestBody(JSON)
                val request = Request.Builder().url(baseUrl + "api/v1/auth/refresh")
                    .post(body).header("Accept", "application/json").build()
                val result = runCatching { refreshClient.newCall(request).execute() }.getOrNull()
                    ?: return@synchronized null
                result.use {
                    if (!it.isSuccessful) {
                        if (it.code == 401) secureStore.clearSession()
                        return@synchronized null
                    }
                    val pair = runCatching { gson.fromJson(it.body?.string(), AuthTokenResponse::class.java) }.getOrNull()
                        ?: return@synchronized null
                    secureStore.put(SecureStore.ACCESS_TOKEN, pair.accessToken)
                    secureStore.put(SecureStore.REFRESH_TOKEN, pair.refreshToken)
                    response.request.newBuilder().header("Authorization", "Bearer ${pair.accessToken}").build()
                }
            }
        }
        val client = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .writeTimeout(30, TimeUnit.SECONDS)
            .addInterceptor { chain ->
                val original = chain.request()
                val token = secureStore.get(SecureStore.ACCESS_TOKEN)
                val request = if (token != null && original.header("Authorization") == null) {
                    original.newBuilder().header("Authorization", "Bearer $token").build()
                } else original
                chain.proceed(request)
            }
            .authenticator(authenticator)
            .build()
        return Retrofit.Builder().baseUrl(baseUrl).client(client)
            .addConverterFactory(GsonConverterFactory.create(gson)).build()
            .create(HushGuardApi::class.java)
    }

    private fun responseCount(response: okhttp3.Response): Int {
        var count = 1
        var prior = response.priorResponse
        while (prior != null) { count++; prior = prior.priorResponse }
        return count
    }

    private val REFRESH_LOCK = Any()
    private val JSON = "application/json; charset=utf-8".toMediaType()
}
