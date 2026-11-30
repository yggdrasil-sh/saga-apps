package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.call.CallRoom
import io.github.yggdrasil_sh.saga.call.CallRoom.PreStep
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Bugs-DB 2433 (Android, analog Web 3b54e1f0): Signal eines Geraets ohne Verbindung legte in incoming() sofort einen Link
 * an (rs.links[dev], draining), bevor entschluesselt war. Jetzt entscheidet [CallRoom.preStep] nach dem Oeffnen: nur ein
 * Angebot legt eine Verbindung an (PreStep.Link); sonst bleibt der Raum ohne Verbindung (Fail/Wait).
 */
class CallPreOffer2433Test {
    private fun sig(t: String, vararg more: Pair<String, String>) =
        JsonObject(mapOf("t" to JsonPrimitive(t)) + more.associate { it.first to JsonPrimitive(it.second) })

    @Test fun nichtEntschluesselbaresSignalLegtKeineVerbindungAn() {
        assertEquals(PreStep.Fail, CallRoom.preStep(emptyList(), listOf(null)))
        // ein kaputtes unter guten genuegt (wie handle(null) -> securityFail)
        assertEquals(PreStep.Fail, CallRoom.preStep(emptyList(), listOf(sig("offer"), null)))
        // auch mit wartenden Signalen: keine Verbindung
        assertEquals(PreStep.Fail, CallRoom.preStep(listOf(sig("ice")), listOf(null)))
    }

    @Test fun dtmfSvcJoinUndMuellVorDemAngebotLegenNichtsAn() {
        for (t in listOf("dtmf", "svc-join", "", "xyz")) {
            val st = CallRoom.preStep(emptyList(), listOf(sig(t)))
            assertEquals("t=$t", PreStep.Wait(emptyList()), st)
        }
        // Signal ohne Typ
        assertEquals(PreStep.Wait(emptyList()), CallRoom.preStep(emptyList(), listOf(JsonObject(emptyMap()))))
    }

    @Test fun iceUndStateWartenAufDasAngebot() {
        val a = sig("ice", "c" to "1")
        val b = sig("state")
        val st = CallRoom.preStep(emptyList(), listOf(a, sig("dtmf"), b)) as PreStep.Wait
        assertEquals(listOf(a, b), st.keep)
    }

    @Test fun wartendeBegrenztAufAchtzig() {
        val many = List(100) { sig("ice", "n" to "$it") }
        val st = CallRoom.preStep(emptyList(), many) as PreStep.Wait
        assertEquals(CallRoom.PRE_MAX, st.keep.size)
        assertEquals(many.last(), st.keep.last())
        assertEquals(many[20], st.keep.first())
    }

    @Test fun angebotLegtVerbindungAnInReihenfolge() {
        val early = sig("ice", "c" to "0")
        val offer = sig("offer")
        val late = sig("ice", "c" to "1")
        val st = CallRoom.preStep(listOf(early), listOf(sig("svc-join"), offer, late)) as PreStep.Link
        assertEquals(listOf(early, offer, late), st.all)
        assertTrue(st.all.none { (it["t"] as JsonPrimitive).content == "svc-join" })
    }

    @Test fun angebotKommtSpaeterNachWartendenSignalen() {
        val ice = sig("ice")
        val w = CallRoom.preStep(emptyList(), listOf(ice)) as PreStep.Wait
        val st = CallRoom.preStep(w.keep, listOf(sig("offer"))) as PreStep.Link
        assertEquals(2, st.all.size)
        assertEquals(ice, st.all.first())
    }
}
