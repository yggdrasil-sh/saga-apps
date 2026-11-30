package io.github.yggdrasil_sh.saga.call

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * 2.5 (Fund 9.11.) Raum-Signal-Buendel (POST /api/calls/{id}/signal mit Zielliste): neuere Server verwerfen veraltete
 * Ziele einzeln ({ok, n, dropped}) - dann Teilnehmerliste neu holen (hoechstens alle 2 s); aeltere lehnen das ganze
 * Buendel mit 400 ab - fkey/state dann nach der naechsten Liste an die verbliebenen Ziele erneut senden
 * (APP-API "Uebergabe"). Rein, ohne Android (Unit-Tests).
 */
object SignalBundle {
    const val PULL_MS = 2000L

    /** Nachsende-Runden nach 400 je Aenderung der Liste - lehnt der Server ein Ziel der Liste dauerhaft ab: Abbruch */
    const val RETRY_MAX = 3

    sealed class Reply {
        data class Ok(val dropped: List<String>) : Reply()
        object Rejected : Reply()
        object Gone : Reply()
        object Other : Reply()
    }

    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    private fun obj(s: String?): JsonObject? = try {
        s?.takeIf { it.isNotBlank() }?.let { json.parseToJsonElement(it) as? JsonObject }
    } catch (_: Exception) {
        null
    }

    /** Antwort auf ein Buendel: code null = Netzfehler */
    fun reply(code: Int?, body: String?): Reply = when {
        code == null -> Reply.Other
        code in 200..299 -> Reply.Ok(
            (obj(body)?.get("dropped") as? JsonArray).orEmpty()
                .mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content?.takeIf { d -> d.isNotEmpty() } },
        )
        code == 400 -> Reply.Rejected
        code == 409 -> Reply.Gone
        else -> Reply.Other
    }

    /** Art eines Signal-Klartexts ("t"); null = kein JSON */
    fun type(body: String): String? = (obj(body)?.get("t") as? JsonPrimitive)?.takeIf { it.isString }?.content

    /** Nach einem 400 erneut senden? Nur Schluessel und Zustand */
    fun resendable(bodies: Map<String, String>): Map<String, String> = bodies.filterValues { type(it) == "fkey" || type(it) == "state" }

    /** Auf die aktuelle Liste beschraenken (gegangene Geraete fallen weg, nie an sich selbst) */
    fun targets(bodies: Map<String, String>, live: Set<String>, here: String): Map<String, String> =
        bodies.filterKeys { it in live && it != here }

    /** Liste neu holen erlaubt? (last = letzter Abruf, 0 = noch nie) */
    fun pullDue(last: Long, now: Long): Boolean = last == 0L || now - last >= PULL_MS

    // ---- 2437: 429 (Ratenbegrenzung) auf /signal - fkey/state spaeter erneut senden, statt still zu verlieren

    /** Wiederholungen nach 429 je Sendung (danach aufgeben: der Schluessel kommt ueber Nachforderung/Rekey) */
    const val RATE_MAX = 3
    const val RATE_MIN_MS = 500L
    const val RATE_MAX_MS = 10_000L

    /** retry_after (Sekunden) aus dem 429-Body; null = fehlt/ungueltig (/signal liefert es derzeit nicht, /horn schon) */
    fun retryAfter(body: String?): Double? =
        (obj(body)?.get("retry_after") as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toDoubleOrNull()?.takeIf { it > 0 && it.isFinite() }

    /**
     * Wartezeit (ms) vor der naechsten Wiederholung; null = keine mehr. attempt = bisherige Wiederholungen (0 = erste).
     * Mit retry_after: dieser Wert, sonst 1/2/4 s; begrenzt auf 0,5 ... 10 s, dazu bis 25 % Streuung (jitter 0..1).
     */
    fun rateDelayMs(retryAfter: Double?, attempt: Int, jitter: Double): Long? {
        if (attempt < 0 || attempt >= RATE_MAX) return null
        val base = (if (retryAfter != null) retryAfter * 1000.0 else 1000.0 * (1 shl attempt))
            .coerceIn(RATE_MIN_MS.toDouble(), RATE_MAX_MS.toDouble())
        return (base * (1.0 + 0.25 * jitter.coerceIn(0.0, 1.0))).toLong()
    }

    /**
     * Wartende (wegen 429 zurueckgestellte) fkey/state je Zielgeraet. Ein neuerer Schluessel/Zustand fuer dasselbe Ziel
     * ersetzt den wartenden (supersede/park); beim Ablauf kommt nur noch, was nicht ersetzt wurde, der Anruf noch laeuft
     * und das Ziel noch in der Liste steht.
     */
    class RateQueue {
        private class E(val body: String, val token: Long)

        private val m = HashMap<String, E>()
        private var n = 0L

        /** Buendel zurueckstellen (ersetzt je Ziel einen wartenden); Rueckgabe = Marke fuer [due] */
        @Synchronized
        fun park(bodies: Map<String, String>): Long {
            val t = ++n
            for ((d, b) in bodies) m[d] = E(b, t)
            return t
        }

        /** Eine frische Sendung an diese Ziele: wartende aeltere verfallen */
        @Synchronized
        fun supersede(devs: Collection<String>) {
            for (d in devs) m.remove(d)
        }

        /** Nach der Wartezeit: noch gueltige Eintraege dieser Marke (werden entnommen); leer, wenn der Anruf nicht mehr laeuft */
        @Synchronized
        fun due(token: Long, live: Set<String>, here: String, active: Boolean): Map<String, String> {
            val mine = m.filterValues { it.token == token }
            for (d in mine.keys) m.remove(d)
            if (!active) return emptyMap()
            return mine.filterKeys { it in live && it != here }.mapValues { it.value.body }
        }

        @Synchronized
        fun clear() = m.clear()
    }
}
