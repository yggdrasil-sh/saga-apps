package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.data.AccountKey
import io.github.yggdrasil_sh.saga.data.ApiException
import io.github.yggdrasil_sh.saga.data.AuthApi
import io.github.yggdrasil_sh.saga.data.AuthSession
import io.github.yggdrasil_sh.saga.data.LoginResult
import io.github.yggdrasil_sh.saga.data.PairStep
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

    private class Api(val name: String, val username: String?, val chatUid: String?) : AuthApi {
        override suspend fun pair(server: String, code: String, device: String, wantAppKey: Boolean): PairStep =
            PairStep.Done(LoginResult(ok = true, name = name, deviceToken = "hkd_N", appKey = "hk_N"))
        override suspend fun pairPoll(server: String, poll: String): PairStep = throw UnsupportedOperationException()
        override suspend fun exchange(server: String, code: String, verifier: String, device: String, wantAppKey: Boolean) =
            LoginResult(ok = true, name = name, deviceToken = "hkd_N", appKey = "hk_N")
        override suspend fun forget(server: String, deviceToken: String) {}
        override suspend fun username(server: String): String? = username ?: throw ApiException(404, UiText.Raw("x"))
        override suspend fun chatUid(server: String): String? = chatUid
    }

    private fun run(oldKey: String, oldName: String, newName: String, user: String?, mem: MemorySecretStore, extra: MutableList<String> = ArrayList(), chatUid: String? = "U1"): Settings {
        val sec = SecureStore(mem)
        sec.setCredentials(server, "hkd_ALT", "hk_ALT")
        val s = Settings(server, oldName, oldKey)
        val auth = AuthSession(s, sec, Api(newName, user, chatUid), "T", false, io = Dispatchers.Unconfined, clearLocal = {},
            rekeyExtra = { o, n -> extra += "$o>$n" })
        kotlinx.coroutines.runBlocking { auth.exchange(server, "c", "v") }
        return s
    }

    private fun keysOf(uid: String, v: String = "K") = """{"uid":"$uid","v":"$v"}"""

    private fun mem(vararg kv: Pair<String, String>) = MemorySecretStore().also { m -> kv.forEach { m.put(it.first, it.second) } }

    private val K1 = keysOf("U1")

    @Test
    fun adoptKeepChatSchluesseltUm() {
        val m = mem("chat_keys:$server|legacy:anna" to K1, "push_local:$server|legacy:anna" to "{abo}")
        val extra = ArrayList<String>()
        val s = run("legacy:anna", "anna", "anna", "anna", m, extra)
        assertEquals("uid:anna", s.accountKey.value)
        assertEquals(K1, m.get("chat_keys:$server|uid:anna"))
        assertEquals("{abo}", m.get("push_local:$server|uid:anna"))
        assertNull(m.get("chat_keys:$server|legacy:anna"))
        assertEquals(listOf("$server|legacy:anna>$server|uid:anna"), extra)
    }

    @Test
    fun adoptMitLeererKennungNimmtAltenBereichMit() {
        val m = mem("chat_keys:$server|" to K1)
        run("", "anna", "anna", "anna", m)
        assertEquals(K1, m.get("chat_keys:$server|uid:anna"))
    }

    @Test
    fun adoptGleicherAnzeigenameAberAndereUidSchluesseltNichtUm() {
        // Konto A (uid U1) war mit legacy: angemeldet, Konto B (uid U2) mit gleichem Anzeigenamen wird gekoppelt
        val m = mem("chat_keys:$server|legacy:anna" to K1, "chat_draft_7:$server|legacy:anna" to "geheim", "push_local:$server|legacy:anna" to "{abo}")
        val extra = ArrayList<String>()
        val s = run("legacy:anna", "anna", "anna", "anna2", m, extra, chatUid = "U2")
        assertEquals(K1, m.get("chat_keys:$server|legacy:anna"))
        assertEquals("geheim", m.get("chat_draft_7:$server|legacy:anna"))
        assertEquals("{abo}", m.get("push_local:$server|legacy:anna"))
        assertNull(m.get("chat_keys:$server|uid:anna2"))
        assertNull(m.get("chat_draft_7:$server|uid:anna2"))
        assertTrue(extra.isEmpty())
        assertEquals("uid:anna2", s.accountKey.value)
    }

    @Test
    fun adoptUidUnbekanntOderOhneChatKeysSchluesseltNichtUm() {
        val m = mem("chat_keys:$server|legacy:anna" to K1, "chat_rh_5:$server|legacy:anna" to "R")
        run("legacy:anna", "anna", "anna", "anna", m, chatUid = null)
        assertEquals(K1, m.get("chat_keys:$server|legacy:anna"))
        assertEquals("R", m.get("chat_rh_5:$server|legacy:anna"))
        assertNull(m.get("chat_keys:$server|uid:anna"))
        // kein chat_keys unter dem alten Scope: Push-Abo und Reste bleiben liegen
        val m2 = mem("chat_rh_5:$server|legacy:anna" to "R", "push_local:$server|legacy:anna" to "{abo}")
        run("legacy:anna", "anna", "anna", "anna", m2)
        assertEquals("R", m2.get("chat_rh_5:$server|legacy:anna"))
        assertEquals("{abo}", m2.get("push_local:$server|legacy:anna"))
        assertNull(m2.get("chat_rh_5:$server|uid:anna"))
    }

    @Test
    fun adoptAndereUidKontowechselLoeschtNurChatDesAltenKontos() {
        val m2 = mem("chat_keys:$server|uid:anna" to keysOf("U1"))
        run("uid:anna", "anna", "bob", "bob", m2, chatUid = "U2")
        assertNull(m2.get("chat_keys:$server|uid:bob"))
        assertNull(m2.get("chat_keys:$server|uid:anna"))
    }

    @Test
    fun adoptKonfliktBehaeltBeide() {
        val m = mem("chat_keys:$server|legacy:anna" to K1, "chat_keys:$server|uid:anna" to keysOf("U1", "NEU"))
        run("legacy:anna", "anna", "anna", "anna", m)
        assertEquals(K1, m.get("chat_keys:$server|legacy:anna"))
        assertEquals(keysOf("U1", "NEU"), m.get("chat_keys:$server|uid:anna"))
    }

    @Test
    fun rueckholungLegacyZuUid() {
        val m = mem("chat_keys:$server|legacy:anna" to K1, "chat_rh_5:$server|legacy:anna" to "R")
        val s = SecureStore(m)
        val olds = SignOutChat.recoveryScopes(server, "uid:anna", "anna")
        assertEquals(listOf("$server|legacy:anna", "$server|name:anna"), olds)
        assertEquals(2, s.recoverChat("$server|uid:anna", olds, "U1"))
        assertEquals(K1, m.get("chat_keys:$server|uid:anna"))
        assertEquals("R", m.get("chat_rh_5:$server|uid:anna"))
        assertNull(m.get("chat_keys:$server|legacy:anna"))
    }

    @Test
    fun rueckholungNameZuUidUndZweiterLaufAendertNichts() {
        val m = mem("chat_keys:$server|name:anna" to K1)
        val s = SecureStore(m)
        val olds = SignOutChat.recoveryScopes(server, "uid:anna", "")
        assertEquals(1, s.recoverChat("$server|uid:anna", olds, "U1"))
        val before = m.names().associateWith { m.get(it) }
        assertEquals(0, s.recoverChat("$server|uid:anna", olds, "U1"))
        assertEquals(before, m.names().associateWith { m.get(it) })
    }

    @Test
    fun rueckholungFremdeUidOderUnbekanntLaesstAllesLiegen() {
        val m = mem("chat_keys:$server|legacy:anna" to K1, "chat_draft_7:$server|legacy:anna" to "geheim", "chat_rh_5:$server|legacy:anna" to "R")
        val s = SecureStore(m)
        val olds = SignOutChat.recoveryScopes(server, "uid:anna", "anna")
        val before = m.names().associateWith { m.get(it) }
        assertEquals(0, s.recoverChat("$server|uid:anna", olds, "U2"))     // anderes Konto, gleicher Name
        assertEquals(0, s.recoverChat("$server|uid:anna", olds, null))
        assertEquals(0, s.recoverChat("$server|uid:anna", olds, ""))
        assertEquals(before, m.names().associateWith { m.get(it) })
        // ohne chat_keys unter dem alten Scope nichts
        val m2 = mem("chat_rh_5:$server|legacy:anna" to "R")
        assertEquals(0, SecureStore(m2).recoverChat("$server|uid:anna", olds, "U1"))
        assertEquals("R", m2.get("chat_rh_5:$server|legacy:anna"))
    }

    @Test
    fun rueckholungVorhandenerStandUndKonflikt() {
        val m = mem("chat_keys:$server|legacy:anna" to K1, "chat_keys:$server|uid:anna" to keysOf("U1", "NEU"), "chat_rh_5:$server|legacy:anna" to "R")
        val s = SecureStore(m)
        assertEquals(0, s.recoverChat("$server|uid:anna", SignOutChat.recoveryScopes(server, "uid:anna", "anna"), "U1"))
        assertEquals(K1, m.get("chat_keys:$server|legacy:anna"))
        assertEquals("R", m.get("chat_rh_5:$server|legacy:anna"))
        // direkter Konflikt: beide bleiben
        assertEquals(1, s.rekeyScopeIfOwner("$server|legacy:anna", "$server|uid:anna", "U1"))   // nur chat_rh_5 wandert
        assertEquals(K1, m.get("chat_keys:$server|legacy:anna"))
        assertEquals(keysOf("U1", "NEU"), m.get("chat_keys:$server|uid:anna"))
    }

    @Test
    fun rueckholungNurFuerStabileKennungUndFremdeKontenBleiben() {
        assertTrue(SignOutChat.recoveryScopes(server, "legacy:anna", "anna").isEmpty())
        assertTrue(SignOutChat.recoveryScopes("", "uid:anna", "anna").isEmpty())
        val m = mem("chat_keys:$server|legacy:bob" to keysOf("U1"))
        val s = SecureStore(m)
        assertEquals(0, s.recoverChat("$server|uid:anna", SignOutChat.recoveryScopes(server, "uid:anna", "anna"), "U1"))
        assertEquals(keysOf("U1"), m.get("chat_keys:$server|legacy:bob"))
        assertTrue(!AccountKey.isStable("legacy:anna"))
    }
}
