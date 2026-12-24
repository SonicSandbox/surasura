package dev.surasura.piyo.sync

import android.annotation.SuppressLint
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.X509TrustManager

/** A `piyo-link:` string (docs/sync.md): the PC's address and port, the one-time pairing code, the certificate's pin. */
data class LinkInfo(val host: String, val port: Int, val code: String, val pin: String) {
    companion object {
        const val SCHEME = "piyo-link:"
        const val CODE_CHARS = 10
        const val PIN_CHARS = 16
        private val BASE32 = Regex("[A-Z2-7]+")

        /** The link string, scanned or typed: case, spaces and dashes don't matter. Null when it isn't one. */
        fun parse(text: String): LinkInfo? {
            var s = text.filterNot { it.isWhitespace() }
            if (s.startsWith(SCHEME, ignoreCase = true)) s = s.substring(SCHEME.length)
            val parts = s.split('/')
            if (parts.size != 3) return null
            val address = parts[0]
            val host = address.substringBeforeLast(':', "")
            val port = address.substringAfterLast(':', "").toIntOrNull() ?: return null
            if (port !in 1..65535 || !Address.local(host)) return null
            val code = parts[1].replace("-", "").uppercase()
            val pin = parts[2].replace("-", "").uppercase()
            if (code.length != CODE_CHARS || !BASE32.matches(code)) return null
            if (pin.length != PIN_CHARS || !BASE32.matches(pin)) return null
            return LinkInfo(host, port, code, pin)
        }
    }
}

/** Only addresses on the local network, written as IPv4 literals: never a name, never the wider internet. */
object Address {
    fun local(host: String): Boolean {
        val bytes = host.split('.')
        if (bytes.size != 4) return false
        val b = bytes.map { part ->
            if (part.isEmpty() || part.length > 3 || !part.all(Char::isDigit) || (part.length > 1 && part[0] == '0')) return false
            part.toInt().takeIf { it in 0..255 } ?: return false
        }
        return b[0] == 10 ||
            (b[0] == 172 && b[1] in 16..31) ||
            (b[0] == 192 && b[1] == 168) ||
            (b[0] == 127)                       // the phone itself: testing over USB (adb reverse)
    }
}

/** A certificate's pin: the first [LinkInfo.PIN_CHARS] base32 characters of the SHA-256 of its DER encoding. */
object Pin {
    private const val ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"

    fun of(der: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(der)
        val out = StringBuilder()
        var buffer = 0
        var bits = 0
        for (byte in digest) {
            buffer = (buffer shl 8) or (byte.toInt() and 0xFF)
            bits += 8
            while (bits >= 5 && out.length < LinkInfo.PIN_CHARS) {
                out.append(ALPHABET[(buffer shr (bits - 5)) and 31])
                bits -= 5
            }
            buffer = buffer and ((1 shl bits) - 1)
        }
        return out.toString()
    }

    fun matches(chain: Array<out java.security.cert.Certificate>?, pin: String): Boolean {
        val leaf = chain?.firstOrNull() ?: return false
        return MessageDigest.isEqual(of(leaf.encoded).toByteArray(), pin.toByteArray())
    }
}

/**
 * Trusts the one certificate whose pin the link string carried, and nothing else: Surasura's certificate is its own,
 * signed by no authority, so the usual check can't apply. The pin is that check.
 */
@SuppressLint("CustomX509TrustManager")
class PinnedTrust(private val pin: String) : X509TrustManager {
    override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        if (!Pin.matches(chain, pin)) throw CertificateException("Not the PC's certificate.")
    }

    override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        throw CertificateException("Piyo never takes a client's certificate.")
    }

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}
