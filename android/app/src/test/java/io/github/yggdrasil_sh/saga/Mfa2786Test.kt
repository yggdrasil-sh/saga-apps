package io.github.yggdrasil_sh.saga

import com.sun.net.httpserver.HttpServer
import io.github.yggdrasil_sh.saga.call.SignalBundle
import io.github.yggdrasil_sh.saga.data.ApiClient
import io.github.yggdrasil_sh.saga.data.ApiException
import io.github.yggdrasil_sh.saga.data.MemorySecretStore
import io.github.yggdrasil_sh.saga.data.Mfa
import io.github.yggdrasil_sh.saga.data.MfaGate
import io.github.yggdrasil_sh.saga.data.MfaInfo
import io.github.yggdrasil_sh.saga.data.SecureStore
import io.github.yggdrasil_sh.saga.live.LivePolicy
import io.github.yggdrasil_sh.saga.push.StreamAfter
import io.github.yggdrasil_sh.saga.push.StreamClose
import io.github.yggdrasil_sh.saga.util.UiText
import io.github.yggdrasil_sh.saga.data.TaskQueue
import io.github.yggdrasil_sh.saga.db.DbStore
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.InetSocketAddress
import java.util.concurrent.atomic.AtomicInteger

/** 2786 (strenge Sperre: zweiter Faktor verlangt) und 2790 (Chat-Schluessel nach abgelehntem /app/resume) */
class Mfa2786Test {
    private val mfaBody = """{"error":"Second factor required","code":"mfa_setup_required","mfa_setup":true,"url":"https://saga.example.org/security"}"""

    // ---------------------------------------------------------------- reine Logik

    @Test
    fun erkennung() {
        assertTrue(Mfa.isRequired(403, mfaBody))
        assertTrue(Mfa.isRequired(403, """{"error":"x","mfa_setup":true}"""))         // aeltere Server (2710)
        assertFalse(Mfa.isRequired(403, """{"error":"forbidden"}"""))
        assertFalse(Mfa.isRequired(401, mfaBody))
        assertFalse(Mfa.isRequired(403, ""))
        assertFalse(Mfa.isRequired(403, "kein json"))
        val e = ApiException(403, UiText.Raw("x"), mfaBody)
        assertTrue(e.mfa); assertFalse(e.forbidden)
        val f = ApiException(403, UiText.Raw("x"), """{"error":"forbidden"}""")
        assertFalse(f.mfa); assertTrue(f.forbidden)
        val p = Mfa.parse(mfaBody)
        assertEquals("Second factor required", p.text)
        assertEquals("https://saga.example.org/security", p.url)
    }

    @Test
    fun einrichtungsadresse() {
        val s = "https://saga.example.org"
        assertEquals("https://saga.example.org/security?user=anna", Mfa.setupUrl(s, "https://saga.example.org/security", "anna"))
        assertEquals("https://saga.example.org/security", Mfa.setupUrl(s, "https://saga.example.org/security", null))
        // fremde Adresse aus einer Antwort wird nie geoeffnet
        assertEquals("https://saga.example.org/security?user=a%20b", Mfa.setupUrl(s, "https://boese.example.net/x", "a b"))
        assertEquals("https://saga.example.org/security", Mfa.setupUrl(s, null, ""))
        assertEquals("anna", Mfa.userOf("uid:anna")); assertNull(Mfa.userOf("legacy:anna"))
        assertTrue(Mfa.allowedPath("app/resume")); assertTrue(Mfa.allowedPath("/app/forget")); assertFalse(Mfa.allowedPath("api/notes"))
    }

    @Test
    fun gateBehaeltAngaben() {
        val g = MfaGate()
        assertTrue(g.trip(MfaInfo("t", "u")))
        assertFalse(g.trip(MfaInfo()))                                  // WebSocket 4430 ohne Angaben ueberschreibt nichts
        assertEquals(MfaInfo("t", "u"), g.info.value)
        assertTrue(g.clear()); assertFalse(g.active)
    }

    // ---------------------------------------------------------------- keine Schleife, nichts wiederholen

    @Test
    fun signalWarteschlangeWiederholtMfaNie() {
        assertEquals(SignalBundle.Fail.DROP_ALL, SignalBundle.failure(403, mfaBody))
        assertEquals(SignalBundle.Fail.NONE, SignalBundle.failure(403, """{"error":"forbidden"}"""))   // wie bisher: kein Wiederholen
        assertEquals(SignalBundle.Fail.RATE_RETRY, SignalBundle.failure(429, """{"retry_after":1}"""))
        assertEquals(SignalBundle.Fail.RESEND_AFTER_ROSTER, SignalBundle.failure(400, ""))
        // Schleife simulieren: jede Antwort 403 mfa -> hoechstens ein Versuch, danach ist die Warteschlange leer
        val q = SignalBundle.RateQueue()
        val bodies = mapOf("d1" to """{"t":"fkey"}""", "d2" to """{"t":"state"}""")
        var sends = 0
        var tried = 0
        var pending: Map<String, String> = bodies
        while (pending.isNotEmpty() && sends < 50) {
            sends++
            val since = q.supersede(pending)
            pending = emptyMap()
            when (SignalBundle.failure(403, mfaBody)) {
                SignalBundle.Fail.DROP_ALL -> q.clear()
                SignalBundle.Fail.RATE_RETRY -> {
                    val tok = q.park(bodies, since)
                    if (SignalBundle.rateDelayMs(null, tried++, 0.0) != null) pending = q.due(tok, setOf("d1", "d2"), "me", true)
                }
                else -> {}
            }
        }
        assertEquals(1, sends)
        assertTrue(q.due(1L, setOf("d1", "d2"), "me", true).isEmpty())
    }

    @Test
    fun websocketUndLiveKanalWiederVerbindenNicht() {
        assertEquals(StreamAfter.STOP_MFA, StreamClose.after(Mfa.WS_CLOSE))
        assertEquals(4430, Mfa.WS_CLOSE)
        assertNull(LivePolicy.afterBye("mfa"))
    }

    // ---------------------------------------------------------------- ApiClient ueber echtes HTTP

    private class Srv(val http: HttpServer, val hits: MutableList<String>) {
        val base get() = "http://127.0.0.1:${http.address.port}"
    }

    private inline fun <T> withServer(noinline handler: (path: String) -> Pair<Int, String>, body: (Srv) -> T): T {
        val hits = java.util.Collections.synchronizedList(ArrayList<String>())
        val http = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        http.createContext("/") { ex ->
            hits += ex.requestURI.path
            val (code, text) = handler(ex.requestURI.path)
            val b = text.toByteArray()
            ex.responseHeaders.add("Content-Type", "application/json")
            ex.sendResponseHeaders(code, b.size.toLong())
            ex.responseBody.use { it.write(b) }
        }
        http.start()
        try {
            return body(Srv(http, hits))
        } finally {
            http.stop(0)
        }
    }

    @Test
    fun resumeMitMfaBehaeltSchluesselUndMeldetNichtAb() = runBlocking {
        val resume = AtomicInteger(0)
        var open = true
        withServer({ p ->
            when {
                p == "/app/resume" -> { resume.incrementAndGet(); if (open) 403 to mfaBody else 200 to """{"name":"anna"}""" }
                else -> 401 to """{"error":"unauthorized"}"""
            }
        }) { s ->
            val sec = SecureStore(MemorySecretStore())
            sec.setCredentials(s.base, "hkd_ALT", "hk_ALT")
            val gate = MfaGate()
            var lost = 0
            val api = ApiClient({ s.base }, sec, { lost++ }, "T/1", onMfa = { gate.trip(it) }, mfaBlocked = { gate.info.value })
            try {
                api.get("api/notes"); org.junit.Assert.fail()
            } catch (e: ApiException) {
                assertEquals(403, e.code); assertTrue(e.mfa)
            }
            // nichts geloescht, nicht abgemeldet
            assertEquals("hkd_ALT", sec.deviceTokenFor(s.base)); assertEquals("hk_ALT", sec.appKeyFor(s.base)); assertEquals(s.base, sec.tokenServer)
            assertEquals(0, lost)
            assertEquals("https://saga.example.org/security", gate.info.value?.url)
            // Sperre: weitere Anfragen gehen nicht mehr ins Netz (keine Schleife, keine Wiederholung)
            val before = s.hits.size
            repeat(20) { try { api.get("api/notes") } catch (e: ApiException) { assertTrue(e.mfa) } }
            assertEquals(before, s.hits.size)
            assertEquals(1, resume.get())
            // /app/resume ist erlaubt: noch offen -> bleibt, nichts geloescht
            assertEquals(ApiClient.Resume.MFA, api.resumeNow())
            assertEquals("hkd_ALT", sec.deviceToken); assertEquals(0, lost)
            // Pflicht erfuellt: 200 -> OK
            open = false
            assertEquals(ApiClient.Resume.OK, api.resumeNow())
            assertEquals("hkd_ALT", sec.deviceToken)
        }
        Unit
    }

    @Test
    fun resumeAbgelehntOhneMfaLoeschtWieBisher() = runBlocking {
        for (code in listOf(401, 403)) {
            withServer({ p -> if (p == "/app/resume") code to """{"error":"nope"}""" else 401 to "{}" }) { s ->
                val sec = SecureStore(MemorySecretStore())
                sec.setCredentials(s.base, "hkd_ALT", "hk_ALT")
                var lost = 0
                val api = ApiClient({ s.base }, sec, { lost++ }, "T/1", onMfa = { error("kein MFA") })
                try { api.get("api/notes") } catch (_: ApiException) {}
                assertNull(sec.deviceToken); assertNull(sec.tokenServer); assertEquals(1, lost)
            }
        }
    }

    /** Offline-Warteschlangen (Aufgaben, Datenbank-Werte) verwerfen bei 403 mfa_setup_required nichts - nach der Einrichtung nachholen */
    @Test
    fun warteschlangenBehaltenBeiMfa() = runBlocking {
        val dir = java.nio.file.Files.createTempDirectory("mfa2786").toFile()
        try {
            var locked = true
            val sent = ArrayList<String>()
            val call: suspend (String, String, JsonElement?) -> String = { m, p, _ ->
                if (locked) throw ApiException(403, UiText.Raw("x"), mfaBody)
                sent.add("$m $p"); "{}"
            }
            val q = TaskQueue({ dir }, { m, p, b -> call(m, p, b) })
            q.put("t:7", true)
            val r = q.flush()
            assertEquals(0, r.dropped); assertEquals(1, r.kept); assertTrue(q.pending.value.containsKey("t:7"))
            val db = DbStore(dir, { "srv|anna" }, call)
            assertEquals(DbStore.Saved.QUEUED, db.setProp(1, "status", JsonPrimitive("done")))
            db.flush()
            assertTrue(db.pending.value.containsKey(1L))
            locked = false
            assertEquals(1, q.flush().sent); db.flush()
            assertTrue(q.pending.value.isEmpty()); assertTrue(db.pending.value.isEmpty())
            assertEquals(listOf("PATCH api/tasks/7", "PATCH api/notes/1"), sent)
        } finally {
            dir.deleteRecursively()
        }
    }
}
