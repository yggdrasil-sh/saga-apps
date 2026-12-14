package io.github.yggdrasil_sh.saga.data

import io.github.yggdrasil_sh.saga.R
import io.github.yggdrasil_sh.saga.util.UiText
import io.github.yggdrasil_sh.saga.util.UiTextException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.IOException

/**
 * 3660: Ergebnis eines Kopplungs-Schritts. Neue Server antworten auf /app/pair mit 202 und warten auf das
 * "Zulassen" im Browser (Pending); ein alter Server liefert sofort das Token (Done).
 */
sealed interface PairStep {
    data class Done(val login: LoginResult) : PairStep
    /** [poll] ist ein Geheimnis (nie anzeigen, nie loggen); [intervalSec] Abstand der Nachfragen */
    class Pending(val poll: String, val intervalSec: Int, val expiresSec: Int? = null) : PairStep {
        override fun toString() = "Pending(interval=$intervalSec)"
    }
}

/** HTTP-Teil der Kopplung (POST app/pair, POST app/pair/poll) - ohne Anmeldung, an einen ausdruecklich genannten Server */
class PairHttp(private val api: ApiClient) {
    private val json = Json { ignoreUnknownKeys = true; coerceInputValues = true; explicitNulls = false; isLenient = true }

    suspend fun start(server: String, code: String, device: String, wantAppKey: Boolean, platform: String): PairStep =
        parse(api.request("POST", "app/pair", buildJsonObject {
            put("code", code)
            put("device", device)
            put("app_key", wantAppKey)
            put("platform", platform)
            put("confirm", true)
        }, base = server))

    suspend fun poll(server: String, poll: String): PairStep =
        parse(api.request("POST", "app/pair/poll", buildJsonObject { put("poll", poll) }, base = server))

    fun parse(body: String): PairStep {
        val o = try {
            json.parseToJsonElement(body) as? JsonObject
        } catch (_: Exception) {
            null
        }
        if (o?.get("pending")?.let { (it as? JsonPrimitive)?.booleanOrNull } == true) {
            val poll = (o["poll"] as? JsonPrimitive)?.contentOrNull
            val iv = (o["interval"] as? JsonPrimitive)?.intOrNull ?: PairWait.DEFAULT_INTERVAL
            // Poll-Antworten im Wartezustand tragen kein neues Geheimnis; Pending mit leerem poll = "weiter mit dem alten"
            val exp = (o["expires_in"] as? JsonPrimitive)?.intOrNull
            return PairStep.Pending(poll.orEmpty(), iv, exp)
        }
        return PairStep.Done(json.decodeFromString(LoginResult.serializer(), body))
    }
}

/**
 * 3660: Auf das "Zulassen" im Browser warten (Entscheidungslogik ohne Oberflaeche, mit Zeit von aussen testbar).
 * Alle `interval` s nachfragen, bis das Token kommt (Done), der Server ablehnt (403/409/410 -> ApiException mit dem
 * Server-Text) oder [MAX_WAIT_MS] vorbei sind. Abbruch der Coroutine beendet auch die laufende Anfrage.
 */
object PairWait {
    const val DEFAULT_INTERVAL = 2
    const val MAX_WAIT_MS = 90_000L

    /** Server-Text/Vorgaben begrenzen: nie schneller als jede Sekunde, nie traeger als alle 10 s */
    fun intervalMs(sec: Int): Long = sec.coerceIn(1, 10) * 1000L

    /** Frist ab der 202: expires_in des Servers (1..300 s), sonst 90 s */
    fun deadlineMs(expiresSec: Int?): Long = if (expiresSec != null && expiresSec > 0) expiresSec.coerceAtMost(300) * 1000L else MAX_WAIT_MS

    /**
     * [active] false = App im Hintergrund: das Nachfragen pausiert, die Frist laeuft weiter. Nach Fristende gibt es
     * keine Anfrage mehr (auch nicht nach der Rueckkehr).
     */
    suspend fun wait(
        first: PairStep.Pending,
        poll: suspend (String) -> PairStep,
        maxWaitMs: Long = deadlineMs(first.expiresSec),
        active: StateFlow<Boolean> = MutableStateFlow(true),
    ): LoginResult {
        var secret = first.poll
        var interval = intervalMs(first.intervalSec)
        val r: LoginResult? = withTimeoutOrNull(maxWaitMs) {
            var got: LoginResult? = null
            while (got == null) {
                active.first { it }
                delay(interval)
                active.first { it }                             // im Hintergrund waehrend der Wartezeit: erst nach der Rueckkehr fragen
                val step = try {
                    poll(secret)
                } catch (e: CancellationException) {
                    throw e
                } catch (e: ApiException) {
                    // kurze Stoerung des Servers (Begrenzer 429, 5xx) beendet das Warten nicht; alles andere schon
                    if (e.code == 429 || e.code in 500..599) continue
                    throw e
                } catch (_: IOException) {
                    continue                                    // Netz kurz weg - bis zum Ende der Frist weiter versuchen
                }
                when (step) {
                    is PairStep.Done -> got = step.login
                    is PairStep.Pending -> {
                        if (step.poll.isNotEmpty()) secret = step.poll
                        interval = intervalMs(step.intervalSec)
                    }
                }
            }
            got
        }
        return r ?: throw UiTextException(UiText.Res(R.string.pair_wait_timeout))
    }
}
