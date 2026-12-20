package dev.surasura.piyo.tutor

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Where the learner's API key is kept. Never logged, never in results, never synced or backed up. */
interface KeyVault {
    fun get(): String?
    fun put(key: String)
    fun remove()
}

/** The key encrypted with an AES key that never leaves the Android Keystore; the file holds the IV and ciphertext. */
class KeystoreVault(private val file: File) : KeyVault {
    private fun secret(): SecretKey {
        val store = KeyStore.getInstance(STORE).apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE)
        generator.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build(),
        )
        return generator.generateKey()
    }

    override fun get(): String? = runCatching {
        val bytes = file.readBytes()
        val ivSize = bytes[0].toInt()
        val cipher = Cipher.getInstance(CIPHER)
        cipher.init(Cipher.DECRYPT_MODE, secret(), GCMParameterSpec(128, bytes, 1, ivSize))
        String(cipher.doFinal(bytes, 1 + ivSize, bytes.size - 1 - ivSize), Charsets.UTF_8)
    }.getOrNull()

    override fun put(key: String) {
        val cipher = Cipher.getInstance(CIPHER)
        cipher.init(Cipher.ENCRYPT_MODE, secret())
        val iv = cipher.iv
        writeSafely(file, byteArrayOf(iv.size.toByte()) + iv + cipher.doFinal(key.toByteArray(Charsets.UTF_8)))
    }

    override fun remove() {
        file.delete()
        runCatching { KeyStore.getInstance(STORE).apply { load(null) }.deleteEntry(ALIAS) }
    }

    private companion object {
        const val STORE = "AndroidKeyStore"
        const val ALIAS = "piyo-tutor"
        const val CIPHER = "AES/GCM/NoPadding"
    }
}
