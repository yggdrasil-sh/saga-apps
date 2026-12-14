package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.data.AuthApi
import io.github.yggdrasil_sh.saga.data.AuthSession
import io.github.yggdrasil_sh.saga.data.LoginResult
import io.github.yggdrasil_sh.saga.data.PairStep
import io.github.yggdrasil_sh.saga.data.MemorySecretStore
import io.github.yggdrasil_sh.saga.data.SecureStore
import io.github.yggdrasil_sh.saga.data.ServerSettings
import io.github.yggdrasil_sh.saga.data.SignOutChat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** 2790: Chat-Schluessel bleiben, wenn nach abgelehntem /app/resume (clearCredentials leert tokenServer) dasselbe Konto neu anmeldet */
class Mfa2790Test {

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

    private class Api(val name: String, val username: String) : AuthApi {
        override suspend fun pair(server: String, code: String, device: String, wantAppKey: Boolean): PairStep =
            PairStep.Done(LoginResult(ok = true, name = name, deviceToken = "hkd_N", appKey = "hk_N"))
        override suspend fun pairPoll(server: String, poll: String): PairStep = throw UnsupportedOperationException()
        override suspend fun exchange(server: String, code: String, verifier: String, device: String, wantAppKey: Boolean) = LoginResult(ok = true, name = name, deviceToken = "hkd_N", appKey = "hk_N")
        override suspend fun forget(server: String, deviceToken: String) {}
        override suspend fun username(server: String): String? = username
        override suspend fun chatUid(server: String): String? = "U1"
    }

    /** resume abgelehnt (clearCredentials leert auch tokenServer) -> Neuanmeldung */
    private fun relogin(newUser: String, mem: MemorySecretStore): Settings {
        val sec = SecureStore(mem)
        sec.setCredentials(server, "hkd_ALT", "hk_ALT")
        sec.clearCredentials()                                         // wie ApiClient.resumeBlocking bei 401/403
        assertNull(sec.tokenServer)
        val s = Settings(server, "anna", "uid:anna")
        val auth = AuthSession(s, sec, Api(newUser, newUser), "T", false, io = Dispatchers.Unconfined, clearLocal = {})
        runBlocking { auth.exchange(server, "c", "v") }
        return s
    }

    @Test
    fun gleichesKontoNachAbgelehntemResumeBehaeltChat() {
        val m = MemorySecretStore()
        m.put("chat_keys:$server|uid:anna", """{"uid":"U1"}""")
        m.put("chat_state:$server|uid:anna", "S")
        relogin("anna", m)
        assertEquals("""{"uid":"U1"}""", m.get("chat_keys:$server|uid:anna"))
        assertEquals("S", m.get("chat_state:$server|uid:anna"))
    }

    @Test
    fun anderesKontoNachAbgelehntemResumeTrenntWieBisher() {
        val m = MemorySecretStore()
        m.put("chat_keys:$server|uid:anna", """{"uid":"U1"}""")
        relogin("bob", m)
        assertNull(m.get("chat_keys:$server|uid:anna"))
    }

    @Test
    fun vorigerServer() {
        assertEquals("https://a", SignOutChat.previousServer("https://a", "https://b"))
        assertEquals("https://b", SignOutChat.previousServer(null, "https://b"))
        assertEquals("https://b", SignOutChat.previousServer("", "https://b"))
    }
}
