package dev.surasura.piyo.audio

import android.content.Context
import android.speech.tts.TextToSpeech
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.util.Locale

/** The phone's own text-to-speech, for the character's chat replies. */
class Voice(context: Context, language: String) {
    private val locale = if (language == "zh") Locale.SIMPLIFIED_CHINESE else Locale.JAPAN
    private val _ready = MutableStateFlow<Boolean?>(null)
    /** null while starting; false when the phone has no voice for the language. */
    val ready: StateFlow<Boolean?> get() = _ready
    private var tts: TextToSpeech? = null

    init {
        tts = TextToSpeech(context.applicationContext) { status ->
            val engine = tts
            _ready.value = status == TextToSpeech.SUCCESS && engine != null &&
                engine.setLanguage(locale) >= TextToSpeech.LANG_AVAILABLE
        }
    }

    fun say(text: String) {
        if (_ready.value == true) tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, "piyo-chat")
    }

    fun stop() {
        tts?.stop()
    }

    fun close() {
        tts?.shutdown()
        tts = null
    }
}
