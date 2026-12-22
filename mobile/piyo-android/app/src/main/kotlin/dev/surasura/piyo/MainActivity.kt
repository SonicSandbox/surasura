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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.IntentCompat
import dev.surasura.piyo.ui.HomeScreen
import dev.surasura.piyo.ui.LinkAsk
import dev.surasura.piyo.ui.LiveAsk
import dev.surasura.piyo.ui.LiveScreen
import dev.surasura.piyo.ui.LiveState
import dev.surasura.piyo.ui.kindName
import dev.surasura.piyo.ui.LinkState
import dev.surasura.piyo.ui.PrepareScreen
import dev.surasura.piyo.ui.PrepareState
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
import dev.surasura.piyo.ui.Slab

class MainActivity : ComponentActivity() {
    private val model: AppViewModel by viewModels()

    override fun onResume() {
        super.onResume()
        model.resumed()                                    // past 04:00 since Home was picked: the new day's pack
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) openFrom(intent)
        setContent {
            PiyoTheme {
                val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
                    uri?.let(model::openPack)
                }
                Box(Modifier.fillMaxSize().background(PiyoTokens.bg).systemBarsPadding()) {
                    val playing = model.playing
                    val view = model.view
                    if (playing != null && view != null) {
                        BackHandler { model.leaveRound() }
                        RoundScreen(playing, model.pack?.language ?: "ja", view, model.kept,
                            Cheering(model.cheer, model.cheers, model.badges), model::choose, model::type, model::said, model::tryAgain, model::next,
                            model::playAudio, model::leaveRound, model::typeFree, model::markFree,
                            if (model.tutorReady) TutorHelp(model.tutor.model, model.help, model::askWhy, model::askJudge, model::askHint, model::startChat) else null)
                    } else {
                        HomeScreen(
                            pack = model.pack,
                            played = model.played,
                            toShare = model.toShare,
                            keptRounds = model.keptRounds,
                            busy = model.busy,
                            soundOn = model.soundOn,
                            onSound = model::toggleSound,
                            tutorOn = model.tutorReady,
                            onTutor = model::openTutor,
                            link = LinkState(
                                pc = model.linked?.pc,
                                syncing = model.syncing,
                                sent = model.synced?.sent,
                                newPack = model.synced?.newPack,
                                onLink = { model.linking = true },
                                onSync = model::sync,
                                onUnlink = model::unlink,
                                onPrepare = model::openPrepare,
                                onLive = model::openLive,
                            ),
                            onOpen = { pick.launch(arrayOf("*/*")) },
                            onShare = ::share,
                            onRound = model::start,
                            coming = model.coming,
                            onComing = model::openComing,
                            awayFromToday = model.awayFromToday,
                            onBackToToday = model::backToToday,
                        )
                        BackHandler(enabled = model.awayFromToday) { model.backToToday() }
                    }
                    if (model.preparing) {
                        BackHandler { model.closePrepare() }
                        PrepareScreen(PrepareState(
                            days = model.prepareDays,
                            today = model.prepareToday,
                            preview = model.preview,
                            job = model.prepareJob,
                            problem = model.prepareProblem,
                            onDays = model::pickDays,
                            onToday = model::pickStart,
                            onPrepare = model::startPrepare,
                            onRetry = model::retryDay,
                            onMore = model::prepareMore,
                            done = model.doneDays,
                            onSync = { model.closePrepare(); model.sync() },
                            onClose = model::closePrepare,
                        ))
                    }
                    if (model.liveOpen) {
                        BackHandler { model.closeLive() }
                        LiveScreen(LiveState(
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
                            onClose = model::closeLive,
                        ))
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
                        LinkTyping(model::offerLink) { model.linking = false }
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

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        openFrom(intent)
    }

    /** A pack handed over by "Open with" or a share. */
    private fun openFrom(intent: Intent?) {
        // A piyo-link: string from the camera's QR reader: the app asks before linking.
        if (intent?.action == Intent.ACTION_VIEW && intent.data?.scheme == "piyo-link") {
            intent.dataString?.let(model::offerLink)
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
