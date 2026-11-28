package io.github.yggdrasil_sh.saga.ai

import io.github.yggdrasil_sh.saga.chat.voice.OggOpus
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/** GET /api/ai/status -> stt (APP-API-KI 15.2): null = nicht eingerichtet bzw. aelterer Server; on=false = gesperrt */
@Serializable
data class SttStatus(
    val on: Boolean = false,
    val where: SttWhere? = null,
    /** DER Satz am Knopf (fertig in Sprache und Anrede der Person) - nie selbst bilden */
    val notice: String? = null,
    @SerialName("max_s") val maxS: Int = 60,
    @SerialName("max_bytes") val maxBytes: Int = DictationLogic.MAX_BYTES,
    val formats: List<String> = emptyList(),
    val langs: List<String> = emptyList(),
)

@Serializable
data class SttWhere(val host: String = "", val net: String = "", val label: String = "")

/**
 * Diktat im Ort "Saga" (2.6, Bugs-DB 2274 K-F, APP-API-KI 15): reine Regeln ohne Android (Tests: DictationTest).
 *
 * Gerät zuerst: nur SpeechRecognizer.createOnDeviceSpeechRecognizer (API 31+; API 33+ mit checkRecognitionSupport /
 * triggerModelDownload). Sonst Server-Weg POST /api/ai/transcribe (Ogg/Opus ab API 29, sonst WAV 16 kHz mono - beides
 * nur im Speicher), wenn aistt1 ∧ stt.on ∧ dictation == "server" ∧ fmt_ok. Sonst kein Knopf.
 */
object DictationLogic {
    const val FEATURE = "aistt1"
    const val MAX_S = 60
    const val MAX_BYTES = 2_097_152
    const val TEXT_MAX = 1000
    /** WAV wird mit 16 kHz gesendet (60 s = 1 920 044 Bytes) */
    const val WAV_RATE = 16_000
    /** Antwort abwarten bis 75 s (Dienst-Frist hoechstens 60 s) */
    const val CLIENT_TIMEOUT_S = 75L
    /** Geraete-Erkenner: so lange nach dem Ende auf das Ergebnis warten, dann mit der Vorschau beenden */
    const val RESULT_WAIT_MS = 10_000L
    /** Opus-Encoder (MediaCodec) gibt es ab Android 10 - darunter nur WAV */
    const val OGG_MIN_SDK = 29
    const val DEVICE_MIN_SDK = 31
    const val SUPPORT_MIN_SDK = 33
    val LANGS = listOf("de", "en", "es", "ru", "th")

    enum class Way { DEVICE, SERVER, NONE }

    /** 15.3: Geraet, wenn moeglich; sonst Server; sonst kein Knopf (Vektoren decide) */
    fun decide(deviceOk: Boolean, aistt1: Boolean, sttOn: Boolean, dictation: String?, fmtOk: Boolean): Way = when {
        deviceOk -> Way.DEVICE
        aistt1 && sttOn && (dictation ?: "server") == "server" && fmtOk -> Way.SERVER
        else -> Way.NONE
    }

    /** Formate, die diese App auf dieser Android-Version erzeugen kann */
    fun producible(sdk: Int): List<String> = if (sdk >= OGG_MIN_SDK) listOf("ogg", "wav") else listOf("wav")

    /** Format fuer den Server-Weg: ogg, wenn der Dienst es annimmt und die App es kann, sonst wav; null = keins (fmt_ok falsch) */
    fun format(formats: List<String>?, sdk: Int): String? {
        val f = formats.orEmpty()
        val can = producible(sdk)
        return listOf("ogg", "wav").firstOrNull { it in f && it in can }
    }

    fun contentType(format: String): String = if (format == "ogg") "audio/ogg" else "audio/wav"

    /** Sprache der Aufnahme = App-Sprache (F7); "" (Automatisch) -> Sprache der angezeigten Texte; sonst en */
    fun lang(chosen: String?, uiLanguage: String?): String {
        val c = chosen?.trim()?.lowercase()?.substringBefore('-')?.substringBefore('_').orEmpty()
        if (c in LANGS) return c
        val u = uiLanguage?.trim()?.lowercase()?.substringBefore('-')?.substringBefore('_').orEmpty()
        return if (u in LANGS) u else "en"
    }

    /** Server-Weg moeglich (ohne Schalter der Person)? aistt1 ∧ stt.on ∧ Sprache erlaubt */
    fun serverOn(aistt1: Boolean, stt: SttStatus?, lang: String): Boolean =
        aistt1 && stt?.on == true && (stt.langs.isEmpty() || lang in stt.langs)

    // ------------------------------------------------------------------ Geraet (API-Stufen)

    /** Was die Android-Version auf dem Geraet kann: nichts (< 31), on-device ohne Sprachliste (31/32), mit Sprachliste (33+) */
    enum class DeviceApi { NONE, BASIC, SUPPORT }

    fun deviceApi(sdk: Int): DeviceApi = when {
        sdk >= SUPPORT_MIN_SDK -> DeviceApi.SUPPORT
        sdk >= DEVICE_MIN_SDK -> DeviceApi.BASIC
        else -> DeviceApi.NONE
    }

    /**
     * Ergebnis der Pruefung auf dem Geraet: READY (Sprachpaket da), DOWNLOAD (unterstuetzt, nicht geladen - nachladen erlaubt),
     * PENDING (wird geladen), UNKNOWN (API 31/32: on-device da, Sprache erst beim Start pruefbar), UNAVAILABLE.
     */
    enum class Probe { READY, DOWNLOAD, PENDING, UNKNOWN, UNAVAILABLE }

    /** API 33+: Sprachlisten von RecognitionSupport -> Stand fuer die App-Sprache */
    fun probe(lang: String, installed: List<String>, pending: List<String>, supported: List<String>): Probe = when {
        matchTag(lang, installed) != null -> Probe.READY
        matchTag(lang, pending) != null -> Probe.PENDING
        matchTag(lang, supported) != null -> Probe.DOWNLOAD
        else -> Probe.UNAVAILABLE
    }

    /**
     * device_ok (15.3): diese App kann auf dem Geraet in der App-Sprache erkennen (Modell nachladen erlaubt). failed = der
     * Geraete-Weg ist in dieser Sitzung beim Start ausgefallen (unavailable) -> neu entscheiden ohne Geraet.
     */
    fun deviceOk(sdk: Int, onDeviceAvailable: Boolean, probe: Probe?, failed: Boolean): Boolean = when {
        failed || !onDeviceAvailable || probe == null -> false
        deviceApi(sdk) == DeviceApi.NONE -> false
        // 31/32: Sprache erst beim Start pruefbar (UNKNOWN); 33+: Sprachliste, kann der Dienst sie nicht liefern, auch UNKNOWN
        else -> probe != Probe.UNAVAILABLE
    }

    private val REGION = mapOf("de" to "DE", "en" to "US", "es" to "ES", "ru" to "RU", "th" to "TH")

    /** Sprach-Tag fuer den Erkenner (de -> de-DE) */
    fun recognizerTag(lang: String): String = REGION[lang]?.let { "$lang-$it" } ?: lang

    /** Passender Tag aus einer Liste des Erkenners: zuerst die Standard-Region (de-DE), sonst irgendein de-*, sonst null */
    fun matchTag(lang: String, tags: List<String>): String? {
        val norm = tags.map { it.trim().replace('_', '-') }.filter { it.isNotEmpty() }
        val want = recognizerTag(lang).lowercase()
        norm.firstOrNull { it.lowercase() == want }?.let { return it }
        return norm.firstOrNull { it.lowercase() == lang || it.lowercase().startsWith("$lang-") }
    }

    /** Fehler des on-device-Erkenners (SpeechRecognizer.ERROR_*) */
    enum class DeviceError { UNAVAILABLE, DENIED, NOTHING, FAILED }

    fun deviceError(code: Int, ready: Boolean = true): DeviceError = when (code) {
        12, 13 -> DeviceError.UNAVAILABLE          // ERROR_LANGUAGE_NOT_SUPPORTED, ERROR_LANGUAGE_UNAVAILABLE
        5, 11 -> if (ready) DeviceError.FAILED else DeviceError.UNAVAILABLE   // ERROR_CLIENT/SERVER_DISCONNECTED vor dem Start: kein Dienst
        9 -> DeviceError.DENIED                    // ERROR_INSUFFICIENT_PERMISSIONS
        6, 7 -> DeviceError.NOTHING                // ERROR_SPEECH_TIMEOUT, ERROR_NO_MATCH
        else -> DeviceError.FAILED
    }

    /** onRmsChanged (dB, etwa -2…10) -> Pegel 0…1 */
    fun level(rmsDb: Float): Float = ((rmsDb + 2f) / 12f).coerceIn(0f, 1f)

    /** Zeit der Aufnahme "0:07" */
    fun clock(secs: Double): String {
        val s = secs.toInt().coerceIn(0, 5999)
        return "${s / 60}:${(s % 60).toString().padStart(2, '0')}"
    }

    // ------------------------------------------------------------------ Hinweis vor dem ersten Start

    /** Wechselt der Weg bzw. stt.where.host/net, muss der Hinweis wieder vor dem Start stehen */
    fun noticeKey(way: Way, stt: SttStatus?): String = when (way) {
        Way.DEVICE -> "device"
        Way.SERVER -> "server|${stt?.where?.host.orEmpty()}|${stt?.where?.net.orEmpty()}"
        Way.NONE -> ""
    }

    /** Weg und Hinweis (Server: stt.notice), wie sie beim Start galten */
    data class NoticeLine(val way: Way, val serverText: String?)

    /**
     * Welche Zeile gezeigt wird: waehrend einer aktiven Phase (Laden, Aufnahme, Erkennen) genau die beim Start
     * festgehaltene - aendern sich Status oder Schalter mittendrin, bleibt der Satz, unter dem aufgenommen wird; sonst
     * der jetzige Weg.
     */
    fun noticeLine(active: Boolean, pinned: NoticeLine?, way: Way, serverText: String?): NoticeLine =
        if (active && pinned != null) pinned else NoticeLine(way, serverText)

    /** Zeile "wohin die Aufnahme geht": vor dem ersten Start (je Geraet und Schluessel) und waehrend der Aufnahme */
    fun noticeShown(way: Way, ackKey: String?, key: String, active: Boolean): Boolean = way != Way.NONE && (active || ackKey != key)

    /** Server-Weg: der erste Tipp zeigt nur den Hinweis, erst der zweite startet (15.4) */
    fun tapOnlyShowsNotice(way: Way, ackKey: String?, key: String, primed: Boolean): Boolean =
        way == Way.SERVER && ackKey != key && !primed

    // ------------------------------------------------------------------ Einfuegen

    data class Inserted(val text: String, val cursor: Int)

    /**
     * Text an der Schreibmarke einfuegen bzw. die Auswahl ersetzen, mit Leerzeichen an den Naehten; hoechstens max Zeichen
     * (der Rest wird abgeschnitten). null = nichts einzufuegen (leer bzw. kein Platz) - das Feld bleibt, wie es war.
     */
    fun insert(cur: String, selStart: Int, selEnd: Int, piece: String, max: Int): Inserted? {
        val p = piece.trim()
        if (p.isEmpty()) return null
        val a = minOf(selStart, selEnd).coerceIn(0, cur.length)
        val b = maxOf(selStart, selEnd).coerceIn(0, cur.length)
        val left = cur.substring(0, a)
        val right = cur.substring(b)
        val pre = if (left.isNotEmpty() && !left.last().isWhitespace()) " " else ""
        val post = if (right.isNotEmpty() && !right.first().isWhitespace() && right.first() !in ".,;:!?)…") " " else ""
        val room = max - left.length - right.length - pre.length - post.length
        if (room <= 0) return null
        val cut = if (p.length > room) p.substring(0, room).trimEnd() else p
        if (cut.isEmpty()) return null
        val mid = pre + cut + post
        return Inserted(left + mid + right, left.length + pre.length + cut.length)
    }

    /**
     * input fuer POST /api/ai/jobs (15.5): "dictation" nur mit aistt1, wenn der gesendete Text diktierte Teile enthaelt -
     * nie mit geteiltem Inhalt oder Rezept (Server: 400 input). null = Feld weglassen (= text).
     */
    fun input(dictated: Boolean, aistt1: Boolean, text: String, shared: Boolean = false, recipe: Boolean = false): String? =
        if (dictated && aistt1 && text.isNotBlank() && !shared && !recipe) "dictation" else null

    // ------------------------------------------------------------------ Ton im Speicher

    /** WAV-Kopf (44 Bytes): RIFF/WAVE, fmt PCM 16 Bit mono, data */
    fun wavHeader(dataBytes: Int, rate: Int = WAV_RATE): ByteArray {
        val h = ByteArray(44)
        fun str(o: Int, s: String) = s.toByteArray(Charsets.US_ASCII).copyInto(h, o)
        fun le32(o: Int, v: Int) { h[o] = v.toByte(); h[o + 1] = (v ushr 8).toByte(); h[o + 2] = (v ushr 16).toByte(); h[o + 3] = (v ushr 24).toByte() }
        fun le16(o: Int, v: Int) { h[o] = v.toByte(); h[o + 1] = (v ushr 8).toByte() }
        str(0, "RIFF"); le32(4, 36 + dataBytes); str(8, "WAVE")
        str(12, "fmt "); le32(16, 16); le16(20, 1); le16(22, 1); le32(24, rate); le32(28, rate * 2); le16(32, 2); le16(34, 16)
        str(36, "data"); le32(40, dataBytes)
        return h
    }

    /** PCM (16 Bit, mono) -> WAV-Datei im Speicher */
    fun wav(pcm: ShortArray, n: Int, rate: Int = WAV_RATE): ByteArray {
        val k = n.coerceIn(0, pcm.size)
        val out = ByteArray(44 + k * 2)
        wavHeader(k * 2, rate).copyInto(out)
        var o = 44
        for (i in 0 until k) {
            val v = pcm[i].toInt()
            out[o++] = v.toByte()
            out[o++] = (v shr 8).toByte()
        }
        return out
    }

    class WavInfo(val tag: Int, val channels: Int, val rate: Int, val bits: Int, val dataBytes: Long) {
        val duration: Double get() = if (rate <= 0 || channels <= 0 || bits <= 0) 0.0 else dataBytes / (rate.toDouble() * channels * bits / 8)
        /** was der Server annimmt (15.1): PCM 16 Bit mono 8-48 kHz */
        val ok: Boolean get() = tag == 1 && channels == 1 && bits == 16 && rate in 8_000..48_000
    }

    /** WAV-Kopf lesen (andere Bloecke wie LIST erlaubt); kaputt -> null */
    fun wavInfo(b: ByteArray): WavInfo? {
        if (b.size < 12 || String(b, 0, 4, Charsets.US_ASCII) != "RIFF" || String(b, 8, 4, Charsets.US_ASCII) != "WAVE") return null
        fun u16(o: Int) = (b[o].toInt() and 0xff) or ((b[o + 1].toInt() and 0xff) shl 8)
        fun u32(o: Int) = (u16(o).toLong()) or (u16(o + 2).toLong() shl 16)
        var o = 12
        var fmt: IntArray? = null
        while (o + 8 <= b.size) {
            val id = String(b, o, 4, Charsets.US_ASCII)
            val len = u32(o + 4)
            if (id == "fmt " && o + 8 + 16 <= b.size) fmt = intArrayOf(u16(o + 8), u16(o + 10), u32(o + 12).toInt(), u16(o + 22))
            if (id == "data") {
                val f = fmt ?: return null
                return WavInfo(f[0], f[1], f[2], f[3], minOf(len, (b.size - o - 8).toLong()))
            }
            if (len > b.size - o - 8) return null
            o += 8 + len.toInt() + (len.toInt() and 1)
        }
        return null
    }

    /** Dauer einer Aufnahme laut Kopf (s): WAV Datengroesse/Byterate, Ogg (Granule der letzten Seite − Pre-Skip) / 48 000 */
    fun duration(format: String, b: ByteArray): Double? = when (format) {
        "wav" -> wavInfo(b)?.duration
        "ogg" -> try { OggOpus.demux(b).duration } catch (_: Exception) { null }
        else -> null
    }

    /** Darf die Aufnahme so an den Server? (Groesse, Dauer mit 0,5 s Spiel, Kopf) */
    fun sendable(format: String, b: ByteArray, maxBytes: Int = MAX_BYTES): Boolean {
        if (b.isEmpty() || b.size > maxBytes) return false
        val d = duration(format, b) ?: return false
        if (format == "wav" && wavInfo(b)?.ok != true) return false
        return d > 0.0 && d <= MAX_S + 0.5
    }

    // ------------------------------------------------------------------ Antwort des Servers

    sealed interface Result {
        data class Text(val text: String, val cut: Boolean) : Result
        /** leerer Text (Stille, [BLANK_AUDIO]) -> ui.nothing */
        data object Nothing : Result
        /** 413 -> ui.too_big (Koerper nicht auswerten) */
        data object TooBig : Result
        /** Fehler mit fertigem Text des Servers (error) bzw. ohne (ui.failed); code fuer Status-Neuladen */
        data class Error(val message: String?, val code: String?, val status: Int) : Result
    }

    fun result(status: Int, body: String): Result {
        if (status == 413) return Result.TooBig
        val o = try {
            SagaLogic.json.parseToJsonElement(body) as? JsonObject
        } catch (_: Exception) {
            null
        }
        fun s(k: String) = (o?.get(k) as? JsonPrimitive)?.contentOrNull
        if (status in 200..299) {
            val t = s("text") ?: return Result.Error(null, null, status)
            val clean = t.filter { it == '\n' || !it.isISOControl() }.trim()
            return if (clean.isEmpty()) Result.Nothing else Result.Text(clean.take(TEXT_MAX), (o?.get("cut") as? JsonPrimitive)?.booleanOrNull == true)
        }
        return Result.Error(s("error")?.trim()?.ifEmpty { null }, s("code") ?: if (status == 403 && s("consent") == "needed") "consent" else null, status)
    }

    /** Nach diesen Fehlern Status (und Einstellung) neu laden - der Server-Weg ist dann ggf. weg */
    fun reloadAfter(r: Result.Error): Boolean = r.code in setOf("off", "blocked", "device_only", "consent", "ai") || r.status == 401
}
