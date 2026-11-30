package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.call.SignalBundle
import io.github.yggdrasil_sh.saga.call.SignalBundle.Reply
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 2.5 (9.11.) Raum-Signal-Buendel nach einer Uebergabe (APP-API "Uebergabe": dropped bzw. 400 eines aelteren Servers) */
class SignalBundleTest {
    @Test
    fun antwort() {
        assertEquals(Reply.Ok(emptyList()), SignalBundle.reply(200, """{"ok":true,"n":2}"""))
        assertEquals(Reply.Ok(listOf("aa")), SignalBundle.reply(200, """{"ok":true,"n":1,"dropped":["aa",5,""]}"""))
        assertEquals(Reply.Ok(emptyList()), SignalBundle.reply(200, ""))                 // aeltere Server: leerer/anderer Text
        assertEquals(Reply.Rejected, SignalBundle.reply(400, """{"error":"x"}"""))
        assertEquals(Reply.Gone, SignalBundle.reply(409, null))
        assertEquals(Reply.Other, SignalBundle.reply(null, null))
        assertEquals(Reply.Other, SignalBundle.reply(500, null))
    }

    @Test
    fun erneutNurSchluesselUndZustandAnVerbliebene() {
        val b = mapOf("a" to """{"t":"fkey","n":1}""", "b" to """{"t":"state","mic":true}""", "c" to """{"t":"offer"}""", "d" to "kein json")
        val r = SignalBundle.resendable(b)
        assertEquals(setOf("a", "b"), r.keys)
        val t = SignalBundle.targets(r + ("me" to """{"t":"state"}"""), live = setOf("b", "me"), here = "me")
        assertEquals(setOf("b"), t.keys)                                                  // gegangenes Geraet faellt weg, nie an sich selbst
    }

    @Test
    fun listeHoechstensAlleZweiSekunden() {
        assertTrue(SignalBundle.pullDue(0, 100))
        assertFalse(SignalBundle.pullDue(100, 1500))
        assertTrue(SignalBundle.pullDue(100, 2100))
    }

    // ---- 2437: 429 auf /signal

    @Test
    fun retryAfterAusDemBody() {
        assertEquals(3.0, SignalBundle.retryAfter("""{"error":"x","retry_after":3}"""))
        assertEquals(1.5, SignalBundle.retryAfter("""{"retry_after":1.5}"""))
        assertEquals(null, SignalBundle.retryAfter("""{"error":"Zu viele Signale"}"""))      // /signal liefert es derzeit nicht
        assertEquals(null, SignalBundle.retryAfter("""{"retry_after":"abc"}"""))
        assertEquals(null, SignalBundle.retryAfter("""{"retry_after":0}"""))
        assertEquals(null, SignalBundle.retryAfter(""))
        assertEquals(null, SignalBundle.retryAfter(null))
    }

    @Test
    fun wartezeitMitUndOhneRetryAfter() {
        assertEquals(2000L, SignalBundle.rateDelayMs(2.0, 0, 0.0))
        assertEquals(500L, SignalBundle.rateDelayMs(0.1, 0, 0.0))            // Untergrenze
        assertEquals(10_000L, SignalBundle.rateDelayMs(60.0, 0, 0.0))        // Obergrenze
        assertEquals(1000L, SignalBundle.rateDelayMs(null, 0, 0.0))          // ohne retry_after: 1/2/4 s
        assertEquals(2000L, SignalBundle.rateDelayMs(null, 1, 0.0))
        assertEquals(4000L, SignalBundle.rateDelayMs(null, 2, 0.0))
        assertEquals(2500L, SignalBundle.rateDelayMs(2.0, 0, 1.0))           // Streuung bis +25 %
        assertEquals(2000L, SignalBundle.rateDelayMs(2.0, 0, -5.0))
    }

    @Test
    fun hoechstensRateMaxWiederholungen() {
        assertEquals(3, SignalBundle.RATE_MAX)
        assertTrue(SignalBundle.rateDelayMs(1.0, 2, 0.0) != null)
        assertEquals(null, SignalBundle.rateDelayMs(1.0, 3, 0.0))
        assertEquals(null, SignalBundle.rateDelayMs(null, 3, 0.0))
    }

    @Test
    fun neuererSchluesselErsetztWartenden() {
        val q = SignalBundle.RateQueue()
        val s1 = q.supersede(mapOf("a" to """{"t":"fkey","n":1}""", "b" to """{"t":"state"}"""))
        val t1 = q.park(mapOf("a" to """{"t":"fkey","n":1}""", "b" to """{"t":"state"}"""), s1)
        val s2 = q.supersede(mapOf("a" to """{"t":"fkey","n":2}"""))                 // neuer Schluessel fuer a
        val t2 = q.park(mapOf("a" to """{"t":"fkey","n":2}"""), s2)
        val live = setOf("a", "b")
        assertEquals(mapOf("b" to """{"t":"state"}"""), q.due(t1, live, "me", true))  // der alte fkey fuer a wird nicht gesendet
        assertEquals(mapOf("a" to """{"t":"fkey","n":2}"""), q.due(t2, live, "me", true))
        assertTrue(q.due(t2, live, "me", true).isEmpty())                            // nur einmal
    }

    @Test
    fun frischeSendungVerdraengtWartenden() {
        val q = SignalBundle.RateQueue()
        val b = mapOf("a" to """{"t":"state"}""", "b" to """{"t":"state"}""")
        val t = q.park(b, q.supersede(b))
        q.supersede(mapOf("a" to """{"t":"state","mic":false}"""))
        assertEquals(setOf("b"), q.due(t, setOf("a", "b"), "me", true).keys)
    }

    @Test
    fun andereArtVerdraengtSchluesselNicht() {
        val q = SignalBundle.RateQueue()
        val k = mapOf("a" to """{"t":"fkey","n":3}""")
        val t = q.park(k, q.supersede(k))
        q.supersede(mapOf("a" to """{"t":"fkey-ack","n":1,"s":"x","ok":true}"""))      // ack/state an a: der fkey wartet weiter
        q.supersede(mapOf("a" to """{"t":"state"}"""))
        assertEquals(k, q.due(t, setOf("a"), "me", true))
    }

    @Test
    fun spaete429UeberschreibtNeuerenNicht() {
        val q = SignalBundle.RateQueue()
        val old = mapOf("a" to """{"t":"fkey","n":1}""", "b" to """{"t":"fkey","n":1}""")
        val s1 = q.supersede(old)                                                    // Sendung 1 unterwegs
        q.supersede(mapOf("a" to """{"t":"fkey","n":2}"""))                          // Sendung 2 an a, kommt an
        val t = q.park(old, s1)                                                      // erst jetzt 429 fuer Sendung 1
        assertEquals(setOf("b"), q.due(t, setOf("a", "b"), "me", true).keys)        // a bekommt n=1 nicht nachgeschickt
    }

    @Test
    fun abbruchBeiAnrufendeUndGegangenemZiel() {
        val q = SignalBundle.RateQueue()
        val x = mapOf("a" to """{"t":"fkey"}""", "gone" to """{"t":"fkey"}""", "me" to """{"t":"fkey"}""")
        val t = q.park(x, q.supersede(x))
        assertEquals(setOf("a"), q.due(t, setOf("a", "me"), "me", true).keys)        // gegangen/selbst fallen weg
        val y = mapOf("a" to """{"t":"fkey"}""")
        val t2 = q.park(y, q.supersede(y))
        assertTrue(q.due(t2, setOf("a"), "me", false).isEmpty())                      // Anruf zu Ende
        val t3 = q.park(y, q.supersede(y))
        q.clear()
        assertTrue(q.due(t3, setOf("a"), "me", true).isEmpty())
    }

    @Test
    fun nurSchluesselUndZustandWiederholbar() {
        val x = SignalBundle.resendable(mapOf("a" to """{"t":"fkey"}""", "b" to """{"t":"offer"}""", "c" to """{"t":"ice"}""", "d" to """{"t":"state"}"""))
        assertEquals(setOf("a", "d"), x.keys)
    }
}
