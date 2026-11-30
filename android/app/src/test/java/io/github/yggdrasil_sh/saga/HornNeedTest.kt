package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.call.HornNeed
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Random

/** 2784: Nachforderung nach docs/HORN-E2E.md §4, angelehnt an tests/horn_nachfordern.js (Uhr und Zufall eingespeist) */
class HornNeedTest {
    private val z = { 0.0 }

    @Test
    fun fensterFolge() {
        val p = HornNeed.Peer()
        val at = ArrayList<Long>()
        var t = 1000L
        while (t <= 200_000) {
            if (p.unreadable(t, z)) at.add(t)
            t += 50
        }
        val gaps = at.zipWithNext { a, b -> b - a }
        assertEquals(1000L + HornNeed.NEED_MS, at[0])
        assertEquals(listOf(5000L, 10000L, 20000L, 30000L, 30000L), gaps.take(5))
        assertTrue(at.size <= 9)
    }

    @Test
    fun streuungUndKonstanten() {
        val q = HornNeed.Peer()
        val h = { 0.5 }
        q.unreadable(1000, h)
        assertFalse(q.unreadable(3499, h))
        assertTrue(q.unreadable(3500, h))
        assertEquals(1000L, HornNeed.NEED_JIT)
        assertEquals(30000L, HornNeed.NEED_MAX)
        assertEquals(5000L, HornNeed.NEED_EVERY)
        assertEquals(2000L, HornNeed.NEED_MS)
    }

    @Test
    fun hundertEmpfaengerGestreut() {
        val r = Random(7)
        val first = ArrayList<Long>()
        repeat(100) {
            val p = HornNeed.Peer()
            var t = 0L
            while (t <= 4000) {
                if (p.unreadable(t) { r.nextDouble() }) { first.add(t); break }
                t += 10
            }
        }
        first.sort()
        assertEquals(100, first.size)
        assertTrue(first.last() - first.first() >= 800)
        assertTrue(first.maxOf { x -> first.count { it >= x && it < x + 100 } } <= 25)
    }

    @Test
    fun lesbarSetztZurueckUndFalscherSchluesselDrosselt() {
        val p = HornNeed.Peer()
        for (t in 0..2100 step 20) p.unreadable(t.toLong(), z)
        assertEquals(1, p.needN)
        p.readable(7000)
        assertEquals(0, p.needN)
        assertEquals(0L, p.bad)
        // dauerhaft falscher Schluessel, 2 min: Anforderungen nach 2, 7, 17, 37, 67, 97 s
        val b = HornNeed.Peer()
        var n = 0
        var t = 0L
        while (t <= 120_000) { if (b.unreadable(t, z)) n++; t += 100 }
        assertEquals(6, n)
    }

    @Test
    fun beobachtungNokeyUndAuth() {
        val w = HornNeed.Watch()
        assertNull("noch nichts angekommen", w.sample(0, 0))
        assertEquals("Bytes ohne Bild (nokey)", false, w.sample(20_000, 0))
        assertEquals("weiter nichts lesbar", false, w.sample(40_000, 0))
        assertEquals("Bild geht auf", true, w.sample(60_000, 12))
        // auth nach frueherem Erfolg: Bytes wachsen, Bilder nicht
        assertEquals(false, w.sample(90_000, 12))
        assertNull("Kamera aus: keine neuen Bytes", w.sample(90_100, 12))
        assertEquals("neue Spur, Zaehler zurueck", false, w.sample(30_000, 0))
    }

    @Test
    fun senderSammeltUndDrosselt() {
        val q = HornNeed.ResendQueue()
        val d0 = q.add("a", 1000, z)
        val d1 = q.add("b", 1010) { 0.9 }
        val d2 = q.add("a", 1020, z)
        assertEquals(HornNeed.RESEND_MS, d0)
        assertEquals(0L, d1)
        assertEquals(0L, d2)
        assertEquals(listOf("a", "b"), q.take(1250).sorted())
        assertNull(q.add("a", 1250 + HornNeed.RESEND_EVERY - 1, z))
        assertEquals(HornNeed.RESEND_MS + 125, q.add("a", 1250 + HornNeed.RESEND_EVERY) { 0.5 })
        assertEquals(HornNeed.RESEND_MS, HornNeed.ResendQueue().add("x", 0) { -3.0 })
        assertTrue(HornNeed.ResendQueue().add("x", 0) { 0.9999 }!! < HornNeed.RESEND_MS + HornNeed.RESEND_JIT)
        assertNull(HornNeed.ResendQueue().add("", 0, z))
    }

    @Test
    fun hundertNachforderungenEineAnfrage() {
        val q = HornNeed.ResendQueue()
        val r = Random(3)
        var due: Long? = null
        var sends = 0
        var served = 0
        for (t in 0..1500 step 10) {
            if (due != null && t >= due) { served += q.take(t.toLong()).size; sends++; due = null }
            for (i in 0 until 100) if (i * 10 == t) q.add("d$i", t.toLong()) { r.nextDouble() }?.let { if (it > 0) due = t + it }
        }
        due?.let { served += q.take(it).size; sends++ }
        assertEquals(100, served)
        assertTrue("Anfragen: $sends", sends <= 5)
    }
}
