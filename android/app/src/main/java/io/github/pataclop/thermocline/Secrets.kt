package io.github.pataclop.thermocline

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import androidx.core.content.edit
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Garde la cle d'acces chiffree. La cle de chiffrement reste dans le coffre
 * d'Android, d'ou elle ne peut pas sortir; le fichier seul ne sert a rien.
 */
class Secrets(context: Context) {
    private val store = context.getSharedPreferences("secrets", Context.MODE_PRIVATE)

    /** La valeur gardee, ou une chaine vide. */
    @Synchronized
    fun get(name: String): String {
        val kept = store.getString(name, null) ?: return ""
        return try {
            val bytes = Base64.decode(kept, Base64.NO_WRAP)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(TAG_BITS, bytes, 0, IV_SIZE))
            // Le nom est authentifie: une valeur ne peut pas passer pour une autre.
            cipher.updateAAD(name.toByteArray())
            String(cipher.doFinal(bytes, IV_SIZE, bytes.size - IV_SIZE))
        } catch (exc: Exception) {
            // Coffre vide par Android: le secret est perdu, il faudra le redonner.
            Log.w("Thermocline", "Secret illisible, oublié", exc)
            store.edit { remove(name) }
            ""
        }
    }

    /** Une valeur vide efface le secret. */
    @Synchronized
    fun set(name: String, value: String) {
        if (value.isEmpty()) return store.edit(commit = true) { remove(name) }
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, key())
        cipher.updateAAD(name.toByteArray())
        val sealed = cipher.iv + cipher.doFinal(value.toByteArray())
        store.edit(commit = true) { putString(name, Base64.encodeToString(sealed, Base64.NO_WRAP)) }
    }

    private fun key(): SecretKey {
        val keys = KeyStore.getInstance(PROVIDER).apply { load(null) }
        (keys.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, PROVIDER).run {
            init(
                KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256)
                    .build()
            )
            generateKey()
        }
    }

    private companion object {
        const val PROVIDER = "AndroidKeyStore"
        const val ALIAS = "thermocline-secrets"
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val IV_SIZE = 12
        const val TAG_BITS = 128
    }
}
