package io.github.yggdrasil_sh.saga.data

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

/** Angaben der Sperre aus der 403-Antwort: Text des Servers und Einrichtungsadresse (beides kann fehlen) */
data class MfaInfo(val text: String? = null, val url: String? = null)

/**
 * 2786: strenge Sperre "zweiter Faktor verlangt" (APP-API, mfagate1). 403 {code: "mfa_setup_required", mfa_setup: true, url}
 * oder WebSocket-Schliesscode 4430 ist KEIN Rechte- oder Anmeldefehler: nichts loeschen (Schluessel, Zwischenspeicher,
 * Chat), nichts wiederholen, Hintergrund ruht, die App zeigt "Zweiter Faktor noetig". Rein, ohne Android (Unit-Tests).
 */
object Mfa {
    const val CODE = "mfa_setup_required"

    /** WebSocket-Schliesscode (/api/push/stream, /api/collab) */
    const val WS_CLOSE = 4430

    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    private fun obj(body: String?): JsonObject? = try {
        body?.takeIf { it.isNotBlank() }?.let { json.parseToJsonElement(it) as? JsonObject }
    } catch (_: Exception) {
        null
    }

    /** 403 (2882: auch 503) mit code == mfa_setup_required bzw. mfa_setup: true (aeltere Server: nur Letzteres) */
    fun isRequired(httpCode: Int, body: String?): Boolean {
        if (httpCode != 403 && httpCode != 503) return false
        val o = obj(body) ?: return false
        val c = (o["code"] as? JsonPrimitive)?.takeIf { it.isString }?.content
        if (httpCode == 503) return c == CODE                 // 2882: 503 nur mit ausdruecklichem Code
        val f = (o["mfa_setup"] as? JsonPrimitive)?.takeIf { !it.isString }?.content
        return c == CODE || f == "true"
    }

    fun parse(body: String?): MfaInfo {
        val o = obj(body)
        fun s(k: String) = (o?.get(k) as? JsonPrimitive)?.takeIf { it.isString }?.content?.takeIf { it.isNotBlank() }
        return MfaInfo(text = s("error"), url = s("url"))
    }

    /** Wege, die der Server in der Sperre zulaesst - nur dafuer gehen waehrend der Sperre noch Anfragen hinaus */
    fun allowedPath(path: String): Boolean {
        val p = path.trimStart('/').substringBefore('?')
        return p == "app/resume" || p == "app/forget" || p == "api/version" || p == "api/client/log" ||
            p == "api/account/security" || p.startsWith("api/account/security/") || p == "security"
    }

    /**
     * Adresse fuer "Im Browser einrichten": die url der Antwort mit ?user=<Anmeldename>, aber nur, wenn sie zum
     * eingestellten Server gehoert (sonst <server>/security) - nie eine fremde Adresse aus einer Antwort oeffnen.
     */
    fun setupUrl(server: String, url: String?, user: String?): String? {
        val own = url?.toHttpUrlOrNull()?.takeIf { sameServer(server, it) }
        val base = own ?: (server.trimEnd('/') + "/security").toHttpUrlOrNull() ?: return null
        if (base.scheme != "https" && base.scheme != "http") return null
        val b = base.newBuilder()
        if (!user.isNullOrBlank()) b.setQueryParameter("user", user)
        return b.build().toString()
    }

    /** Anmeldename aus der Konto-Kennung ("uid:<name>"); sonst null */
    fun userOf(accountKey: String): String? = accountKey.takeIf { it.startsWith("uid:") }?.removePrefix("uid:")?.takeIf { it.isNotBlank() }

    /** Antwort-Rumpf fuer eine ohne Netz abgewiesene Anfrage (gleiche Form wie die des Servers) */
    fun blockedBody(info: MfaInfo?): String {
        val o = buildMap<String, kotlinx.serialization.json.JsonElement> {
            put("error", JsonPrimitive(info?.text ?: "second factor required"))
            put("code", JsonPrimitive(CODE))
            put("mfa_setup", JsonPrimitive(true))
            info?.url?.let { put("url", JsonPrimitive(it)) }
        }
        return JsonObject(o).toString()
    }
}

/** Zustand "Zweiter Faktor noetig": gesetzt von 403/4430, geloescht erst, wenn /app/resume wieder 200 liefert */
class MfaGate {
    private val _info = MutableStateFlow<MfaInfo?>(null)
    val info: StateFlow<MfaInfo?> get() = _info

    val active: Boolean get() = _info.value != null

    /** Sperre melden; true = neu (vorher war keine). Bekannte Angaben (Text, Adresse) bleiben, wenn die neue Meldung keine hat. */
    @Synchronized
    fun trip(i: MfaInfo): Boolean {
        val cur = _info.value
        _info.value = MfaInfo(i.text ?: cur?.text, i.url ?: cur?.url)
        return cur == null
    }

    /** Pflicht erfuellt (oder abgemeldet); true = es war eine Sperre da */
    @Synchronized
    fun clear(): Boolean {
        val was = _info.value != null
        _info.value = null
        return was
    }
}

/** 2882: Drosselung des /api/version-Abrufs bei mfa_setup_required/4430: hoechstens einmal je Zeitraum (Standard 1 min) */
class VersionRefreshGate(private val intervalMs: Long) {
    private var last: Long? = null

    @Synchronized
    fun allow(now: Long): Boolean {
        val l = last
        if (l != null && now >= l && now - l < intervalMs) return false
        last = now
        return true
    }
}
