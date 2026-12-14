package io.github.yggdrasil_sh.saga

import com.sun.net.httpserver.HttpServer
import io.github.yggdrasil_sh.saga.auth.PairTarget
import io.github.yggdrasil_sh.saga.data.AccountKey
import io.github.yggdrasil_sh.saga.data.ApiClient
import io.github.yggdrasil_sh.saga.data.ApiException
import io.github.yggdrasil_sh.saga.data.AuthApi
import io.github.yggdrasil_sh.saga.data.AuthSession
import io.github.yggdrasil_sh.saga.data.LoginResult
import io.github.yggdrasil_sh.saga.data.MemorySecretStore
import io.github.yggdrasil_sh.saga.data.PairHttp
import io.github.yggdrasil_sh.saga.data.PairStep
import io.github.yggdrasil_sh.saga.data.PairWait
import io.github.yggdrasil_sh.saga.data.SecureStore
import io.github.yggdrasil_sh.saga.data.ServerSettings
import io.github.yggdrasil_sh.saga.util.UiText
import io.github.yggdrasil_sh.saga.util.UiTextException
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.net.InetSocketAddress

/**
 * 3660: QR-Kopplung wartet auf "Zulassen" im Browser. Entscheidungslogik (PairWait/AuthSession.pair) mit virtueller
 * Zeit und Attrappen, Anfragen/Antworten (PairHttp) ueber echtes HTTP gegen einen Attrappen-Server nach SPEC-3660.
 */
@OptIn(kotlinx.coroutines.ExperimentalCoroutinesApi::class)
class Pair3660Test {
    private val code = "AbCdEfGhIjKlMnOpQrStUvWx_-12"
    private val srv = "https://neu.example.org"

    private class Settings : ServerSettings {
        override val server = MutableStateFlow("")
        override val account = MutableStateFlow("")
        override val accountKey = MutableStateFlow("")
        override suspend fun setServer(value: String) { server.value = value }
        override suspend fun setAccount(value: String) { account.value = value }
        override suspend fun setAccountKey(value: String) { accountKey.value = value }
        override suspend fun clearRecent() {}
    }

    /** Attrappe: zuerst `start`, dann nacheinander die Antworten aus `polls` (Exception = werfen) */
    private class Api(val start: PairStep, val polls: MutableList<Any>) : AuthApi {
        var pollCount = 0
        var startCount = 0
        val pollSecrets = ArrayList<String>()
        override suspend fun pair(server: String, code: String, device: String, wantAppKey: Boolean): PairStep { startCount++; return start }
        override suspend fun pairPoll(server: String, poll: String): PairStep {
            pollCount++
            pollSecrets += poll
            val n = if (polls.size > 1) polls.removeAt(0) else polls[0]
            if (n is Exception) throw n
            return n as PairStep
        }
        override suspend fun exchange(server: String, code: String, verifier: String, device: String, wantAppKey: Boolean) = throw UnsupportedOperationException()
        override suspend fun forget(server: String, deviceToken: String) {}
        override suspend fun username(server: String): String? = "u-neu"
    }

    private val ok = PairStep.Done(LoginResult(ok = true, name = "Mia", deviceToken = "hkd_NEU", appKey = "hk_NEU"))
    private fun pending(poll: String = "poll1", iv: Int = 2) = PairStep.Pending(poll, iv)
    private fun err(code: Int, text: String) = ApiException(code, UiText.Raw(text))

    private fun session(api: AuthApi, s: Settings = Settings(), sec: SecureStore = SecureStore(MemorySecretStore())) =
        AuthSession(s, sec, api, "Pixel", false, io = Dispatchers.Unconfined, clearLocal = {})

    // ------------------------------------------------------------------ Entscheidungslogik

    @Test
    fun pending_dann_200_nimmt_token_wie_bisher() = runTest {
        val s = Settings(); val sec = SecureStore(MemorySecretStore())
        val api = Api(pending(), mutableListOf(pending(), ok))
        var waiting = 0; var approved = 0
        session(api, s, sec).pair(PairTarget(srv, code), onWaiting = { waiting++ }, onApproved = { approved++ })
        assertEquals(1, waiting); assertEquals(1, approved)
        assertEquals(2, api.pollCount)
        assertEquals(4000L, testScheduler.currentTime)         // 2 Nachfragen im Abstand von 2 s
        assertEquals(srv, s.server.value)
        assertEquals("Mia", s.account.value)
        assertEquals("hkd_NEU", sec.deviceTokenFor(srv))
        assertEquals("hk_NEU", sec.appKeyFor(srv))
        assertEquals(AccountKey.uid("u-neu"), s.accountKey.value)
    }

    @Test
    fun poll_geheimnis_geht_in_jede_nachfrage_und_kann_wechseln() = runTest {
        val api = Api(pending("A"), mutableListOf(pending(""), pending("B"), ok))
        session(api).pair(PairTarget(srv, code))
        assertEquals(listOf("A", "A", "B"), api.pollSecrets)
    }

    @Test
    fun alter_server_sofort_200_ohne_warten() = runTest {
        val s = Settings(); val sec = SecureStore(MemorySecretStore())
        val api = Api(ok, mutableListOf())
        var waiting = 0
        session(api, s, sec).pair(PairTarget(srv, code), onWaiting = { waiting++ })
        assertEquals(0, waiting); assertEquals(0, api.pollCount)
        assertEquals(0L, testScheduler.currentTime)
        assertEquals("hkd_NEU", sec.deviceTokenFor(srv))
    }

    private suspend fun assertFailsWith(code: Int, text: String, api: Api, s: Settings = Settings(), sec: SecureStore = SecureStore(MemorySecretStore())) {
        try {
            session(api, s, sec).pair(PairTarget(srv, this.code))
            fail("Fehler erwartet")
        } catch (e: ApiException) {
            assertEquals(code, e.code)
            assertEquals(UiText.Raw(text), e.text)               // Text des Servers bleibt erhalten
        }
        assertEquals("nichts uebernommen", "", s.server.value)
        assertNull(sec.deviceTokenFor(srv))
    }

    @Test fun abgelehnt_403_zeigt_servertext() = runTest { assertFailsWith(403, "Im Browser abgelehnt.", Api(pending(), mutableListOf(pending(), err(403, "Im Browser abgelehnt.")))) }
    @Test fun konflikt_409_zeigt_servertext() = runTest { assertFailsWith(409, "Zwei Geraete", Api(pending(), mutableListOf(err(409, "Zwei Geraete")))) }
    @Test fun abgelaufen_410_zeigt_servertext() = runTest { assertFailsWith(410, "Code abgelaufen", Api(pending(), mutableListOf(err(410, "Code abgelaufen")))) }
    @Test fun alte_app_426_beim_start_zeigt_servertext() = runTest {
        val api = Api(pending(), mutableListOf())
        val failing = object : AuthApi by api {
            override suspend fun pair(server: String, code: String, device: String, wantAppKey: Boolean): PairStep = throw err(426, "Bitte die App aktualisieren")
        }
        try {
            session(failing).pair(PairTarget(srv, code))
            fail()
        } catch (e: ApiException) {
            assertEquals(426, e.code); assertEquals(UiText.Raw("Bitte die App aktualisieren"), e.text)
        }
        assertEquals(0, api.pollCount)
    }

    @Test
    fun zeitueberschreitung_nach_90_s_ohne_token() = runTest {
        val s = Settings(); val sec = SecureStore(MemorySecretStore())
        val api = Api(pending(), mutableListOf(pending()))      // bleibt ewig wartend
        try {
            session(api, s, sec).pair(PairTarget(srv, code))
            fail("Zeitueberschreitung erwartet")
        } catch (e: UiTextException) {
            assertEquals(UiText.Res(R.string.pair_wait_timeout), e.text)
        }
        assertEquals(90_000L, testScheduler.currentTime)
        assertEquals(44, api.pollCount)                          // 2 s, 4 s ... 88 s
        assertEquals("", s.server.value)
        assertNull(sec.deviceTokenFor(srv))
    }

    @Test
    fun abbruch_beendet_das_nachfragen() = runTest {
        val api = Api(pending(), mutableListOf(pending()))
        val job = launch(start = CoroutineStart.UNDISPATCHED) { session(api).pair(PairTarget(srv, code)) }
        advanceTimeBy(5_000); runCurrent()
        assertEquals(2, api.pollCount)                           // 2 s und 4 s
        assertTrue(job.isActive)
        job.cancel()
        advanceTimeBy(60_000); runCurrent()
        assertEquals("kein Polling-Leck nach dem Abbruch", 2, api.pollCount)
        assertTrue(job.isCancelled)
    }

    @Test
    fun kurze_stoerung_429_5xx_netz_beendet_das_warten_nicht() = runTest {
        val api = Api(pending(), mutableListOf(err(429, "zu schnell"), err(503, "kurz weg"), java.io.IOException("Netz"), ok))
        session(api).pair(PairTarget(srv, code))
        assertEquals(4, api.pollCount)
    }

    @Test
    fun ungueltiges_poll_401_bricht_ab() = runTest { assertFailsWith(401, "ungueltig", Api(pending(), mutableListOf(err(401, "ungueltig")))) }

    @Test
    fun intervall_wird_begrenzt() {
        assertEquals(1000L, PairWait.intervalMs(0))
        assertEquals(2000L, PairWait.intervalMs(2))
        assertEquals(10_000L, PairWait.intervalMs(600))
    }

    // ------------------------------------------------------------------ Pause im Hintergrund (3660, Entscheidung 10:55)

    @Test
    fun pause_dann_fortsetzung_dann_200_wird_uebernommen() = runTest {
        val s = Settings(); val sec = SecureStore(MemorySecretStore())
        val api = Api(pending(), mutableListOf(pending(), ok))
        val active = MutableStateFlow(true)
        val job = launch(start = CoroutineStart.UNDISPATCHED) { session(api, s, sec).pair(PairTarget(srv, code), active = active) }
        advanceTimeBy(2_500); runCurrent()
        assertEquals(1, api.pollCount)
        active.value = false                                   // App im Hintergrund
        advanceTimeBy(30_000); runCurrent()
        assertEquals("pausiert: keine Anfrage im Hintergrund", 1, api.pollCount)
        assertTrue(job.isActive)
        active.value = true                                    // Rueckkehr, Frist (90 s) laeuft noch
        advanceTimeBy(2_500); runCurrent()
        assertEquals(2, api.pollCount)
        assertTrue(job.isCompleted && !job.isCancelled)
        assertEquals("hkd_NEU", sec.deviceTokenFor(srv))
    }

    @Test
    fun pause_ueber_das_fristende_hinaus_dann_zeitueberschreitung_ohne_poll() = runTest {
        val s = Settings(); val sec = SecureStore(MemorySecretStore())
        val api = Api(pending(), mutableListOf(pending()))
        val active = MutableStateFlow(true)
        var err: Throwable? = null
        val job = launch(start = CoroutineStart.UNDISPATCHED) {
            try { session(api, s, sec).pair(PairTarget(srv, code), active = active) } catch (e: Throwable) { err = e }
        }
        advanceTimeBy(2_500); runCurrent()
        active.value = false
        advanceTimeBy(100_000); runCurrent()                   // Frist (90 s) vorbei, waehrend pausiert
        assertTrue(job.isCompleted)
        assertEquals(UiText.Res(R.string.pair_wait_timeout), (err as UiTextException).text)
        val n = api.pollCount
        active.value = true                                    // Rueckkehr nach Fristende
        advanceTimeBy(60_000); runCurrent()
        assertEquals("kein Poll nach Fristende", n, api.pollCount)
        assertNull(sec.deviceTokenFor(srv))
    }

    @Test
    fun expires_in_bestimmt_die_frist() = runTest {
        val api = Api(PairStep.Pending("p", 2, 30), mutableListOf(pending()))
        try { session(api).pair(PairTarget(srv, code)); fail() } catch (e: UiTextException) {}
        assertEquals(30_000L, testScheduler.currentTime)
        assertEquals(14, api.pollCount)                  // 2 s ... 28 s
        assertEquals(90_000L, PairWait.deadlineMs(null))
        assertEquals(90_000L, PairWait.deadlineMs(0))
        assertEquals(300_000L, PairWait.deadlineMs(100_000))
    }

    @Test
    fun parse_liest_expires_in() {
        val h = PairHttp(ApiClient({ "http://127.0.0.1" }, SecureStore(MemorySecretStore()), {}, "T/1"))
        assertEquals(45, (h.parse("""{"pending":true,"poll":"x","interval":2,"expires_in":45}""") as PairStep.Pending).expiresSec)
        assertNull((h.parse("""{"pending":true,"interval":2}""") as PairStep.Pending).expiresSec)
    }

    // ------------------------------------------------------------------ HTTP gegen Attrappen-Server (SPEC-3660)

    private class Req(val path: String, val body: JsonObject)

    private inline fun <T> withServer(crossinline handler: (Req) -> Pair<Int, String>, body: (String) -> T): T {
        val http = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        http.createContext("/") { ex ->
            val b = ex.requestBody.readBytes().decodeToString()
            val (c, t) = handler(Req(ex.requestURI.path, Json.parseToJsonElement(b).jsonObject))
            val out = t.toByteArray()
            ex.responseHeaders.add("Content-Type", "application/json")
            ex.sendResponseHeaders(c, out.size.toLong())
            ex.responseBody.use { it.write(out) }
        }
        http.start()
        try { return body("http://127.0.0.1:${http.address.port}") } finally { http.stop(0) }
    }

    private fun pairHttp(base: String) = PairHttp(ApiClient({ base }, SecureStore(MemorySecretStore()), {}, "SagaTest/1.0"))

    @Test
    fun anfrage_sendet_confirm_und_platform_und_202_wird_pending() = runBlocking {
        val seen = ArrayList<Req>()
        withServer({ r ->
            seen += r
            202 to """{"pending":true,"poll":"geheim","interval":3,"expires_in":90,"message":"Bitte im Browser bestätigen"}"""
        }) { base ->
            val st = pairHttp(base).start(base, code, "Pixel", true, "android")
            assertTrue(st is PairStep.Pending)
            st as PairStep.Pending
            assertEquals("geheim", st.poll); assertEquals(3, st.intervalSec)
        }
        val b = seen.single().body
        assertEquals("/app/pair", seen.single().path)
        assertTrue(b["confirm"]!!.jsonPrimitive.boolean)
        assertEquals("android", b["platform"]!!.jsonPrimitive.content)
        assertEquals("Pixel", b["device"]!!.jsonPrimitive.content)
        assertEquals(code, b["code"]!!.jsonPrimitive.content)
    }

    @Test
    fun alter_server_200_wird_done() = runBlocking {
        withServer({ 200 to """{"ok":true,"name":"Mia","server":"x","device_token":"hkd_A","app_key":"hk_A","extra":1}""" }) { base ->
            val st = pairHttp(base).start(base, code, "Pixel", true, "android")
            assertTrue(st is PairStep.Done)
            assertEquals("hkd_A", (st as PairStep.Done).login.deviceToken)
        }
    }

    @Test
    fun poll_wartend_200_und_fehlercodes_ueber_http() = runBlocking {
        val seen = ArrayList<Req>()
        val answers = mutableListOf(
            202 to """{"pending":true,"interval":2}""",
            200 to """{"ok":true,"name":"Mia","device_token":"hkd_A","app_key":"hk_A"}""",
            403 to """{"error":"Im Browser abgelehnt.","denied":true}""",
            409 to """{"error":"Zwei Geräte haben diesen Code gescannt","conflict":true}""",
            410 to """{"error":"Code abgelaufen","expired":true}""",
            426 to """{"error":"App aktualisieren","upgrade":true}""",
        )
        withServer({ r -> seen += r; answers.removeAt(0) }) { base ->
            val h = pairHttp(base)
            val w = h.poll(base, "geheim")
            assertTrue(w is PairStep.Pending); assertEquals("", (w as PairStep.Pending).poll)
            assertEquals("hkd_A", (h.poll(base, "geheim") as PairStep.Done).login.deviceToken)
            for ((c, t) in listOf(403 to "Im Browser abgelehnt.", 409 to "Zwei Geräte haben diesen Code gescannt", 410 to "Code abgelaufen", 426 to "App aktualisieren")) {
                try { h.poll(base, "geheim"); fail("$c") } catch (e: ApiException) { assertEquals(c, e.code); assertEquals(UiText.Raw(t), e.text) }
            }
        }
        assertTrue(seen.all { it.path == "/app/pair/poll" && it.body["poll"]!!.jsonPrimitive.content == "geheim" })
    }

    @Test
    fun ende_zu_ende_http_202_poll_200_wie_bisher() = runBlocking {
        var polls = 0
        withServer({ r ->
            if (r.path == "/app/pair") 202 to """{"pending":true,"poll":"p","interval":1,"expires_in":90}"""
            else if (++polls < 2) 202 to """{"pending":true,"interval":1}"""
            else 200 to """{"ok":true,"name":"Mia","device_token":"hkd_H","app_key":"hk_H"}"""
        }) { base ->
            val h = pairHttp(base)
            val api = object : AuthApi {
                override suspend fun pair(server: String, code: String, device: String, wantAppKey: Boolean) = h.start(server, code, device, wantAppKey, "android")
                override suspend fun pairPoll(server: String, poll: String) = h.poll(server, poll)
                override suspend fun exchange(server: String, code: String, verifier: String, device: String, wantAppKey: Boolean) = throw UnsupportedOperationException()
                override suspend fun forget(server: String, deviceToken: String) {}
                override suspend fun username(server: String): String? = "u"
            }
            val sec = SecureStore(MemorySecretStore())
            AuthSession(Settings(), sec, api, "Pixel", true, io = Dispatchers.Unconfined, clearLocal = {}).pair(PairTarget(base, code))
            assertEquals("hkd_H", sec.deviceTokenFor(base))
        }
        assertEquals(2, polls)
    }
}
