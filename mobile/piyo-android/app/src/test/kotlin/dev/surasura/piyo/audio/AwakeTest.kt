package dev.surasura.piyo.audio

import android.media.AudioDeviceInfo
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

class AwakeTest {
    private var now = 1_000L
    private var works = true
    private val said = mutableListOf<String>()
    private val hum = object : Hum {
        override fun start(): Boolean { said += "start"; return works }
        override fun stop() { said += "stop" }
    }
    private val awake = Awake(hum) { now }

    @Test
    fun onlyInARoundWithBluetoothHeadphones() {
        awake.keep(true)
        assertEquals("the phone's own speaker never sleeps", emptyList<String>(), said)
        awake.bluetooth = true
        awake.keep(true)
        assertEquals(listOf("start"), said)
        awake.keep(false)
        awake.keep(false)
        assertEquals(listOf("start", "stop"), said)
    }

    @Test
    fun headphonesThatComeOrGoInARoundAreFollowed() {
        awake.bluetooth = true
        awake.keep(true)
        awake.bluetooth = false
        awake.bluetooth = true
        assertEquals(listOf("start", "stop", "start"), said)
    }

    /** The round's first line comes at once, before the headphones have woken: it is the one that must wait. */
    @Test
    fun aLineWaitsOnlyUntilTheHeadphonesHaveWoken() {
        assertEquals(0L, awake.leftMs())
        awake.bluetooth = true
        assertEquals(0L, awake.leftMs())
        awake.keep(true)
        assertEquals(Awake.WAKE_MS, awake.leftMs())
        now += 200
        awake.keep(true)
        assertEquals(Awake.WAKE_MS - 200, awake.leftMs())
        now += 5_000
        assertEquals(0L, awake.leftMs())
    }

    @Test
    fun aPhoneThatCannotKeepThemAwakePlaysAsBefore() {
        works = false
        awake.bluetooth = true
        awake.keep(true)
        assertEquals(0L, awake.leftMs())
        awake.keep(false)
        assertFalse("stop" in said)
    }

    @Test
    fun bluetoothIsHeadphonesASpeakerAndHearingAidsNotTheCallLink() {
        assertTrue(Awake.isBluetooth(listOf(AudioDeviceInfo.TYPE_BUILTIN_SPEAKER, AudioDeviceInfo.TYPE_BLUETOOTH_A2DP)))
        assertTrue(Awake.isBluetooth(listOf(AudioDeviceInfo.TYPE_BLE_HEADSET)))
        assertTrue(Awake.isBluetooth(listOf(AudioDeviceInfo.TYPE_HEARING_AID)))
        assertFalse(Awake.isBluetooth(listOf(AudioDeviceInfo.TYPE_BUILTIN_SPEAKER, AudioDeviceInfo.TYPE_WIRED_HEADPHONES,
            AudioDeviceInfo.TYPE_BLUETOOTH_SCO)))
    }

    /** Some headphones sleep on pure silence, so it is noise, about 80 dB below a full sound. */
    @Test
    fun theHumIsNeverSilentAndNeverHeard() {
        val noise = Awake.noise(48_000)
        assertTrue(noise.all { abs(it.toInt()) <= 3 })
        assertTrue(noise.count { it.toInt() != 0 } > noise.size / 2)
    }
}
