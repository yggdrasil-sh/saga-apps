package io.github.yggdrasil_sh.saga.data

import io.github.yggdrasil_sh.saga.push.NotifyReply
import io.github.yggdrasil_sh.saga.R
import io.github.yggdrasil_sh.saga.auth.PairLink
import io.github.yggdrasil_sh.saga.auth.PairTarget
import io.github.yggdrasil_sh.saga.util.UiText
import io.github.yggdrasil_sh.saga.util.UiTextException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Anmelde-Aufrufe an einen ausdruecklich genannten Server (fuer Tests austauschbar) */
interface AuthApi {
    /** 3660: neue Server antworten mit 202 (PairStep.Pending) und warten auf "Zulassen" im Browser; alte liefern sofort das Token */
    suspend fun pair(server: String, code: String, device: String, wantAppKey: Boolean): PairStep
    /** 3660: POST app/pair/poll */
    suspend fun pairPoll(server: String, poll: String): PairStep
    suspend fun exchange(server: String, code: String, verifier: String, device: String, wantAppKey: Boolean): LoginResult
    suspend fun forget(server: String, deviceToken: String)
    /** Stabile Kennung des gerade angemeldeten Kontos (Benutzername aus /api/account); null = nicht ermittelbar */
    suspend fun username(server: String): String?
    /** 2768: Chat-uid des gerade angemeldeten Kontos (GET api/chat/me); null = nicht ermittelbar */
    suspend fun chatUid(server: String): String? = null
}

/**
 * Anmeldung, Kopplung und Serverwechsel. Regeln (Sicherheit, siehe Review K1):
 *  - Kopplung nur an https-Server (lokaler Testserver nur im Debug-Build)
 *  - der Server wird erst NACH erfolgreicher Anmeldung uebernommen; schlaegt sie fehl, bleibt alles wie es war
 *  - Geraete-/App-Schluessel werden an den Server gebunden, der sie ausgestellt hat
 *  - war schon jemand angemeldet: dort abmelden (Geraete-Anmeldung loeschen, nur an den alten Server) und
 *    lokale Daten leeren, bevor das neue Konto uebernommen wird
 */
class AuthSession(
    private val settings: ServerSettings,
    private val secure: SecureStore,
    private val api: AuthApi,
    private val deviceName: String,
    private val allowLocalHttp: Boolean,
    /** lokale Daten des bisherigen Kontos leeren (Seiten, Aufgaben, Entwuerfe, Cookies ...) */
    private val io: CoroutineDispatcher = Dispatchers.IO,
    private val clearLocal: suspend (oldServer: String) -> Unit,
    /** Pruefer R5: offene Antworten aus Mitteilungen des alten Kontos abbrechen (WorkManager-Auftraege) */
    private val cancelReplies: () -> Unit = {},
    /** 2768: weitere lokale Eintraege (Push-Einstellungen) von "<server>|<alt>" auf "<server>|<neu>" umschluesseln */
    private val rekeyExtra: (oldScope: String, newScope: String) -> Unit = { _, _ -> },
) {
    /** Angemeldet = Geraete-Schluessel fuer den eingestellten Server vorhanden */
    val signedIn: Boolean get() = secure.deviceTokenFor(settings.server.value) != null

    /** Kopplungsziel pruefen und vereinheitlichen; null = nicht erlaubt (kein https, kaputte Adresse) */
    fun check(target: PairTarget): PairTarget? = PairLink.check(target, allowLocalHttp)

    /**
     * [onWaiting] wird aufgerufen, sobald der Server auf die Bestaetigung im Browser wartet (202); danach laeuft das
     * Nachfragen in dieser Coroutine - Abbruch der Coroutine beendet es. Bei 200 geht es wie bisher weiter (adopt).
     */
    suspend fun pair(target: PairTarget, onWaiting: () -> Unit = {}, onApproved: () -> Unit = {}, maxWaitMs: Long? = null, active: kotlinx.coroutines.flow.StateFlow<Boolean> = kotlinx.coroutines.flow.MutableStateFlow(true)) {
        val t = check(target) ?: throw UiTextException(UiText.Res(R.string.login_server_https))
        val r = when (val step = api.pair(t.server, t.code, deviceName, wantAppKey())) {
            is PairStep.Done -> step.login
            is PairStep.Pending -> {
                onWaiting()
                PairWait.wait(step, { api.pairPoll(t.server, it) }, maxWaitMs ?: PairWait.deadlineMs(step.expiresSec), active).also { onApproved() }
            }
        }
        adopt(t.server, r)
    }

    suspend fun exchange(server: String, code: String, verifier: String) {
        val r = api.exchange(server, code, verifier, deviceName, wantAppKey())
        adopt(server, r)
    }

    private fun wantAppKey(): Boolean = true

    /** Erfolgreiche Anmeldung uebernehmen - erst jetzt wird der Server gewechselt */
    private suspend fun adopt(server: String, r: LoginResult) {
        val token = r.deviceToken?.takeIf { it.startsWith("hkd_") }
            ?: throw UiTextException(UiText.Res(R.string.login_no_device_token))
        // Kennung fuer die Entwuerfe, solange die neue Sitzung (Cookie) noch da ist; der Name kann sich spaeter aendern
        val user = try {
            api.username(server)?.takeIf { it.isNotBlank() }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            null
        }
        // A10: erneut mit demselben Konto am selben Server gekoppelt -> Chat-Schluessel behalten (kein Abmelden)
        val newKey = if (user != null) AccountKey.uid(user) else AccountKey.name(r.name.orEmpty())
        // Review: nur sicher anderes Konto loescht (Kennung kurz unbekannt -> name:, alte Kennung legacy:/name: -> behalten)
        val oldKey = settings.accountKey.value
        // 2790: tokenServer ist nach einer Ablehnung von /app/resume (401/403) schon geloescht (clearCredentials) - dann
        // gilt der eingestellte Server (settings.server wird erst nach erfolgreicher Anmeldung gesetzt, bleibt also der
        // des bisherigen Kontos). Sonst wuerde dasselbe Konto am selben Server als "anderer Server" erkannt und der Chat geloescht.
        val oldServer = SignOutChat.previousServer(secure.tokenServer, settings.server.value)
        val same = SignOutChat.keepOnRepair(oldServer, oldKey, server, newKey)
        // 2768: gleiches Konto, aber andere Kennung (legacy:/name:/leer -> uid:): Chat-Stand und Push-Abo mitnehmen
        val rekey = same && SignOutChat.rekeyOnRepair(oldKey, newKey)
        // Identitaets-Tor: Anzeigenamen sind nicht eindeutig - die Chat-uid des neuen Kontos muss zum alten Stand passen
        val chatUid = if (rekey) try { api.chatUid(server) } catch (e: CancellationException) { throw e } catch (_: Exception) { null } else null
        signOutLocal(forgetRemote = true, keepChat = same)
        withContext(io) {
            secure.setCredentials(server, token, r.appKey?.takeIf { it.startsWith("hk_") })
            if (rekey) {
                try {
                    if (secure.rekeyScopeIfOwner("$server|$oldKey", "$server|$newKey", chatUid) > 0) {
                        rekeyExtra("$server|$oldKey", "$server|$newKey")
                    }
                } catch (_: Exception) {                // Umschluesseln darf die Anmeldung nicht kippen; alte Eintraege bleiben
                }
            }
        }
        settings.setServer(server)
        settings.setAccount(r.name.orEmpty())
        settings.setAccountKey(newKey)
    }

    /**
     * Bisherige Anmeldung beenden: Geraete-Anmeldung beim ALTEN Server loeschen (nur dorthin geht der Schluessel),
     * Schluessel und lokale Daten entfernen. Fehler beim Server werden ignoriert (offline).
     */
    suspend fun signOutLocal(forgetRemote: Boolean, keepChat: Boolean = false) {
        val (oldServer, tok) = withContext(io) { secure.tokenServer.orEmpty() to secure.deviceToken }
        // A10: "Loescht ... die Daten in der App" - auch Chat-Schluessel und Chat-Stand dieses Kontos (wie iOS)
        val chatScope = SignOutChat.scope(settings.server.value.ifEmpty { oldServer }, settings.accountKey.value)
        if (forgetRemote && tok != null && oldServer.isNotEmpty()) {
            try {
                api.forget(oldServer, tok)
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
            }
        }
        val had = tok != null || settings.account.value.isNotEmpty()
        withContext(io) {
            secure.clearCredentials()
            if (!keepChat && chatScope != null) secure.clearChat(chatScope)
            // Pruefer R5: Antworten aus Mitteilungen (Klartext bis zum Senden) nicht unter dem naechsten Konto liegen lassen
            if (!keepChat) {
                secure.clearPrefix(NotifyReply.STORE_PREFIX)
                try { cancelReplies() } catch (_: Exception) {}
            }
        }
        if (had || oldServer.isNotEmpty()) clearLocal(oldServer.ifEmpty { settings.server.value })
        settings.setAccount("")
        settings.setAccountKey("")
        settings.clearRecent()
    }
}

/** A10: Chat-Daten beim Abmelden (rein, testbar) */
object SignOutChat {
    /** Ablage-Bereich der Chat-Eintraege eines Kontos wie in ChatStore; null = kein Konto bekannt */
    fun scope(server: String, accountKey: String): String? =
        if (server.isEmpty() || accountKey.isEmpty()) null else "$server|$accountKey"

    /** 2790: Server des bisherigen Kontos - gemerkter Schluessel-Server, sonst (nach Ablehnung geloescht) der eingestellte */
    fun previousServer(tokenServer: String?, settingsServer: String): String =
        tokenServer?.takeIf { it.isNotEmpty() } ?: settingsServer

    /** Neue Anmeldung gehoert zum selben Konto am selben Server (dann bleiben die Chat-Schluessel) */
    fun sameAccount(oldServer: String, oldKey: String, newServer: String, newKey: String): Boolean =
        oldServer.isNotEmpty() && oldKey.isNotEmpty() && oldServer == newServer && oldKey == newKey

    /**
     * Beim erneuten Koppeln die Chat-Schluessel behalten? Ja, ausser es ist sicher ein anderes Konto bzw. ein anderer
     * Server: Ist eine der Kennungen nicht stabil (uid: unbekannt, z. B. kurzer Netzfehler bei der Abfrage -> name:,
     * oder eine alte legacy:/name:-Kennung), gilt es als dasselbe Konto - sonst gingen Schluessel verloren, die kurz
     * danach (ensureAccountKey) wieder gepasst haetten (iOS: forgetsOldChat behaelt ebenso bei unbekanntem Konto).
     */
    fun keepOnRepair(oldServer: String, oldKey: String, newServer: String, newKey: String): Boolean =
        oldServer.isNotEmpty() && oldServer == newServer && !AccountKey.switched(oldKey, newKey)

    /**
     * 2768: beim erneuten Koppeln desselben Kontos die Kennung wechseln und den Chat-Stand mitnehmen? Nur wenn die
     * alte Kennung nicht stabil ist (leer/legacy:/name:). Ob der Stand wirklich diesem Konto gehoert, entscheidet
     * danach das Identitaets-Tor (SecureStore.rekeyScopeIfOwner, Chat-uid); uid: -> name: braucht kein Umziehen.
     */
    fun rekeyOnRepair(oldKey: String, newKey: String): Boolean =
        !AccountKey.isStable(oldKey) && oldKey != newKey && newKey.isNotEmpty()

    /**
     * 2768: Rueckholung fuer schon Betroffene: Namen, unter denen Chat-Stand eines frueheren legacy:/name:-Schluessels
     * dieses Kontos liegen kann. Nur der eindeutige Fall: Benutzername (uid:<name>) bzw. gemeldeter Kontoname.
     */
    fun recoveryScopes(server: String, accountKey: String, accountName: String): List<String> {
        if (server.isEmpty() || !AccountKey.isStable(accountKey)) return emptyList()
        val user = accountKey.removePrefix("uid:")
        val names = listOf(user, accountName).filter { it.isNotBlank() }.distinct()
        return names.flatMap { listOf("$server|${AccountKey.legacy(it)}", "$server|${AccountKey.name(it)}") }
    }
}
