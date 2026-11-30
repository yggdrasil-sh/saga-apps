package io.github.yggdrasil_sh.saga.chat

import com.goterl.lazysodium.LazySodiumAndroid
import com.goterl.lazysodium.SodiumAndroid
import io.github.yggdrasil_sh.saga.R
import io.github.yggdrasil_sh.saga.chat.ChatFormat.b64
import io.github.yggdrasil_sh.saga.chat.ChatFormat.unb64
import io.github.yggdrasil_sh.saga.data.ApiException
import io.github.yggdrasil_sh.saga.data.SagaRepository
import io.github.yggdrasil_sh.saga.live.LiveEvent
import io.github.yggdrasil_sh.saga.util.UiText
import io.github.yggdrasil_sh.saga.util.UiTextException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

/** Zustand der Chats auf diesem Geraet */
enum class ChatSetup {
    LOADING,
    /** Server kennt keine Chats (aelter als 1.5) */
    UNSUPPORTED,
    /** Admin hat Chats abgeschaltet */
    OFF,
    /** Konto hat noch keine Chat-Schluessel: einrichten (Wiederherstellungsschluessel) */
    NEW_ACCOUNT,
    /** Konto hat Schluessel, dieses Geraet nicht: koppeln oder Wiederherstellungsschluessel eingeben */
    NEW_DEVICE,
    READY,
    ERROR,
}

/** Einrichtung in Arbeit: Schluessel + Wiederherstellungsschluessel (noch nicht hochgeladen, erst nach Bestaetigung) */
class PendingSetup(val ident: Identity, val dev: DeviceKeys, val recoveryKey: String)

/** Neues Geraet wartet auf Bestaetigung durch ein vorhandenes */
class LinkSession(val id: String, val code: String, val dev: DeviceKeys, val expires: Double?)

/**
 * Neu beginnen braucht eine frische Anmeldung: Passwort bzw. Code der Authenticator-App (Feld) oder neu anmelden (SSO).
 * methods = reauth_methods des Servers (2.1), leer bei aelteren Servern.
 */
class ReauthNeeded(val kind: String, message: UiText, val methods: List<String> = emptyList()) : UiTextException(message)

/** Reine Hilfen fuer Anzeige und Pruefung (Tests) */
object ChatLogic {
    /** Admin darf diese Person aus einer freien Gruppe entfernen: nicht sich selbst (dafuer "Gruppe verlassen"), nur mit Konto-Kennung */
    fun canRemoveMember(m: ChatPerson): Boolean = !m.me && m.username.isNotEmpty()

    /** 2.4 (W4): Treffer der Personensuche (Handle, bei aelteren Servern der Benutzername) schon Mitglied? Abgleich ueber ref */
    fun isMember(hit: String, members: List<ChatPerson>): Boolean = hit.isNotEmpty() && members.any { it.username == hit || it.ref == hit }

    /** 2.4 (W4): Name zum Zeigen - Anzeigename, Bezeichnung (andere Server) oder Handle; die Kennung nur als letzter Rueckfall */
    fun shown(p: ChatPerson): String {
        // D01: ohne Namen (oder mit einer Kennung als Name) lesbarer Ersatz "Unbekannte Person (spqz)" statt '~…'
        val raw = p.handle ?: p.ref?.ifEmpty { null } ?: p.username
        if (io.github.yggdrasil_sh.saga.util.PersonName.unnamed(p.name, raw, p.host) != null) {
            val s = io.github.yggdrasil_sh.saga.util.PersonName.shown(p.name, raw, p.host)
            if (!s.startsWith("~")) return s
        }
        return p.name.ifEmpty { p.label?.ifEmpty { null } ?: p.ref?.ifEmpty { null } ?: p.username }
    }

    /**
     * 2.4 (Server Linux-Runde 2): Unterzeile fuer Gleichnamige - `sub` (oeffentlicher Name bzw. Handle, nie der
     * Anmeldename) und Hinweise, ohne leere Teile mit " · " verbunden; nichts -> null (aeltere Server ohne Feld).
     */
    fun subline(vararg parts: String?): String? = parts.mapNotNull { it?.trim()?.ifEmpty { null } }.joinToString(" · ").ifEmpty { null }

    private val OPAQUE = Regex("^@?~[A-Za-z0-9]{6,}(@\\S+)?$")

    /** TT 55: maschinelle Kennung (Handle "~4wup3m…") statt eines lesbaren Namens? */
    fun opaque(s: String?): Boolean = s != null && OPAQUE.matches(s.trim())

    /** Kennung kurz: "~4wup3msnxxjvemea" -> "~4wup3m…" */
    fun shortHandle(s: String): String = s.trim().let { if (it.length > 9) it.take(7) + "…" else it }

    /**
     * TT 55: wie im Web der Name; nur ohne Namen die Kennung, gekuerzt und gekennzeichnet (mark("~4wup3m…") ->
     * "Kennung ~4wup3m…").
     */
    fun shownMarked(p: ChatPerson, mark: (String) -> String): String = shown(p).let { if (opaque(it)) mark(shortHandle(it)) else it }

    /**
     * TT 55: Unterzeile einer Person - lesbares `sub` wie bisher; eine maschinelle Kennung nur, wenn es den Namen in
     * der Liste mehrfach gibt (dann unterscheidet sie), gekuerzt und gekennzeichnet.
     */
    fun personSub(sub: String?, sameName: Boolean, mark: (String) -> String): String? {
        val t = sub?.trim().orEmpty()
        if (t.isEmpty()) return null
        if (!opaque(t)) return t
        return if (sameName) mark(shortHandle(t)) else null
    }

    /**
     * GET /api/chat/keys?users=: Eintrag steht unter der ANGEFRAGTEN Kennung (Server 2.4: Handle bleibt Handle); fehlt bzw.
     * null = keine Schluessel (noch keine Chats eingerichtet bzw. ab 2.4 noch kein gemeinsamer Chat). Schluessel gibt es nur
     * fuer Chat-Mitglieder: neue Chats erst anlegen (POST /api/chats), dann Empfaenger holen und versiegeln.
     */
    fun keyEntry(o: JsonObject?, id: String): JsonObject? = (o?.get("users") as? JsonObject)?.get(id) as? JsonObject

    /** Name eines Chats: dm = Gegenueber, group = Gruppe, page = Seitentitel, free = Titel aus der Titel-Nachricht oder Mitglieder */
    /** Personensuche ab wie vielen Zeichen: Server ab 2.3 ab 1, aeltere (oder noch unbekannte Version) wie bisher ab 3 */
    fun peopleMin(serverVersion: String?): Int = if (io.github.yggdrasil_sh.saga.util.Versions.atLeast(serverVersion, "2.3.0")) 1 else 3

    fun displayName(c: ChatSummary, freeTitle: String?): String = when {
        c.kind == "free" && !freeTitle.isNullOrBlank() -> freeTitle
        !c.name.isNullOrBlank() -> io.github.yggdrasil_sh.saga.util.PersonName.shown(c.name)       // D01: Kennung -> lesbar
        else -> c.members.filter { !it.me }.joinToString(", ") { shown(it) }
    }

    /** Empfaenger fuer die Versiegelung: jedes Geraet + "backup:<uid>" je Mitglied mit Schluesseln; ungueltige Zertifikate -> Fehler */
    fun recipientKeys(rc: List<Recipient>, verifyDevice: (Recipient, RecipientDevice) -> Boolean, verifyBackup: (Recipient) -> Boolean): Map<String, ByteArray>? {
        val out = LinkedHashMap<String, ByteArray>()
        for (r in rc) {
            if (!r.ready) continue
            if (!verifyBackup(r)) return null
            out["backup:" + r.username] = unb64(r.backupPub, 32) ?: return null
            for (d in r.devices) {
                if (!verifyDevice(r, d)) return null
                out[d.id] = unb64(d.encPub, 32) ?: return null
            }
        }
        return out
    }

    /** Datei-Kennungen fuer POST .../messages: je Anhang das Original, bei Bildern danach das Vorschaubild */
    fun sendFileIds(files: List<ChatFile>): List<String> = files.flatMap { f -> listOfNotNull(f.id, f.th?.id?.takeIf { it.isNotEmpty() }) }

    /** Inhalt einer Textnachricht als JSON-Text (unbekannte Felder liest die Gegenseite nicht) */
    fun content(text: String, files: List<ChatFile>, notes: List<Long>): String = buildJsonObject {
        put("v", 1)
        put("type", "text")
        put("text", text)
        if (files.isNotEmpty()) put("files", buildJsonArray {
            files.forEach { f ->
                add(buildJsonObject {
                    put("id", f.id); put("k", f.k); put("n", f.n); put("m", f.m); put("s", f.s)
                    f.w?.let { put("w", it) }
                    f.h?.let { put("h", it) }
                    // 2.4 Videos (aeltere Apps ignorieren die Felder): Format v2 + Blockgroesse, Dauer, Drehung, faststart
                    f.x?.takeIf { it != 1 }?.let { put("x", it) }
                    f.cs?.let { put("cs", it) }
                    f.dur?.let { put("dur", it) }
                    f.rot?.let { put("rot", it) }
                    f.fs?.let { put("fs", it) }
                    // 2.5 Sprachnachricht: voice, Wellenform (dur steht oben)
                    if (f.voice == true) put("voice", true)
                    f.wf?.let { put("wf", it) }
                    f.th?.let { t ->
                        put("th", buildJsonObject { put("id", t.id); put("k", t.k); put("m", t.m); put("w", t.w); put("h", t.h); put("s", t.s) })
                    }
                })
            }
        })
        if (notes.isNotEmpty()) put("notes", buildJsonArray { notes.forEach { add(JsonPrimitive(it)) } })
    }.toString()

    /**
     * Bestaetigung fuer "Neu beginnen" (2FA, Server 2.1): Hat das Konto eine Authenticator-App ("totp" in reauth_methods),
     * gehen genau 6 Ziffern als {code}, alles andere als {password} - wie die Web-Oberflaeche. Passkeys nur im Browser.
     */
    fun reauthField(input: String, methods: List<String>): Pair<String, String>? {
        val v = input.trim().takeIf { it.isNotEmpty() } ?: return null
        val digits = v.replace(" ", "")
        return if ("totp" in methods && digits.length == 6 && digits.all { it in '0'..'9' }) "code" to digits else "password" to input
    }

    /** Beschriftung des Feldes: "Passwort oder Code" nur, wenn das Konto eine Authenticator-App hat */
    fun reauthWithCode(methods: List<String>): Boolean = "totp" in methods

    /** 2.1 KI-Antwort: {"v":1,"type":"text","text": done.text,"ai":{"reply": beleg,"name": Name der KI}} */
    fun aiReplyContent(text: String, replyId: String, aiName: String): String = buildJsonObject {
        put("v", 1)
        put("type", "text")
        put("text", text)
        putJsonObject("ai") {
            put("reply", replyId)
            put("name", aiName)
        }
    }.toString()

    /** Beleg einer empfangenen Nachricht pruefen (Inhalt entschluesselt, Beleg vom Server) */
    fun aiCheck(c: ChatContent?, ref: ApiAiRef?): io.github.yggdrasil_sh.saga.ai.AiReplyCheck {
        val hasAi = c?.ai != null && c.ai !is kotlinx.serialization.json.JsonNull
        // 2.3 (v2): der Hash des Antworttextes ist Teil der signierten Nachricht - er muss zum Text passen
        if (ref?.hashOnly == true) {
            if (!hasAi) return io.github.yggdrasil_sh.saga.ai.AiReplyCheck.NONE
            val t = c.text
            return if (io.github.yggdrasil_sh.saga.ai.AiChatLogic.sha256(t).equals(ref.sha256, ignoreCase = true)) io.github.yggdrasil_sh.saga.ai.AiReplyCheck.OK
            else io.github.yggdrasil_sh.saga.ai.AiReplyCheck.BAD
        }
        return io.github.yggdrasil_sh.saga.ai.AiChatLogic.check(c?.aiReply, hasAi, c?.text, ref?.ref, ref?.sha256)
    }

    /** 2.3: Systemzeile (kind 'sys'): Klartext-JSON vom Heim; kaputt -> leerer Hinweis */
    private val sysJson = Json { ignoreUnknownKeys = true; coerceInputValues = true; isLenient = true }

    fun sys(body: String): ChatSys = try {
        sysJson.decodeFromString(ChatSys.serializer(), body)
    } catch (_: Exception) {
        ChatSys()
    }

    fun titleContent(title: String): String = buildJsonObject {
        put("v", 1)
        put("type", "title")
        put("title", title)
    }.toString()
}

/**
 * Chats mit Ende-zu-Ende-Verschluesselung (Server 1.5/2.0): Einrichtung, Kopplung neuer Geraete, Wiederherstellung,
 * Geraete, Chat-Liste. Private Schluessel nur im Keystore (ChatStore), nie an den Server.
 */
class ChatService(val repo: SagaRepository, private val scope: CoroutineScope) {
    /** 4.11.: gerade sichtbarer Chat (Conversation) - Mitteilungen dieses Chats im Vordergrund nicht anzeigen */
    @Volatile var visibleChat: Long? = null
    private val json = Json { ignoreUnknownKeys = true; coerceInputValues = true; explicitNulls = false; isLenient = true }

    /** libsodium erst bei Bedarf laden */
    val crypto: ChatCrypto by lazy { ChatCrypto(LazySodiumAndroid(SodiumAndroid())) }
    val store = ChatStore(repo.secure) { repo.settings.server.value + "|" + repo.settings.accountKey.value }

    val state = MutableStateFlow(ChatSetup.LOADING)
    val me = MutableStateFlow<ChatMe?>(null)
    val chats = MutableStateFlow<List<ChatSummary>>(emptyList())
    val chatsLoaded = MutableStateFlow(false)
    val error = MutableStateFlow<UiText?>(null)
    /** Titel freier Gruppen (entschluesselt) */
    val freeTitles = MutableStateFlow<Map<Long, String>>(emptyMap())
    /** offene Kopplungsanfragen neuer Geraete (zum Bestaetigen auf diesem Geraet) */
    val pendingLinks = MutableStateFlow<List<LinkRequest>>(emptyList())

    @Volatile private var cached: LocalChatKeys? = null
    private val lock = Mutex()

    private suspend inline fun <reified T> decode(s: String): T = withContext(Dispatchers.Default) { json.decodeFromString<T>(s) }

    fun keys(): LocalChatKeys? = cached ?: store.keys()?.also { cached = it }

    val deviceId: String? get() = keys()?.dev?.id

    init {
        scope.launch { repo.live.events.collect { onEvent(it) } }
    }

    /** Anhaenge: Plattencache (nur Ciphertext) + Vorschaubilder im Speicher (2.1-c) */
    val blobs: ChatBlobCache by lazy { ChatBlobCache(java.io.File(repo.chatCacheDir, ChatBlobCache.DIR)) }
    val thumbs: ChatThumbs by lazy {
        ChatThumbs(
            blobs,
            fetch = { id -> repo.api.getBytes("api/chat/files/$id") },
            decrypt = { cid, blob, key -> decryptFileAny(cid, blob, key) },
            encrypt = { cid, data, key -> encryptFileAny(cid, data, key).first },
        )
    }

    /** 2.3: Chats ueber Servergrenzen (saga-chat/v2) - Zertifikate, gepruefte Schluessel, Anfragen, Sperrliste */
    val fed: FedChat by lazy { FedChat(this) }

    /** Anhang ver-/entschluesseln: v1 mit der lokalen chat_id, v2 mit der chat_ref ('<hex>@<heim>' - enthaelt immer '@') */
    fun encryptFileAny(cryptoId: String, data: ByteArray, key: ByteArray = crypto.keygen()): Pair<ByteArray, ByteArray> =
        if ('@' in cryptoId) fed.crypto.encryptFile(cryptoId, data, key) else crypto.encryptFile(cryptoId, data, key)

    fun decryptFileAny(cryptoId: String, blob: ByteArray, key: ByteArray): ByteArray =
        if ('@' in cryptoId) fed.crypto.decryptFile(cryptoId, blob, key) else crypto.decryptFile(cryptoId, blob, key)

    /** 2.3: offene Nachrichtenanfragen (zaehlen nicht als ungelesen) */
    val requests = MutableStateFlow(0)

    /** 2.4: Gelesen-Bestaetigungen (signiert, versiegelt) */
    val receipts: ReceiptCrypto by lazy { ReceiptCrypto(crypto) }
    /** 2.5: Reaktionen (saga-chat/v3) */
    val react: ReactCrypto by lazy { ReactCrypto(crypto) }

    /** 2.5: zuletzt benutzte Emojis (nur Bequemlichkeit, hoechstens 24) */
    val recentEmojis = kotlinx.coroutines.flow.MutableStateFlow<List<String>>(emptyList())

    fun rememberEmoji(e: String) {
        val l = (listOf(e) + recentEmojis.value.filter { it != e }).take(24)
        recentEmojis.value = l
        try {
            repo.secure.put("chat_emoji_recent", l.joinToString("\u0001"))
        } catch (_: Exception) {
        }
    }

    fun loadRecentEmojis() {
        if (recentEmojis.value.isNotEmpty()) return
        recentEmojis.value = try {
            repo.secure.get("chat_emoji_recent").orEmpty().split('\u0001').filter { ChatX3.emojiOk(it) }.take(24)
        } catch (_: Exception) {
            emptyList()
        }
    }

    /** 2.4: Online-Status - Abo nur fuer sichtbare Ansichten (Chatliste, offener Direkt-Chat), im Hintergrund keins */
    val presence = PresenceHub(
        scope,
        post = { body -> repo.api.post("api/chat/presence", body) },
        // 2.6 (2029-7): mit userstatus1 auch bei eigenem Online-Status aus (dann kommt nur der Status der Personen)
        allowed = {
            state.value == ChatSetup.READY && ReceiptLogic.has(me.value, "online") &&
                (ReceiptLogic.privacy(me.value).online || ReceiptLogic.has(me.value, UserStatusLogic.FEATURE))
        },
        onDisabled = { me.value = me.value?.let { it.copy(privacy = (it.privacy ?: ChatPrivacy()).copy(online = false)) } },
        maxUsers = { me.value?.statusLimits?.presenceUsers ?: 50 },
        statusOn = { ReceiptLogic.has(me.value, UserStatusLogic.FEATURE) },
    )

    /** 2.6 (2029-7): Server kann den eigenen Status (features in /api/chat/me bzw. /api/version) */
    fun hasUserStatus(): Boolean = ReceiptLogic.has(me.value, UserStatusLogic.FEATURE) || repo.hasFeature(UserStatusLogic.FEATURE)

    /** 2.6 (2029-7): eigener Status (Verfuegbar / Beschaeftigt / Nicht stoeren) */
    val status = UserStatusCenter(
        scope,
        get = { path -> repo.api.get(path) },
        put = { path, body -> repo.api.put(path, body) },
        supported = { hasUserStatus() },
    )

    init {
        // (nach status/presence: der Haupt-Dispatcher startet sofort) Sammelmeldung nach "Nicht stoeren" als ruhige
        // Meldung in der App (nur Zahlen, nie Namen)
        scope.launch { status.digests.collect { d -> StatusTexts.digest(d)?.let { repo.notify(it) } } }
        // 2.6: eigener Status - laden, sobald der Server es kann bzw. die Live-Verbindung (wieder) steht
        scope.launch {
            kotlinx.coroutines.flow.combine(me, repo.serverFeatures, repo.live.connected) { _, _, c -> hasUserStatus() to c }
                .distinctUntilChanged().collect { (on, _) -> if (on) quietly { status.load() } else status.clear() }
        }
    }

    /** 2.4: Einstellung aendern (gegenseitig) -> neuer Stand; Abo und Haken richten sich danach */
    suspend fun setPrivacy(receipts: Boolean? = null, online: Boolean? = null) {
        val body = buildJsonObject {
            receipts?.let { put("receipts", it) }
            online?.let { put("online", it) }
        }
        val p = decode<ChatPrivacy>(repo.api.put("api/chat/privacy", body))
        applyPrivacy(p)
    }

    /** neuer Stand der eigenen Einstellung (Antwort bzw. Live chat.privacy von einem anderen Geraet) */
    fun applyPrivacy(p: ChatPrivacy) {
        me.value = me.value?.copy(privacy = p)
        privacyRev.value++
        presence.refresh()
    }

    /** zaehlt bei jeder Aenderung der eigenen Einstellung hoch (offene Unterhaltung laedt Bestaetigungen neu) */
    val privacyRev = MutableStateFlow(0)

    /** Abmelden, "Neu beginnen", Geraet entfernt: zwischengespeicherte Anhaenge weg */
    fun clearMedia() {
        thumbs.clearMemory()
        scope.launch(Dispatchers.IO) { blobs.clear() }
        repo.clearVideoCache()
    }

    /** Abmelden/Kontowechsel */
    fun reset() {
        clearMedia()
        cached = null
        state.value = ChatSetup.LOADING
        me.value = null
        chats.value = emptyList()
        chatsLoaded.value = false
        freeTitles.value = emptyMap()
        pendingLinks.value = emptyList()
        requests.value = 0
        groupExtras.value = emptyMap()
        hiddenChats.value = null
        hiddenCount.value = 0
        presence.clearAll()
        status.clear()
        fed.reset()
    }

    // ---------------------------------------------------------------- Stand

    suspend fun refresh() = lock.withLock {
        if (repo.needsLogin.value || repo.mfa.active) return@withLock
        try {
            cached = null
            var local = withContext(Dispatchers.IO) { keys() }
            var m = decode<ChatMe>(repo.api.get("api/chat/me" + (local?.dev?.id?.let { "?device=$it" } ?: "")))
            // 2768: Chat-Stand, der unter einer alten Kennung (legacy:/name:) liegen blieb, nur mit passender uid zurueckholen
            if (local == null && m.enabled && m.uid.isNotEmpty() && repo.recoverOrphanChat(m.uid)) {
                local = withContext(Dispatchers.IO) { keys() }
                local?.let { m = decode<ChatMe>(repo.api.get("api/chat/me?device=" + it.dev.id)) }
            }
            me.value = m
            error.value = null
            state.value = when {
                !m.enabled -> ChatSetup.OFF
                m.identity == null -> ChatSetup.NEW_ACCOUNT
                local == null || local.uid != m.uid || b64(local.ident.identPk) != m.identity.identPub ||
                    m.devices.none { it.id == local.dev.id && !it.revoked } -> ChatSetup.NEW_DEVICE
                else -> ChatSetup.READY
            }
            if (state.value == ChatSetup.READY && m.links > 0) loadLinksLocked()
            // 2.3: Zertifikate v2 (Handle, Geraete, Geraete-Liste) still nachziehen - Server vor 2.3: 404, nichts passiert
            if (state.value == ChatSetup.READY) scope.launch { fed.certs() }
        } catch (e: CancellationException) {
            throw e
        } catch (e: ApiException) {
            if (e.code == 404) state.value = ChatSetup.UNSUPPORTED
            else if (e.forbidden) state.value = ChatSetup.OFF
            else {
                error.value = repo.friendly(e)
                if (state.value == ChatSetup.LOADING) state.value = ChatSetup.ERROR
            }
        } catch (e: Exception) {
            error.value = repo.friendly(e)
            if (state.value == ChatSetup.LOADING) state.value = ChatSetup.ERROR
        }
    }

    suspend fun loadChats() {
        if (state.value != ChatSetup.READY) return
        try {
            val r = decode<ChatList>(repo.api.get("api/chats" + (deviceId?.let { "?device=$it" } ?: "")))
            chats.value = r.chats
            chatsLoaded.value = true
            repo.live.chatUnread.value = r.unread
            requests.value = r.requests
            hiddenCount.value = r.hiddenCount
            noteHandles(r.chats)
            decryptTitles(r.chats)
            decryptExtras(r.chats)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error.value = repo.friendly(e)
        }
    }

    private var voiceCalls = false

    /** 2.5: Sprachnachricht pausiert, sobald ein Saga-Anruf beginnt (Telefonate: Audio-Fokus) - einmal je Prozess */
    fun watchCallsForVoice() {
        if (voiceCalls) return
        voiceCalls = true
        scope.launch {
            repo.calls.ui.collect { st -> if (io.github.yggdrasil_sh.saga.call.CallReturn.active(st)) io.github.yggdrasil_sh.saga.chat.voice.VoicePlayer.onCall() }
        }
    }

    /**
     * 2.5: Zuordnung Handle -> Benutzer aus Chats v1 (members[].handle) merken, damit trust:<benutzer> beim ersten Kontakt
     * im Format v2 uebernommen werden kann (nur bei gleichem Identitaetsschluessel, ChatStore.observe2)
     */
    suspend fun noteHandles(list: List<ChatSummary>) {
        val pairs = HashMap<String, String>()
        for (c in list) if (!c.isFed) for (m in c.members) {
            val h = m.handle ?: continue
            if (!m.me && m.username.isNotEmpty() && h != m.username) pairs[h] = m.username
        }
        if (pairs.isNotEmpty()) withContext(Dispatchers.IO) { store.noteHandles(pairs) }
    }

    private suspend fun decryptTitles(list: List<ChatSummary>) {
        val k = keys() ?: return
        val out = HashMap(freeTitles.value)
        // 2.3 (E5): Gruppenname in Gruppen ueber Servergrenzen als v2-Nachricht - Schluessel der Absender selbst pruefen (TOFU)
        val v2 = list.filter { it.isFed && !it.titleMsg?.senderHandle.isNullOrEmpty() }
        val fk = if (v2.isEmpty()) emptyMap() else try {
            fed.keys(v2.mapNotNull { it.titleMsg?.senderHandle })
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            emptyMap()                                       // Name bleibt vorerst die Mitgliederliste
        }
        withContext(Dispatchers.Default) {
            for (c in list) {
                val m = c.titleMsg ?: continue
                val dec = if (c.isFed && !m.senderHandle.isNullOrEmpty()) FedOpener(this@ChatService, k, fk).open(c.cryptoId, m)
                else MessageOpener(this@ChatService, k).open(c.id, m, m.device?.let { mapOf(m.senderDevice to it) }.orEmpty(),
                    m.identPub?.let { ip -> mapOf((m.sender?.username ?: "") to ip) }.orEmpty())
                dec.content?.title?.takeIf { it.isNotBlank() && dec.verified }?.let { out[c.id] = it }
            }
        }
        freeTitles.value = out
    }

    fun displayName(c: ChatSummary): String = ChatLogic.displayName(c, freeTitles.value[c.id])

    // ---------------------------------------------------------------- 2.5 Chat-Standard

    /** Gruppenbild/Beschreibung freier Gruppen (entschluesselt, Signatur geprueft): Chat -> Info */
    data class GroupExtra(val desc: String? = null, val avatar: ChatFile? = null, val descId: String? = null, val avatarId: String? = null)

    val groupExtras = MutableStateFlow<Map<Long, GroupExtra>>(emptyMap())
    val blocksTick = MutableStateFlow(0)
    /** ausgeblendete Chats (nur geladen, wenn der Bereich offen ist bzw. gesucht wird) */
    val hiddenChats = MutableStateFlow<List<ChatSummary>?>(null)
    val hiddenCount = MutableStateFlow(0)

    /** Steuer-Nachrichten desc/avatar oeffnen (wie decryptTitles); unveraenderte nicht erneut */
    suspend fun decryptExtras(list: List<ChatSummary>) {
        if (!std.groupInfo2) return
        val k = keys() ?: return
        val todo = list.filter { c ->
            c.kind == "free" && (c.descMsg != null || c.avatarMsg != null) &&
                groupExtras.value[c.id].let { it == null || it.descId != c.descMsg?.id || it.avatarId != c.avatarMsg?.id }
        }
        val gone = list.filter { c -> c.kind == "free" && c.descMsg == null && c.avatarMsg == null && groupExtras.value.containsKey(c.id) }.map { it.id }
        if (todo.isEmpty() && gone.isEmpty()) return
        val hs = todo.flatMap { listOfNotNull(it.descMsg?.senderHandle, it.avatarMsg?.senderHandle) }.filter { it.isNotEmpty() }
        val fk = if (hs.isEmpty()) emptyMap() else try {
            fed.keys(hs)
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            emptyMap()
        }
        val out = HashMap(groupExtras.value)
        gone.forEach { out.remove(it) }
        withContext(Dispatchers.Default) {
            for (c in todo) {
                fun open(m: ApiMessage?): ChatContent? {
                    m ?: return null
                    val dec = if (c.isFed && !m.senderHandle.isNullOrEmpty()) FedOpener(this@ChatService, k, fk).open(c.cryptoId, m)
                    else MessageOpener(this@ChatService, k).open(c.id, m, m.device?.let { mapOf(m.senderDevice to it) }.orEmpty(),
                        m.identPub?.let { ip -> mapOf((m.sender?.username ?: "") to ip) }.orEmpty())
                    return dec.content?.takeIf { dec.verified }
                }
                val d = open(c.descMsg)?.takeIf { it.type == "desc" }
                val a = open(c.avatarMsg)?.takeIf { it.type == "avatar" }
                out[c.id] = GroupExtra(d?.desc?.take(ChatStd.DESC_MAX), a?.file?.takeIf { it.id.isNotEmpty() }, c.descMsg?.id, c.avatarMsg?.id)
            }
        }
        groupExtras.value = out
    }

    /** Gruppenbild laden (verschluesselter Anhang, ueber den Vorschaubild-Cache) */
    suspend fun groupAvatar(c: ChatSummary): androidx.compose.ui.graphics.ImageBitmap? {
        val f = groupExtras.value[c.id]?.avatar ?: return null
        val asThumb = f.copy(th = ChatThumb(f.id, f.k, f.m.ifEmpty { "image/jpeg" }, f.w ?: ChatStd.AVATAR_PX, f.h ?: ChatStd.AVATAR_PX, f.s))
        return thumbs.load(c.id, asThumb, (me.value?.limits ?: ChatLimits()).fileMax, c.cryptoId)
    }

    /** 2.5 Alltag: PATCH /api/chats/{cid} (muted_until, notify, pinned, unread_mark, hidden) -> neuer Stand */
    suspend fun patchChat(cid: Long, body: JsonObject): ChatSummary {
        val c = decode<ChatWrap>(repo.api.patch("api/chats/$cid", body)).chat
        chats.value = chats.value.map { if (it.id == cid) c else it }
        loadChats()
        if (hiddenChats.value != null) loadHidden()
        return c
    }

    suspend fun loadHidden() {
        if (!std.hide) return
        val r = decode<ChatList>(repo.api.get("api/chats?hidden=1" + (deviceId?.let { "&device=$it" } ?: "")))
        hiddenChats.value = r.chats
        decryptTitles(r.chats)
        decryptExtras(r.chats)
    }

    /** 2.5 (block2): sperren (Handle ~x@host bzw. Such-Handle) / entsperren */
    suspend fun block(target: String) {
        repo.api.post("api/chat/blocks", buildJsonObject { put("target", target) })
        blocksTick.value++
        loadChats()
    }

    suspend fun unblock(target: String) {
        repo.api.delete("api/chat/blocks?target=" + java.net.URLEncoder.encode(target, "UTF-8"))
        blocksTick.value++
        loadChats()
    }

    suspend fun report(body: JsonObject) {
        repo.api.post("api/chat/report", body)
    }

    /** 2.5 (unfurl1): Linkvorschau holen (der Server ruft die Seite ab); {} -> null */
    suspend fun unfurl(url: String): UnfurlResult? {
        val r = decode<UnfurlResult>(repo.api.get("api/chat/unfurl?url=" + java.net.URLEncoder.encode(url, "UTF-8")))
        return r.takeIf { ChatStd.usable(it) }
    }

    // ---------------------------------------------------------------- CH-07: Vorschau in der Chat-Liste

    /** Einstellung "Vorschau in der Chat-Liste" (nur dieses Geraet): Nachrichtentext (Standard) oder nur die Art */
    val listPreviewMode = MutableStateFlow(
        ListPreviewLogic.Mode.of(try { repo.secure.get("chat_list_preview") } catch (_: Exception) { null }),
    )

    fun setListPreviewMode(m: ListPreviewLogic.Mode) {
        listPreviewMode.value = m
        try { repo.secure.put("chat_list_preview", if (m == ListPreviewLogic.Mode.TEXT) null else m.key) } catch (_: Exception) {}
        // Pruefer R5: "Nur Art" - schon gemerkte Texte verwerfen (nur Art und Absender bleiben)
        if (m == ListPreviewLogic.Mode.KIND) scope.launch(Dispatchers.IO) {
            loadListPreviews()
            val next = ListPreviewLogic.stripTexts(listPreviews.value)
            if (next != listPreviews.value) {
                listPreviews.value = next
                try { store.saveListPreviews(next) } catch (_: Exception) {}
            }
        }
    }

    /** Vorschau je Chat aus dem lokalen Stand (Konto-Bereich, fuer den sie geladen ist) */
    val listPreviews = MutableStateFlow<Map<Long, ListPreview>>(emptyMap())
    @Volatile private var previewScope: String? = null

    /** Je Konto aus der Ablage lesen; force beim Oeffnen der Liste (nach Abmelden leer) - abseits des Haupt-Threads */
    fun loadListPreviews(force: Boolean = false) {
        val sc = try { store.scopeNow() } catch (_: Exception) { return }
        if (!force && previewScope == sc) return
        previewScope = sc
        listPreviews.value = try { store.listPreviews() } catch (_: Exception) { emptyMap() }
    }

    /** Vorschau eines Chats merken (null = vergessen); speichert nur bei Aenderung */
    suspend fun rememberListPreview(chat: Long, p0: ListPreview?) = withContext(Dispatchers.IO) {
        // Pruefer R5: bei "Nur Art" keinen Text speichern
        val p = ListPreviewLogic.forMode(p0, listPreviewMode.value)
        loadListPreviews()
        if (listPreviews.value[chat] == p) return@withContext
        val next = ListPreviewLogic.put(listPreviews.value, chat, p)
        listPreviews.value = next
        try { store.saveListPreviews(next) } catch (_: Exception) {}
    }

    /** Nutzereinstellung "Linkvorschau" (nur dieses Geraet, Standard an) */
    var unfurlOn: Boolean
        get() = try { repo.secure.get("chat_unfurl_on") != "0" } catch (_: Exception) { true }
        set(v) { try { repo.secure.put("chat_unfurl_on", if (v) null else "0") } catch (_: Exception) {} }

    // ---------------------------------------------------------------- Einrichtung

    /** Schritt 1: Schluessel und Wiederherstellungsschluessel erzeugen (noch nichts hochladen) */
    suspend fun prepareSetup(): PendingSetup = withContext(Dispatchers.Default) {
        PendingSetup(crypto.identity(), crypto.device(), crypto.recoveryKey())
    }

    /** Einrichtung in Arbeit (nach Prozess-Tod derselbe Wiederherstellungsschluessel, BUG-022) */
    fun savedPending(): PendingSetup? = store.pending()

    /** Wie prepareSetup, aber gemerkt: eine schon begonnene Einrichtung wird fortgesetzt (BUG-022) */
    suspend fun preparePending(): PendingSetup = withContext(Dispatchers.IO) { store.pending() }
        ?: prepareSetup().also { p -> withContext(Dispatchers.IO) { store.savePending(p) } }

    /** "Abbrechen": begonnene Einrichtung verwerfen (der gezeigte Schluessel wird nie gueltig) */
    fun discardPending() = store.clearPending()

    /**
     * Schritt 2 (nach Bestaetigung der letzten 4 Zeichen): hochladen. reset = "Neu beginnen" (alte Geraete abgemeldet).
     * 403 {reauth} -> ReauthNeeded (Passwort bzw. neu anmelden).
     */
    suspend fun completeSetup(p: PendingSetup, reset: Boolean = false, password: String? = null) {
        val m = me.value ?: throw UiTextException(UiText.Res(R.string.error_generic))
        if (reset) clearMedia()                              // "Neu beginnen": alte Anhaenge sind nicht mehr lesbar
        val uid = m.uid
        val body = withContext(Dispatchers.Default) {
            val bundle = crypto.sealBundle(uid, p.recoveryKey, p.ident)
            buildJsonObject {
                put("ident_pub", b64(p.ident.identPk))
                put("backup_pub", b64(p.ident.backupPk))
                put("backup_sig", b64(crypto.backupSig(uid, p.ident)))
                put("bundle", bundle)
                putJsonObject("device") {
                    put("id", p.dev.id)
                    put("name", repo.deviceName)
                    put("enc_pub", b64(p.dev.encPk))
                    put("sign_pub", b64(p.dev.signPk))
                    put("sig", b64(crypto.deviceSig(uid, p.ident.identSk, p.dev)))
                }
                if (reset) put("reset", true)
                ChatLogic.reauthField(password.orEmpty(), m.reauthMethods)?.let { (k, v) -> put(k, v) }
            }
        }
        try {
            repo.api.request("PUT", "api/chat/identity", body)
        } catch (e: ApiException) {
            if (e.forbidden) {
                val o = try {
                    Json.parseToJsonElement(e.body) as? JsonObject
                } catch (_: Exception) {
                    null
                }
                val kind = (o?.get("reauth") as? JsonPrimitive)?.content
                val methods = (o?.get("reauth_methods") as? kotlinx.serialization.json.JsonArray)
                    ?.mapNotNull { (it as? JsonPrimitive)?.content }
                if (methods != null) me.value = me.value?.copy(reauthMethods = methods)
                if (kind != null) throw ReauthNeeded(kind, e.text, methods ?: m.reauthMethods)
            }
            throw e
        }
        withContext(Dispatchers.IO) {
            store.saveKeys(LocalChatKeys(uid, p.ident, p.dev))
            store.clearPending()
            cached = null
        }
        refresh()
        loadChats()
    }

    /** Neues Geraet: mit dem Wiederherstellungsschluessel das Buendel oeffnen und dieses Geraet anmelden */
    suspend fun recover(rk: String) {
        ChatFormat.normRecovery(rk) ?: throw UiTextException(UiText.Res(R.string.chat_recovery_invalid))
        refresh()
        val m = me.value ?: throw UiTextException(UiText.Res(R.string.error_generic))
        val idn = m.identity ?: throw UiTextException(UiText.Res(R.string.error_generic))
        val (ident, dev) = withContext(Dispatchers.Default) {
            val ident = try {
                crypto.openBundle(m.uid, rk, idn.bundle)
            } catch (_: BundleFormatException) {
                throw UiTextException(UiText.Res(R.string.chat_bundle_format))
            } catch (_: Exception) {
                throw UiTextException(UiText.Res(R.string.chat_recovery_wrong))
            }
            if (b64(ident.identPk) != idn.identPub) throw UiTextException(UiText.Res(R.string.chat_recovery_wrong))
            ident to crypto.device()
        }
        val body = buildJsonObject {
            put("id", dev.id)
            put("name", repo.deviceName)
            put("enc_pub", b64(dev.encPk))
            put("sign_pub", b64(dev.signPk))
            put("sig", b64(crypto.deviceSig(m.uid, ident.identSk, dev)))
        }
        // 2.5: an der Geraetegrenze 409 device_limit -> DeviceLimitException (Meldung mit Weg zu "Chats & Geraete")
        ChatDeviceLimit.mapLimit { repo.api.post("api/chat/devices", body) }
        withContext(Dispatchers.IO) {
            store.saveKeys(LocalChatKeys(m.uid, ident, dev))
            cached = null
        }
        refresh()
        loadChats()
    }

    // ---------------------------------------------------------------- Kopplung: neues Geraet

    suspend fun startLink(): LinkSession {
        val m = me.value ?: throw UiTextException(UiText.Res(R.string.error_generic))
        val dev = withContext(Dispatchers.Default) { crypto.device() }
        val r = decode<LinkCreated>(ChatDeviceLimit.mapLimit {
            repo.api.post("api/chat/link", buildJsonObject {
                put("id", dev.id)
                put("name", repo.deviceName)
                put("enc_pub", b64(dev.encPk))
                put("sign_pub", b64(dev.signPk))
            })
        })
        val code = withContext(Dispatchers.Default) { crypto.linkCode(m.uid, dev.id, dev.encPk, dev.signPk) }
        // gemerkt (verschluesselt): nach Prozess-Tod wird dieselbe Anfrage weiter abgefragt (BUG-068)
        return LinkSession(r.id, code, dev, r.expires).also { l -> withContext(Dispatchers.IO) { store.saveLink(l) } }
    }

    /** Laufende Kopplungsanfrage dieses Geraets (nach Prozess-Tod fortsetzen) */
    fun savedLink(): LinkSession? = store.link()

    /**
     * -> Pending | Approved (Schluessel uebernommen) | Expired | Gone (abgelehnt/zurueckgezogen) | Limit (2.5: Bestaetigung
     * scheiterte an der Geraetegrenze) | Failed (anderer Grund / unbekannter Zustand) - ausser Pending endet das Warten.
     */
    suspend fun pollLink(ls: LinkSession): ChatDeviceLimit.Poll {
        val r = decode<LinkState>(repo.api.get("api/chat/link/${ls.id}"))
        val p = ChatDeviceLimit.poll(r, me.value?.limits?.devicesMax ?: 10)
        if (p != ChatDeviceLimit.Poll.Pending && p != ChatDeviceLimit.Poll.Approved) withContext(Dispatchers.IO) { store.clearLink() }
        if (p is ChatDeviceLimit.Poll.Limit) scope.launch { refresh() }            // devices_count fuer Hinweis/Geraeteliste
        if (p != ChatDeviceLimit.Poll.Approved) return p
        val m = me.value ?: throw UiTextException(UiText.Res(R.string.error_generic))
        val ident = withContext(Dispatchers.Default) {
            val pt = crypto.sealOpen(unb64(r.sealed) ?: throw UiTextException(UiText.Res(R.string.chat_link_failed)), ls.dev.encPk, ls.dev.encSk)
            crypto.parsePlain(String(pt, Charsets.UTF_8))
        }
        // Buendel muss zur oeffentlichen Identitaet des Kontos passen (sonst hat jemand anderes bestaetigt)
        if (m.identity?.identPub != b64(ident.identPk)) throw UiTextException(UiText.Res(R.string.chat_link_failed))
        withContext(Dispatchers.IO) {
            store.saveKeys(LocalChatKeys(m.uid, ident, ls.dev))
            store.clearLink()
            cached = null
        }
        refresh()
        loadChats()
        return ChatDeviceLimit.Poll.Approved
    }

    /** 2.5: Live chat.link zu einer Anfrage (bestaetigt, gescheitert, weg) - das neue Geraet fragt dann sofort ab */
    val linkPoke = kotlinx.coroutines.flow.MutableSharedFlow<String>(extraBufferCapacity = 4)

    suspend fun cancelLink(ls: LinkSession) {
        withContext(Dispatchers.IO) { if (store.link()?.id == ls.id) store.clearLink() }
        try {
            repo.api.delete("api/chat/link/${ls.id}")
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
        }
    }

    // ---------------------------------------------------------------- Kopplung: dieses Geraet bestaetigt

    suspend fun loadLinks() = lock.withLock { loadLinksLocked() }

    private suspend fun loadLinksLocked() {
        if (keys() == null) return
        try {
            pendingLinks.value = decode<LinkList>(repo.api.get("api/chat/link")).links
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
        }
    }

    fun linkCode(l: LinkRequest): String? {
        val m = me.value ?: return null
        val e = unb64(l.encPub, 32) ?: return null
        val s = unb64(l.signPub, 32) ?: return null
        return crypto.linkCode(m.uid, l.deviceId, e, s)
    }

    /** "Code stimmt – bestätigen": Geraete-Zertifikat signieren, Buendel an das neue Geraet versiegeln */
    suspend fun approve(l: LinkRequest) {
        val k = keys() ?: throw UiTextException(UiText.Res(R.string.error_generic))
        val body = withContext(Dispatchers.Default) {
            val e = unb64(l.encPub, 32) ?: throw UiTextException(UiText.Res(R.string.chat_link_failed))
            val s = unb64(l.signPub, 32) ?: throw UiTextException(UiText.Res(R.string.chat_link_failed))
            val sig = crypto.sign(crypto.deviceMsg(k.uid, l.deviceId, e, s), k.ident.identSk)
            val sealed = crypto.seal(crypto.bundlePlain(k.ident.identSk, k.ident.backupSk).toByteArray(Charsets.UTF_8), e)
            buildJsonObject {
                put("sig", b64(sig))
                put("sealed", b64(sealed))
            }
        }
        try {
            ChatDeviceLimit.mapLimit { repo.api.post("api/chat/link/${l.id}", body) }
        } catch (e: DeviceLimitException) {
            // 2.5: Grenze erreicht - der Server hat die Anfrage beendet (das neue Geraet erfaehrt es); Meldung zeigt die Oberflaeche
            pendingLinks.value = pendingLinks.value.filter { it.id != l.id }
            scope.launch { refresh() }
            throw e
        }
        pendingLinks.value = pendingLinks.value.filter { it.id != l.id }
        refresh()
    }

    suspend fun reject(l: LinkRequest) {
        repo.api.delete("api/chat/link/${l.id}")
        pendingLinks.value = pendingLinks.value.filter { it.id != l.id }
    }

    // ---------------------------------------------------------------- Geraete, Wiederherstellungsschluessel

    suspend fun removeDevice(id: String) {
        repo.api.delete("api/chat/devices/$id")
        refresh()
    }

    /** Neuer Wiederherstellungsschluessel: erst anzeigen, nach Bestaetigung hochladen (commitRecovery) */
    fun newRecoveryKey(): String = crypto.recoveryKey()

    suspend fun commitRecovery(rk: String) {
        val k = keys() ?: throw UiTextException(UiText.Res(R.string.error_generic))
        val body = withContext(Dispatchers.Default) {
            val bundle = crypto.sealBundle(k.uid, rk, k.ident)
            buildJsonObject {
                put("bundle", bundle)
                put("sig", b64(crypto.bundleUpdateSig(k.uid, bundle, k.ident.identSk)))
            }
        }
        repo.api.request("PUT", "api/chat/bundle", body)
    }

    // ---------------------------------------------------------------- Chats anlegen, Personen, Seiten

    /** Suche ab so vielen Zeichen: Server ab 2.3 ab 1 (bei 1-2 Zeichen nur genaue Treffer), aeltere Server wie bisher ab 3 */
    val peopleMin: Int get() = ChatLogic.peopleMin(repo.serverVersion.value)

    /** 2.3: ab 1 Zeichen (Server liefert bei 1-2 Zeichen nur genaue Treffer); aeltere Server: erst ab 3 */
    suspend fun people(q: String): PeopleResult =
        if (q.trim().length < peopleMin) PeopleResult() else decode(repo.api.get("api/chat/people?q=" + java.net.URLEncoder.encode(q.trim(), "UTF-8")))

    /** 2.5 (contacts1): Server kennt Kontakte bzw. Gruppeninfo/Admins (features in /api/version) */
    val contactsOn: Boolean get() = repo.hasFeature("contacts1")
    val groupInfoOn: Boolean get() = repo.hasFeature("chatadm1")
    /** 2.5 Chat-Standard (Seiten-Chat-Mitglieder, Gruppen B, Alltag A, Nachrichten C): was der Server kann */
    val std: ChatStd.Features get() = ChatStd.Features.of(repo.serverFeatures.value)

    /** 2.6 (Bugs-DB 2027a, contacts2): Adressbuch (features in /api/version bzw. /api/chat/me) */
    fun hasContactBook(): Boolean = repo.hasFeature(ContactBookLogic.FEATURE) || ReceiptLogic.has(me.value, ContactBookLogic.FEATURE)
    val book = ContactBook(
        get = { p -> repo.api.get(p) },
        post = { p, b -> repo.api.post(p, b) },
        patch = { p, b -> repo.api.patch(p, b) },
        put = { p, b -> repo.api.put(p, b) },
        delete = { p -> repo.api.delete(p) },
        supported = { hasContactBook() },
    )

    /** hochgezaehlt bei chat.contacts (anderes Geraet hat einen Kontakt ausgeblendet) - offene Listen laden neu */
    val contactsTick = MutableStateFlow(0)

    /** 2.5: Kontakte (zuletzt zuerst); ohne contacts1 leer */
    suspend fun contacts(limit: Int = Contacts.LIMIT): List<ChatContact> =
        if (!contactsOn) emptyList() else Contacts.sorted(decode<ChatContacts>(repo.api.get("api/chat/contacts?limit=$limit")).contacts)

    /** 2.5: "Aus Kontakten entfernen" (ausgeblendet bis zu einem neuen gemeinsamen Chat) */
    suspend fun removeContact(ref: String) {
        repo.api.delete(Contacts.deletePath(ref))
        contactsTick.value++
    }

    suspend fun create(body: JsonObject): ChatSummary {
        val c = decode<ChatWrap>(repo.api.post("api/chats", body)).chat
        loadChats()
        return c
    }

    suspend fun createDm(user: String) = create(buildJsonObject { put("kind", "dm"); put("user", user) })
    suspend fun createGroup(group: String) = create(buildJsonObject { put("kind", "group"); put("group", group) })
    suspend fun createPage(noteId: Long) = create(buildJsonObject { put("kind", "page"); put("note_id", noteId) })
    suspend fun createFree(members: List<String>) = create(buildJsonObject {
        put("kind", "free")
        put("members", buildJsonArray { members.forEach { add(JsonPrimitive(it)) } })
    })

    suspend fun pages(q: String): List<ChatNoteRef> = decode<ChatPages>(repo.api.get("api/chat/pages?q=" + java.net.URLEncoder.encode(q, "UTF-8"))).pages

    suspend fun noteTitles(ids: Collection<Long>): Map<Long, ChatNoteRef> {
        if (ids.isEmpty()) return emptyMap()
        val r = decode<ChatNotes>(repo.api.get("api/chat/notes?ids=" + ids.joinToString(",")))
        return r.notes.mapNotNull { (k, v) -> k.toLongOrNull()?.let { it to v } }.toMap()
    }

    // ---------------------------------------------------------------- Archiv und Loeschen (2.1)

    /** PATCH /api/chats/{cid} {"archived"} (nur fuer mich) -> neue Zusammenfassung; Liste neu laden */
    suspend fun archive(cid: Long, archived: Boolean): ChatSummary {
        val c = decode<ChatWrap>(repo.api.patch("api/chats/$cid", buildJsonObject { put("archived", archived) })).chat
        chats.value = chats.value.map { if (it.id == cid) c.copy(unread = it.unread) else it }
        loadChats()
        return c
    }

    /**
     * DELETE /api/chats/{cid}?scope=me|all; danach optional die freie Gruppe verlassen. Lokale Daten des Chats
     * (Vorschaubilder, Anhaenge, Mitteilungen) sofort weg - nicht erst beim Live-Ereignis.
     */
    suspend fun deleteChat(cid: Long, forAll: Boolean, leave: Boolean): ChatDeleteResult {
        val r = decode<ChatDeleteResult>(repo.api.delete("api/chats/$cid?scope=" + if (forAll) "all" else "me"))
        wipeLocal(cid, removeFromList = r.removed || r.hidden)
        if (leave) me.value?.uid?.takeIf { it.isNotEmpty() }?.let { u -> repo.api.delete("api/chats/$cid/members/$u") }
        loadChats()
        return r
    }

    /** Zwischenspeicher eines Chats leeren: Vorschaubilder (Speicher + Platte), Anhaenge, System-Mitteilungen */
    fun wipeLocal(cid: Long, removeFromList: Boolean) {
        thumbs.clearMemory(cid)
        scope.launch(Dispatchers.IO) {
            blobs.clearChat(ChatDeleteLogic.blobPrefix(cid))
            repo.dropChatLocal(cid)
            // CH-07: gemerkte Vorschau (entschluesselter Text) mit wegnehmen
            quietly { rememberListPreview(cid, null) }
        }
        if (removeFromList) {
            chats.value = chats.value.filter { it.id != cid }
            freeTitles.value = freeTitles.value - cid
        }
    }

    private fun onWipe(w: ChatWipe) {
        val gone = w is ChatWipe.Removed || (w is ChatWipe.Cleared && !w.forAll && chats.value.firstOrNull { it.id == w.chatId }?.kind == "dm")
        wipeLocal(w.chatId, removeFromList = gone)
        ChatDeleteLogic.noticeFor(w)?.let { res ->
            val who = when (w) {
                is ChatWipe.Removed -> w.byName
                is ChatWipe.Cleared -> w.byName
            }
            repo.notify(UiText.Res(res, who ?: "?"))
        }
    }

    // ---------------------------------------------------------------- Live

    private suspend fun onEvent(ev: LiveEvent) {
        when (ev.type) {
            "chat.link" -> {
                // 2.5: failed (Geraetegrenze) - Anfrage ist beendet, wie gone/approved
                val done = ev.bool("gone") || ev.bool("approved") || ev.bool("failed")
                if (state.value == ChatSetup.READY && !done) loadLinks()
                else if (done) pendingLinks.value = pendingLinks.value.filter { it.id != ev.str("id") }
                if (done) ev.str("id")?.let { linkPoke.tryEmit(it) }
            }
            "chat.device" -> if (ev.bool("revoked") && ev.str("id") == deviceId) {
                // dieses Geraet wurde entfernt: Schluessel loeschen, Einrichtung "neues Geraet"
                withContext(Dispatchers.IO) { store.clearKeys() }
                clearMedia()
                cached = null
                refresh()
            }
            "chat.removed", "chat.cleared" -> {
                ChatDeleteLogic.parse(ev.type, ev.data, me.value?.uid.orEmpty())?.let { onWipe(it) }
                if (chatsLoaded.value) loadChats()
            }
            "chat.message", "chat.changed", "chat.deleted", "chat.hidden", "chat.read", "chat.request" -> {
                // CH-07: geloeschte Nachricht nicht weiter als Vorschau zeigen (Loeschen erhoeht last_seq nicht)
                if (ev.type == "chat.deleted") ev.long("chat_id")?.let { cid ->
                    val seq = ev.long("seq")
                    if (listPreviews.value[cid]?.let { seq == null || it.seq == seq } == true) {
                        quietly { rememberListPreview(cid, null) }
                    }
                }
                if (chatsLoaded.value) loadChats()
            }
            // 2.3: eigene Schluessel geaendert (Geraet neu/entfernt): Zertifikate/Geraete-Liste v2 neu signieren
            "chat.keys.changed" -> if (state.value == ChatSetup.READY && FedChat.keysChanged(ev.data).second) fed.certs()
            "reset" -> {
                refresh()
                loadChats()
            }
            // 2.4: Online-Status (nur mit laufendem Abo) und eigene Einstellung von einem anderen Geraet
            "chat.presence" -> ev.str("username")?.let { u ->
                presence.onEvent(u, ev.bool("online"), (ev.data["last"] as? JsonPrimitive)?.content?.toDoubleOrNull())
            }
            // 2.5 (contacts1): Kontakt auf einem anderen Geraet ausgeblendet -> Listen neu laden
            "chat.contacts" -> contactsTick.value++
            // 2.6 (contacts2): Adressbuch-Eintrag angelegt/geaendert/geloescht (eigene Verbindungen) -> Kontakte neu laden
            "contacts.changed" -> {
                book.onLive(ev.data)
                contactsTick.value++
            }
            // 2.5 (block2): Sperrliste auf einem anderen Geraet geaendert
            "chat.blocks" -> {
                blocksTick.value++
                if (chatsLoaded.value) loadChats()
            }
            "chat.privacy" -> if (me.value?.privacy != null) applyPrivacy(ChatPrivacy(ev.bool("receipts"), ev.bool("online")))
            // 2.6 (2029-7): Status eines Chat-Partners (null = nicht mehr bekannt) bzw. eigener Status / Sammelmeldung
            "chat.status" -> ev.str("username")?.let { u -> presence.onStatus(u, UserStatusLogic.peer(ev.data["status"])) }
            "status.changed", "status.digest", "call.state" -> status.onLive(ev.type, ev.data)
        }
    }
}
