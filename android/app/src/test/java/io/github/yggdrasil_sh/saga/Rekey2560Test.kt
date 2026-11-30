package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.data.AccountRekey
import io.github.yggdrasil_sh.saga.data.MemorySecretStore
import io.github.yggdrasil_sh.saga.data.SecureStore
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** 2560: Wechsel der Konto-Kennung nimmt Push-Abo und Chat-Stand mit */
class Rekey2560Test {
    private val server = "https://saga.example.org"

    private fun store(vararg kv: Pair<String, String>) = MemorySecretStore().also { m -> kv.forEach { m.put(it.first, it.second) } }

    @Test
    fun pushAboWandertVonLeeremSchluesselAufLegacy() {
        val m = store("push_local:$server|" to "{abo}", "chat_keys:$server|" to "K", "chat_rh_5:$server|" to "R")
        val s = SecureStore(m)
        assertEquals(3, s.rekeyScope("$server|", "$server|legacy:anna"))
        assertEquals("{abo}", s.get("push_local:$server|legacy:anna"))
        assertEquals("K", s.get("chat_keys:$server|legacy:anna"))
        assertEquals("R", s.get("chat_rh_5:$server|legacy:anna"))
        assertNull(s.get("push_local:$server|"))
        assertNull(s.get("chat_keys:$server|"))
    }

    @Test
    fun zweiterLaufAendertNichts() {
        val m = store("push_local:$server|" to "{abo}")
        val s = SecureStore(m)
        s.rekeyScope("$server|", "$server|legacy:anna")
        val before = m.names().associateWith { m.get(it) }
        assertEquals(0, s.rekeyScope("$server|", "$server|legacy:anna"))
        assertEquals(before, m.names().associateWith { m.get(it) })
    }

    @Test
    fun neuerEintragWirdNichtUeberschriebenAlterBleibt() {
        val m = store("chat_keys:$server|" to "{alt}", "chat_keys:$server|legacy:anna" to "{neu}")
        val s = SecureStore(m)
        assertEquals(0, s.rekeyScope("$server|", "$server|legacy:anna"))
        assertEquals("{neu}", s.get("chat_keys:$server|legacy:anna"))
        assertEquals("{alt}", s.get("chat_keys:$server|"))           // im Zweifel nichts verwerfen (Chat-Schluessel)
    }

    @Test
    fun gleicherWertUnterNeuemSchluesselAlterWirdAufgeraeumt() {
        val m = store("chat_keys:$server|" to "K", "chat_keys:$server|legacy:anna" to "K")   // Abbruch nach dem Kopieren
        val s = SecureStore(m)
        assertEquals(0, s.rekeyScope("$server|", "$server|legacy:anna"))
        assertEquals("K", s.get("chat_keys:$server|legacy:anna"))
        assertNull(s.get("chat_keys:$server|"))
    }

    @Test
    fun andereServerKontenUndFremdeNamenBleiben() {
        val m = store(
            "push_local:https://other.example.org|" to "{x}",
            "push_local:$server|legacy:bob" to "{bob}",
            "device_token:$server|" to "t",
        )
        val s = SecureStore(m)
        assertEquals(0, s.rekeyScope("$server|", "$server|legacy:anna"))
        assertEquals("{x}", s.get("push_local:https://other.example.org|"))
        assertEquals("{bob}", s.get("push_local:$server|legacy:bob"))
        assertEquals("t", s.get("device_token:$server|"))
    }

    @Test
    fun legacyAufUidUndLeereScopesTuenNichts() {
        val m = store("push_local:$server|legacy:anna" to "{abo}")
        val s = SecureStore(m)
        assertEquals(1, s.rekeyScope("$server|legacy:anna", "$server|uid:anna"))
        assertEquals("{abo}", s.get("push_local:$server|uid:anna"))
        assertEquals(0, s.rekeyScope("", "x"))
        assertEquals(0, s.rekeyScope("a", "a"))
    }

    @Test
    fun prefsPlanUeberschreibtNichts() {
        // Namen wie in PushService: "push_names:" + "push_local:<server>|<kennung>"
        val ex = setOf("push_names:push_local:s|", "push_user_off:push_local:s|", "push_user_off:push_local:s|legacy:a")
        assertEquals(listOf("push_names:push_local:s|" to "push_names:push_local:s|legacy:a"), AccountRekey.plan(ex, "s|", "s|legacy:a"))
        assertEquals(emptyList<Pair<String, String>>(), AccountRekey.plan(setOf("push_names:s|"), "s|", "s|legacy:a"))
        assertEquals(emptyList<Pair<String, String>>(), AccountRekey.plan(ex, "s|", "s|"))
    }
}
