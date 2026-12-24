package dev.surasura.piyo

import android.app.Application
import android.net.Uri
import android.os.SystemClock
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.core.content.FileProvider
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import dev.surasura.piyo.audio.Effect
import dev.surasura.piyo.audio.Player
import dev.surasura.piyo.audio.Sounds
import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.pack.PackProblem
import dev.surasura.piyo.pack.PackStore
import dev.surasura.piyo.pack.DayWords
import dev.surasura.piyo.play.AttemptResult
import dev.surasura.piyo.play.Badge
import dev.surasura.piyo.play.Badges
import dev.surasura.piyo.play.Bonus
import dev.surasura.piyo.play.BonusPlay
import dev.surasura.piyo.play.Carry
import dev.surasura.piyo.play.Cheer
import dev.surasura.piyo.play.Cheers
import dev.surasura.piyo.play.DayPath
import dev.surasura.piyo.play.Offer
import dev.surasura.piyo.play.RoundPlay
import dev.surasura.piyo.play.Sky
import dev.surasura.piyo.play.Star
import dev.surasura.piyo.play.Stone
import dev.surasura.piyo.play.Verdicts
import dev.surasura.piyo.record.Back
import dev.surasura.piyo.record.Extra
import dev.surasura.piyo.record.ExtraStore
import dev.surasura.piyo.record.Halfway
import dev.surasura.piyo.record.HalfwayStore
import dev.surasura.piyo.record.Keep
import dev.surasura.piyo.record.Light
import dev.surasura.piyo.record.PhoneRound
import dev.surasura.piyo.record.ResultsStore
import dev.surasura.piyo.sync.DayCheck
import dev.surasura.piyo.sync.DayRow
import dev.surasura.piyo.sync.Days
import dev.surasura.piyo.sync.DaysAnswer
import dev.surasura.piyo.sync.LinkInfo
import dev.surasura.piyo.sync.LocalDay
import dev.surasura.piyo.sync.Live
import dev.surasura.piyo.sync.LiveTurn
import dev.surasura.piyo.sync.LiveVoices
import dev.surasura.piyo.sync.LinkStore
import dev.surasura.piyo.sync.SeenLink
import dev.surasura.piyo.sync.Linked
import dev.surasura.piyo.sync.Prepare
import dev.surasura.piyo.sync.SyncClient
import dev.surasura.piyo.sync.SyncProblem
import dev.surasura.piyo.sync.Unsent
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import dev.surasura.piyo.audio.Awake
import dev.surasura.piyo.audio.BluetoothWatch
import dev.surasura.piyo.audio.NoiseHum
import dev.surasura.piyo.audio.Voice
import dev.surasura.piyo.record.AiNoteJson
import dev.surasura.piyo.record.ChatLineJson
import dev.surasura.piyo.tutor.ChatSession
import dev.surasura.piyo.tutor.TutorProblem
import dev.surasura.piyo.tutor.Ask
import dev.surasura.piyo.tutor.Helpers
import dev.surasura.piyo.tutor.KeyVault
import dev.surasura.piyo.tutor.Prompts
import dev.surasura.piyo.tutor.problemFor
import dev.surasura.piyo.ui.Help
import dev.surasura.piyo.ui.Place
import dev.surasura.piyo.ui.TodayState
import dev.surasura.piyo.tutor.KeystoreVault
import dev.surasura.piyo.tutor.Tutor
import dev.surasura.piyo.tutor.TutorClient
import dev.surasura.piyo.pack.ankiDay
import dev.surasura.piyo.pack.HomeDay
import dev.surasura.piyo.sync.PackSync
import dev.surasura.piyo.sync.JobDay
import dev.surasura.piyo.sync.JobView
import dev.surasura.piyo.sync.Preview
import dev.surasura.piyo.tutor.HintGuard
import dev.surasura.piyo.tutor.PcAnswer
import dev.surasura.piyo.tutor.Route
import dev.surasura.piyo.tutor.Way
import dev.surasura.piyo.tutor.TutorModel
import dev.surasura.piyo.tutor.TutorSettings
import dev.surasura.piyo.tutor.Usage
import dev.surasura.piyo.tutor.cleanKey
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
    private val awake = Awake(NoiseHum(), SystemClock::elapsedRealtime)
    private val bluetooth = BluetoothWatch(app) { awake.bluetooth = it }
    val player = Player {
        stayAwake()                                            // a round's first line can come before the watch below
        awake.leftMs()
    }
    private val sounds = Sounds(app, File(files, "sound_off")) { player.speaking }

    /** Where the learner is in the app, outside a round. */
    var place by mutableStateOf<Place>(Place.Today)
        private set
    /** The app is on the screen: only then is the PC asked how its work goes. */
    private var visible by mutableStateOf(false)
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
    private val seenLink = SeenLink(File(files, "seen_link"))
    /** The PC this phone is linked to, if any (docs/sync.md). */
    var linked by mutableStateOf<Linked?>(null)
        private set
    /** The packs on the phone have been looked at: until then "no pack" would be a guess. */
    var loaded by mutableStateOf(false)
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

    /** [newPack]: the one that came; [packs]: how many did. */
    data class Synced(val sent: Int, val newPack: String?, val packs: Int = 0)

    private val tutorSettings = TutorSettings(File(files, "tutor/settings.json"))
    private val vault: KeyVault = KeystoreVault(File(files, "tutor/key"))
    private val usage = Usage(File(files, "tutor/usage.json"))
    /** The online tutor's settings (off by default) and whether a key is kept. */
    var tutor by mutableStateOf(Tutor(viaPc = true, withKey = false, TutorModel.DEFAULT))
        private set
    var hasKey by mutableStateOf(false)
        private set
    var tutorOpen by mutableStateOf(false)
    /** The last thing the tutor's settings said (key saved, key works, a problem). */
    var tutorStatus by mutableStateOf<Int?>(null)
        private set
    var testingKey by mutableStateOf(false)
        private set
    var monthDollars by mutableDoubleStateOf(0.0)
        private set
    /** Whether the tutor's helpers show: it is on, with a key kept or the PC chosen and linked. */
    val tutorReady: Boolean get() = Helpers.ready(tutor.viaPc, linked != null, tutor.withKey, hasKey)
    /** Where the tutor's next question goes first. */
    private fun ways(): List<Way> = Route.ways(tutor.viaPc, linked != null, tutor.withKey, hasKey)
    val tutorPcFirst: Boolean get() = ways().firstOrNull() == Way.PC

    /** Add days: what its screen asks for, the PC's preview of it, and the job's days. */
    var prepareDays by mutableIntStateOf(3)
        private set
    var prepareToday by mutableStateOf(false)
        private set
    var preview by mutableStateOf<Preview?>(null)
        private set
    var jobView by mutableStateOf<JobView?>(null)
        private set
    var prepareProblem by mutableStateOf<String?>(null)
        private set
    private var jobId: String? = null
    private var previewing: Job? = null
    private var polling: Job? = null
    private val jobFile = File(files, "prepare_job")
    /** The job's days that already had a pack: it stays until the new one is ready. */
    var again by mutableStateOf<Set<String>>(emptySet())
        private set
    private val againFile = File(files, "prepare_again")
    /** The PC is being asked to start a job. */
    var ordering by mutableStateOf(false)
        private set
    /** The days the learner is being asked about before they are made again. */
    var redoAsked by mutableStateOf<List<String>?>(null)
        private set
    private var fetchingReady: Job? = null
    private var fetchAgain = false

    var pack by mutableStateOf<Pack?>(null)
        private set
    /** Pack rounds already finished here (their first play counted). */
    var played by mutableStateOf<Set<String>>(emptySet())
        private set
    /** Rounds left before their end; each goes on where it was. */
    var halfway by mutableStateOf<List<Halfway>>(emptyList())
        private set
    private val halfwayStore = HalfwayStore(File(files, "halfway.json"))
    private val inTurn = Dispatchers.IO.limitedParallelism(1)
    private var keptHere by mutableStateOf<List<PhoneRound>>(emptyList())
    /** The open pack as a path, and its new words as a sky. */
    val stones: List<Stone> by derivedStateOf { pack?.let { DayPath.of(it, keptHere, halfway) } ?: emptyList() }
    val stars: List<Star> by derivedStateOf { pack?.let { Sky.of(it, keptHere, halfway, extra) } ?: emptyList() }
    /** What the rounds beside the day's own gave: more light in the sky, and the words asked again after a night. */
    private var extra by mutableStateOf(Extra())
    private val extraStore = ExtraStore(File(files, "extra.json"))
    /** The bonus round that waits under the sky, once the day's own rounds are done and until every star is full. */
    val offer: Offer? by derivedStateOf { pack?.takeIf { stones.none { s -> s.state != Stone.State.DONE } }?.let { Bonus.offer(it, stars) } }
    /** How many of today's words come back tomorrow, said once the day is done; those lit in a bonus round do too. */
    val comingBack: Int by derivedStateOf {
        pack?.takeIf { it.date == pickedFor?.toString() && stones.none { s -> s.state != Stone.State.DONE } }?.let { Carry.missed(it, keptHere).size } ?: 0
    }
    private var allPacks by mutableStateOf<List<Pack>>(emptyList())
    /** Words of the last days to ask again, beside today's own pack only. */
    val carry: Carry? by derivedStateOf {
        val day = pickedFor
        if (day == null || pack == null || pack?.date != day.toString()) null else Carry.of(allPacks, keptHere, extra, pack, day)
    }
    /** The round just finished, until Today has shown it: Piyo goes on from its stone. */
    var landed by mutableStateOf<String?>(null)
        private set
    /** Rounds done and in all in the pack for Anki's day now. */
    var todayDone by mutableStateOf<Pair<Int, Int>?>(null)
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

    class Playing(val play: RoundPlay, val started: String, val practiceOnly: Boolean, /** Beside the day's own rounds: nothing of it is a result. */ val bonus: BonusPlay? = null) {
        /** What the tutor said in this round, kept with its results. */
        val ai = mutableListOf<AiNoteJson>()
        /** The typed chat after a scene's last line, kept with its results. */
        var chat: List<ChatLineJson> = emptyList()
    }

    /** Keep talking: the chat with the scene's character, while it is open. */
    var chat by mutableStateOf<ChatSession?>(null)
        private set
    /** The character's reply while it comes in, and what stopped the last one. */
    var chatComing by mutableStateOf<String?>(null)
        private set
    var chatProblem by mutableStateOf<TutorProblem?>(null)
        private set
    /** The PC is writing the character's reply. */
    var chatOnPc by mutableStateOf(false)
        private set
    /** The PC was asked for the last reply and couldn't answer. */
    var chatPcFailed by mutableStateOf(false)
        private set
    /** Why the PC couldn't, in its own words. */
    var chatPcWhy by mutableStateOf<String?>(null)
        private set
    /** Bumps on every chat change, so the screen redraws. */
    var chatLines by mutableStateOf<List<ChatLineJson>>(emptyList())
        private set
    var voice: Voice? = null
        private set
    var voiceReady by mutableStateOf<Boolean?>(null)
        private set
    private var chatting: Job? = null

    /** What a helper is saying on the current item, and the call behind it. */
    var help by mutableStateOf<Help?>(null)
        private set
    private var helping: Job? = null

    /** The round's state as the screen shows it, and whether its results were kept (null until known). */
    var view by mutableStateOf<RoundPlay.View?>(null)
        private set
    var kept by mutableStateOf<Boolean?>(null)
        private set

    init {
        viewModelScope.launch {
            halfway = withContext(inTurn) { halfwayStore.load() }
            extra = withContext(inTurn) { extraStore.load() }
            choosePack()
            refreshResults()                                    // before a round can be opened: a finished one is practice
            loaded = true
            linked = withContext(Dispatchers.IO) { links.load() }
            tutor = withContext(Dispatchers.IO) { tutorSettings.load() }
            hasKey = withContext(Dispatchers.IO) { vault.get() != null }
            jobId = withContext(Dispatchers.IO) { runCatching { jobFile.readText().trim() }.getOrNull()?.takeIf { it.isNotEmpty() } }
            again = withContext(Dispatchers.IO) { runCatching { againFile.readLines().filter { it.isNotBlank() }.toSet() }.getOrDefault(emptySet()) }
            refreshDays()
            poll()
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
                place = Place.Today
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

    private var starting: Job? = null

    /** Opens a round of the pack; while a Sync goes on, as soon as it is done (it may replace the pack). */
    fun start(roundId: String) {
        if (playing != null || starting?.isActive == true) return
        if (HomeDay.mayStart(syncing, busy)) return begin(roundId)
        starting = viewModelScope.launch {
            while (!HomeDay.mayStart(syncing, busy)) delay(100)
            if (playing == null && (place == Place.Today || place == Place.Sky)) begin(roundId)
        }
    }

    private fun begin(roundId: String) {
        val current = pack ?: return
        val round = current.rounds.firstOrNull { it.roundId == roundId } ?: return
        place = Place.Today
        landed = null
        stopHelp()
        val left = halfway.firstOrNull { it.isOf(current.id, roundId) && (it.practice || roundId !in played) }
        val on = left?.let { RoundPlay.from(round, it.play, ::now) }
        playing = if (left != null && on != null) Playing(on, left.started, left.practice).apply { ai += left.ai; chat = left.chat }
            else Playing(RoundPlay(round, ::now), now(), roundId in played)
        kept = null
        cheer = null
        badges = emptyList()
        view = playing?.play?.view()
        if (playing?.play?.step == RoundPlay.Step.SHOWN) player.stop() else onItemShown(current)
    }

    /** The bonus round under the sky; it leads back there. */
    fun startBonus() = startBonus(null, emptyList())

    /** Mixed anew each time it starts. */
    private fun startBonus(only: Set<String>?, before: List<String>) {
        if (offer == null) return
        val tasks = pack?.let { Bonus.offer(it, stars, only = only, before = before) }?.tasks ?: return
        beginExtra(BonusPlay(getApplication<Application>().getString(R.string.bonus_title), tasks, carry = false, now = ::now))
    }

    /** Once more with the words still missed: straight from the end of a bonus round into the next. */
    fun bonusAgain() {
        val last = playing?.bonus ?: return
        leaveRound()
        startBonus(last.missedWords, last.asked)
    }

    /** The words of the last days. */
    fun startCarry() {
        val words = carry?.takeIf { it.left.isNotEmpty() } ?: return
        beginExtra(BonusPlay(getApplication<Application>().getString(if (words.yesterday) R.string.carry_yesterday else R.string.carry_earlier),
            words.tasks, carry = true, day = pickedFor, now = ::now))
    }

    private fun beginExtra(bonus: BonusPlay) {
        val current = pack ?: return
        if (playing != null || starting?.isActive == true || !HomeDay.mayStart(syncing, busy)) return
        landed = null
        stopHelp()
        playing = Playing(bonus.play, now(), practiceOnly = true, bonus = bonus)
        kept = null
        cheer = null
        badges = emptyList()
        view = bonus.play.view()
        onItemShown(current)
    }

    /** Keeps what the item just answered gave, at once: a round left before its end loses nothing. */
    private fun settle(bonus: BonusPlay): Boolean {
        val (task, right) = bonus.settle() ?: return false
        val of = task.pack.id
        val next = if (bonus.carry) extra.copy(back = extra.back + Back(of, task.word, pickedFor.toString(), right))
            else if (right) extra.copy(lights = extra.lights + Light(of, task.word, task.kind ?: return false, now()))
            else return false
        extra = next
        viewModelScope.launch(inTurn) { runCatching { extraStore.save(next) } }
        return right
    }

    /** A scene said out loud: no cheer (nothing is graded); its first example reply plays. */
    fun said() {
        val now = playing ?: return
        now.play.said()
        view = now.play.view()
        holdOn(now)
        val scene = now.play.item as? Item.Scene ?: return
        playAudio(scene.replies.first().audio)
    }

    /** The scene once more: its line plays again. */
    fun tryAgain() {
        val now = playing ?: return
        now.play.tryAgain()
        view = now.play.view()
        holdOn(now)
        (now.play.item as? Item.Scene)?.let { playAudio(it.audio) }
    }

    fun choose(index: Int) = act { it.choose(index) }
    fun type(text: String) = act { it.type(text) }

    /** A free answer: the tutor judges it along [Route]; when none answers, the learner marks it ([markFree]). */
    fun typeFree(text: String) {
        val now = playing ?: return
        now.play.typeFree(text)
        view = now.play.view()
        holdOn(now)
        stopHelp()
        ask(
            Helpers.JUDGE,
            { current, playing, item -> (item as? Item.Free)?.let { Prompts.judgeFree(current, playing.play.round, it, text) } },
            { playing, item, asked, answer ->
                (answer as? PcAnswer.Judged)?.verdict?.let {
                    help = help?.copy(text = it.line, verdict = it.verdict)
                    note(playing, item, Helpers.JUDGE, asked, it.line, it.verdict, PC)
                    judged(playing, it.verdict)
                } != null
            },
        ) { client, playing, item, asked ->
            val verdict = client.judge(asked)
            help = help?.copy(text = verdict.line, verdict = verdict.verdict)
            note(playing, item, Helpers.JUDGE, asked, verdict.line, verdict.verdict)
            judged(playing, verdict.verdict)
        }
    }

    /** The learner's own mark on a free answer no tutor judged. */
    fun markFree(ok: Boolean) {
        if (playing?.play?.awaitingMark != true) return
        act { it.markFree(ok, AttemptResult.SELF) }
    }

    private fun judged(now: Playing, verdict: String) {
        if (playing !== now || !now.play.awaitingMark) return
        act { it.markFree(Verdicts.right(verdict), AttemptResult.TUTOR) }
    }

    fun next() {
        val now = playing ?: return
        stopHelp()
        now.play.next()
        view = now.play.view()
        cheer = null
        if (now.play.finished) {
            player.stop()
            sounds.roundEnd()
            now.bonus?.let {
                if (it.carry) landed = TodayState.CARRY
                return
            }
            badges = Badges.of(now.play)
            if (!now.practiceOnly) landed = now.play.round.roundId
            keep(now)
        } else {
            holdOn(now)
            pack?.let { onItemShown(it) }
        }
    }

    /** A link string, scanned (the camera opens piyo-link:) or typed: asks before linking. [starting]: the
     *  app was started with it, which Android does again with an old one: a spent link is then left alone. */
    fun offerLink(text: String, starting: Boolean = false) {
        val info = LinkInfo.parse(text)
        if (info == null) {
            problem = R.string.link_problem to getApplication<Application>().getString(R.string.link_bad)
            return
        }
        if (seenLink.spent(info, System.currentTimeMillis()) && starting) return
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
                    Linked(info.host, info.port, info.pin, paired.token, paired.pc).also(links::save).also { seenLink.used(info) }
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
        polling?.cancel()
        forgetJob()
        redoAsked = null
        daysAnswer = null
        daysWhy = null
        daysAsked = false
    }

    /**
     * Results to the PC, then the PC's newest pack when it differs from the one here (docs/sync.md). Never during a
     * round. A pack that doesn't read leaves the current one in place.
     */
    fun sync() = sync(open = null)

    /** Sync, then opens the pack [open] when this Sync leaves it here. */
    private fun sync(open: String?) {
        val link = linked ?: return
        if (playing != null || busy || syncing) return
        syncing = true
        viewModelScope.launch {
            try {
                val client = SyncClient(link.host, link.port, link.pin)
                val (sent, left) = withContext(Dispatchers.IO) { sendResults(client, link) }
                val fetched = withContext(Dispatchers.IO) { fetchPacks(client, link) }
                if (fetched.got.isNotEmpty()) {
                    playing = null
                    choosePack()
                }
                refreshResults()
                left?.let { problem = R.string.sync_problem to it }
                val lost = fetched.problem
                if (lost != null && lost !is PackProblem) throw lost        // what came before it is already on Home
                synced = Synced(sent, fetched.got.singleOrNull()?.let { it.title ?: it.id }, fetched.got.size)
                viewModelScope.launch {
                    val shown = synced
                    delay(NOTE_MS)
                    if (synced === shown) synced = null
                }
                refreshDays()
                open?.let(::openComing)
                lost?.let { throw it }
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

    /** Every round kept here to the PC. -> how many were new to it, and in words what it didn't take. */
    private fun sendResults(client: SyncClient, link: Linked): Pair<Int, String?> {
        val kept = runCatching { results.load() }.getOrNull()
        val file = File(files, "results/results.piyoresults")
        if (kept == null || kept.rounds.isEmpty() || !file.isFile) return 0 to null
        val received = client.sendResults(link.token, file.readBytes())
        val mine = kept.rounds.map { it.id }
        received.missing(mine)?.let { return 0 to it }
        val before = runCatching { sharedCount.readText().trim().toInt() }.getOrDefault(0)
        sharedCount.writeText(mine.size.toString())
        return (mine.size - before).coerceAtLeast(0) to null
    }

    /**
     * Every pack the PC has that isn't here as it is there (docs/sync.md, /v0/packs); from an older PC its newest pack
     * only.
     */
    private fun fetchPacks(client: SyncClient, link: Linked): PackSync.Fetched<Pack> {
        val incoming = File(getApplication<Application>().cacheDir, "sync.piyo")
        val listed = client.packs(link.token)
        val wanted = if (listed != null) PackSync.toFetch(listed, packs::sha256, playing = null)
            else listOfNotNull(client.latestPack(link.token)?.takeIf { it.id != pack?.id })
        return PackSync.fetchEach(wanted) { info ->
            try {
                client.fetchPack(link.token, info, incoming)
                // a pack built by hand is opened as before; a day's pack waits for its day
                incoming.inputStream().use {
                    if (listed == null) packs.install(it)
                    else packs.install(it, makeCurrent = info.date == null, sha256 = info.sha256)
                }
            } finally {
                incoming.delete()
            }
        }
    }

    /**
     * Brings the packs that are ready while others are still being made, quietly: a problem waits for the next Sync.
     * It waits out a Sync already going, and a round being played keeps its pack until it is closed.
     */
    private fun fetchReady() {
        val link = linked ?: return
        fetchAgain = true
        if (fetchingReady?.isActive == true) return
        fetchingReady = viewModelScope.launch {
            while (fetchAgain) {
                while (syncing || busy || playing != null) delay(200)
                fetchAgain = false
                syncing = true
                try {
                    val fetched = withContext(Dispatchers.IO) { fetchPacks(SyncClient(link.host, link.port, link.pin), link) }
                    if (fetched.got.isNotEmpty()) {
                        val open = pack?.id.takeIf { awayFromToday }
                        choosePack()
                        if (open != null) withContext(Dispatchers.IO) { packs.open(open) }?.let { pack = it }
                        refreshResults()
                    }
                    // all here: nothing is left to say, unless the learner is looking at it
                    if (fetched.problem == null && place != Place.Making) forgetIfDone()
                } catch (_: SyncProblem) {
                } catch (_: java.io.IOException) {
                } finally {
                    syncing = false
                }
                refreshDays()
            }
        }
    }

    fun openTutor() {
        tutorStatus = null
        tutorOpen = true
        viewModelScope.launch { monthDollars = withContext(Dispatchers.IO) { usage.thisMonthDollars() } }
    }

    fun setWithKey(on: Boolean) = saveTutor(tutor.copy(withKey = on))

    fun pickModel(model: TutorModel) = saveTutor(tutor.copy(model = model))

    fun setViaPc(on: Boolean) = saveTutor(tutor.copy(viaPc = on))

    private fun saveTutor(next: Tutor) {
        tutor = next
        viewModelScope.launch(Dispatchers.IO) { runCatching { tutorSettings.save(next) } }
    }

    fun saveKey(pasted: String) {
        val key = cleanKey(pasted)
        if (key == null) {
            tutorStatus = R.string.tutor_key_paste_whole
            return
        }
        viewModelScope.launch {
            val saved = withContext(Dispatchers.IO) { runCatching { vault.put(key) }.isSuccess }
            hasKey = saved
            tutorStatus = if (saved) R.string.tutor_key_saved else R.string.tutor_key_not_saved
            if (saved) testKey()
        }
    }

    fun testKey() {
        val client = tutorClient() ?: return
        testingKey = true
        viewModelScope.launch {
            val problem = client.test()
            testingKey = false
            tutorStatus = problem?.text ?: R.string.tutor_key_works
        }
    }

    fun removeKey() {
        viewModelScope.launch {
            withContext(Dispatchers.IO) { vault.remove() }
            hasKey = false
            tutorStatus = R.string.tutor_key_removed
        }
    }

    /** A client on the kept key and the chosen model; null when no key is kept. */
    private fun tutorClient(): TutorClient? = vault.get()?.let { TutorClient(it, tutor.model, usage) }

    fun toggleSound() {
        sounds.enabled = !sounds.enabled
        soundOn = sounds.enabled
    }

    fun leaveRound() {
        delayed?.cancel()
        player.stop()
        stopHelp()
        playing = null                                         // (left before its end it waits as it is: [holdOn])
    }

    /** The round as it now stands is kept, so it can be left at any time and go on from there. */
    private fun holdOn(now: Playing) {
        val current = pack ?: return
        val round = now.play.round
        if (now.play.finished || !now.play.begun && now.ai.isEmpty() || current.rounds.none { it.roundId == round.roundId }) return
        val half = Halfway(current.id, round.roundId, current.language, round.kind, now.started, now.practiceOnly, now.play.state(),
            now.ai.toList(), now.chat)
        saveHalfway(halfway.filterNot { it.isOf(half.packId, half.roundId) } + half)
    }

    private fun saveHalfway(all: List<Halfway>) {
        if (all == halfway) return
        halfway = all
        viewModelScope.launch(inTurn) { runCatching { halfwayStore.save(all) } }
    }

    /** A round whose pack is gone, made again or of a day gone by can't go on: what the tutor and the learner wrote in it is kept. */
    private suspend fun sortHalfway(day: java.time.LocalDate) {
        val (stay, gone) = withContext(Dispatchers.IO) { runCatching { Halfway.sort(halfway, packs.all(), day.toString(), todayId) }.getOrNull() } ?: return
        if (gone.isEmpty()) return
        val kept = withContext(Dispatchers.IO) {
            runCatching { gone.forEach { h -> Keep.left(h, now(), "phone-" + UUID.randomUUID())?.let { results.add(it, now()) } } }.isSuccess
        }
        if (kept) saveHalfway(halfway.filter { it in stay })
    }

    /** Why the answer was wrong: streamed on the key, whole from the PC. */
    fun askWhy() = ask(
        Helpers.WHY,
        { current, now, item ->
            Prompts.why(current, now.play.round, item, Helpers.learnerAnswer(item, now.play.lastTyped, now.play.chosen))
        },
        { now, item, asked, answer ->
            (answer as? PcAnswer.Text)?.let {
                help = help?.copy(text = it.text)
                note(now, item, Helpers.WHY, asked, it.text, null, PC)
            } != null
        },
    ) { client, now, item, asked ->
        var text = ""
        try {
            client.stream(asked, 600).collect {
                text = it
                help = help?.copy(text = it)
            }
        } finally {
            if (text.isNotEmpty()) note(now, item, Helpers.WHY, asked, text, null)
        }
    }

    /** Whether the typed answer the grader refused is right too. */
    fun askJudge() = ask(
        Helpers.JUDGE,
        { current, now, item -> now.play.lastTyped?.let { Prompts.judge(current, now.play.round, item, it) } },
        { now, item, asked, answer ->
            (answer as? PcAnswer.Judged)?.verdict?.let {
                help = help?.copy(text = it.line, verdict = it.verdict)
                note(now, item, Helpers.JUDGE, asked, it.line, it.verdict, PC)
                alsoRight(now, it.verdict)
            } != null
        },
    ) { client, now, item, asked ->
        val verdict = client.judge(asked)
        help = help?.copy(text = verdict.line, verdict = verdict.verdict)
        note(now, item, Helpers.JUDGE, asked, verdict.line, verdict.verdict)
        alsoRight(now, verdict.verdict)
    }

    /** The tutor found a refused typed answer right after all: it counts as right. */
    private fun alsoRight(now: Playing, verdict: String) {
        if (playing !== now || !Verdicts.right(verdict)) return
        now.play.judgedRight()
        view = now.play.view()
        holdOn(now)
    }

    /** Another hint, never the answer. A PC hint that gives the answer away counts as no answer. */
    fun askHint() = ask(
        Helpers.HINT,
        { current, now, item -> Prompts.hint(current, now.play.round, item) },
        { now, item, asked, answer ->
            (answer as? PcAnswer.Hint)?.hint?.takeIf { HintGuard.allowed(it, item) }?.let {
                help = help?.copy(text = it)
                note(now, item, Helpers.HINT, asked, it, null, PC)
            } != null
        },
    ) { client, now, item, asked ->
        val hint = Helpers.newHint(item) { client.hint(asked) }
        if (hint != null) {
            help = help?.copy(text = hint)
            note(now, item, Helpers.HINT, asked, hint, null)
        }
    }

    /** Opens Keep talking after the scene's last line. */
    fun startChat() {
        val current = pack ?: return
        if (playing == null || !tutorReady) return
        stopHelp()
        player.stop()
        chat = ChatSession()
        chatLines = emptyList()
        chatComing = null
        chatProblem = null
        val spoken = Voice(getApplication(), current.language)
        voice = spoken
        voiceReady = null
        viewModelScope.launch { spoken.ready.collect { voiceReady = it } }
    }

    fun sendChat(text: String) {
        val session = chat ?: return
        val now = playing ?: return
        val current = pack ?: return
        val ways = ways()
        if (ways.isEmpty()) return
        if (chatComing != null || !session.learner(text)) return
        chatLines = session.lines
        chatProblem = null
        chatPcFailed = false
        chatPcWhy = null
        chatComing = ""
        val asked = Prompts.chat(current, now.play.round, session.lines, session.last)
        chatting = viewModelScope.launch {
            var reply = ""
            var via: String? = null
            try {
                for ((i, way) in ways.withIndex()) {
                    if (way == Way.PC) {
                        chatOnPc = true
                        val answer = try { fromPc(CHAT, asked) } finally { chatOnPc = false }
                        if (answer is PcAnswer.Text) {
                            reply = answer.text
                            via = PC
                            break
                        }
                        if (answer != PcAnswer.Unreachable || i == ways.lastIndex) chatPcFailed = true
                        chatPcWhy = (answer as? PcAnswer.Failed)?.why
                    } else {
                        val client = tutorClient() ?: break
                        client.stream(asked, 400).collect {
                            reply = it
                            chatComing = it
                        }
                        break
                    }
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                chatProblem = problemFor(e)
            } finally {
                if (reply.isNotBlank()) {
                    val (line, correction) = ChatSession.split(reply, Prompts.correctionMark(current))
                    session.character(line, correction, via)
                    chatLines = session.lines
                    voice?.say(line)
                }
                chatComing = null
            }
        }
    }

    fun sayChat(text: String) {
        voice?.say(text)
    }

    /** Leaves the chat: the scene round ends and is kept with the chat. */
    fun leaveChat() {
        val session = chat ?: return
        chatting?.cancel()
        voice?.close()
        voice = null
        chat = null
        chatComing = null
        val now = playing ?: return
        now.chat = session.lines
        holdOn(now)
        if (now.play.step == RoundPlay.Step.SHOWN && now.play.isLast) next()
    }

    /**
     * Asks [helper] the way [Route] says: the learner's PC first when chosen and linked ([pc] takes its answer, false
     * when it isn't one), then the key ([key]). A PC that doesn't take the connection is passed over without a word;
     * one that answers badly is mentioned ("Your PC couldn't answer.") before the key answers.
     */
    private fun ask(
        helper: String,
        prompt: (Pack, Playing, Item) -> Ask?,
        pc: (Playing, Item, Ask, PcAnswer) -> Boolean,
        key: suspend (TutorClient, Playing, Item, Ask) -> Unit,
    ) {
        val now = playing ?: return
        val current = pack ?: return
        val ways = ways()
        if (ways.isEmpty()) return
        val item = now.play.item
        val asked = prompt(current, now, item) ?: return
        helping?.cancel()
        val index = now.play.index
        help = Help(index, helper, "", null, busy = true, problem = null, via = if (ways.first() == Way.PC) PC else null)
        helping = viewModelScope.launch {
            try {
                for ((i, way) in ways.withIndex()) {
                    if (way == Way.PC) {
                        val answer = fromPc(helper, asked)
                        if (answer != PcAnswer.Unreachable && pc(now, item, asked, answer)) break
                        val failed = answer != PcAnswer.Unreachable || i == ways.lastIndex
                        help = help?.copy(via = null, pcFailed = failed, pcWhy = (answer as? PcAnswer.Failed)?.why)
                    } else {
                        val client = tutorClient() ?: break
                        key(client, now, item, asked)
                        break
                    }
                }
                help = help?.copy(busy = false)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                help = help?.copy(busy = false, problem = problemFor(e))
            }
        }
    }

    private fun note(now: Playing, item: Item, helper: String, asked: Ask, reply: String, verdict: String?, via: String? = null) {
        now.ai += AiNoteJson(item.word, helper, tutor.model.id, asked.user, reply, verdict, via)
        holdOn(now)
    }

    /** One question for the learner's own PC over the link (docs/sync.md, `/v0/tutor`). */
    private suspend fun fromPc(helper: String, asked: Ask): PcAnswer {
        val link = linked ?: return PcAnswer.Unreachable
        val language = pack?.language ?: "ja"
        return withContext(Dispatchers.IO) {
            runCatching { SyncClient(link.host, link.port, link.pin).tutor(link.token, helper, language, tutor.model.id, asked) }
                .getOrDefault(PcAnswer.Failed())
        }
    }

    private fun stopHelp() {
        helping?.cancel()
        helping = null
        help = null
    }

    fun playAudio(path: String?) {
        val current = playing?.bonus?.task?.pack ?: pack ?: return     // a word that comes back is in its own day's pack
        path?.let { player.play(packs.audioFile(current, it)) }
    }

    private fun act(answer: (RoundPlay) -> Unit) {
        val now = playing ?: return
        answer(now.play)
        val won = now.bonus?.let(::settle) == true
        val shown = now.play.view()
        view = shown
        holdOn(now)
        val cheered = Cheers.after(shown)
        cheer = cheered
        cheers++
        if (won && cheered !is Cheer.Streak) sounds.play(Effect.Bell, minOf(2 * (now.bonus?.won ?: 0), 12)) else sounds.play(cheered, Cheers.note(shown.streak))
        if (now.play.step == RoundPlay.Step.SHOWN) {
            val example = when (val item = now.play.item) {
                is Item.Choice -> item.exampleAudio
                is Item.Cloze -> item.audio
                is Item.Free -> item.audio
                is Item.Dictation, is Item.Scene -> null
            } ?: return
            // The line plays once the cheer has rung out.
            delayed?.cancel()
            delayed = viewModelScope.launch {
                if (cheered is Cheer.Streak) delay(Cheers.wowMs(cheered.count)) else if (sounds.audible) delay(CHEER_MS)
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
        val round = Keep.round(now.play, current, now.started, now(), now.practiceOnly, now.play.finished,
            now.ai.toList(), now.chat, "phone-" + UUID.randomUUID())
        val done = { saveHalfway(halfway.filterNot { it.isOf(current.id, now.play.round.roundId) }) }
        if (round == null || round.practice) {
            kept = false
            if (round == null) return done()
        }
        viewModelScope.launch {
            try {
                val added = withContext(Dispatchers.IO) { results.add(round, now()) }
                if (!round.practice) kept = added
                refreshResults()
                done()                                          // (not kept: it still waits at its last item)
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

    /**
     * Home's pack: the one for Anki's day (packs.today), and packs no longer needed
     * removed first (over a week old and every round played; never a result).
     */
    private suspend fun choosePack() {
        val day = ankiDay(LocalDateTime.now())
        val today = withContext(Dispatchers.IO) {
            runCatching {
                packs.prune(day) { p ->
                    results.playedRounds(p.id).containsAll(p.rounds.map { it.roundId })
                }
            }
            packs.today(day)
        }
        pack = today
        todayId = today?.id
        sortHalfway(day)
        pickedFor = day
    }

    /** Today's pack, as Home picked it; another pack may be open instead ([openComing]). */
    private var todayId by mutableStateOf<String?>(null)

    /** Rounds of today's pack begun and not finished. */
    val halfwayToday: Int get() = halfway.count { !it.practice && it.packId == todayId }

    val awayFromToday: Boolean get() = HomeDay.awayFromToday(pack?.id, todayId)

    /** Back from a coming day to today's pack. */
    fun backToToday() {
        if (busy || playing != null) return
        place = Place.Today
        viewModelScope.launch {
            choosePack()
            refreshResults()
        }
    }

    /** The Anki day Home's pack was picked for; on resume, a later day picks again (unless a round is playing). */
    private var pickedFor by mutableStateOf<java.time.LocalDate?>(null)

    fun resumed() {
        visible = true
        if (pickedFor == null) return                          // just started: the first look goes on in init
        if (jobView?.running != false) poll()
        if (liveJobId != null) pollLive()
        if (playing != null || syncing || busy) return
        val turned = HomeDay.turned(pickedFor, LocalDateTime.now())
        if (turned || place.aboutDays) refreshDays()
        if (!turned) return
        landed = null
        viewModelScope.launch {
            choosePack()
            refreshResults()
        }
    }

    fun hidden() {
        visible = false
    }

    /** Goes to another part of the app; what it shows is asked for on the way. */
    fun go(to: Place) {
        val from = place
        if (from == to) {
            if (to == Place.Days) refreshDays()                     // the lit tab again: ask once more
            return
        }
        place = to
        if (from == Place.Making) forgetIfDone()
        if (from == Place.Live && liveJob?.running == false) {      // it failed and was read: the next time starts at the form
            liveJob = null
            liveJobId = null
        }
        if (to == Place.Live) liveProblem = null
        if (to == Place.AddDays) {
            prepareProblem = null
            loadPreview()
        }
        if (to == Place.Days && !from.aboutDays) refreshDays()
    }

    fun back() {
        place.back?.let(::go)
    }

    fun hasLanded() {
        landed = null
    }

    /** A sound of a moment on the screen. */
    fun play(effect: Effect, note: Int) = sounds.play(effect, note)

    // --- The days that have a pack, and making them (docs/sync.md, /v0/days and /v0/prepare) ---

    private var localDays by mutableStateOf<List<LocalDay>>(emptyList())
    private var daysAnswer by mutableStateOf<DaysAnswer?>(null)
    /** Anki's day now, as the screens about days use it. */
    var dayNow by mutableStateOf(ankiDay(LocalDateTime.now()).toString())
        private set
    val dayRows: List<DayRow> by derivedStateOf { Days.rows(localDays, daysAnswer, dayNow) }
    var daysAsking by mutableStateOf(false)
        private set
    /** Why the days couldn't be compared with Anki. */
    var daysWhy by mutableStateOf<String?>(null)
        private set
    var daysOldPc by mutableStateOf(false)
        private set
    private var readingDays: Job? = null
    /** The PC has said which days it has: only then is it known which day comes next. */
    private var daysAsked = false

    /** The PC's job as the screens show it. */
    val prepareJob: JobView? get() = Prepare.shown(jobView, dayRows.map { it.date }, dayNow, again)

    /** Reads the days here, then asks the PC how they stand against Anki's queue. */
    fun refreshDays() {
        readingDays?.cancel()
        readingDays = viewModelScope.launch {
            dayNow = ankiDay(LocalDateTime.now()).toString()
            localDays = withContext(Dispatchers.IO) {
                runCatching { packs.all().mapNotNull { p -> p.date?.let { LocalDay(it, p.id, DayWords.of(p)) } } }.getOrDefault(emptyList())
            }
            val link = linked
            if (link == null) {
                daysAsking = false
                return@launch
            }
            daysAsking = true
            try {
                val client = SyncClient(link.host, link.port, link.pin)
                val answer = withContext(Dispatchers.IO) { client.days(link.token) }
                daysOldPc = answer == null
                // an older PC only lists its packs: the days are known, not how they stand
                daysAnswer = answer ?: DaysAnswer(false, days = withContext(Dispatchers.IO) { client.packs(link.token) }.orEmpty()
                    .mapNotNull { info -> info.date?.let { DayCheck(it, info.id) } })
                daysWhy = answer?.why
                daysAsked = true
            } catch (e: SyncProblem) {
                daysAnswer = null
                daysAsked = false
                daysWhy = e.message
                if (place == Place.AddDays) prepareProblem = e.message     // no preview comes: say why
                if (e.unlinked) unlinked(e)
            }
            daysAsking = false
            if (place == Place.AddDays) loadPreview()
        }
    }

    /** Asks before days are made again: nothing is without a yes. */
    fun askRedo(dates: List<String>) {
        if (linked == null || dates.isEmpty() || jobView?.running == true) return
        prepareProblem = null
        redoAsked = dates
    }

    fun refuseRedo() {
        if (!ordering) redoAsked = null
    }

    /** Yes: the results go to the PC first, so it still has the packs they were played from; then [dates] are made again. */
    fun redo(dates: List<String>) {
        val link = linked ?: return
        order(dates, dates.toSet()) { client ->
            sendResults(client, link).second?.let {
                throw SyncProblem(getApplication<Application>().getString(R.string.redo_results_first, it))
            }
            client.prepareDates(link.token, dates)
        }
    }

    /** Starts a job for [dates] on the PC with [ask], and shows it. */
    private fun order(dates: List<String>, old: Set<String>, ask: (SyncClient) -> String) {
        val link = linked ?: return
        if (ordering || jobView?.running == true) return
        ordering = true
        prepareProblem = null
        viewModelScope.launch {
            try {
                while (syncing) delay(100)
                val id = withContext(Dispatchers.IO) {
                    ask(SyncClient(link.host, link.port, link.pin)).also {
                        jobFile.writeText(it)
                        againFile.writeText(old.joinToString("\n"))
                    }
                }
                jobId = id
                again = old
                jobView = JobView(dates.map { JobDay(it, "waiting") })
                redoAsked = null
                place = Place.Making
                poll()
            } catch (e: SyncProblem) {
                prepareProblem = e.message
                if (e.unlinked) unlinked(e)
            } catch (e: java.io.IOException) {
                prepareProblem = e.message
            } finally {
                ordering = false
            }
        }
    }

    /** The PC no longer knows this phone: the link goes, and the learner hears it wherever they are. */
    private fun unlinked(e: SyncProblem) {
        unlink()
        problem = R.string.sync_problem to e.message.orEmpty()
    }

    private fun forgetJob() {
        jobView = null
        jobId = null
        again = emptySet()
        jobFile.delete()
        againFile.delete()
    }

    /** A job whose every day was made has nothing more to say. */
    private fun forgetIfDone() {
        if (jobView != null && Prepare.finished(prepareJob)) forgetJob()
    }

    /** The learner leaves the days that failed as they are. */
    fun leaveFailed() {
        if (jobView?.running == true) return
        forgetJob()
        go(Place.Days)
    }

    fun pickDays(n: Int) {
        prepareDays = n.coerceIn(1, 14)
        loadPreview()
    }

    fun pickStart(today: Boolean) {
        prepareToday = today
        loadPreview()
    }

    private fun prepareStart(): String = Prepare.nextStart(dayRows.map { it.date }, ankiDay(LocalDateTime.now()), prepareToday).toString()

    private fun loadPreview() {
        val link = linked ?: return
        previewing?.cancel()
        preview = null
        if (!daysAsked) {                                     // refreshDays comes back here once it has the days
            if (readingDays?.isActive != true) refreshDays()
            return
        }
        val days = prepareDays
        val start = prepareStart()
        previewing = viewModelScope.launch {
            try {
                preview = withContext(Dispatchers.IO) { SyncClient(link.host, link.port, link.pin).preview(link.token, days, start) }
                prepareProblem = null
            } catch (e: SyncProblem) {
                if (e.unlinked) unlink()
                prepareProblem = e.message
            }
        }
    }

    /** Asks the PC to make the days of the preview. */
    fun startPrepare() {
        val link = linked ?: return
        val shown = preview ?: return
        val days = prepareDays
        val start = prepareStart()
        order(shown.days.map { it.date }, emptySet()) { it.prepare(link.token, days, start) }
    }

    fun retryDay(date: String) {
        val link = linked ?: return
        val id = jobId ?: return
        viewModelScope.launch {
            val ok = runCatching {
                withContext(Dispatchers.IO) { SyncClient(link.host, link.port, link.pin).retry(link.token, id, date) }
            }.getOrDefault(false)
            if (ok) {
                prepareProblem = null
                poll()
            } else prepareProblem = "The PC is busy. Try again in a moment."
        }
    }

    private fun poll() {
        val link = linked ?: return
        val id = jobId ?: return
        polling?.cancel()
        polling = viewModelScope.launch {
            Prepare.follow(5_000, open = { visible }, ask = {
                withContext(Dispatchers.IO) { SyncClient(link.host, link.port, link.pin).job(link.token, id) }
            }, onProblem = {
                if (it?.unlinked == true) unlinked(it)
                prepareProblem = it?.message
            }) { view ->
                val before = jobView
                jobView = view
                // seen for the first time (Piyo was closed meanwhile): days may have got ready since
                val first = before == null && view?.days?.any { it.state == "done" } == true
                if (first || Prepare.gotReady(before, view).isNotEmpty()) fetchReady()
                else if (Prepare.justEnded(before, view)) refreshDays()
                if (view == null) {                              // the PC no longer knows it
                    forgetJob()
                    if (place == Place.Making) go(Place.Days)
                    refreshDays()
                }
                view?.running == true
            }
        }
    }

    // --- Practice live through the PC (docs/sync.md, /v0/live and a round made now) ---

    /** A round made now that came while the learner was elsewhere: its pack. */
    var liveReady by mutableStateOf<String?>(null)
        private set
    var liveKind by mutableStateOf("chat")
        private set
    var liveSource by mutableStateOf("known")
        private set
    var liveWords by mutableIntStateOf(5)
        private set
    var liveRole by mutableStateOf("friend")
        private set
    var liveProblem by mutableStateOf<String?>(null)
    /** A round being made now on the PC, as its job's state. */
    var liveJob by mutableStateOf<JobView?>(null)
    /** A talked round is open (the chat screen). */
    var liveTalking by mutableStateOf(false)
    var liveLines by mutableStateOf<List<ChatLineJson>>(emptyList())
    /** The text of the live line being read aloud. */
    var livePlaying by mutableStateOf<String?>(null)
        private set
    /** Waiting for the PC's turn. */
    var liveWaiting by mutableStateOf(false)
    /** The PC has closed and saved the round. */
    var liveEnded by mutableStateOf(false)
    /** Back was pressed in an open round: "Finish this round?". */
    var liveAsking by mutableStateOf(false)
    /** The learner's message the PC didn't answer. */
    var liveUnsent by mutableStateOf<Unsent?>(null)
        private set
    private var liveSession: String? = null
    private var liveVoices = mapOf<String, File>()
    private var liveJobId: String? = null
    private var liveTalk: kotlinx.coroutines.Job? = null
    private var livePolling: kotlinx.coroutines.Job? = null
    private val liveCache = LiveVoices(File(app.cacheDir, "live"))
    /** The open live round's folder of voices; a turn of a round left since belongs to another. */
    private var liveDir: File? = null

    fun pickLiveKind(kind: String) {
        if (kind in Live.KINDS) liveKind = kind
    }

    fun pickLiveSource(source: String) {
        if (source in Live.SOURCES) liveSource = source
    }

    fun pickLiveWords(n: Int) {
        liveWords = n.coerceIn(1, 20)
    }

    fun pickLiveRole(role: String) {
        if (role in Live.ROLES) liveRole = role
    }

    /** Starts the chosen round: made now as a pack, or talked turn by turn. */
    fun startLive() {
        val link = linked ?: return
        if (liveWaiting || liveJob?.running == true) return
        val kind = Live.sent(liveKind)
        val source = liveSource
        val words = liveWords
        liveProblem = null
        if (Live.wayOf(liveKind) == Live.Way.NOW) {
            viewModelScope.launch {
                try {
                    liveJobId = withContext(Dispatchers.IO) {
                        SyncClient(link.host, link.port, link.pin).prepareNow(link.token, kind, source, words)
                    }
                    pollLive()
                } catch (e: SyncProblem) {
                    if (e.unlinked) unlink()
                    liveProblem = e.message
                }
            }
            return
        }
        val role = if (Live.hasRole(liveKind)) liveRole else null
        val model = tutor.model.id
        player.stop()
        liveTalking = true
        liveSession = null
        liveLines = emptyList()
        liveVoices = emptyMap()
        liveUnsent = null
        liveEnded = false
        liveDir = liveCache.open()
        liveTalk = viewModelScope.launch { liveTurn { it.liveStart(link.token, kind, source, words, role, model) } }
    }

    /** What the learner typed in the live round. */
    fun sayLive(text: String) {
        val link = linked ?: return
        val session = liveSession ?: return
        val line = text.trim()
        if (liveWaiting || liveEnded || line.isEmpty()) return
        val message = Unsent.of(line, liveUnsent) { UUID.randomUUID().toString() }
        if (message != liveUnsent) liveLines = liveLines + ChatLineJson(ChatSession.LEARNER, line)
        liveUnsent = null
        liveTalk = viewModelScope.launch { liveTurn(message) { it.liveSay(link.token, session, line, message.id) } }
    }

    fun hasLiveVoice(text: String): Boolean = text in liveVoices

    fun playLive(text: String) {
        liveVoices[text]?.let { playVoices(listOf(text to it)) }
    }

    private fun playVoices(voices: List<Pair<String, File>>) {
        player.playAll(voices.map { it.second }) { file -> livePlaying = voices.firstOrNull { it.second == file }?.first }
    }

    /** Back in the live round: asks first while the PC still has it open. */
    fun backFromLive() {
        if (liveSession != null && !liveEnded) liveAsking = true else leaveLive(end = false)
    }

    /** Finish: the PC saves the round. */
    fun finishLive() = leaveLive(end = true)

    private fun leaveLive(end: Boolean) {
        val link = linked
        val session = liveSession
        liveTalk?.cancel()
        player.stop()
        liveAsking = false
        liveTalking = false
        liveWaiting = false
        liveSession = null
        liveLines = emptyList()
        liveVoices = emptyMap()
        liveUnsent = null
        liveProblem = null
        val ended = liveEnded
        liveEnded = false
        val voices = liveDir
        liveDir = null
        viewModelScope.launch(Dispatchers.IO) {
            if (end && !ended && session != null && link != null) {
                runCatching { SyncClient(link.host, link.port, link.pin).liveEnd(link.token, session) }
            }
            voices?.let(liveCache::close)
        }
    }

    /** One turn with the PC: its lines are shown, their voices fetched and played in order. */
    private suspend fun liveTurn(said: Unsent? = null, call: (SyncClient) -> LiveTurn) {
        val link = linked ?: return
        val dir = liveDir ?: return
        liveWaiting = true
        liveProblem = null
        try {
            val (turn, voices) = withContext(Dispatchers.IO) {
                val client = SyncClient(link.host, link.port, link.pin)
                val turn = call(client)
                turn to turn.messages.mapNotNull { m ->
                    val name = m.audio ?: return@mapNotNull null
                    runCatching { File(dir, "$name.mp3").also { client.liveAudio(link.token, name, it) } }.getOrNull()?.let { m.text to it }
                }
            }
            if (turn.session.isNotEmpty()) liveSession = turn.session
            liveVoices = liveVoices + voices
            liveLines = liveLines + turn.messages.map { ChatLineJson(ChatSession.CHARACTER, it.text, via = PC) }
            if (voices.isNotEmpty()) playVoices(voices)
            if (turn.ended) liveEnded = true
        } catch (e: SyncProblem) {
            if (liveDir !== dir) return                     // the round was left: its problem is nobody's now
            if (e.unlinked) unlink()
            if (liveSession == null) {                      // it never began: back to the form, which says why
                leaveLive(end = false)
                if (e.unlinked) problem = R.string.sync_problem to e.message.orEmpty()
            } else {
                liveUnsent = said
            }
            liveProblem = e.message
        } finally {
            if (liveDir === dir) liveWaiting = false         // not when a new round has begun since
        }
    }

    /** Follows a round made now; once it is done, Sync brings it and it opens. */
    private fun pollLive() {
        val link = linked ?: return
        val id = liveJobId ?: return
        livePolling?.cancel()
        livePolling = viewModelScope.launch {
            var made: JobDay? = null
            Prepare.follow(3_000, open = { visible }, ask = {
                withContext(Dispatchers.IO) { SyncClient(link.host, link.port, link.pin).job(link.token, id) }
            }, onProblem = {
                if (it?.unlinked == true) unlink()
                liveProblem = it?.message
            }) { view ->
                liveJob = view
                made = view?.days?.firstOrNull()?.takeIf { it.state == "done" }
                (view?.running == true).also { if (!it) liveJobId = null }
            }
            made?.let { day ->
                liveJob = null
                while (syncing || playing != null || liveTalking) delay(200)   // a Sync already going may have missed it
                if (place == Place.Live) sync(open = day.pack)
                else {
                    liveReady = day.pack
                    fetchReady()
                }
            }
        }
    }

    private var openingLive: Job? = null

    /** Opens the round that was made now and got ready while the learner was elsewhere. */
    fun openLiveReady() {
        val id = liveReady ?: return
        if (openingLive?.isActive == true) return
        openingLive = viewModelScope.launch {
            while (syncing || busy) delay(100)                      // it may be on its way right now
            liveReady = null
            if (withContext(Dispatchers.IO) { packs.sha256(id) } != null) openComing(id) else sync(open = id)
        }
    }

    /** Opens another pack than today's: a day's before it comes, or a round made now. */
    fun openComing(id: String) {
        if (busy || playing != null) return
        viewModelScope.launch {
            val opened = withContext(Dispatchers.IO) { packs.open(id) } ?: return@launch
            pack = opened
            landed = null
            place = Place.Today
            refreshResults()
        }
    }

    private suspend fun refreshResults() {
        val current = pack
        val total = withContext(Dispatchers.IO) {
            val kept = runCatching { results.load() }.getOrNull()
            val rounds = kept?.rounds ?: emptyList()
            val ids = runCatching { results.playedRounds(current?.id) }.getOrDefault(emptySet())
            keptHere = rounds
            val here = packs.all()
            allPacks = here
            val now = here.firstOrNull { it.date == ankiDay(LocalDateTime.now()).toString() }
            todayDone = now?.let { p ->
                val done = runCatching { results.playedRounds(p.id) }.getOrDefault(emptySet())
                p.rounds.count { it.roundId in done } to p.rounds.size
            }
            played = ids
            rounds.size
        }
        keptRounds = total
        val shared = runCatching { sharedCount.readText().trim().toInt() }.getOrDefault(0)
        toShare = (total - shared).coerceAtLeast(0)
    }

    /** Bluetooth headphones are kept awake while a round, or a live talk, is open and the app on the screen. */
    private fun stayAwake() = awake.keep(visible && (playing != null || liveTalking))

    init {                                                     // (last: it reads what is declared above)
        viewModelScope.launch { snapshotFlow { visible && (playing != null || liveTalking) }.collect { stayAwake() } }
    }

    private fun deviceId(): String {
        val file = File(files, "device_id")
        file.takeIf { it.isFile }?.readText()?.trim()?.takeIf { it.isNotEmpty() }?.let { return it }
        return UUID.randomUUID().toString().also { file.writeText(it) }
    }

    override fun onCleared() {
        player.stop()
        bluetooth.close()
        awake.keep(false)
        sounds.release()
    }

    companion object {
        const val CHEER_MS = 550L
        /** How long Today says what a Sync did. */
        const val NOTE_MS = 5_000L
        /** The `via` of answers from the learner's own PC. */
        const val PC = "pc"
        /** The chat's helper name on `/v0/tutor`. */
        const val CHAT = "chat"
        private val STAMP = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss")
        fun now(): String = LocalDateTime.now().format(STAMP)
    }
}
