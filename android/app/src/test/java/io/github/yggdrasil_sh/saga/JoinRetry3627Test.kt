package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.call.CallRoom
import io.github.yggdrasil_sh.saga.data.ApiException
import io.github.yggdrasil_sh.saga.util.UiText
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/**
 * 3627 (Folge von 2785): /join mit 429 einmal nach retry_after wiederholen wie im Web (static/calls.js joinPost).
 * CallRoom.joinRetryWaitMs (Regeln) und CallRoom.joinRetrying (Ablauf; send/live/pause als Parameter, ohne echte Wartezeit).
 */
class JoinRetry3627Test {
    private fun e429(ra: String?) = ApiException(429, UiText.Raw("x"), if (ra == null) """{"error":"Zu viele"}""" else """{"error":"Zu viele","retry_after":$ra}""")

    @Test fun regeln() {
        assertEquals(2000L, CallRoom.joinRetryWaitMs(429, """{"retry_after":2}"""))
        assertEquals(15000L, CallRoom.joinRetryWaitMs(429, """{"retry_after":15}"""))
        assertNull(CallRoom.joinRetryWaitMs(429, """{"retry_after":20}"""))
        assertEquals(3000L, CallRoom.joinRetryWaitMs(429, null))
        assertEquals(3000L, CallRoom.joinRetryWaitMs(429, ""))
        assertEquals(3000L, CallRoom.joinRetryWaitMs(429, "<html>"))
        assertEquals(3000L, CallRoom.joinRetryWaitMs(429, """{}"""))
        assertEquals(3000L, CallRoom.joinRetryWaitMs(429, """{"retry_after":0}"""))
        assertEquals(3000L, CallRoom.joinRetryWaitMs(429, """{"retry_after":-5}"""))
        assertEquals(3000L, CallRoom.joinRetryWaitMs(429, """{"retry_after":"7"}"""))
        assertEquals(3000L, CallRoom.joinRetryWaitMs(429, """{"retry_after":true}"""))
        assertEquals(3000L, CallRoom.joinRetryWaitMs(429, """{"retry_after":null}"""))
        assertNull(CallRoom.joinRetryWaitMs(409, """{"retry_after":2}"""))
        assertNull(CallRoom.joinRetryWaitMs(500, null))
    }

    private class Run(val answers: List<Any>, val hangAfterPauses: Int? = null, val liveAtStart: Boolean = true) {
        var sends = 0
        var slept = 0L
        var pauses = 0
        val hints = ArrayList<Boolean>()
        fun go(): Any? = try {
            runBlocking {
                CallRoom.joinRetrying(
                    live = { liveAtStart && (hangAfterPauses?.let { pauses < it } ?: true) },
                    onWait = { hints.add(true) },
                    onGo = { hints.add(false) },
                    pause = { slept += it; pauses++ },
                ) { val a = answers[minOf(sends, answers.size - 1)]; sends++; if (a is ApiException) throw a else a }
            }
        } catch (e: ApiException) {
            e
        }
    }

    @Test fun mit2sEineWiederholungErfolg() {
        val r = Run(listOf(e429("2"), "ok"))
        assertEquals("ok", r.go())
        assertEquals(2, r.sends)
        assertEquals(2000L, r.slept)
        assertEquals(listOf(true, false), r.hints)
    }

    @Test fun mit20sSofortFehler() {
        val r = Run(listOf(e429("20"), "ok"))
        assertTrue(r.go() is ApiException)
        assertEquals(1, r.sends)
        assertEquals(0L, r.slept)
        assertTrue(r.hints.isEmpty())
    }

    @Test fun ohneWert3s() {
        val r = Run(listOf(e429(null), "ok"))
        assertEquals("ok", r.go())
        assertEquals(2, r.sends)
        assertEquals(3000L, r.slept)
    }

    @Test fun auflegenInWartezeitKeineWiederholung() {
        val r = Run(listOf(e429("2"), "ok"), hangAfterPauses = 3)
        assertNull(r.go())
        assertEquals(1, r.sends)
        assertTrue(r.slept < 2000L)
    }

    @Test fun auflegenGenauAmEndeKeineWiederholung() {
        val r = Run(listOf(e429("2"), "ok"), hangAfterPauses = 8)
        assertNull(r.go())
        assertEquals(1, r.sends)
    }

    @Test fun zweites429IstFehlerKeineDritteAnfrage() {
        val r = Run(listOf(e429("2"), e429("2"), "ok"))
        val x = r.go()
        assertTrue(x is ApiException && x.code == 429)
        assertEquals(2, r.sends)
    }

    @Test fun andereFehlerNieWiederholen() {
        val r = Run(listOf(ApiException(409, UiText.Raw("x"), """{"join_block":"full"}"""), "ok"))
        val x = r.go()
        assertTrue(x is ApiException && x.code == 409)
        assertEquals(1, r.sends)
    }

    @Test fun schonAufgelegtBei429FehlerDurchreichen() {
        val r = Run(listOf(e429("2"), "ok"), liveAtStart = false)
        assertTrue(r.go() is ApiException)
        assertEquals(1, r.sends)
        assertTrue(r.hints.isEmpty())
    }

    @Test fun erfolgGleichEineAnfrage() {
        val r = Run(listOf("ok"))
        assertEquals("ok", r.go())
        assertEquals(1, r.sends)
        if (r.hints.isNotEmpty()) fail("kein Hinweis")
    }
}
