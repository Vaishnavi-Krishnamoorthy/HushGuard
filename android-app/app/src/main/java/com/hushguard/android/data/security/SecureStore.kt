package com.hushguard.android.data.security

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Encrypts tokens and the SQLCipher passphrase with an AES-GCM key held by Android Keystore. */
class SecureStore(context: Context) {
    private val preferences = context.applicationContext.getSharedPreferences("secure_state", Context.MODE_PRIVATE)
    private val keyAlias = "hushguard.session.aes.v1"
    private val key: SecretKey by lazy(::loadOrCreateKey)

    fun put(name: String, value: String) {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, key)
        val encrypted = cipher.iv + cipher.doFinal(value.toByteArray(Charsets.UTF_8))
        check(preferences.edit().putString(name, Base64.encodeToString(encrypted, Base64.NO_WRAP)).commit())
    }

    fun get(name: String): String? {
        val encoded = preferences.getString(name, null) ?: return null
        return runCatching {
            val payload = Base64.decode(encoded, Base64.NO_WRAP)
            require(payload.size > IV_BYTES)
            val iv = payload.copyOfRange(0, IV_BYTES)
            val ciphertext = payload.copyOfRange(IV_BYTES, payload.size)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(TAG_BITS, iv))
            String(cipher.doFinal(ciphertext), Charsets.UTF_8)
        }.getOrElse {
            remove(name)
            null
        }
    }

    fun remove(name: String) { preferences.edit().remove(name).apply() }
    fun clearSession() {
        preferences.edit().remove(ACCESS_TOKEN).remove(REFRESH_TOKEN).remove(USER_ID).remove(USER_EMAIL).apply()
    }

    fun clearSecretSos() {
        preferences.edit().remove(SECRET_SOS_PHRASE).remove(SECRET_SOS_ENABLED).apply()
    }

    fun databasePassphrase(): ByteArray {
        val existing = get(DATABASE_KEY)
        if (existing != null) return Base64.decode(existing, Base64.NO_WRAP)
        val bytes = ByteArray(32).also(SecureRandom()::nextBytes)
        put(DATABASE_KEY, Base64.encodeToString(bytes, Base64.NO_WRAP))
        return bytes
    }

    private fun loadOrCreateKey(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(keyAlias, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(keyAlias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .build(),
        )
        return generator.generateKey()
    }

    companion object {
        const val ACCESS_TOKEN = "access_token"
        const val REFRESH_TOKEN = "refresh_token"
        const val USER_ID = "user_id"
        const val USER_EMAIL = "user_email"
        const val SECRET_SOS_PHRASE = "secret_sos_phrase"
        const val SECRET_SOS_ENABLED = "secret_sos_enabled"
        private const val DATABASE_KEY = "room_database_key"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val IV_BYTES = 12
        private const val TAG_BITS = 128
    }
}
