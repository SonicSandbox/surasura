package dev.surasura.piyo.sync

import dev.surasura.piyo.record.ChatLineJson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.File
import java.security.KeyStore
import java.security.cert.X509Certificate
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLServerSocket
import kotlin.concurrent.thread

class LiveTest {
    @Test
    fun closingARoundLeavesTheNextRoundsVoices() {
        val root = File(java.nio.file.Files.createTempDirectory("live").toFile(), "live")
        File(root, "left").mkdirs()
        val voices = LiveVoices(root)
        val first = voices.open()
        val second = voices.open()
        File(second, "a.mp3").writeText("x")
        voices.close(first)
        assertEquals(listOf(second.name), root.list()!!.toList())
        assertTrue(File(second, "a.mp3").isFile)
        root.parentFile!!.deleteRecursively()
    }

    @Test
    fun theLinePlayingIsTheLastWithItsText() {
        val lines = listOf(ChatLineJson("me", "やあ"), ChatLineJson("them", "うん"), ChatLineJson("them", "やあ"))
        assertEquals(2, Live.playing(lines, "やあ"))
        assertEquals(1, Live.playing(lines, "うん"))
        assertEquals(null, Live.playing(lines, null))
        assertEquals(null, Live.playing(lines, "いいえ"))
    }

    @Test
    fun readingIsMadeNow() {
        assertEquals(Live.Way.NOW, Live.wayOf("reading"))
        assertEquals(Live.Way.NOW, Live.wayOf("story"))
        assertEquals("reading", Live.sent("story"))
        assertEquals(Live.Way.NOW, Live.wayOf("dictation"))
    }

    @Test
    fun chatIsTalked() {
        assertEquals(Live.Way.TALK, Live.wayOf("chat"))
        assertEquals(Live.Way.TALK, Live.wayOf("review"))
    }

    @Test
    fun liveStartOverTheLink() {
        val pc = Stub("""{"session": "abc123", "messages": [{"text": "やあ！", "audio": "l1a2b3"}, {"text": "Your turn.", "audio": null}]}""")
        val turn = pc.use { pc.client().liveStart("token", "chat", "known", 5, "friend", "claude-opus-5-6") }
        assertEquals("abc123", turn.session)
        assertEquals(listOf(LiveMessage("やあ！", "l1a2b3"), LiveMessage("Your turn.", null)), turn.messages)
        assertTrue(pc.asked.startsWith("POST /v0/live "))
        assertTrue(pc.asked.contains("\"kind\":\"chat\""))
        assertTrue(pc.asked.contains("\"role\":\"friend\""))
        assertTrue(pc.asked.contains("\"model\":\"claude-opus-5-6\""))
    }

    @Test
    fun aMessageGoesWithItsIdAndTheSameOneAgainKeepsIt() {
        val pc = Stub("""{"session": "abc123", "messages": []}""")
        pc.use { pc.client().liveSay("token", "abc123", "うん", "m1") }
        assertTrue(pc.asked.contains("\"id\":\"m1\""))
        val first = Unsent("うん", "m1")
        assertEquals(first, Unsent.of("うん", first) { "m2" })
        assertEquals(Unsent("ううん", "m2"), Unsent.of("ううん", first) { "m2" })
        assertEquals(Unsent("うん", "m2"), Unsent.of("うん", null) { "m2" })
    }

    @Test
    fun liveTurnTimeoutSaysThePcIsQuiet() {
        val pc = Stub(null)
        val problem = pc.use {
            runCatching { pc.client(wait = 500).liveSay("token", "abc123", "うん", "m1") }.exceptionOrNull()
        }
        assertTrue(problem is SyncProblem)
        assertTrue(problem!!.message!!.contains("didn't answer in time"))
    }

    /** A PC on the test certificate that answers one request with [body], or never when it is null. */
    private class Stub(body: String?) : AutoCloseable {
        private val store = KeyStore.getInstance("PKCS12").apply {
            LiveTest::class.java.getResourceAsStream("/test-pc.p12").use { load(it, PASS) }
        }
        private val pin = Pin.of((store.getCertificate("pc") as X509Certificate).encoded)
        private val server = SSLContext.getInstance("TLS").apply {
            init(KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply { init(store, PASS) }.keyManagers,
                null, null)
        }.serverSocketFactory.createServerSocket(0) as SSLServerSocket
        @Volatile var asked = ""
        private val pc = thread(isDaemon = true) {
            runCatching {
                server.accept().use { s ->
                    val input = s.getInputStream()
                    val head = ByteArrayOutputStream()
                    while (!head.toString().endsWith("\r\n\r\n")) head.write(input.read())
                    val length = Regex("(?i)content-length: (\\d+)").find(head.toString())?.groupValues?.get(1)?.toInt() ?: 0
                    asked = head.toString() + String(input.readNBytes(length))
                    if (body == null) {
                        Thread.sleep(3_000)
                        return@use
                    }
                    val bytes = body.toByteArray()
                    s.getOutputStream().apply {
                        write("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n\r\n".toByteArray())
                        write(bytes)
                        flush()
                    }
                }
            }
        }

        fun client(wait: Int = SyncClient.LIVE_WAIT) = SyncClient("127.0.0.1", server.localPort, pin, liveWait = wait)

        override fun close() {
            server.close()
            pc.join(5_000)
        }
    }

    private companion object {
        val PASS = "testpass".toCharArray()
    }
}
