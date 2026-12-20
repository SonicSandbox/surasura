package dev.surasura.piyo.sync

import dev.surasura.piyo.tutor.Ask
import dev.surasura.piyo.tutor.PcAnswer
import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.net.ServerSocket
import java.security.KeyStore
import java.security.cert.X509Certificate
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLServerSocket
import kotlin.concurrent.thread

class TutorOverLinkTest {
    @Test
    fun aPcThatDoesNotAnswerIsUnreachable() {
        val port = ServerSocket(0).use { it.localPort }          // free now, so nothing listens there
        val answer = SyncClient("127.0.0.1", port, "BLG6TR3AE3SZMOMN")
            .tutor("token", "why", "ja", "claude-sonnet-5-5", Ask("system", "context", "why?"))
        assertEquals(PcAnswer.Unreachable, answer)
    }

    @Test
    fun aPcThatAnswersIsHeard() {
        val store = KeyStore.getInstance("PKCS12").apply {
            TutorOverLinkTest::class.java.getResourceAsStream("/test-pc.p12").use { load(it, PASS) }
        }
        val pin = Pin.of((store.getCertificate("pc") as X509Certificate).encoded)
        val tls = SSLContext.getInstance("TLS").apply {
            init(KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply { init(store, PASS) }.keyManagers,
                null, null)
        }
        val server = tls.serverSocketFactory.createServerSocket(0) as SSLServerSocket
        var asked = ""
        val pc = thread {
            server.accept().use { s ->
                val input = s.getInputStream()
                val head = ByteArrayOutputStream()
                while (!head.toString().endsWith("\r\n\r\n")) head.write(input.read())
                val length = Regex("(?i)content-length: (\\d+)").find(head.toString())!!.groupValues[1].toInt()
                asked = String(input.readNBytes(length))
                val body = """{"text": "Because 気 is the feeling."}""".toByteArray()
                s.getOutputStream().apply {
                    write("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ${body.size}\r\nConnection: close\r\n\r\n".toByteArray())
                    write(body)
                    flush()
                }
            }
        }
        val answer = server.use {
            SyncClient("127.0.0.1", server.localPort, pin)
                .tutor("token", "why", "ja", "claude-sonnet-5-5", Ask("system", "context", "why?"))
        }
        pc.join(5_000)
        assertEquals(PcAnswer.Text("Because 気 is the feeling."), answer)
        assertEquals(true, asked.contains("\"helper\":\"why\""))
    }

    private companion object {
        val PASS = "testpass".toCharArray()
    }
}
