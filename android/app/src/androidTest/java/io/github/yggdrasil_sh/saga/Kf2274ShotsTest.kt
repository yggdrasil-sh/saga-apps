package io.github.yggdrasil_sh.saga

import android.os.Build
import androidx.test.ext.junit.runners.AndroidJUnit4
import io.github.yggdrasil_sh.saga.ai.Dictation
import io.github.yggdrasil_sh.saga.ai.DictationLogic
import io.github.yggdrasil_sh.saga.ui.saga.SagaSessions
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.FixMethodOrder
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.MethodSorters
import java.io.File

/**
 * 2.6 K-F (Bugs-DB 2274 Android) auf dem Geraet mit Fake-Server (Kf2274Base): Ort "Saga" mit Mikro-Knopf "Diktieren"
 * (48 dp), Zeile stt.notice vor dem ersten Start, erster Tipp nur Hinweis (keine Anfrage), zweiter startet die Aufnahme
 * (Zeit, Pegel, Grenze, Fertig/Abbrechen), Fertig -> POST /api/ai/transcribe (roh, nur lang in der Adresse) -> Text im
 * Feld, nie gesendet; "Auftrag geben" -> input "dictation" -> Plan-Karte "Diktiert" + ⚠ warn_text; Detail mit Sie-Text vom
 * Server; Einstellung "Diktat nur auf dem Gerät" -> PUT prefs -> kein Knopf; ohne aistt1 kein Server-Knopf. Der Geraete-Weg
 * wird fuer den Server-Teil als "beim Start ausgefallen" gesetzt (das Emulator-Abbild kann on-device erkennen oder nicht -
 * der gefundene Stand steht in shots/kf-geraet.txt). Bilder kf-*-nachher.png. Emulator ohne Ton (-no-audio): die
 * Aufnahme ist Stille.
 */
@RunWith(AndroidJUnit4::class)
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
class Kf2274ShotsTest : Kf2274Base() {
    private fun big(n: android.view.accessibility.AccessibilityNodeInfo, what: String) {
        val (w, h) = hitDp(n)
        assertTrue("$what: Trefferflaeche ${w}x$h dp >= 48", w >= 47.5f && h >= 47.5f)
    }

    @Before fun perms() {
        for (p in listOf("android.permission.POST_NOTIFICATIONS", "android.permission.ACCESS_LOCAL_NETWORK", "android.permission.RECORD_AUDIO")) {
            try { ins.uiAutomation.grantRuntimePermission(ctx.packageName, p) } catch (_: Exception) {}
        }
        // frischer Stand: Hinweis noch nie bestaetigt
        ctx.getSharedPreferences("saga_dictation", android.content.Context.MODE_PRIVATE).edit().clear().commit()
    }

    /** Knopf verschwindet (Neuzeichnen abwarten, hoechstens 5 s) */
    private fun gone(d: String): Boolean {
        val end = System.currentTimeMillis() + 5000
        while (System.currentTimeMillis() < end) {
            if (desc(d, 300) == null) return true
            Thread.sleep(300)
        }
        return false
    }

    /** Eintrag der unteren Leiste (unteres Fuenftel des Bildschirms), nicht gleichnamige Texte im Inhalt */
    private fun bottomTab(label: String): android.view.accessibility.AccessibilityNodeInfo? {
        val h = ctx.resources.displayMetrics.heightPixels
        return find(8000) { n ->
            val r = android.graphics.Rect().also { n.getBoundsInScreen(it) }
            (n.text?.toString() == label || n.contentDescription?.toString() == label) && r.top > h * 0.8
        }
    }

    /** echter Tipp (Shell "input tap") in die Mitte des Knotens */
    private fun tap(n: android.view.accessibility.AccessibilityNodeInfo) {
        val r = android.graphics.Rect().also { n.getBoundsInScreen(it) }
        ins.uiAutomation.executeShellCommand("input tap ${r.centerX()} ${r.centerY()}").use { pfd ->
            android.os.ParcelFileDescriptor.AutoCloseInputStream(pfd).readBytes()
        }
        Thread.sleep(600)
    }

    private fun session() = SagaSessions.of(app.repo, "${app.repo.server.value}|${app.repo.account.value}")

    private fun ctl(): Dictation {
        val end = System.currentTimeMillis() + 10_000
        while (System.currentTimeMillis() < end) {
            session().dictationCtl?.let { c -> if (c.probe != null) return c }
            Thread.sleep(200)
        }
        return session().dictationCtl!!
    }

    @Test fun a_serverWegBisPlanKarte() {
        launchMain().use {
            assertTrue("Ort Saga", openSaga())
            val c = ctl()
            File(dir, "kf-geraet.txt").writeText("sdk=${Build.VERSION.SDK_INT} onDevice=${c.onDevice} probe=${c.probe}\n")
            ins.runOnMainSync { c.deviceFailed = true }                       // Server-Weg erzwingen (wie "unavailable" beim Start)
            // "Als Auftrag" an
            click(text("Als Auftrag")!!)
            val mic = desc("Diktieren")
            assertNotNull("Knopf Diktieren", mic)
            big(mic!!, "Diktieren")
            assertNotNull("Hinweis vor dem ersten Start", text(notice))
            snap("saga-server-hinweis-nachher")
            // erster Tipp: nur der Hinweis, keine Aufnahme, keine Anfrage
            assertTrue(click(mic))
            Thread.sleep(800)
            assertNull("keine Aufnahme nach dem ersten Tipp", text("Aufnahme läuft", 1000))
            assertEquals(0, count("POST", "api/ai/transcribe"))
            assertTrue(c.primed)
            // zweiter Tipp startet
            assertTrue(click(desc("Diktieren")!!))
            val rec = text("Aufnahme läuft", 6000)
            if (rec == null) {
                File(dir, "kf-geraet.txt").appendText("aufnahme: nicht gestartet (${c.message})\n")
                throw AssertionError("Aufnahme startet nicht: ${c.message}")
            }
            assertNotNull("Grenze", text("Höchstens 60 Sekunden"))
            assertNotNull("Hinweis waehrend der Aufnahme", text(notice))
            val done = find { it.text?.toString() == "Fertig" }
            assertNotNull(done)
            big(done!!, "Fertig")
            assertNotNull(find { it.text?.toString() == "Abbrechen" })
            Thread.sleep(1500)
            snap("saga-aufnahme-nachher")
            click(done)
            // Text an der Schreibmarke, nie gesendet
            assertNotNull("Text im Feld", find(15000) { it.isEditable && (it.text?.toString() ?: "").contains(heard) })
            val t = last("POST", "api/ai/transcribe")!!
            assertEquals("nur lang in der Adresse", "lang=de", t.query)
            val ogg = Build.VERSION.SDK_INT >= 29
            assertEquals(if (ogg) "audio/ogg" else "audio/wav", t.type.substringBefore(';'))
            assertEquals(if (ogg) "OggS" else "RIFF", String(t.body, 0, 4, Charsets.US_ASCII))
            assertTrue("Dauer laut Kopf", (DictationLogic.duration(if (ogg) "ogg" else "wav", t.body) ?: 0.0) in 0.5..61.0)
            assertEquals("nie automatisch gesendet", 0, count("POST", "api/ai/jobs"))
            assertEquals(0, count("POST", "api/ai/thread"))
            assertFalse("Hinweis nach dem Start weg", text(notice, 1000) != null)
            snap("saga-diktiert-nachher")
            // Senden bleibt der Knopf der Person -> input dictation
            assertTrue(click(find { it.text?.toString() == "Auftrag geben" }!!))
            assertNotNull("Herkunft", text("Diktiert", 10000))
            assertNotNull("Warnung mit Text", text("Im diktierten Text stehen Anweisungen an die KI"))
            assertNotNull("Warnsymbol", find { it.text?.toString() == "⚠" })
            val b = Json.parseToJsonElement(last("POST", "api/ai/jobs")!!.text).jsonObject
            assertEquals("dictation", b["input"]!!.jsonPrimitive.content)
            assertEquals(heard, b["text"]!!.jsonPrimitive.content)
            Thread.sleep(800)
            snap("saga-plan-diktiert-nachher")
        }
    }

    @Test fun b_planDetailSie() {
        detailShot(8, "plan-detail-sie-nachher") {
            assertNotNull("Diktiert", text("Diktiert"))
            assertNotNull("Sie-Text vom Server unveraendert", text("Prüfen Sie, ob das Ihre Bitte ist."))
        }
    }

    @Test fun c_einstellung() {
        settingsShot("einstellung-nachher") {
            val sw = text("Diktat nur auf dem Gerät", 10000)
            assertNotNull("Schalter", sw)
            big(sw!!, "Diktat nur auf dem Gerät")
            assertTrue(click(sw))
            val end = System.currentTimeMillis() + 5000
            while (count("PUT", "api/ai/prefs") == 0 && System.currentTimeMillis() < end) Thread.sleep(200)
            assertTrue(last("PUT", "api/ai/prefs")!!.text.contains("\"dictation\":\"device\""))
        }
    }

    @Test fun d_nurGeraetOhneKnopf() {
        dictationPref = "device"
        launchMain().use {
            assertTrue(openSaga())
            val c = ctl()
            ins.runOnMainSync { c.deviceFailed = true; c.pref = "device" }
            Thread.sleep(800)
            assertTrue("kein Knopf bei nur auf dem Gerät ohne Geraete-Weg", gone("Diktieren"))
        }
    }

    @Test fun e_ohneAistt1OhneServerKnopf() {
        features = """"aishare1","aitoday1","jobpush1""""
        kotlinx.coroutines.runBlocking { app.repo.checkVersion() }
        launchMain().use {
            assertTrue(openSaga())
            val c = ctl()
            ins.runOnMainSync { c.deviceFailed = true; c.pref = "server" }
            Thread.sleep(800)
            val st = app.repo.ai.status.value
            val info = "features=${app.repo.serverFeatures.value} way=${c.way(st, app.repo.serverFeatures.value, "de")} failed=${c.deviceFailed} pref=${c.pref} same=${c === session().dictationCtl}"
            File(dir, "kf-geraet.txt").appendText("e: $info\n")
            assertTrue("ohne aistt1 kein Server-Weg ($info)", gone("Diktieren"))
            assertEquals(0, count("POST", "api/ai/transcribe"))
        }
    }

    @Test fun g_schalterBeimBetretenNeu() {
        // Auflage 7: auf einem anderen Geraet "nur auf dem Gerät" eingeschaltet -> nach erneutem Betreten kein Server-Knopf
        launchMain().use {
            assertTrue(openSaga())
            val c = ctl()
            ins.runOnMainSync { c.deviceFailed = true }
            assertNotNull("Server-Knopf", desc("Diktieren", 8000))
            dictationPref = "device"                                           // Server: jetzt "device"
            val n0 = synchronized(reqs) { reqs.size }
            tap(bottomTab("Heute")!!)
            assertNotNull("Heute", text("offene Aufgaben", 10000))
            val endGone = System.currentTimeMillis() + 5000
            while (text("Als Auftrag", 300) != null && System.currentTimeMillis() < endGone) Thread.sleep(200)
            var back = false
            repeat(3) { if (!back) { bottomTab("Saga")?.let { tap(it) }; back = text("Als Auftrag", 5000) != null } }
            assertTrue("zurueck in Saga", back)
            // erst das Neuladen abwarten, dann pruefen, dass der Knopf wegbleibt (nicht den Moment vor dem Zeichnen werten)
            val end = System.currentTimeMillis() + 5000
            while (c.pref != "device" && System.currentTimeMillis() < end) Thread.sleep(200)
            val after = synchronized(reqs) { reqs.drop(n0).joinToString { "${it.method} ${it.path}" } }
            assertEquals("Schalter beim Betreten neu geladen (danach: $after)", "device", c.pref)
            assertTrue("prefs mindestens zweimal geholt", count("GET", "api/ai/prefs") >= 2)
            assertNotNull("Feld steht", find(5000) { it.isEditable })
            Thread.sleep(800)
            assertNull("kein Knopf nach dem Neuladen", desc("Diktieren", 1500))
        }
    }

    @Test fun f_reineRegelnAufDemGeraet() {
        // ICU != JVM: dieselben Regeln auf dem Geraet
        assertEquals(DictationLogic.Way.SERVER, DictationLogic.decide(false, true, true, "server", true))
        assertEquals("Bitte morgen anrufen", DictationLogic.insert("Bitte anrufen", 6, 6, "morgen", 1000)!!.text)
        assertEquals("th", DictationLogic.lang("", "th"))
        val p = DictationLogic.NoticeLine(DictationLogic.Way.SERVER, notice)
        assertEquals(p, DictationLogic.noticeLine(true, p, DictationLogic.Way.NONE, null))
        assertEquals(60.0, DictationLogic.wavInfo(DictationLogic.wav(ShortArray(960_000), 960_000))!!.duration, 1e-9)
    }
}
