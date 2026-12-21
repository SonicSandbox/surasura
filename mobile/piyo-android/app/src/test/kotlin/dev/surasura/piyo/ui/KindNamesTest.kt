package dev.surasura.piyo.ui

import dev.surasura.piyo.sync.Live
import org.junit.Assert.assertEquals
import org.junit.Test

class KindNamesTest {
    @Test
    fun everyKindHasItsOwnName() {
        val kinds = (Live.KINDS + listOf("reading", "scene", "produce", "write")).distinct()
        assertEquals(kinds.size, kinds.map { KindNames.of(it) }.distinct().size)
    }
}
