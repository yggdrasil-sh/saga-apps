package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.data.Mfa
import io.github.yggdrasil_sh.saga.data.VersionInfo
import io.github.yggdrasil_sh.saga.data.VersionRefreshGate
import io.github.yggdrasil_sh.saga.util.Versions
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 2882: deutlicher Update-Hinweis - Rechnung (Maximum, -rc, unlesbar, offline), Feld min_app_strict, Drosselung, 503 */
class AppTooOld2882Test {
    private val json = Json { ignoreUnknownKeys = true }

    @Test fun maximumOfMinAppAndStrict() {
        assertEquals("2.6.0", Versions.required("1.0.0", "2.6.0"))
        assertEquals("2.6.0", Versions.required("2.6.0", "1.5.0"))
        assertEquals("1.0.0", Versions.required("1.0.0", null))
        assertEquals("2.6.0", Versions.required(null, "2.6.0"))
        assertNull(Versions.required(null, null))
        assertEquals("2.6.0", Versions.tooOldFor("2.5.9", "1.0.0", "2.6.0"))
        assertNull(Versions.tooOldFor("2.6.0", "1.0.0", "2.6.0"))
        assertNull(Versions.tooOldFor("2.7.1", "1.0.0", "2.6.0"))
        assertEquals("2.6.0", Versions.tooOldFor("1.9.0", "2.6.0", "2.0.0"))      // allgemeines min_app darf groesser sein
    }

    @Test fun rcAndDebugNeverFalseAlarm() {
        assertNull(Versions.tooOldFor("2.6.0-rc.3", "1.0.0", "2.6.0"))            // rc zaehlt als x.y.z
        assertNull(Versions.tooOldFor("2.6.0-debug", "1.0.0", "2.6.0"))
        assertEquals("2.6.0", Versions.tooOldFor("2.5.0-rc.9", "1.0.0", "2.6.0"))  // echt aelter bleibt aelter
        assertNull(Versions.tooOldFor("2.6.1", "1.0.0", "2.6.0-rc.2"))
    }

    @Test fun unreadableNeverFalseAlarm() {
        assertNull(Versions.tooOldFor("dev", "1.0.0", "2.6.0"))                    // eigene Version unlesbar
        assertNull(Versions.tooOldFor("", "1.0.0", "2.6.0"))
        assertNull(Versions.tooOldFor(null, "1.0.0", "2.6.0"))
        assertNull(Versions.tooOldFor("2.5.0", "abc", "xyz"))                      // Anforderung unlesbar
        assertNull(Versions.tooOldFor("2.5.0", "", " "))
        assertEquals("1.0.0", Versions.tooOldFor("0.9.0", "1.0.0", "kaputt"))      // lesbarer Teil zaehlt trotzdem
        assertNull(Versions.strict("2.x"))
    }

    @Test fun offlineNothingKnownNoBanner() {
        assertNull(Versions.tooOldFor("2.5.0", null, null))                        // kein /api/version erhalten
    }

    @Test fun versionInfoReadsStrictField() {
        val v = json.decodeFromString(VersionInfo.serializer(), """{"version":"2.7.0","min_app":"1.0.0","min_app_strict":"2.6.0"}""")
        assertEquals("2.6.0", v.minAppStrict)
        assertNull(json.decodeFromString(VersionInfo.serializer(), """{"version":"2.7.0","min_app_strict":null}""").minAppStrict)
        val old = json.decodeFromString(VersionInfo.serializer(), this::class.java.getResource("/e1/version.json")!!.readText())
        assertNull(old.minAppStrict)                                               // aeltere Server: Feld fehlt
        assertEquals("1.0.0", old.minApp)
    }

    @Test fun refreshAtMostOncePerMinute() {
        val g = VersionRefreshGate(60_000L)
        assertTrue(g.allow(1_000))
        assertFalse(g.allow(30_000))
        assertFalse(g.allow(60_999))
        assertTrue(g.allow(61_000))
        assertFalse(g.allow(100_000))
        assertTrue(g.allow(121_000))
        assertTrue(VersionRefreshGate(60_000L).allow(0))
    }

    @Test fun mfaSetupRequired503IsRecognised() {
        val b = """{"error":"x","code":"mfa_setup_required"}"""
        assertTrue(Mfa.isRequired(403, b))
        assertTrue(Mfa.isRequired(503, b))
        assertFalse(Mfa.isRequired(503, """{"error":"wartung"}"""))
        assertFalse(Mfa.isRequired(503, """{"mfa_setup":true}"""))                 // 503 nur mit ausdruecklichem Code
        assertFalse(Mfa.isRequired(503, ""))
        assertFalse(Mfa.isRequired(500, b))
    }
}
