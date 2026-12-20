package dev.surasura.piyo

import android.app.Application
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.FileProvider
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import dev.surasura.piyo.audio.Player
import dev.surasura.piyo.audio.Sounds
import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.pack.PackProblem
import dev.surasura.piyo.pack.PackStore
import dev.surasura.piyo.pack.Round
import dev.surasura.piyo.play.Badge
import dev.surasura.piyo.play.Badges
import dev.surasura.piyo.play.Cheer
import dev.surasura.piyo.play.Cheers
import dev.surasura.piyo.play.RoundPlay
import dev.surasura.piyo.record.PhoneRound
import dev.surasura.piyo.record.ResultJson
import dev.surasura.piyo.record.ResultsStore
import dev.surasura.piyo.record.SpokenJson
import dev.surasura.piyo.sync.LinkInfo
import dev.surasura.piyo.sync.LinkStore
import dev.surasura.piyo.sync.Linked
import dev.surasura.piyo.sync.SyncClient
import dev.surasura.piyo.sync.SyncProblem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.UUID

/** The app's state: the current pack, the round being played, and what has been kept and shared. */
class AppViewModel(app: Application) : AndroidViewModel(app) {
    private val files = app.filesDir
    private val packs = PackStore(files)
    private val results = ResultsStore(File(files, "results/results.piyoresults")) { deviceId() }
    private val sharedCount = File(files, "shared_count")
    val player = Player()
    private val sounds = Sounds(app, File(files, "sound_off"))
    /** The learner's sound switch. */
    var soundOn by mutableStateOf(sounds.enabled)
        private set
    /** The last answer's cheer, and a count that changes with every answer (the screen buzzes and pops on it). */
    var cheer by mutableStateOf<Cheer?>(null)
        private set
    var cheers by mutableIntStateOf(0)
        private set
    /** What the finished round earned. */
    var badges by mutableStateOf<List<Badge>>(emptyList())
        private set
    private var delayed: Job? = null

    private val links = LinkStore(File(files, "link.json"))
    /** The PC this phone is linked to, if any (docs/sync.md). */
    var linked by mutableStateOf<Linked?>(null)
        private set
    /** A link string waiting for the learner's yes: nothing links without it. */
    var offered by mutableStateOf<LinkInfo?>(null)
        private set
    /** Whether the Link screen (type the link string) is open. */
    var linking by mutableStateOf(false)
    var syncing by mutableStateOf(false)
        private set
    /** What the last Sync did. */
    var synced by mutableStateOf<Synced?>(null)
        private set

    data class Synced(val sent: Int, val newPack: String?)

    var pack by mutableStateOf<Pack?>(null)
        private set
    /** Pack rounds already finished here (their first play counted). */
    var played by mutableStateOf<Set<String>>(emptySet())
        private set
    var toShare by mutableIntStateOf(0)
        private set
    /** Rounds kept on this phone so far, shared or not. */
    var keptRounds by mutableIntStateOf(0)
        private set
    var problem by mutableStateOf<Pair<Int, String>?>(null)
    var busy by mutableStateOf(false)
        private set

    /** The round being played, and a counter that changes with every step of it (the screen redraws on it). */
    var playing by mutableStateOf<Playing?>(null)
        private set

    class Playing(val play: RoundPlay, val started: String, val practiceOnly: Boolean)

    /** The round's state as the screen shows it, and whether its results were kept (null until known). */
    var view by mutableStateOf<RoundPlay.View?>(null)
        private set
    var kept by mutableStateOf<Boolean?>(null)
        private set

    init {
        viewModelScope.launch {
            val current = withContext(Dispatchers.IO) { packs.current() }
            pack = current
            linked = withContext(Dispatchers.IO) { links.load() }
            refreshResults()
        }
    }

    fun openPack(uri: Uri) {
        if (busy) return
        busy = true
        viewModelScope.launch {
            try {
                val opened = withContext(Dispatchers.IO) {
                    val stream = getApplication<Application>().contentResolver.openInputStream(uri)
                        ?: throw PackProblem("The file can't be opened.")
                    packs.install(stream)
                }
                playing = null
                pack = opened
                refreshResults()
            } catch (e: PackProblem) {
                problem = R.string.pack_problem to (e.message ?: "")
            } catch (e: java.io.IOException) {
                problem = R.string.pack_problem to (e.message ?: "")
            } catch (e: SecurityException) {
                problem = R.string.pack_problem to (e.message ?: "")
            } finally {
                busy = false
            }
        }
    }

    fun start(round: Round) {
        val current = pack ?: return
        playing = Playing(RoundPlay(round), now(), round.roundId in played)
        kept = null
        cheer = null
        badges = emptyList()
        view = playing?.play?.view()
        onItemShown(current)
    }

    /** A scene said out loud: no cheer (nothing is graded); its first example reply plays. */
    fun said() {
        val now = playing ?: return
        now.play.said()
        view = now.play.view()
        val scene = now.play.item as? Item.Scene ?: return
        playAudio(scene.replies.first().audio)
    }

    /** The scene once more: its line plays again. */
    fun tryAgain() {
        val now = playing ?: return
        now.play.tryAgain()
        view = now.play.view()
        (now.play.item as? Item.Scene)?.let { playAudio(it.audio) }
    }

    fun choose(index: Int) = act { it.choose(index) }
    fun type(text: String) = act { it.type(text) }

    fun next() {
        val now = playing ?: return
        now.play.next()
        view = now.play.view()
        cheer = null
        if (now.play.finished) {
            badges = Badges.of(now.play)
            player.stop()
            sounds.roundEnd()
            keep(now)
        } else {
            pack?.let { onItemShown(it) }
        }
    }

    /** A link string, scanned (the camera opens piyo-link:) or typed: asks before linking. */
    fun offerLink(text: String) {
        val info = LinkInfo.parse(text)
        if (info == null) {
            problem = R.string.link_problem to getApplication<Application>().getString(R.string.link_bad)
            return
        }
        linking = false
        offered = info
    }

    fun refuseLink() {
        offered = null
    }

    /** The learner said yes: pair with the PC, keep the link, then sync once. */
    fun acceptLink() {
        val info = offered ?: return
        offered = null
        if (busy || syncing) return
        syncing = true
        viewModelScope.launch {
            try {
                val link = withContext(Dispatchers.IO) {
                    val paired = SyncClient(info.host, info.port, info.pin).pair(info.code, android.os.Build.MODEL ?: "Android")
                    Linked(info.host, info.port, info.pin, paired.token, paired.pc).also(links::save)
                }
                linked = link
                syncing = false
                sync()
            } catch (e: SyncProblem) {
                problem = R.string.link_problem to (e.message ?: "")
            } catch (e: java.io.IOException) {
                problem = R.string.link_problem to (e.message ?: "")
            } finally {
                syncing = false
            }
        }
    }

    fun unlink() {
        links.forget()
        linked = null
        synced = null
    }

    /**
     * Results to the PC, then the PC's newest pack when it differs from the one here (docs/sync.md). Never during a
     * round. A pack that doesn't read leaves the current one in place.
     */
    fun sync() {
        val link = linked ?: return
        if (playing != null || busy || syncing) return
        syncing = true
        viewModelScope.launch {
            try {
                val done = withContext(Dispatchers.IO) {
                    val client = SyncClient(link.host, link.port, link.pin)
                    val kept = runCatching { results.load() }.getOrNull()
                    var sent = 0
                    val file = File(files, "results/results.piyoresults")
                    if (kept != null && kept.rounds.isNotEmpty() && file.isFile) {
                        val received = client.sendResults(link.token, file.readBytes())
                        val mine = kept.rounds.map { it.id }
                        if (received.containsAll(mine)) {
                            val before = runCatching { sharedCount.readText().trim().toInt() }.getOrDefault(0)
                            sharedCount.writeText(mine.size.toString())
                            sent = (mine.size - before).coerceAtLeast(0)
                        }
                    }
                    val latest = client.latestPack(link.token)
                    var opened: Pack? = null
                    if (latest != null && latest.id != pack?.id) {
                        val incoming = File(getApplication<Application>().cacheDir, "sync.piyo")
                        try {
                            client.fetchPack(link.token, latest, incoming)
                            opened = incoming.inputStream().use { packs.install(it) }
                        } finally {
                            incoming.delete()
                        }
                    }
                    sent to opened
                }
                done.second?.let {
                    playing = null
                    pack = it
                }
                synced = Synced(done.first, done.second?.let { it.title ?: it.id })
                refreshResults()
            } catch (e: SyncProblem) {
                if (e.unlinked) unlink()
                problem = R.string.sync_problem to (e.message ?: "")
            } catch (e: PackProblem) {
                problem = R.string.sync_problem to (e.message ?: "")
            } catch (e: java.io.IOException) {
                problem = R.string.sync_problem to (e.message ?: "")
            } finally {
                syncing = false
            }
        }
    }

    fun toggleSound() {
        sounds.enabled = !sounds.enabled
        soundOn = sounds.enabled
    }

    fun leaveRound() {
        delayed?.cancel()
        player.stop()
        playing = null
    }

    fun playAudio(path: String?) {
        val current = pack ?: return
        path?.let { player.play(packs.audioFile(current, it)) }
    }

    private fun act(answer: (RoundPlay) -> Unit) {
        val now = playing ?: return
        answer(now.play)
        val shown = now.play.view()
        view = shown
        val cheered = Cheers.after(shown)
        cheer = cheered
        cheers++
        sounds.play(cheered)
        if (now.play.step == RoundPlay.Step.SHOWN) {
            val example = when (val item = now.play.item) {
                is Item.Choice -> item.exampleAudio
                is Item.Cloze -> item.audio
                is Item.Dictation, is Item.Scene -> null
            } ?: return
            // The line plays once the cheer has rung out.
            delayed?.cancel()
            delayed = viewModelScope.launch {
                if (sounds.audible) delay(CHEER_MS)
                if (playing === now && now.play.index == shown.index) playAudio(example)
            }
        }
    }

    private fun onItemShown(current: Pack) {
        delayed?.cancel()
        player.stop()
        when (val item = playing?.play?.item) {
            is Item.Choice -> playAudio(item.promptAudio)
            is Item.Dictation -> playAudio(item.audio)
            is Item.Scene -> playAudio(item.audio)
            else -> Unit
        }
    }

    private fun keep(now: Playing) {
        val current = pack ?: return
        if (now.practiceOnly) {
            kept = false
            return
        }
        val round = PhoneRound(
            id = "phone-" + UUID.randomUUID(),
            packId = current.id,
            fromRound = now.play.round.roundId,
            language = current.language,
            kind = now.play.round.kind,
            started = now.started,
            ended = now(),
            results = now.play.results.map(ResultJson::of),
            spoken = now.play.spoken.map { SpokenJson(it.word, it.tries) },
        )
        viewModelScope.launch {
            try {
                kept = withContext(Dispatchers.IO) { results.add(round, now()) }
                refreshResults()
            } catch (e: Exception) {
                problem = R.string.results_problem to (e.message ?: "")
            }
        }
    }

    /** A copy of the results file to share, as a content uri; null when there is nothing yet. */
    fun shareUri(): Uri? {
        val app = getApplication<Application>()
        val source = File(files, "results/results.piyoresults").takeIf { it.isFile } ?: return null
        val dir = File(app.cacheDir, "share").apply { deleteRecursively(); mkdirs() }
        val stamp = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd-HHmm"))
        val copy = File(dir, "piyo-results-$stamp.piyoresults")
        source.copyTo(copy, overwrite = true)
        val count = runCatching { results.load()?.rounds?.size ?: 0 }.getOrDefault(0)
        sharedCount.writeText(count.toString())
        toShare = 0
        return FileProvider.getUriForFile(app, "${app.packageName}.files", copy)
    }

    private suspend fun refreshResults() {
        val current = pack
        val (ids, total) = withContext(Dispatchers.IO) {
            val kept = runCatching { results.load() }.getOrNull()
            val rounds = kept?.rounds ?: emptyList()
            rounds.filter { it.packId == current?.id }.map { it.fromRound }.toSet() to rounds.size
        }
        played = ids
        keptRounds = total
        val shared = runCatching { sharedCount.readText().trim().toInt() }.getOrDefault(0)
        toShare = (total - shared).coerceAtLeast(0)
    }

    private fun deviceId(): String {
        val file = File(files, "device_id")
        file.takeIf { it.isFile }?.readText()?.trim()?.takeIf { it.isNotEmpty() }?.let { return it }
        return UUID.randomUUID().toString().also { file.writeText(it) }
    }

    override fun onCleared() {
        player.stop()
        sounds.release()
    }

    companion object {
        const val CHEER_MS = 550L
        private val STAMP = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss")
        fun now(): String = LocalDateTime.now().format(STAMP)
    }
}
