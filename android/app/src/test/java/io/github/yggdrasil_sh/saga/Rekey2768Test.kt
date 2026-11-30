package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.data.AccountKey
import io.github.yggdrasil_sh.saga.data.ApiException
import io.github.yggdrasil_sh.saga.data.AuthApi
import io.github.yggdrasil_sh.saga.data.AuthSession
import io.github.yggdrasil_sh.saga.data.LoginResult
import io.github.yggdrasil_sh.saga.data.MemorySecretStore
import io.github.yggdrasil_sh.saga.data.SecureStore
import io.github.yggdrasil_sh.saga.data.ServerSettings
import io.github.yggdrasil_sh.saga.data.SignOutChat
import io.github.yggdrasil_sh.saga.util.UiText
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 2768: Anmelden/Reparieren (adopt) und Rueckholung schluesseln den Chat-Stand um */
class Rekey2768Test {
    private val server = "https://saga.example.org"

    private class Settings(server: String, account: String, key: String) : ServerSettings {
        override val server = MutableStateFlow(server)
        override val account = MutableStateFlow(account)
        override val accountKey = MutableStateFlow(key)
        override suspend fun setServer(value: String) { server.value = value }
        override suspend fun setAccount(value: String) { account.value = value }
        override suspend fun setAccountKey(value: String) { accountKey.value = value }
        override suspend fun clearRecent() {}
    }

    private class Api(val name: String, val username: String?) : AuthApi {
        override suspend fun pair(server: String, code: String, device: String, wantAppKey: Boolean) =
            LoginResult(ok = true, name = name, deviceToken = "hkd_N", appKey = "hk_N")
        override suspend fun exchange(server: String, code: String, verifier: String, device: String, wantAppKey: Boolean) =
            LoginResult(ok = true, name = name, deviceToken = "hkd_N", appKey = "hk_N")
        override suspend fun forget(server: String, deviceToken: String) {}
        override suspend fun username(server: String): String? = username ?: throw ApiException(404, UiText.Raw("x"))
    }

    private fun run(oldKey: String, oldName: String, newName: String, user: String?, mem: MemorySecretStore, extra: MutableList<String> = ArrayList()): Settings {
        val sec = SecureStore(mem)
        sec.setCredentials(server, "hkd_ALT", "hk_ALT")
        val s = Settings(server, oldName, oldKey)
        val auth = AuthSession(s, sec, Api(newName, user), "T", false, io = Dispatchers.Unconfined, clearLocal = {},
            rekeyExtra = { o, n -> extra += "$o>$n" })
        kotlinx.coroutines.runBlocking { auth.exchange(server, "c", "v") }
        return s
    }

    private fun mem(vararg kv: Pair<String, String>) = MemorySecretStore().also { m -> kv.forEach { m.put(it.first, it.second) } }

    @Test
    fun adoptKeepChatSchluesseltUm() {
        val m = mem("chat_keys:$server|legacy:anna" to "K", "push_local:$server|legacy:anna" to "{abo}")
        val extra = ArrayList<String>()
        val s = run("legacy:anna", "anna", "anna", "anna", m, extra)
        assertEquals("uid:anna", s.accountKey.value)
        assertEquals("K", m.get("chat_keys:$server|uid:anna"))
        assertEquals("{abo}", m.get("push_local:$server|uid:anna"))
        assertNull(m.get("chat_keys:$server|legacy:anna"))
        assertEquals(listOf("$server|legacy:anna>$server|uid:anna"), extra)
    }

    @Test
    fun adoptMitLeererKennungNimmtAltenBereichMit() {
        val m = mem("chat_keys:$server|" to "K")
        run("", "anna", "anna", "anna", m)
        assertEquals("K", m.get("chat_keys:$server|uid:anna"))
    }

    @Test
    fun adoptAnderesKontoSchluesseltNichtUm() {
        // anderer Name, nicht stabil: keepOnRepair haelt die Daten, sie wandern aber nie zum fremden Konto
        val m = mem("chat_keys:$server|legacy:anna" to "K")
        run("legacy:anna", "anna", "bob", "bob", m)
        assertEquals("K", m.get("chat_keys:$server|legacy:anna"))
        assertNull(m.get("chat_keys:$server|uid:bob"))
        // sicher anderes Konto (uid -> andere uid): Chat wird geloescht, nichts umgeschluesselt
        val m2 = mem("chat_keys:$server|uid:anna" to "K")
        run("uid:anna", "anna", "bob", "bob", m2)
        assertNull(m2.get("chat_keys:$server|uid:bob"))
        assertNull(m2.get("chat_keys:$server|uid:anna"))
    }

    @Test
    fun adoptKonfliktBehaeltBeide() {
        val m = mem("chat_keys:$server|legacy:anna" to "ALT", "chat_keys:$server|uid:anna" to "NEU")
        run("legacy:anna", "anna", "anna", "anna", m)
        assertEquals("ALT", m.get("chat_keys:$server|legacy:anna"))
        assertEquals("NEU", m.get("chat_keys:$server|uid:anna"))
    }

    @Test
    fun rueckholungLegacyZuUid() {
        val m = mem("chat_keys:$server|legacy:anna" to "K", "chat_rh_5:$server|legacy:anna" to "R")
        val s = SecureStore(m)
        val olds = SignOutChat.recoveryScopes(server, "uid:anna", "anna")
        assertEquals(listOf("$server|legacy:anna", "$server|name:anna"), olds)
        assertEquals(2, s.recoverChat("$server|uid:anna", olds))
        assertEquals("K", m.get("chat_keys:$server|uid:anna"))
        assertEquals("R", m.get("chat_rh_5:$server|uid:anna"))
        assertNull(m.get("chat_keys:$server|legacy:anna"))
    }

    @Test
    fun rueckholungNameZuUidUndZweiterLaufAendertNichts() {
        val m = mem("chat_keys:$server|name:anna" to "K")
        val s = SecureStore(m)
        val olds = SignOutChat.recoveryScopes(server, "uid:anna", "")
        assertEquals(1, s.recoverChat("$server|uid:anna", olds))
        val before = m.names().associateWith { m.get(it) }
        assertEquals(0, s.recoverChat("$server|uid:anna", olds))
        assertEquals(before, m.names().associateWith { m.get(it) })
    }

    @Test
    fun rueckholungKonfliktUndVorhandenerStand() {
        val m = mem("chat_keys:$server|legacy:anna" to "ALT", "chat_keys:$server|uid:anna" to "NEU", "chat_rh_5:$server|legacy:anna" to "R")
        val s = SecureStore(m)
        // unter uid liegt schon Chat-Stand: nichts anfassen
        assertEquals(0, s.recoverChat("$server|uid:anna", SignOutChat.recoveryScopes(server, "uid:anna", "anna")))
        assertEquals("ALT", m.get("chat_keys:$server|legacy:anna"))
        assertEquals("R", m.get("chat_rh_5:$server|legacy:anna"))
        // direkter Konflikt bei rekeyScope: beide bleiben
        assertEquals(0, s.rekeyScope("$server|legacy:anna", "$server|uid:anna").let { if (m.get("chat_keys:$server|legacy:anna") == "ALT") 0 else 1 })
        assertEquals("NEU", m.get("chat_keys:$server|uid:anna"))
    }

    @Test
    fun rueckholungNurFuerStabileKennungUndFremdeKontenBleiben() {
        assertTrue(SignOutChat.recoveryScopes(server, "legacy:anna", "anna").isEmpty())
        assertTrue(SignOutChat.recoveryScopes("", "uid:anna", "anna").isEmpty())
        val m = mem("chat_keys:$server|legacy:bob" to "B")
        val s = SecureStore(m)
        assertEquals(0, s.recoverChat("$server|uid:anna", SignOutChat.recoveryScopes(server, "uid:anna", "anna")))
        assertEquals("B", m.get("chat_keys:$server|legacy:bob"))
        assertTrue(!AccountKey.isStable("legacy:anna"))
    }
}
