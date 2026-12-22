package dev.surasura.piyo

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.IntentCompat
import dev.surasura.piyo.ui.LinkAsk
import dev.surasura.piyo.ui.LiveAsk
import dev.surasura.piyo.ui.LiveScreen
import dev.surasura.piyo.ui.LiveState
import dev.surasura.piyo.ui.kindName
import dev.surasura.piyo.ui.LinkTyping
import dev.surasura.piyo.ui.ChatScreen
import dev.surasura.piyo.ui.ChatState
import dev.surasura.piyo.ui.TutorHelp
import dev.surasura.piyo.ui.TutorScreen
import dev.surasura.piyo.ui.TutorState
import dev.surasura.piyo.ui.PiyoButton
import dev.surasura.piyo.ui.PiyoTheme
import dev.surasura.piyo.ui.PiyoTokens
import dev.surasura.piyo.ui.Cheering
import dev.surasura.piyo.ui.RoundScreen
import dev.surasura.piyo.sync.Days
import dev.surasura.piyo.sync.DayState
import dev.surasura.piyo.ui.AddDaysScreen
import dev.surasura.piyo.ui.AddDaysState
import dev.surasura.piyo.ui.DayScreen
import dev.surasura.piyo.ui.DaysScreen
import dev.surasura.piyo.ui.DaysState
import dev.surasura.piyo.ui.LocalFeel
import dev.surasura.piyo.ui.MakingScreen
import dev.surasura.piyo.ui.MakingState
import dev.surasura.piyo.ui.Place
import dev.surasura.piyo.ui.RedoSheet
import dev.surasura.piyo.ui.RedoState
import dev.surasura.piyo.ui.RiseIn
import dev.surasura.piyo.ui.SettingsScreen
import dev.surasura.piyo.ui.SettingsState
import dev.surasura.piyo.ui.Shell
import dev.surasura.piyo.ui.SkyScreen
import dev.surasura.piyo.ui.TodayScreen
import dev.surasura.piyo.ui.TodayState
import dev.surasura.piyo.ui.rememberFeel

class MainActivity : ComponentActivity() {
    private val model: AppViewModel by viewModels()

    override fun onResume() {
        super.onResume()
        model.resumed()                                    // past 04:00 since Home was picked: the new day's pack
    }

    override fun onStop() {
        super.onStop()
        model.hidden()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) openFrom(intent, starting = true)
        setContent {
            PiyoTheme {
                val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
                    uri?.let(model::openPack)
                }
                CompositionLocalProvider(LocalFeel provides rememberFeel(model::play)) {
                Box(Modifier.fillMaxSize().background(PiyoTokens.bg).systemBarsPadding()) {
                    val playing = model.playing
                    val view = model.view
                    if (playing != null && view != null) {
                        BackHandler { model.leaveRound() }
                        RiseIn { RoundScreen(playing, model.pack?.language ?: "ja", view, model.kept,
                            Cheering(model.cheer, model.cheers, model.badges), model::choose, model::type, model::said, model::tryAgain, model::next,
                            model::playAudio, model::leaveRound, model::typeFree, model::markFree,
                            if (model.tutorReady && playing.bonus == null) TutorHelp(model.tutor.model, model.help, model::askWhy, model::askJudge, model::askHint, model::startChat) else null, model::bonusAgain) }
                    } else {
                        BackHandler(enabled = model.awayFromToday || model.place.back != null) {
                            if (model.place.back != null) model.back() else model.backToToday()
                        }
                        Shell(model.place, Days.changed(model.dayRows).size, model.liveReady != null, model::go) { place ->
                            Shown(place) { pick.launch(arrayOf("*/*")) }
                        }
                        model.redoAsked?.let { dates ->
                            BackHandler { model.refuseRedo() }
                            val together = Days.asked(dates, model.dayRows)
                            RedoSheet(RedoState(
                                dates = dates,
                                together = together,
                                playedToday = Days.restartsToday(together, model.dayNow,
                                    (model.todayDone?.first ?: 0) + model.halfwayToday),
                                sending = model.ordering,
                                problem = model.prepareProblem,
                                onYes = model::redo,
                                onNo = model::refuseRedo,
                            ))
                        }
                    }
                    if (model.liveTalking) {
                        BackHandler { model.backFromLive() }
                        ChatScreen(ChatState(
                            name = "",
                            language = model.pack?.language ?: "ja",
                            opening = null,
                            lines = model.liveLines,
                            coming = if (model.liveWaiting) "" else null,
                            canSend = !model.liveEnded,
                            problem = null,
                            voice = true,
                            model = model.tutor.model,
                            onPc = model.liveWaiting,
                            pcFirst = true,
                            unsent = model.liveUnsent?.text,
                            onSend = model::sayLive,
                            onSay = model::playLive,
                            onLeave = model::finishLive,
                            canPlay = { model.hasLiveVoice(it.text) },
                            playing = dev.surasura.piyo.sync.Live.playing(model.liveLines, model.livePlaying),
                            title = stringResource(R.string.live_chat_title, kindName(model.liveKind)),
                            leave = R.string.live_finish,
                            note = model.liveProblem ?: if (model.liveEnded) stringResource(R.string.live_saved) else null,
                        ))
                        if (model.liveAsking) {
                            BackHandler { model.liveAsking = false }
                            LiveAsk(model::finishLive) { model.liveAsking = false }
                        }
                    }
                    if (model.linking) {
                        BackHandler { model.linking = false }
                        LinkTyping({ model.offerLink(it) }) { model.linking = false }
                    }
                    model.offered?.let {
                        BackHandler { model.refuseLink() }
                        LinkAsk(it, model::acceptLink, model::refuseLink)
                    }
                    model.chat?.let { session ->
                        val round = model.playing?.play?.round
                        BackHandler { model.leaveChat() }
                        ChatScreen(ChatState(
                            name = round?.speaker?.name ?: round?.speaker?.role ?: "",
                            language = model.pack?.language ?: "ja",
                            opening = (round?.items?.lastOrNull() as? dev.surasura.piyo.pack.Item.Scene)?.line,
                            lines = model.chatLines,
                            coming = model.chatComing,
                            canSend = session.canSend(),
                            problem = model.chatProblem,
                            voice = model.voiceReady,
                            model = model.tutor.model,
                            onPc = model.chatOnPc,
                            pcFailed = model.chatPcFailed,
                            pcWhy = model.chatPcWhy,
                            pcFirst = model.tutorPcFirst,
                            onSend = model::sendChat,
                            onSay = model::sayChat,
                            onLeave = model::leaveChat,
                        ))
                    }
                    if (model.tutorOpen) {
                        BackHandler { model.tutorOpen = false }
                        TutorScreen(TutorState(
                            tutor = model.tutor,
                            hasKey = model.hasKey,
                            status = model.tutorStatus?.let { stringResource(it) },
                            testing = model.testingKey,
                            monthDollars = model.monthDollars,
                            onWithKey = model::setWithKey,
                            onSaveKey = model::saveKey,
                            onTestKey = model::testKey,
                            onRemoveKey = model::removeKey,
                            onModel = model::pickModel,
                            linked = model.linked != null,
                            onViaPc = model::setViaPc,
                            onClose = { model.tutorOpen = false },
                        ))
                    }
                    model.problem?.let { (title, detail) ->
                        Problem(stringResource(title), detail) { model.problem = null }
                    }
                }
                }
            }
        }
    }

    /** One place in the app, outside a round. */
    @Composable
    private fun Shown(place: Place, onOpen: () -> Unit) = when (place) {
        Place.Today -> TodayScreen(TodayState(
            day = model.pack?.let { it.date ?: it.title ?: it.id },
            stones = model.stones,
            stars = model.stars,
            landed = model.landed,
            away = model.awayFromToday,
            linked = model.linked != null,
            loaded = model.loaded,
            waiting = model.dayRows.any { it.state == DayState.OnPc },
            syncing = model.syncing,
            note = model.synced?.let { did ->
                val sent = did.sent
                when {
                    did.newPack != null -> stringResource(R.string.sync_new_pack, did.newPack)
                    did.packs > 1 -> pluralStringResource(R.plurals.sync_new_packs, did.packs, did.packs)
                    sent > 0 -> stringResource(R.string.sync_sent, sent)
                    else -> stringResource(R.string.sync_nothing)
                }
            },
            carry = model.carry,
            onCarry = model::startCarry,
            onLanded = model::hasLanded,
            onRound = model::start,
            onSky = { model.go(Place.Sky) },
            onSync = model::sync,
            onLink = { model.linking = true },
            onDays = { model.go(Place.Days) },
            onSettings = { model.go(Place.Settings) },
            onToday = model::backToToday,
        ))
        Place.Sky -> SkyScreen(model.pack?.date, model.stars, model.stones, model::start, model::back, model.offer, model::startBonus, model.comingBack)
        Place.Settings -> SettingsScreen(SettingsState(
            tutorOn = model.tutorReady,
            soundOn = model.soundOn,
            pc = model.linked?.pc,
            toShare = model.toShare.takeIf { model.keptRounds > 0 },
            busy = model.busy,
            onTutor = model::openTutor,
            onSound = model::toggleSound,
            onLink = { model.linking = true },
            onUnlink = model::unlink,
            onOpen = onOpen,
            onShare = ::share,
            onBack = model::back,
        ))
        Place.Days -> DaysScreen(days())
        is Place.Day -> model.dayRows.firstOrNull { it.date == place.date }?.let { DayScreen(it, days()) } ?: DaysScreen(days())
        Place.AddDays -> AddDaysScreen(AddDaysState(
            days = model.prepareDays,
            today = model.prepareToday,
            mayStartToday = model.dayRows.isEmpty(),
            preview = model.preview,
            problem = model.prepareProblem,
            sending = model.ordering,
            onDays = model::pickDays,
            onToday = model::pickStart,
            onMake = model::startPrepare,
            onBack = model::back,
        ))
        Place.Making -> MakingScreen(MakingState(model.prepareJob, model.again, model.prepareProblem, model::retryDay, model::leaveFailed, model::back))
        Place.Live -> LiveScreen(LiveState(
            kind = model.liveKind,
            source = model.liveSource,
            words = model.liveWords,
            role = model.liveRole,
            job = model.liveJob,
            problem = model.liveProblem,
            onKind = model::pickLiveKind,
            onSource = model::pickLiveSource,
            onWords = model::pickLiveWords,
            onRole = model::pickLiveRole,
            onStart = model::startLive,
            linked = model.linked != null,
            ready = model.liveReady != null,
            onOpen = model::openLiveReady,
            onLink = { model.linking = true },
        ))
    }

    @Composable
    private fun days() = DaysState(
        rows = model.dayRows,
        today = model.dayNow,
        todayDone = model.todayDone,
        linked = model.linked != null,
        asking = model.daysAsking,
        why = model.daysWhy,
        oldPc = model.daysOldPc,
        job = model.prepareJob,
        onDay = { model.go(Place.Day(it)) },
        onRedo = model::askRedo,
        onPlay = { if (it.date == model.dayNow) model.backToToday() else model.openComing(it.pack) },
        onAdd = { model.go(Place.AddDays) },
        onMaking = { model.go(Place.Making) },
        onLink = { model.linking = true },
        onBack = model::back,
    )

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        openFrom(intent)
    }

    /** A pack handed over by "Open with" or a share. */
    private fun openFrom(intent: Intent?, starting: Boolean = false) {
        // A piyo-link: string from the camera's QR reader: the app asks before linking.
        if (intent?.action == Intent.ACTION_VIEW && intent.data?.scheme == "piyo-link") {
            intent.dataString?.let { model.offerLink(it, starting) }
            return
        }
        val uri: Uri? = when (intent?.action) {
            Intent.ACTION_VIEW -> intent.data
            Intent.ACTION_SEND -> IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
            else -> null
        }
        uri?.let(model::openPack)
    }

    private fun share() {
        val uri = model.shareUri() ?: return
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "application/json"
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        startActivity(Intent.createChooser(send, getString(R.string.share_results)))
    }
}

@androidx.compose.runtime.Composable
private fun Problem(title: String, detail: String, onDismiss: () -> Unit) {
    dev.surasura.piyo.ui.Overlay {
        run {
            Text(title, color = PiyoTokens.warn, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
            Text(detail, color = PiyoTokens.ink, fontSize = 16.sp, lineHeight = 24.sp)
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                PiyoButton(stringResource(R.string.ok), onDismiss, Modifier.fillMaxWidth(), main = true)
            }
        }
    }
}
