package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.call.CallAdd
import io.github.yggdrasil_sh.saga.call.CallConfig
import io.github.yggdrasil_sh.saga.call.CallInfo
import io.github.yggdrasil_sh.saga.call.CallLeg
import io.github.yggdrasil_sh.saga.call.CallRoom
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import kotlinx.serialization.json.Json
import org.junit.Test

/**
 * 2263-7 (Bugs-DB 2418): Im Knoten-Anruf (`topo horn`) kappte die App die Grenze des Anrufs ohne Horn-Unterscheidung auf
 * die Mesh-Grenze 4/6 (CallManager joinRoom/offerAll/moveIn und CallRoom.runBar) -> "Personen hinzufuegen" ab 4 voll,
 * "voll (4)" in Leiste und Beitritt. Vorher (cfd3063) lieferten dieselben Rechenwege 4 statt 12 (Beleg im Bericht).
 */
class Horn2418Test {
    private fun legs(n: Int) = List(n) { CallLeg(who = "u$it", device = "d$it", devName = "Geraet $it") }

    @Test fun knotenAnrufBehaeltGrenzeDesServers() {
        assertEquals(12, CallRoom.limit("video", 12, horn = true))
        assertEquals(25, CallRoom.limit("video", 25, horn = true))
        assertEquals(50, CallRoom.limit("audio", 50, horn = true))
        assertEquals(100, CallRoom.limit("audio", 100, horn = true))
        // Admin hat gesenkt: Wert des Servers gilt auch unter der Mesh-Grenze; nie unter 2
        assertEquals(3, CallRoom.limit("video", 3, horn = true))
        assertEquals(2, CallRoom.limit("video", 1, horn = true))
        // ohne Wert vom Server und ohne limits.horn (aelterer Server): die vorsichtigere Mesh-Grenze
        assertEquals(CallRoom.MAX_VIDEO, CallRoom.limit("video", null, horn = true))
        assertEquals(CallRoom.MAX_AUDIO, CallRoom.limit("audio", 0, horn = true))
    }

    /** Bugs-DB 2422: ohne `limit` des Anrufs gilt `limits.horn` aus /api/calls/config */
    private fun cfg(limits: String?) = CallConfig(limits = limits?.let { Json.parseToJsonElement(it) })

    @Test fun grenzeAusLimitsHorn() {
        val c = cfg("""{"endpoints_video":4,"endpoints_audio":6,"horn":{"video_tcp":16,"audio_tcp":50,"video_udp":25,"audio_udp":50}}""")
        assertEquals(16, c.hornLimit("video"))
        assertEquals(50, c.hornLimit("audio"))
        assertEquals(16, CallRoom.limit("video", null, horn = true, cfgHorn = c.hornLimit("video")))
        assertEquals(50, CallRoom.limit("audio", 0, horn = true, cfgHorn = c.hornLimit("audio")))
        // limit des Anrufs geht vor (UDP-Anruf 25)
        assertEquals(25, CallRoom.limit("video", 25, horn = true, cfgHorn = 16))
        // Mesh ignoriert limits.horn
        assertEquals(4, CallRoom.limit("video", null, horn = false, cfgHorn = 16))
        // Admin senkt in limits.horn
        assertEquals(3, cfg("""{"horn":{"video_tcp":3}}""").hornLimit("video"))
        // Leiste ohne limit des Anrufs
        val k = CallInfo(id = "g1", chatId = 5, media = "video", state = "active", kind = "group", joinable = true,
            topo = CallRoom.TOPO_HORN, legs = legs(5))
        assertEquals(16, CallRoom.runBar(listOf(k), "carl", "c9", null, hornLimit = c::hornLimit)!!.limit)
        assertEquals(4, CallRoom.runBar(listOf(k), "carl", "c9", null)!!.limit)
    }

    @Test fun ohneLimitsHornKeinWert() {
        assertNull(cfg(null).hornLimit("video"))
        assertNull(cfg("""{"endpoints_video":4}""").hornLimit("video"))
        assertNull(cfg("""{"horn":{"video_tcp":1}}""").hornLimit("video"))
        assertNull(cfg("""{"horn":{"video_tcp":16}}""").hornLimit("audio"))
    }

    @Test fun meshBleibtBeiVierUndSechs() {
        assertEquals(4, CallRoom.limit("video", 12, horn = false))
        assertEquals(6, CallRoom.limit("audio", 50, horn = false))
        assertEquals(4, CallRoom.limit("video", 12))
        assertEquals(3, CallRoom.limit("video", 3, horn = false))
    }

    /** CallManager: CallAdd.seats(legs, rs.limit).full steuert "Personen hinzufuegen" */
    @Test fun personenHinzufuegenBeiZwoelf() {
        val lim = CallRoom.limit("video", 12, horn = true)
        assertFalse(CallAdd.seats(legs(4), lim).full)
        assertFalse(CallAdd.seats(legs(5), lim).full)
        assertEquals(1, CallAdd.seats(legs(11), lim).left)
        assertFalse(CallAdd.seats(legs(11), lim).full)
        assertTrue(CallAdd.seats(legs(12), lim).full)
        assertEquals(0, CallAdd.seats(legs(12), lim).left)
        // Ton ueber den Knoten: 6 Geraete sind nicht voll
        assertFalse(CallAdd.seats(legs(6), CallRoom.limit("audio", 50, horn = true)).full)
        // Mesh unveraendert: 4 mit Video voll
        assertTrue(CallAdd.seats(legs(4), CallRoom.limit("video", 12, horn = false)).full)
    }

    @Test fun leisteKnotenAnruf() {
        val k = CallInfo(id = "g1", chatId = 5, media = "video", state = "active", kind = "group", joinable = true, limit = 12,
            topo = CallRoom.TOPO_HORN, legs = legs(5))
        assertEquals(12, CallRoom.runBar(listOf(k), "carl", "c9", null)!!.limit)
        assertEquals(50, CallRoom.runBar(listOf(k.copy(media = "audio", limit = 50)), "carl", "c9", null)!!.limit)
        // Mesh-Gruppe: weiter hoechstens 4/6
        assertEquals(4, CallRoom.runBar(listOf(k.copy(topo = "mesh")), "carl", "c9", null)!!.limit)
    }
}
