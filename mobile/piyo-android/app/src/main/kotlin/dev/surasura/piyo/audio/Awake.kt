package dev.surasura.piyo.audio

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import kotlin.random.Random

/** The sound nobody hears that keeps the headphones awake. */
interface Hum {
    /** Whether it plays. */
    fun start(): Boolean
    fun stop()
}

/**
 * Keeps Bluetooth headphones awake while a round is open. With nothing playing they sleep after a few seconds, and the
 * start of the next line is lost while they wake. Only over Bluetooth, only in a round on the screen ([keep]).
 */
class Awake(private val hum: Hum, private val clock: () -> Long) {
    private var wanted = false
    private var since: Long? = null

    /** The phone's sound goes to Bluetooth headphones or a speaker. */
    var bluetooth = false
        set(value) {
            field = value
            settle()
        }

    /** [inRound]: a round is open and on the screen. */
    fun keep(inRound: Boolean) {
        wanted = inRound
        settle()
    }

    /** How long a line waits so that its start is heard: none but just after the headphones began to wake. */
    fun leftMs(): Long = since?.let { (WAKE_MS - (clock() - it)).coerceIn(0, WAKE_MS) } ?: 0

    private fun settle() {
        val on = wanted && bluetooth
        if (on && since == null) {
            if (hum.start()) since = clock()
        } else if (!on && since != null) {
            hum.stop()
            since = null
        }
    }

    companion object {
        /** What headphones need to wake, with some to spare. */
        const val WAKE_MS = 700L

        @SuppressLint("InlinedApi")                            // (plain numbers: an older phone never names them)
        private val BLUETOOTH = setOf(
            AudioDeviceInfo.TYPE_BLUETOOTH_A2DP,
            AudioDeviceInfo.TYPE_HEARING_AID,
            AudioDeviceInfo.TYPE_BLE_HEADSET,
            AudioDeviceInfo.TYPE_BLE_SPEAKER,
        )

        fun isBluetooth(types: Iterable<Int>): Boolean = types.any { it in BLUETOOTH }

        /** Noise some 80 dB below a full sound: not heard, and not the pure silence some headphones sleep on. */
        fun noise(frames: Int): ShortArray = Random(1).let { r -> ShortArray(frames) { r.nextInt(-3, 4).toShort() } }
    }
}

/** [Hum] on the media stream, one second round and round. It asks for no audio focus: music from another app goes on. */
class NoiseHum : Hum {
    private var track: AudioTrack? = null

    override fun start(): Boolean = runCatching {
        val noise = Awake.noise(RATE)
        val made = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(RATE)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setTransferMode(AudioTrack.MODE_STATIC)
            .setBufferSizeInBytes(noise.size * Short.SIZE_BYTES)
            .build()
        track = made
        made.write(noise, 0, noise.size)
        made.setLoopPoints(0, noise.size, -1)
        made.play()
    }.onFailure { stop() }.isSuccess

    override fun stop() {
        track?.let {
            runCatching { it.stop() }
            it.release()
        }
        track = null
    }

    private companion object {
        const val RATE = 48_000
    }
}

/** Tells [onChange], at once and whenever it changes, whether the phone's sound can go to Bluetooth. No permission. */
class BluetoothWatch(context: Context, private val onChange: (Boolean) -> Unit) {
    private val audio = context.getSystemService(AudioManager::class.java)
    private val callback = object : AudioDeviceCallback() {
        override fun onAudioDevicesAdded(added: Array<out AudioDeviceInfo>?) = look()
        override fun onAudioDevicesRemoved(removed: Array<out AudioDeviceInfo>?) = look()
    }

    init {
        look()
        audio.registerAudioDeviceCallback(callback, null)
    }

    private fun look() = onChange(Awake.isBluetooth(audio.getDevices(AudioManager.GET_DEVICES_OUTPUTS).map { it.type }))

    fun close() = audio.unregisterAudioDeviceCallback(callback)
}
