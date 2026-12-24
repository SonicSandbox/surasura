package dev.surasura.piyo.sync

import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import dev.surasura.piyo.pack.PackProblem
import dev.surasura.piyo.tutor.Ask
import dev.surasura.piyo.tutor.PcAnswer
import dev.surasura.piyo.tutor.PcReplies
import java.io.File
import java.io.IOException
import java.net.URL
import java.security.MessageDigest
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext

/** Something the PC link couldn't do; [unlinked] when the PC no longer knows this phone (link again). */
class SyncProblem(message: String, val unlinked: Boolean = false) : Exception(message)

@Serializable
data class Paired(val token: String, val pc: String)

@Serializable
data class PackInfo(val id: String, val size: Long, val sha256: String, val date: String? = null)

object PackSync {
    /**
     * The PC's packs to fetch: those not kept here or kept with another SHA-256, never the pack being [playing]. Of the
     * packs without a date (built by hand) only the newest: it becomes the current pack, as `/v0/pack`'s did; older
     * ones would only be fetched to be pruned.
     */
    fun toFetch(infos: List<PackInfo>, kept: (String) -> String?, playing: String?): List<PackInfo> {
        val newestUndated = infos.filter { it.date == null }.maxWithOrNull(compareBy({ it.id.substringBeforeLast('-') },
            { it.id.substringAfterLast('-').toIntOrNull() ?: 0 }, { it.id }))
        return infos.filter { (it.date != null || it == newestUndated) && it.id != playing &&
            !it.sha256.equals(kept(it.id) ?: "", ignoreCase = true) }
    }

    /** What a fetch brought, and what stopped it (null: it got everything). */
    class Fetched<T>(val got: List<T>, val problem: Exception?)

    /** Fetches [infos] one by one until the PC is lost: those that came are kept. A pack that doesn't read is passed over. */
    fun <T> fetchEach(infos: List<PackInfo>, fetch: (PackInfo) -> T): Fetched<T> {
        val got = mutableListOf<T>()
        var unread: PackProblem? = null
        for (info in infos) {
            try {
                got += fetch(info)
            } catch (e: PackProblem) {
                unread = unread ?: e
            } catch (e: Exception) {
                return Fetched(got, e)
            }
        }
        return Fetched(got, unread)
    }
}

@Serializable
private data class PairRequest(val code: String, val phone: String)

@Serializable
data class Received(val received: List<String>, val problems: List<String> = emptyList()) {
    /** What to say of [mine], the rounds sent, that the PC didn't take; null when it has them all. */
    fun missing(mine: List<String>): String? {
        val left = mine.count { it !in received }
        if (left == 0) return null
        return (listOf("The PC didn't take $left of the rounds. They stay on the phone.") + problems).joinToString("\n")
    }
}

@Serializable
private data class LiveStart(val kind: String, val source: String, val words: Int, val role: String? = null,
                             val model: String? = null)

@Serializable
private data class LiveSay(val text: String, val id: String)

@Serializable
private data class NowSpec(val kind: String, val source: String, val words: Int)

@Serializable
private data class NowRequest(val now: NowSpec)

@Serializable
private data class TutorRequest(val helper: String, val language: String, val model: String, val system: String,
                                val context: String, val user: String)

/**
 * Talks to Surasura on the local network (docs/sync.md): HTTPS to [host]:[port] only, trusting only the certificate
 * whose pin is [pin]. Blocking: call it off the main thread.
 */
class SyncClient(
    private val host: String,
    private val port: Int,
    private val pin: String,
    /** How long a live turn may take, in ms (the PC gives one 3 minutes). */
    private val liveWait: Int = LIVE_WAIT,
) {
    private val json = Json { ignoreUnknownKeys = true; explicitNulls = false }
    private val tls = SSLContext.getInstance("TLS").apply { init(null, arrayOf(PinnedTrust(pin)), null) }
    // A certificate on an IP address has no name to check: the pin is the check.
    private val sameCertificate = HostnameVerifier { _, session -> Pin.matches(session.peerCertificates, pin) }

    init {
        require(Address.local(host)) { "not a local address" }
    }

    fun pair(code: String, phone: String): Paired {
        val body = json.encodeToString(PairRequest.serializer(), PairRequest(code, phone)).toByteArray()
        return request("POST", "/v0/pair", null, body) { status, bytes ->
            when (status) {
                200 -> decode(Paired.serializer(), bytes)
                403 -> throw SyncProblem("The PC didn't take the code. Show a new QR code on the PC and scan it again.")
                else -> throw unexpected(status)
            }
        }
    }

    /** Sends the whole results file. -> the ids of every round the PC has, and why it didn't take the others. */
    fun sendResults(token: String, file: ByteArray): Received =
        request("POST", "/v0/results", token, file) { status, bytes ->
            if (status != 200) throw unexpected(status)
            decode(Received.serializer(), bytes)
        }

    /**
     * One tutor question for the learner's own PC (`/v0/tutor`). Never throws: a PC that doesn't take the connection
     * within 3 s is [PcAnswer.Unreachable]; anything else that goes wrong is [PcAnswer.Failed].
     */
    fun tutor(token: String, helper: String, language: String, model: String, ask: Ask): PcAnswer {
        val body = json.encodeToString(TutorRequest.serializer(),
            TutorRequest(helper, language, model, ask.system, ask.context, ask.user)).toByteArray()
        val c = try {
            open("POST", "/v0/tutor", token).apply {
                connectTimeout = 3_000
                readTimeout = TUTOR_WAIT
                doOutput = true                                  // all set before connecting: none can be after
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                setFixedLengthStreamingMode(body.size)
                connect()
            }
        } catch (e: IOException) {
            return PcAnswer.Unreachable
        }
        return try {
            c.outputStream.use { it.write(body) }
            val status = c.responseCode
            val stream = if (status in 200..299) c.inputStream else c.errorStream
            val bytes = stream?.use { it.readCapped(MOST_ANSWER) } ?: ByteArray(0)
            PcReplies.read(helper, status, bytes.decodeToString())
        } catch (e: IOException) {
            PcAnswer.Failed()
        } catch (e: SyncProblem) {
            PcAnswer.Failed()
        } finally {
            c.disconnect()
        }
    }

    /** Every pack the PC has (`/v0/packs`), or null from a PC too old to list them (404). */
    fun packs(token: String): List<PackInfo>? =
        request("GET", "/v0/packs", token, null) { status, bytes ->
            when (status) {
                200 -> decode(kotlinx.serialization.builtins.ListSerializer(PackInfo.serializer()), bytes)
                404 -> null
                else -> throw unexpected(status)
            }
        }

    /** How the days that have a pack stand against Anki's queue (`/v0/days`); null from a PC too old to say (404). */
    fun days(token: String): DaysAnswer? =
        request("GET", "/v0/days", token, null, DAYS_WAIT) { status, bytes ->
            when (status) {
                200 -> PrepareReplies.days(bytes.decodeToString()) ?: throw SyncProblem("The PC's answer couldn't be read.")
                404 -> null
                else -> throw unexpected(status)
            }
        }

    /** What [days] days of packs from [start] would hold (`/v0/prepare/preview`). */
    fun preview(token: String, days: Int, start: String): Preview =
        request("GET", "/v0/prepare/preview?days=$days&start=$start", token, null) { status, bytes ->
            when (status) {
                200 -> PrepareReplies.preview(bytes.decodeToString()) ?: throw SyncProblem("The PC's answer couldn't be read.")
                404 -> throw SyncProblem("This PC can't prepare packs yet.")
                else -> throw SyncProblem(errorOf(bytes) ?: "The PC answered $status.")
            }
        }

    /** Starts preparing [days] days of packs from [start]. -> the job's id; a [SyncProblem] while another job runs. */
    fun prepare(token: String, days: Int, start: String): String =
        prepare(token, """{"days": $days, "start": "$start"}""")

    /** Starts making the packs of [dates] again, from the queue as it is now. -> as [prepare]. */
    fun prepareDates(token: String, dates: List<String>): String =
        prepare(token, dates.joinToString(", ", """{"dates": [""", "]}") { "\"$it\"" })

    private fun prepare(token: String, body: String): String {
        return request("POST", "/v0/prepare", token, body.toByteArray(), DAYS_WAIT) { status, bytes ->
            when (status) {
                202 -> Regex("\"job\"\\s*:\\s*\"([0-9a-f]+)\"").find(bytes.decodeToString())?.groupValues?.get(1)
                    ?: throw SyncProblem("The PC's answer couldn't be read.")
                409 -> throw SyncProblem("The PC is already preparing packs.")
                else -> throw SyncProblem(errorOf(bytes) ?: "The PC answered $status.")
            }
        }
    }

    /** How the job [job] is going; null when the PC no longer knows it. */
    fun job(token: String, job: String): JobView? =
        request("GET", "/v0/prepare/$job", token, null) { status, bytes ->
            when (status) {
                200 -> PrepareReplies.job(bytes.decodeToString())
                404 -> null
                else -> throw unexpected(status)
            }
        }

    /** Builds the failed day [date] of [job] again. -> false while the PC is busy. */
    fun retry(token: String, job: String, date: String): Boolean =
        request("POST", "/v0/prepare/$job/retry", token, """{"date": "$date"}""".toByteArray()) { status, _ -> status == 202 }

    /** Starts a live round of [kind] on the PC (`/v0/live`), run by [model]; a new one ends the PC's old one. */
    fun liveStart(token: String, kind: String, source: String, words: Int, role: String?, model: String?): LiveTurn {
        val body = json.encodeToString(LiveStart.serializer(), LiveStart(kind, source, words, role, model)).toByteArray()
        return liveTurn("/v0/live", token, body, gone = "This PC can't practise live yet.")
    }

    /**
     * What the learner typed in the live round [session]. -> the PC's reply. The same [id] again is the same message
     * sent again: the PC answers with the reply that was missed.
     */
    fun liveSay(token: String, session: String, text: String, id: String): LiveTurn {
        val body = json.encodeToString(LiveSay.serializer(), LiveSay(text, id)).toByteArray()
        return liveTurn("/v0/live/${safe(session)}", token, body, gone = null)
    }

    /** Finishes the live round [session]: the PC saves it. A round the PC no longer has is already saved. */
    fun liveEnd(token: String, session: String) {
        request("POST", "/v0/live/${safe(session)}/end", token, "{}".toByteArray()) { status, _ ->
            if (status != 200 && status != 404) throw unexpected(status)
        }
    }

    /** Fetches a live line's voice [name] into [into]. */
    fun liveAudio(token: String, name: String, into: File) {
        val c = open("GET", "/v0/live/audio/${safe(name)}.mp3", token)
        try {
            val status = c.responseCode
            if (status != 200) throw unexpected(status)
            val bytes = c.inputStream.use { it.readCapped(MOST_LIVE_AUDIO) }
            into.writeBytes(bytes)
        } catch (e: IOException) {
            into.delete()
            throw offline(e)
        } finally {
            c.disconnect()
        }
    }

    /** Asks the PC to make one round of [kind] right away, as a pack. -> the job's id (`/v0/prepare/<job>`). */
    fun prepareNow(token: String, kind: String, source: String, words: Int): String {
        val body = json.encodeToString(NowRequest.serializer(), NowRequest(NowSpec(kind, source, words))).toByteArray()
        return request("POST", "/v0/prepare", token, body) { status, bytes ->
            when (status) {
                202 -> Regex("\"job\"\\s*:\\s*\"([0-9a-f]+)\"").find(bytes.decodeToString())?.groupValues?.get(1)
                    ?: throw SyncProblem("The PC's answer couldn't be read.")
                409 -> throw SyncProblem("The PC is already preparing packs.")
                else -> throw SyncProblem(errorOf(bytes) ?: "The PC answered $status.")
            }
        }
    }

    /** One live turn; a 404 is [gone]'s problem, or with none the round the PC no longer has (ended). */
    private fun liveTurn(path: String, token: String, body: ByteArray, gone: String?): LiveTurn =
        request("POST", path, token, body, liveWait) { status, bytes ->
            when (status) {
                200 -> decode(LiveTurn.serializer(), bytes)
                404 -> if (gone != null) throw SyncProblem(gone) else LiveTurn("", ended = true)
                else -> throw SyncProblem(errorOf(bytes) ?: "The PC answered $status.")
            }
        }

    private fun safe(name: String): String {
        if (!name.matches(Regex("[A-Za-z0-9]{1,40}"))) throw SyncProblem("The PC's answer couldn't be read.")
        return name
    }

    private fun errorOf(bytes: ByteArray): String? = PcReplies.error(bytes.decodeToString())

    /** The PC's newest pack, or null when it has none. */
    fun latestPack(token: String): PackInfo? =
        request("GET", "/v0/pack", token, null) { status, bytes ->
            when (status) {
                200 -> decode(PackInfo.serializer(), bytes)
                204 -> null
                else -> throw unexpected(status)
            }
        }

    /** Downloads [info]'s pack into [into], checking its size and SHA-256. */
    fun fetchPack(token: String, info: PackInfo, into: File) {
        if (info.size !in 1..MOST_PACK) throw SyncProblem("The PC's pack is too big for the phone.")
        if (!info.id.matches(Regex("[A-Za-z0-9._-]{1,80}"))) throw SyncProblem("The PC's pack has an odd name.")
        val c = open("GET", "/v0/pack/${info.id}", token)
        try {
            val status = c.responseCode
            if (status != 200) throw unexpected(status)
            val digest = MessageDigest.getInstance("SHA-256")
            var total = 0L
            c.inputStream.use { input ->
                into.outputStream().use { out ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val n = input.read(buffer)
                        if (n < 0) break
                        total += n
                        if (total > info.size) throw SyncProblem("The pack from the PC is bigger than it said.")
                        digest.update(buffer, 0, n)
                        out.write(buffer, 0, n)
                    }
                }
            }
            val hex = digest.digest().joinToString("") { "%02x".format(it) }
            if (total != info.size || !hex.equals(info.sha256, ignoreCase = true)) {
                into.delete()
                throw SyncProblem("The pack didn't arrive whole. Try Sync again.")
            }
        } catch (e: IOException) {
            into.delete()
            throw offline(e)
        } finally {
            c.disconnect()
        }
    }

    private fun <T> request(method: String, path: String, token: String?, body: ByteArray?, wait: Int = 30_000,
                            answer: (Int, ByteArray) -> T): T {
        val c = open(method, path, token)
        c.readTimeout = wait
        try {
            if (body != null) {
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                c.setFixedLengthStreamingMode(body.size)
                c.outputStream.use { it.write(body) }
            }
            val status = c.responseCode
            if (status == 401) throw SyncProblem("The PC no longer knows this phone. Link it again.", unlinked = true)
            val stream = if (status in 200..299) c.inputStream else c.errorStream
            val bytes = stream?.use { it.readCapped(MOST_ANSWER) } ?: ByteArray(0)
            return answer(status, bytes)
        } catch (e: IOException) {
            throw offline(e)
        } finally {
            c.disconnect()
        }
    }

    private fun open(method: String, path: String, token: String?): HttpsURLConnection {
        val c = URL("https", host, port, path).openConnection() as HttpsURLConnection
        c.sslSocketFactory = tls.socketFactory
        c.hostnameVerifier = sameCertificate
        c.requestMethod = method
        c.instanceFollowRedirects = false
        c.useCaches = false
        c.connectTimeout = 5_000
        c.readTimeout = 30_000
        token?.let { c.setRequestProperty("Authorization", "Bearer $it") }
        return c
    }

    private fun <T> decode(serializer: kotlinx.serialization.KSerializer<T>, bytes: ByteArray): T = try {
        json.decodeFromString(serializer, bytes.decodeToString())
    } catch (e: SerializationException) {
        throw SyncProblem("The PC's answer couldn't be read.")
    } catch (e: IllegalArgumentException) {
        throw SyncProblem("The PC's answer couldn't be read.")
    }

    private fun unexpected(status: Int) = SyncProblem("The PC answered $status.")

    private fun offline(e: IOException) = (e.cause as? SyncProblem) ?: if (e is java.net.SocketTimeoutException)
        SyncProblem("Your PC didn't answer in time. Try again.") else SyncProblem(
        if (e is javax.net.ssl.SSLException) "This isn't the PC the QR code named. Scan the QR code again."
        else "The PC can't be reached. Are the phone and the PC on the same Wi-Fi, with Surasura open?",
    )

    private fun java.io.InputStream.readCapped(most: Int): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        val buffer = ByteArray(8 * 1024)
        while (true) {
            val n = read(buffer)
            if (n < 0) break
            if (out.size() + n > most) throw SyncProblem("The PC's answer is too long.")
            out.write(buffer, 0, n)
        }
        return out.toByteArray()
    }

    companion object {
        const val MOST_PACK = 300L * 1024 * 1024
        const val MOST_ANSWER = 1024 * 1024
        /** Reading a long queue in Anki can take the PC a while. */
        const val DAYS_WAIT = 60_000
        /** The PC gives a tutor run 60 s; the phone waits a little longer for its answer. */
        const val TUTOR_WAIT = 65_000
        /** The PC gives a live turn 3 minutes; the phone waits a little longer. */
        const val LIVE_WAIT = 185_000
        const val MOST_LIVE_AUDIO = 20 * 1024 * 1024
    }
}
