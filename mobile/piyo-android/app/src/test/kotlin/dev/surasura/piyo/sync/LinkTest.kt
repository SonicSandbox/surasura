package dev.surasura.piyo.sync

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.security.cert.CertificateException
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate

class LinkTest {
    @Test
    fun aLinkStringIsReadWhetherScannedOrTyped() {
        val scanned = LinkInfo.parse("piyo-link:192.168.50.138:47652/K7Q2X6MFAB/QA3CFZD2JE6BT7QW")
        assertEquals(LinkInfo("192.168.50.138", 47652, "K7Q2X6MFAB", "QA3CFZD2JE6BT7QW"), scanned)
        assertEquals(scanned, LinkInfo.parse("  piyo-link:192.168.50.138:47652 / k7q2-x6mf-ab / qa3c-fzd2-je6b-t7qw \n"))
        assertEquals(scanned, LinkInfo.parse("192.168.50.138:47652/K7Q2X6MFAB/QA3CFZD2JE6BT7QW"))
    }

    @Test
    fun aBrokenLinkStringIsRefused() {
        for (bad in listOf(
            "",
            "piyo-link:192.168.50.138:47652/K7Q2X6MFA/QA3CFZD2JE6BT7QW",      // code too short
            "piyo-link:192.168.50.138:47652/K7Q2X6MFAB/QA3CFZD2JE6BT7Q",      // pin too short
            "piyo-link:192.168.50.138:47652/K7Q2X6MFA1/QA3CFZD2JE6BT7QW",     // 1 isn't base32
            "piyo-link:192.168.50.138:0/K7Q2X6MFAB/QA3CFZD2JE6BT7QW",
            "piyo-link:192.168.50.138:70000/K7Q2X6MFAB/QA3CFZD2JE6BT7QW",
            "piyo-link:8.8.8.8:47652/K7Q2X6MFAB/QA3CFZD2JE6BT7QW",            // not on the local network
            "piyo-link:surasura.local:47652/K7Q2X6MFAB/QA3CFZD2JE6BT7QW",     // a name, not an address
            "https://192.168.50.138:47652/K7Q2X6MFAB/QA3CFZD2JE6BT7QW",
        )) assertNull(bad, LinkInfo.parse(bad))
    }

    @Test
    fun onlyLocalAddressesAreAllowed() {
        for (ok in listOf("10.0.0.2", "172.16.0.1", "172.31.255.254", "192.168.1.5", "127.0.0.1")) assertTrue(ok, Address.local(ok))
        for (no in listOf("172.32.0.1", "192.169.0.1", "8.8.8.8", "0.0.0.0", "255.255.255.255", "192.168.1", "192.168.1.256",
            "192.168.01.5", "::1", "localhost", "")) assertFalse(no, Address.local(no))
    }

    private val cert: X509Certificate = CertificateFactory.getInstance("X.509")
        .generateCertificate(ByteArrayInputStream(TEST_CERT.toByteArray())) as X509Certificate

    @Test
    fun thePinIsTheStartOfTheCertificatesSha256InBase32() {
        assertEquals("BLG6TR3AE3SZMOMN", Pin.of(cert.encoded))
    }

    @Test
    fun onlyThePinnedCertificateIsTrusted() {
        PinnedTrust("BLG6TR3AE3SZMOMN").checkServerTrusted(arrayOf(cert), "ECDHE_ECDSA")
        assertTrue(runCatching { PinnedTrust("BLG6TR3AE3SZMOMA").checkServerTrusted(arrayOf(cert), "ECDHE_ECDSA") }
            .exceptionOrNull() is CertificateException)
        assertTrue(runCatching { PinnedTrust("BLG6TR3AE3SZMOMN").checkServerTrusted(emptyArray(), "ECDHE_ECDSA") }
            .exceptionOrNull() is CertificateException)
    }

    companion object {
        const val TEST_CERT = """-----BEGIN CERTIFICATE-----
MIIBUjCB+KADAgECAhRXmTMpOcm3ygAVZkVCNjH1KtSLozAKBggqhkjOPQQDAjAP
MQ0wCwYDVQQDDARUZXN0MB4XDTI2MTIyMDEyMjg1MVoXDTM2MTIxNzEyMjg1MVow
DzENMAsGA1UEAwwEVGVzdDBZMBMGByqGSM49AgEGCCqGSM49AwEHA0IABARduW54
U3Stzk0NNjFSId/fdzQRA+UlUGx7u5PrcUdMih+yytSqrTwPiz0Qh3ZxgcyGiwBz
WFP4i3kc8i4G9B2jMjAwMB0GA1UdDgQWBBTKsPAFYvYHHmARl4fO/VWvlo1jezAP
BgNVHRMBAf8EBTADAQH/MAoGCCqGSM49BAMCA0kAMEYCIQD/eBhTMQl8d8OoYEtg
Nuldjt02LObTX+9Z2oEYETaBVwIhAKtlKg3QnpqUlOalLP6KBucVEiG/gzmPL4W6
TIIZjSkC
-----END CERTIFICATE-----
"""
    }
}
