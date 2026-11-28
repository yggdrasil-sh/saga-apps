package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.ai.AiStatus
import io.github.yggdrasil_sh.saga.ai.DictationLogic
import io.github.yggdrasil_sh.saga.ai.DictationLogic.DeviceApi
import io.github.yggdrasil_sh.saga.ai.DictationLogic.DeviceError
import io.github.yggdrasil_sh.saga.ai.DictationLogic.Probe
import io.github.yggdrasil_sh.saga.ai.DictationLogic.Result
import io.github.yggdrasil_sh.saga.ai.DictationLogic.Way
import io.github.yggdrasil_sh.saga.ai.PlanOrigin
import io.github.yggdrasil_sh.saga.ai.SagaLogic
import io.github.yggdrasil_sh.saga.ai.SagaPrefs
import io.github.yggdrasil_sh.saga.ai.SagaShare
import io.github.yggdrasil_sh.saga.ai.SharedPayload
import io.github.yggdrasil_sh.saga.ai.SttStatus
import io.github.yggdrasil_sh.saga.chat.voice.OggOpus
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/**
 * 2.6 K-F (Bugs-DB 2274 Android): Diktat im Ort "Saga" gegen die Vektoren (test/resources/vectors/stt_contract.json =
 * Server tests/vectors/stt_contract.json, APP-API-KI 15): Entscheidung decide, Oberflaechentexte ui wortgleich in 5
 * Sprachen, Herkunft dictation (du/Sie fertig vom Server), stt-Beispiele, API-Stufen 26/29/31/33, WAV/Ogg-Kopf und Dauer
 * wie der Server, Einfuegen an der Schreibmarke, input nur bei diktierten Teilen, Antworten/Fehler, und im Quelltext nur
 * der on-device-Erkenner (nie der Cloud-faehige), keine Datei fuer den Ton.
 */
class DictationTest {
    private val vec: JsonObject = Json.parseToJsonElement(javaClass.classLoader!!.getResource("vectors/stt_contract.json")!!.readText()).jsonObject
    private val json = SagaLogic.json

    private fun s(e: JsonElement?): String? = (e as? JsonPrimitive)?.takeIf { it !is JsonNull }?.contentOrNull

    // ------------------------------------------------------------------ Entscheidung

    @Test
    fun decideVectors() {
        val rows = vec["decide"]!!.jsonArray
        assertEquals(18, rows.size)
        for (r in rows) {
            val o = r.jsonObject
            fun b(k: String) = o[k]!!.jsonPrimitive.booleanOrNull!!
            val want = when (s(o["result"])) { "device" -> Way.DEVICE; "server" -> Way.SERVER; else -> Way.NONE }
            assertEquals(o.toString(), want, DictationLogic.decide(b("device_ok"), b("aistt1"), b("stt_on"), s(o["dictation"]), b("fmt_ok")))
        }
        // fehlender Schalter (aelterer Stand) = Standard server
        assertEquals(Way.SERVER, DictationLogic.decide(false, true, true, null, true))
    }

    @Test
    fun apiStages() {
        assertEquals(DeviceApi.NONE, DictationLogic.deviceApi(26))
        assertEquals(DeviceApi.NONE, DictationLogic.deviceApi(30))
        assertEquals(DeviceApi.BASIC, DictationLogic.deviceApi(31))
        assertEquals(DeviceApi.BASIC, DictationLogic.deviceApi(32))
        assertEquals(DeviceApi.SUPPORT, DictationLogic.deviceApi(33))
        assertEquals(DeviceApi.SUPPORT, DictationLogic.deviceApi(36))
        // API 26: nie Geraet, auch wenn der Dienst "da" waere
        assertFalse(DictationLogic.deviceOk(26, true, Probe.UNKNOWN, false))
        assertFalse(DictationLogic.deviceOk(30, true, Probe.READY, false))
        // API 31/32: on-device da -> versuchen (Sprache erst beim Start pruefbar)
        assertTrue(DictationLogic.deviceOk(31, true, Probe.UNKNOWN, false))
        assertFalse(DictationLogic.deviceOk(31, false, Probe.UNKNOWN, false))
        assertFalse(DictationLogic.deviceOk(31, true, Probe.UNKNOWN, true))           // beim Start ausgefallen
        assertFalse(DictationLogic.deviceOk(31, true, null, false))                   // noch nicht geprueft: kein Knopf
        // API 33: Sprachliste
        for (p in listOf(Probe.READY, Probe.DOWNLOAD, Probe.PENDING, Probe.UNKNOWN)) assertTrue(p.name, DictationLogic.deviceOk(33, true, p, false))
        assertFalse(DictationLogic.deviceOk(33, true, Probe.UNAVAILABLE, false))
        // Formate je Stufe: Opus-Encoder erst ab 29
        assertEquals(listOf("wav"), DictationLogic.producible(26))
        assertEquals(listOf("wav"), DictationLogic.producible(28))
        assertEquals(listOf("ogg", "wav"), DictationLogic.producible(29))
        assertEquals("ogg", DictationLogic.format(listOf("ogg", "wav"), 33))
        assertEquals("wav", DictationLogic.format(listOf("ogg", "wav"), 26))
        assertEquals("wav", DictationLogic.format(listOf("wav"), 33))
        assertNull(DictationLogic.format(listOf("ogg"), 26))                         // fmt_ok falsch -> kein Server-Weg
        assertNull(DictationLogic.format(emptyList(), 33))
        // durchgespielt: API 26 mit Server -> Server (WAV); API 26 ohne Server -> kein Knopf; API 33 mit Paket -> Geraet
        fun way(sdk: Int, probe: Probe?, stt: SttStatus?, pref: String = "server", aistt1: Boolean = true): Way {
            val lang = "de"
            return DictationLogic.decide(
                DictationLogic.deviceOk(sdk, sdk >= 31, probe, false), aistt1, DictationLogic.serverOn(aistt1, stt, lang), pref,
                DictationLogic.format(stt?.formats, sdk) != null,
            )
        }
        val home = SttStatus(on = true, notice = "x", formats = listOf("ogg", "wav"))
        assertEquals(Way.SERVER, way(26, Probe.UNAVAILABLE, home))
        assertEquals(Way.NONE, way(26, Probe.UNAVAILABLE, null))
        assertEquals(Way.NONE, way(26, Probe.UNAVAILABLE, home, pref = "device"))
        assertEquals(Way.NONE, way(26, Probe.UNAVAILABLE, home, aistt1 = false))
        assertEquals(Way.NONE, way(26, Probe.UNAVAILABLE, home.copy(formats = listOf("ogg"))))
        assertEquals(Way.SERVER, way(29, Probe.UNAVAILABLE, home.copy(formats = listOf("ogg"))))
        assertEquals(Way.DEVICE, way(31, Probe.UNKNOWN, null))
        assertEquals(Way.DEVICE, way(33, Probe.READY, home, pref = "device"))
        assertEquals(Way.DEVICE, way(33, Probe.DOWNLOAD, null))
        assertEquals(Way.SERVER, way(33, Probe.UNAVAILABLE, home))
        assertEquals(Way.NONE, way(33, Probe.UNAVAILABLE, home, pref = "device"))
        assertEquals(Way.NONE, way(33, Probe.UNAVAILABLE, SttStatus(on = false)))
        // Sprache nicht in stt.langs -> kein Server-Weg
        assertFalse(DictationLogic.serverOn(true, home.copy(langs = listOf("de", "en")), "th"))
        assertTrue(DictationLogic.serverOn(true, home.copy(langs = listOf("de", "en")), "de"))
    }

    @Test
    fun probeLanguages() {
        assertEquals(Probe.READY, DictationLogic.probe("de", listOf("en-US", "de-DE"), emptyList(), listOf("fr-FR")))
        assertEquals(Probe.PENDING, DictationLogic.probe("de", listOf("en-US"), listOf("de-DE"), emptyList()))
        assertEquals(Probe.DOWNLOAD, DictationLogic.probe("th", listOf("en-US"), emptyList(), listOf("th-TH", "ru-RU")))
        assertEquals(Probe.UNAVAILABLE, DictationLogic.probe("ru", listOf("en-US"), emptyList(), listOf("de-DE")))
        assertEquals("de-DE", DictationLogic.matchTag("de", listOf("de-AT", "de-DE")))
        assertEquals("de-AT", DictationLogic.matchTag("de", listOf("en-US", "de_AT")))
        assertNull(DictationLogic.matchTag("de", listOf("dev-XX", "en-US")))
        assertEquals("es-ES", DictationLogic.recognizerTag("es"))
        assertEquals("th-TH", DictationLogic.recognizerTag("th"))
        // Fehler des Erkenners
        assertEquals(DeviceError.UNAVAILABLE, DictationLogic.deviceError(12))
        assertEquals(DeviceError.UNAVAILABLE, DictationLogic.deviceError(13))
        assertEquals(DeviceError.UNAVAILABLE, DictationLogic.deviceError(5, ready = false))
        assertEquals(DeviceError.FAILED, DictationLogic.deviceError(5, ready = true))
        assertEquals(DeviceError.DENIED, DictationLogic.deviceError(9))
        assertEquals(DeviceError.NOTHING, DictationLogic.deviceError(7))
        assertEquals(DeviceError.NOTHING, DictationLogic.deviceError(6))
        assertEquals(DeviceError.FAILED, DictationLogic.deviceError(2))
        // Sprache = App-Sprache
        assertEquals("de", DictationLogic.lang("de", "en"))
        assertEquals("th", DictationLogic.lang("", "th"))
        assertEquals("ru", DictationLogic.lang(null, "ru-RU"))
        assertEquals("en", DictationLogic.lang("", "fr"))
        assertEquals(0f, DictationLogic.level(-10f))
        assertEquals(1f, DictationLogic.level(20f))
        assertEquals("0:07", DictationLogic.clock(7.9))
        assertEquals("1:00", DictationLogic.clock(60.0))
    }

    // ------------------------------------------------------------------ Hinweis vor dem ersten Start

    @Test
    fun noticeFirstTap() {
        val home = json.decodeFromString(SttStatus.serializer(), vec["status"]!!.jsonObject["home"].toString())
        val inet = json.decodeFromString(SttStatus.serializer(), vec["status"]!!.jsonObject["internet"].toString())
        val kd = DictationLogic.noticeKey(Way.DEVICE, home)
        val kh = DictationLogic.noticeKey(Way.SERVER, home)
        val ki = DictationLogic.noticeKey(Way.SERVER, inet)
        assertEquals("device", kd)
        assertEquals("server|whisper.lan:8000|home", kh)
        assertTrue(kh != ki)
        // noch nie gestartet: Zeile steht; Server: erster Tipp nur Hinweis, zweiter startet
        assertTrue(DictationLogic.noticeShown(Way.SERVER, null, kh, active = false))
        assertTrue(DictationLogic.tapOnlyShowsNotice(Way.SERVER, null, kh, primed = false))
        assertFalse(DictationLogic.tapOnlyShowsNotice(Way.SERVER, null, kh, primed = true))
        // Geraet: Zeile vor dem ersten Start, der erste Tipp startet
        assertTrue(DictationLogic.noticeShown(Way.DEVICE, null, kd, active = false))
        assertFalse(DictationLogic.tapOnlyShowsNotice(Way.DEVICE, null, kd, primed = false))
        // nach dem Start: Zeile nur waehrend der Aufnahme
        assertFalse(DictationLogic.noticeShown(Way.SERVER, kh, kh, active = false))
        assertTrue(DictationLogic.noticeShown(Way.SERVER, kh, kh, active = true))
        assertFalse(DictationLogic.tapOnlyShowsNotice(Way.SERVER, kh, kh, primed = false))
        // Wechsel des Weges bzw. von host/net: wieder Hinweis zuerst
        assertTrue(DictationLogic.noticeShown(Way.SERVER, kd, kh, active = false))
        assertTrue(DictationLogic.tapOnlyShowsNotice(Way.SERVER, kh, ki, primed = false))
        assertFalse(DictationLogic.noticeShown(Way.NONE, null, "", active = true))
    }

    @Test
    fun pinnedNoticeWhileActive() {
        // Auflage 5: waehrend Aufnahme/Erkennen die Zeile vom Start - auch wenn Status oder Schalter inzwischen wechseln
        val home = "Deine Aufnahme geht an whisper.lan:8000 (im Heimnetz) und wird dort zu Text. Saga speichert sie nicht."
        val inet = "Deine Aufnahme geht übers Internet an api.openai.com (OpenAI, USA) und wird dort zu Text. Saga speichert sie nicht."
        val start = DictationLogic.NoticeLine(Way.SERVER, home)
        assertEquals(start, DictationLogic.noticeLine(true, start, Way.SERVER, inet))       // Status neu: anderer Host
        assertEquals(start, DictationLogic.noticeLine(true, start, Way.NONE, null))         // Schalter/Status weg
        assertEquals(start, DictationLogic.noticeLine(true, start, Way.DEVICE, null))       // Weg gewechselt
        val dev = DictationLogic.NoticeLine(Way.DEVICE, null)
        assertEquals(dev, DictationLogic.noticeLine(true, dev, Way.SERVER, home))
        // nicht aktiv: der jetzige Weg
        assertEquals(DictationLogic.NoticeLine(Way.SERVER, inet), DictationLogic.noticeLine(false, start, Way.SERVER, inet))
        assertEquals(DictationLogic.NoticeLine(Way.NONE, null), DictationLogic.noticeLine(false, null, Way.NONE, null))
        // aktiv ohne Festgehaltenes (sollte nicht vorkommen): jetziger Weg
        assertEquals(DictationLogic.NoticeLine(Way.SERVER, home), DictationLogic.noticeLine(true, null, Way.SERVER, home))
        // die festgehaltene Zeile steht waehrend der Aufnahme immer (auch wenn der Hinweis schon bestaetigt ist)
        val l = DictationLogic.noticeLine(true, start, Way.NONE, null)
        assertTrue(DictationLogic.noticeShown(l.way, "server|whisper.lan:8000|home", "", active = true))
    }

    // ------------------------------------------------------------------ Texte

    private fun res(lang: String): Map<String, String> {
        val dir = if (lang == "en") "values" else "values-$lang"
        val f = listOf(File("src/main/res/$dir/strings_kf.xml"), File("app/src/main/res/$dir/strings_kf.xml")).first { it.exists() }
        val doc = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(f)
        val nodes = doc.getElementsByTagName("string")
        return (0 until nodes.length).associate { i ->
            val n = nodes.item(i)
            // Android-Escapes zurueck: \' \" \\
            n.attributes.getNamedItem("name").nodeValue to n.textContent.replace("\\'", "'").replace("\\\"", "\"").replace("\\\\", "\\")
        }
    }

    @Test
    fun uiTextsVerbatim() {
        val ui = vec["ui"]!!.jsonObject
        assertEquals(setOf("de", "en", "es", "ru", "th"), ui.keys)
        for ((lang, t) in ui) {
            val have = res(lang)
            for ((k, v) in t.jsonObject) assertEquals("$lang.$k", s(v), have["kf_$k"])
            assertEquals("$lang: keine zusaetzlichen kf_-Texte", t.jsonObject.keys.map { "kf_$it" }.toSet(), have.keys)
        }
        assertEquals("Diktieren", res("de")["kf_button"])
    }

    @Test
    fun originDuSie() {
        val o = vec["origin"]!!.jsonObject
        val du = json.decodeFromString(PlanOrigin.serializer(), o["mit_warnung"].toString())
        val sie = json.decodeFromString(PlanOrigin.serializer(), o["mit_warnung_sie"].toString())
        val none = json.decodeFromString(PlanOrigin.serializer(), o["ohne_warnung"].toString())
        for (x in listOf(du, sie, none)) {
            assertEquals("dictation", x.kind)
            assertTrue(SagaShare.originShown(x))
            assertEquals("Diktiert", x.text)
        }
        // warn_text unveraendert aus der Antwort (Anrede bildet der Server) - nie ein eigener Satz
        assertEquals(s(o["mit_warnung"]!!.jsonObject["warn_text"]), SagaShare.warnShown(du))
        assertEquals(s(o["mit_warnung_sie"]!!.jsonObject["warn_text"]), SagaShare.warnShown(sie))
        assertTrue(SagaShare.warnShown(sie)!!.contains("Prüfen Sie, ob das Ihre Bitte ist."))
        assertTrue(SagaShare.warnShown(du)!!.contains("Prüf, ob das deine Bitte ist."))
        assertNull(SagaShare.warnShown(none))
        // Texte der Vektoren: Sie-Form nur de/es/ru
        val texts = vec["texts"]!!.jsonObject
        for (l in listOf("de", "es", "ru")) assertNotNull(l, s(texts[l]!!.jsonObject["warn_text_sie"]))
        for (l in listOf("en", "th")) assertNull(l, s(texts[l]!!.jsonObject["warn_text_sie"]))
        // App-Quelltext baut keinen warn_text selbst
        val src = sources().filter { it.name.startsWith("Dictation") || it.name == "SagaJobs.kt" || it.name == "SagaDictation.kt" }
        for (f in src) assertFalse(f.name, f.readText().contains("Radio oder Fernseher"))
    }

    @Test
    fun statusExamples() {
        val st = vec["status"]!!.jsonObject
        for ((name, v) in st) {
            val a = json.decodeFromString(AiStatus.serializer(), buildJsonObject { put("enabled", JsonPrimitive(true)); put("stt", v) }.toString())
            when (name) {
                "nicht_eingerichtet" -> assertNull(a.stt)
                "gesperrt" -> {
                    assertFalse(a.stt!!.on)
                    assertFalse(DictationLogic.serverOn(true, a.stt, "de"))
                }
                else -> {
                    val x = a.stt!!
                    assertTrue(name, x.on)
                    assertEquals(s(v.jsonObject["notice"]), x.notice)              // Satz am Knopf wortgleich
                    assertEquals(60, x.maxS)
                    assertEquals(DictationLogic.MAX_BYTES, x.maxBytes)
                    assertTrue(DictationLogic.serverOn(true, x, "th"))
                    assertNotNull(DictationLogic.format(x.formats, 26))           // wav steht ueberall drin
                    if (name == "home_mit_satz") assertEquals("wav", DictationLogic.format(x.formats, 33))
                }
            }
        }
        // aeltere Server: Feld fehlt
        assertNull(json.decodeFromString(AiStatus.serializer(), """{"enabled":true}""").stt)
        // Schalter der Person
        assertEquals("device", json.decodeFromString(SagaPrefs.serializer(), """{"dictation":"device"}""").dictation)
        assertEquals("""{"dictation":"device"}""", SagaLogic.prefBody("dictation", "device").toString())
    }

    // ------------------------------------------------------------------ Ton im Speicher (WAV/Ogg)

    private fun wavFrom(o: JsonObject): ByteArray {
        val rate = o["rate"]!!.jsonPrimitive.intOrNull!!
        val sec = o["s"]!!.jsonPrimitive.doubleOrNull!!
        val bits = o["bits"]?.jsonPrimitive?.intOrNull ?: 16
        val ch = o["channels"]?.jsonPrimitive?.intOrNull ?: 1
        val tag = o["tag"]?.jsonPrimitive?.intOrNull ?: 1
        val form = s(o["form"]) ?: "WAVE"
        val data = (rate * sec).toLong().toInt() * ch * bits / 8
        val h = DictationLogic.wavHeader(data, rate)
        form.toByteArray(Charsets.US_ASCII).copyInto(h, 8)
        fun le32(off: Int, v: Int) { h[off] = v.toByte(); h[off + 1] = (v ushr 8).toByte(); h[off + 2] = (v ushr 16).toByte(); h[off + 3] = (v ushr 24).toByte() }
        fun le16(off: Int, v: Int) { h[off] = v.toByte(); h[off + 1] = (v ushr 8).toByte() }
        le16(20, tag); le16(22, ch); le32(28, rate * ch * bits / 8); le16(32, ch * bits / 8); le16(34, bits)
        return h + ByteArray(data)
    }

    /** Ogg/Opus wie die Vektoren: pre-skip 312, 20-ms-Pakete, Granule der letzten Seite = s*48000+312 */
    private fun oggFrom(o: JsonObject): ByteArray {
        val sec = o["s"]!!.jsonPrimitive.doubleOrNull!!
        val n = Math.round(sec * 50).toInt()
        val pk = List(n) { byteArrayOf(0x08, 0, 0) }                              // TOC cfg 1 = 20 ms
        val b = OggOpus.mux(pk, 312, serial = 7, webCompat = true)
        if (s(o["head"]) == "vorbis") "VorbisHd".toByteArray(Charsets.US_ASCII).copyInto(b, 28)
        return b
    }

    private fun audioOf(a: JsonObject): ByteArray = when {
        a["wav"] != null -> wavFrom(a["wav"]!!.jsonObject)
        a["ogg"] != null -> oggFrom(a["ogg"]!!.jsonObject)
        a["bytes"] != null -> {
            val n = a["bytes"]!!.jsonPrimitive.intOrNull!!
            if (s(a["prefix"]) == "wav16k" && n >= 44) DictationLogic.wavHeader(n - 44) + ByteArray(n - 44) else ByteArray(n)
        }
        a["text"] != null -> s(a["text"])!!.toByteArray()
        else -> ByteArray(0)
    }

    @Test
    fun requestVectorsClientCheck() {
        // Was der Client selbst prueft (Groesse, Kopf, Dauer) muss zum Server passen: gesendet wird nur, was er annaehme
        var n = 0
        for (r in vec["requests"]!!.jsonArray) {
            val o = r.jsonObject
            val type = s(o["type"]).orEmpty().substringBefore(';').trim()
            val fmt = when (type) {
                "audio/ogg" -> "ogg"
                "audio/wav", "audio/x-wav", "audio/wave" -> "wav"
                else -> continue
            }
            if (s(o["code"]) == "lang" || o["formats"] != null) continue
            val ok = o["status"]!!.jsonPrimitive.intOrNull == 200
            assertEquals(s(o["name"]), ok, DictationLogic.sendable(fmt, audioOf(o["audio"]!!.jsonObject)))
            n++
        }
        assertTrue("genug Faelle: $n", n >= 18)
    }

    @Test
    fun wavAndOggHeads() {
        val sixty = DictationLogic.wav(ShortArray(16_000 * 60), 16_000 * 60)
        assertEquals(1_920_044, sixty.size)                                       // passt unter 2 MiB
        val info = DictationLogic.wavInfo(sixty)!!
        assertTrue(info.ok)
        assertEquals(60.0, info.duration, 1e-9)
        assertTrue(DictationLogic.sendable("wav", sixty))
        assertEquals(60.0, DictationLogic.duration("wav", sixty)!!, 1e-9)
        // 16-Bit-Werte little-endian
        val w = DictationLogic.wav(shortArrayOf(0x1234, -2), 2)
        assertEquals(0x34.toByte(), w[44]); assertEquals(0x12.toByte(), w[45]); assertEquals(0xfe.toByte(), w[46]); assertEquals(0xff.toByte(), w[47])
        assertEquals("RIFF", String(w, 0, 4)); assertEquals("WAVE", String(w, 8, 4)); assertEquals("fmt ", String(w, 12, 4)); assertEquals("data", String(w, 36, 4))
        // LIST-Block vor data ist erlaubt
        val list = "LIST".toByteArray() + byteArrayOf(4, 0, 0, 0) + "INFO".toByteArray()
        val withList = w.copyOfRange(0, 36) + list + w.copyOfRange(36, w.size)
        assertEquals(2.0 / 16_000, DictationLogic.wavInfo(withList)!!.duration, 1e-12)
        // kaputte Laenge -> null statt Absturz
        assertNull(DictationLogic.wavInfo(w.copyOfRange(0, 30)))
        val bad = w.copyOf(); bad[16] = 0x7f; bad[19] = 0x7f
        assertNull(DictationLogic.wavInfo(bad))
        // Ogg: Dauer = (letzte Granule - pre-skip) / 48000, wie der Server
        val ogg = OggOpus.mux(List(3000) { byteArrayOf(0x08) }, 312, serial = 1)
        assertEquals((3000 * 960 - 312) / 48_000.0, DictationLogic.duration("ogg", ogg)!!, 1e-9)
        assertTrue(DictationLogic.sendable("ogg", ogg))
        assertFalse(DictationLogic.sendable("ogg", OggOpus.mux(List(3030) { byteArrayOf(0x08) }, 312, serial = 1)))   // 60,6 s
        assertFalse(DictationLogic.sendable("ogg", ByteArray(0)))
        assertFalse(DictationLogic.sendable("wav", ogg))
        assertFalse(DictationLogic.sendable("ogg", sixty))
        assertFalse(DictationLogic.sendable("wav", sixty, maxBytes = 1_000_000))
        assertEquals("audio/ogg", DictationLogic.contentType("ogg"))
        assertEquals("audio/wav", DictationLogic.contentType("wav"))
    }

    // ------------------------------------------------------------------ Einfuegen und Senden

    @Test
    fun insertAtCursor() {
        fun ins(cur: String, a: Int, b: Int, p: String, max: Int = 1000) = DictationLogic.insert(cur, a, b, p, max)
        assertEquals(DictationLogic.Inserted("Erinner mich", 12), ins("", 0, 0, "  Erinner mich "))
        // an der Marke, Leerzeichen an beiden Naehten
        assertEquals(DictationLogic.Inserted("Bitte morgen um 9 Uhr anrufen", 21), ins("Bitte anrufen", 6, 6, "morgen um 9 Uhr"))
        assertEquals(DictationLogic.Inserted("Hallo Welt", 10), ins("Hallo", 5, 5, "Welt"))
        // Auswahl ersetzen (auch rueckwaerts gewaehlt)
        assertEquals(DictationLogic.Inserted("Ruf Anna an", 8), ins("Ruf Bob an", 8, 4, "Anna"))
        // vor Satzzeichen kein Leerzeichen
        assertEquals("Ruf Anna.", ins("Ruf .", 4, 4, "Anna")!!.text)
        // Marke ausserhalb -> geklemmt
        assertEquals("ab c", ins("ab", 9, 9, "c")!!.text)
        // leer -> nichts (Feld bleibt)
        assertNull(ins("x", 1, 1, "   "))
        // Grenze: Rest abgeschnitten, nie mehr als max
        val r = ins("12345", 5, 5, "abcdefgh", max = 10)!!
        assertEquals("12345 abcd", r.text)
        assertTrue(r.text.length <= 10)
        assertNull(ins("1234567890", 10, 10, "x", max = 10))
    }

    @Test
    fun inputOnlyForDictatedJobs() {
        assertEquals("dictation", DictationLogic.input(true, true, "Treffen absagen"))
        assertNull(DictationLogic.input(false, true, "Treffen absagen"))
        assertNull(DictationLogic.input(true, false, "Treffen absagen"))              // ohne aistt1 nie senden
        assertNull(DictationLogic.input(true, true, "  "))
        assertNull(DictationLogic.input(true, true, "x", shared = true))
        assertNull(DictationLogic.input(true, true, "x", recipe = true))
        // Koerper wie die Vektoren jobs (diktiert, Warnung, Anrede)
        for (j in vec["jobs"]!!.jsonArray) {
            val b = j.jsonObject["body"]!!.jsonObject
            if (s(b["input"]) != "dictation" || j.jsonObject["status"]!!.jsonPrimitive.intOrNull != 200) continue
            if (b.keys != setOf("text", "input", "thread")) continue
            assertEquals(b, SagaLogic.giveBody(s(b["text"])!!, thread = true, input = "dictation"))
        }
        assertFalse(SagaLogic.giveBody("x", thread = true).containsKey("input"))
        // nie zusammen mit geteiltem Inhalt
        val sh = SharedPayload(text = "t", url = "https://example.org/a", title = null)
        assertFalse(SagaLogic.giveBody("x", thread = true, shared = sh, input = "dictation").containsKey("input"))
        assertFalse(SagaLogic.giveBody("x", input = "foo").containsKey("input"))
    }

    @Test
    fun serverAnswers() {
        val ex = vec["examples"]!!.jsonObject
        fun ans(k: String): Result {
            val e = ex[k]!!.jsonObject
            var body = e["body"]!!.jsonObject
            // {"$repeat": s, "n": k} = s*k
            (body["text"] as? JsonObject)?.let { t -> body = JsonObject(body + ("text" to JsonPrimitive(s(t["\$repeat"])!!.repeat(t["n"]!!.jsonPrimitive.intOrNull!!)))) }
            return DictationLogic.result(e["status"]!!.jsonPrimitive.intOrNull!!, body.toString())
        }
        assertEquals(Result.Text("Erinner mich Freitag an den Pavillon", false), ans("ok"))
        val cut = ans("ok_cut") as Result.Text
        assertEquals(1000, cut.text.length)
        assertTrue(cut.cut)
        assertEquals(Result.Nothing, ans("leer_verstanden"))
        assertEquals(Result.TooBig, ans("too_big_eigen"))
        assertEquals(Result.TooBig, ans("too_big_grenze"))
        for (k in listOf("format", "too_long", "key", "ai", "consent", "off", "device_only", "busy", "rate", "full", "upstream", "blocked", "timeout")) {
            val e = ans(k) as Result.Error
            assertEquals(k, s(ex[k]!!.jsonObject["body"]!!.jsonObject["error"]), e.message)  // fertiger Systemtext des Servers
        }
        assertTrue(DictationLogic.reloadAfter(ans("off") as Result.Error))
        assertTrue(DictationLogic.reloadAfter(ans("blocked") as Result.Error))
        assertTrue(DictationLogic.reloadAfter(ans("device_only") as Result.Error))
        assertTrue(DictationLogic.reloadAfter(ans("consent") as Result.Error))
        assertFalse(DictationLogic.reloadAfter(ans("rate") as Result.Error))
        assertFalse(DictationLogic.reloadAfter(ans("busy") as Result.Error))
        // Steuerzeichen weg (Zeilenumbruch bleibt), Leerraum an den Enden weg
        assertEquals(Result.Text("a\nb", false), DictationLogic.result(200, """{"text":"  a\u0007\nb\t "}"""))
        // kaputt -> Fehler ohne Text (ui.failed)
        assertEquals(Result.Error(null, null, 200), DictationLogic.result(200, "nicht json"))
        assertEquals(Result.Error(null, null, 502), DictationLogic.result(502, "<html>"))
    }

    // ------------------------------------------------------------------ Quelltext

    private fun sources(): List<File> {
        val root = listOf(File("src/main/java"), File("app/src/main/java")).first { it.exists() }
        return root.walkTopDown().filter { it.isFile && it.name.endsWith(".kt") }.toList()
    }

    @Test
    fun onlyOnDeviceRecognizerNoFiles() {
        val all = sources()
        val bad = listOf("createSpeechRecognizer(", "EXTRA_PREFER_OFFLINE", "RecognizerIntent.ACTION_VOICE_SEARCH")
        for (f in all) {
            val t = f.readText()
            for (b in bad) assertFalse("${f.name}: $b", t.contains(b))
        }
        val d = all.first { it.name == "Dictation.kt" }.readText()
        assertTrue(d.contains("SpeechRecognizer.createOnDeviceSpeechRecognizer(app)"))
        assertTrue(d.contains("checkRecognitionSupport"))
        assertTrue(d.contains("triggerModelDownload"))
        // Ton nie in eine Datei, keinen Cache, kein Multipart
        for (f in all.filter { it.name in setOf("Dictation.kt", "DictationLogic.kt", "SagaDictation.kt") }) {
            val t = f.readText()
            for (b in listOf("FileOutputStream", "File(", "cacheDir", "filesDir", "createTempFile", "openFileOutput", "MultipartBody", "RandomAccessFile")) {
                assertFalse("${f.name}: $b", t.contains(b))
            }
        }
        // Auflage 6: dieselbe Ersatzfrist nach "Fertig" und nach onEndOfSpeech (ein Weg, eine Konstante)
        assertEquals(10_000L, DictationLogic.RESULT_WAIT_MS)
        assertEquals(1, Regex("delay\\(DictationLogic.RESULT_WAIT_MS\\)").findAll(d).count())
        assertFalse("keine zweite feste Frist", d.contains("delay(10_000)"))
        val end = d.substringAfter("override fun onEndOfSpeech()").substringBefore("override fun onError")
        assertTrue("onEndOfSpeech startet die Frist", end.contains("armResultFallback(r)"))
        val done = d.substringAfter("fun done()").substringBefore("fun cancel()")
        assertTrue("Fertig startet die Frist", done.contains("armResultFallback(r)"))
        // way() liest probedLang zuerst - das muss Compose-Zustand sein, sonst zeichnet das Ende der Pruefung nicht neu
        assertTrue(d.contains("private var probedLang by mutableStateOf<String?>(null)"))
        // Auflage 7: Schalter bei jedem Betreten (LaunchedEffect ohne "nur wenn null") und beim Zurueckkehren neu laden
        val ui = all.first { it.name == "SagaDictation.kt" }.readText()
        assertFalse(ui.contains("ctl.pref == null"))
        assertTrue(ui.contains("LaunchedEffect(ctl, aistt1) { reloadPref() }"))
        assertTrue(ui.contains("Lifecycle.Event.ON_START) reloadPref()"))
        // in der Adresse nur lang
        assertTrue(d.contains("\"api/ai/transcribe?lang=\$lang\""))
        val manifest = listOf(File("src/main/AndroidManifest.xml"), File("app/src/main/AndroidManifest.xml")).first { it.exists() }.readText()
        assertTrue(manifest.contains("android.permission.RECORD_AUDIO"))
        assertTrue(manifest.contains("android.speech.RecognitionService"))
    }

    @Test
    fun limits() {
        val l = vec["limits"]!!.jsonObject
        assertEquals(l["max_s"]!!.jsonPrimitive.intOrNull, DictationLogic.MAX_S)
        assertEquals(l["max_bytes"]!!.jsonPrimitive.intOrNull, DictationLogic.MAX_BYTES)
        assertEquals(l["text_max"]!!.jsonPrimitive.intOrNull, DictationLogic.TEXT_MAX)
        assertEquals(l["client_timeout_s"]!!.jsonPrimitive.intOrNull?.toLong(), DictationLogic.CLIENT_TIMEOUT_S)
        assertEquals(l["wav"]!!.jsonObject["rate_send"]!!.jsonPrimitive.intOrNull, DictationLogic.WAV_RATE)
        assertEquals(l["langs"]!!.jsonArray.map { s(it) }.toSet(), DictationLogic.LANGS.toSet())
        assertEquals(s(vec["feature"]), DictationLogic.FEATURE)
    }
}
