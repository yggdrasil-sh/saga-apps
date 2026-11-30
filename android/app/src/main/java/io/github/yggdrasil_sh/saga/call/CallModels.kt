package io.github.yggdrasil_sh.saga.call

import io.github.yggdrasil_sh.saga.R
import io.github.yggdrasil_sh.saga.util.UiText
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull

// Antwortformen von saga/calls.py (Server 2.1, Format saga-call/v1)

@Serializable
data class IceServerInfo(
    /** Server liefert eine Liste; eine einzelne Adresse wird ebenfalls angenommen */
    val urls: JsonElement? = null,
    val username: String? = null,
    val credential: String? = null,
) {
    val urlList: List<String>
        get() = when (val u = urls) {
            is JsonArray -> u.mapNotNull { (it as? JsonPrimitive)?.content }
            is JsonPrimitive -> listOf(u.content)
            else -> emptyList()
        }
}

/** GET /api/calls/config - vor jedem Anruf neu holen (TURN-Zugangsdaten laufen ab) */
@Serializable
data class CallConfig(
    val enabled: Boolean = false,
    @SerialName("ice_servers") val iceServers: List<IceServerInfo> = emptyList(),
    @SerialName("relay_only") val relayOnly: Boolean = false,
    val turn: JsonElement? = null,
    @SerialName("ring_s") val ringS: Int = 45,
    @SerialName("alive_s") val aliveS: Int = 15,
    @SerialName("max_s") val maxS: Int = 0,
    /** 2.4 E4/E5: Grenzen (`endpoints_video`, `endpoints_audio`, `ring_silent`, `handover_s`) */
    val limits: JsonElement? = null,
    val format: String = "",
    /** 2.4: Server-Faehigkeiten ("reneg", "pip_hint", ...); fehlt bei 2.1-2.3 */
    val features: JsonElement? = null,
    /** 2.5 "Alle Anrufe ueber Knoten" (calls.horn_all): 1:1 im Direkt-Chat mit `via: "horn"` anrufen */
    @SerialName("horn_dm") val hornDm: Boolean = false,
    /** Horn-Fix (Vertrag 5): Server mit Foederation - im foederierten Direkt-Chat ueber den Knoten anrufen */
    @SerialName("horn_dm_fed") val hornDmFed: Boolean = false,
) {
    val featureSet: Set<String> get() = CallV3.features(features)

    private fun lim(k: String): Int? =
        ((limits as? kotlinx.serialization.json.JsonObject)?.get(k) as? JsonPrimitive)?.content?.toDoubleOrNull()?.toInt()

    /** 2.4: Geraete je Anruf (Mesh 4 Video / 6 Ton; der Admin kann nur senken) */
    fun endpoints(media: String): Int = CallRoom.limit(media, lim(if (media == "video") "endpoints_video" else "endpoints_audio"))

    /**
     * Bugs-DB 2422: Grenze ueber Knoten aus `limits.horn` (`video_tcp`/`audio_tcp`; ohne Angabe zum Weg des Anrufs gilt die
     * niedrigere TCP-Grenze, UDP-Anrufe tragen ihre Grenze in `limit`). null = Server meldet nichts.
     */
    fun hornLimit(media: String): Int? {
        val h = (limits as? kotlinx.serialization.json.JsonObject)?.get("horn") as? kotlinx.serialization.json.JsonObject ?: return null
        return (h[if (media == "video") "video_tcp" else "audio_tcp"] as? JsonPrimitive)?.content?.toDoubleOrNull()?.toInt()?.takeIf { it >= 2 }
    }
    val handoverS: Int get() = lim("handover_s")?.coerceIn(5, 60) ?: CallRoom.HANDOVER_S

    /** TURN eingetragen? (Server: true/false bzw. Adresse) */
    val hasTurn: Boolean
        get() = when (val t = turn) {
            is JsonPrimitive -> t.booleanOrNull ?: t.content.isNotBlank()
            null -> false
            else -> true
        }
}

@Serializable
data class CallPeer(
    val username: String = "",
    val name: String = "",
    val avatar: String? = null,
    /** 2.3: Person eines anderen Servers (saga-call/v2): foederierter Handle und Server */
    val handle: String? = null,
    val host: String? = null,
)

/** D01: Name zum Zeigen - ohne Namen lesbarer Ersatz ("Unbekannte Person (spqz)") statt Kennung */
val CallPeer.shown: String get() = io.github.yggdrasil_sh.saga.util.PersonName.shown(name, handle ?: username, host)

/** Anruf aus Sicht des Abfragenden (calls._dict) */
@Serializable
data class CallInfo(
    val id: String = "",
    @SerialName("chat_id") val chatId: Long = 0,
    val media: String = "audio",
    val state: String = "",
    val reason: String? = null,
    val role: String = "",
    val peer: CallPeer = CallPeer(),
    @SerialName("caller_device") val callerDevice: String? = null,
    @SerialName("callee_device") val calleeDevice: String? = null,
    @SerialName("ring_s") val ringS: Int? = null,
    @SerialName("expires_in") val expiresIn: Double? = null,
    /** 2.3: 2 = Anruf ueber Servergrenzen (saga-call/v2, Handles statt Benutzernamen) */
    val v: Int = 1,
    // 2.4 E4/E5: Raum (Vertrag "Anrufe: Mehrgeraete und Gruppen")
    /** dm | group */
    val kind: String = "dm",
    /** 2.5: 1:1 ueber einen Knoten (Raum-Anruf, Anzeige wie 1:1) */
    val dm: Boolean = false,
    /** Hoechstzahl der Geraete im Anruf (Server; der Admin kann nur senken) */
    val limit: Int? = null,
    val joinable: Boolean = false,
    @SerialName("join_block") val joinBlock: String? = null,
    /** eigene Geraete im Anruf */
    val mine: List<String> = emptyList(),
    /** aktive Endpunkte in Beitrittsreihenfolge */
    val legs: List<CallLeg> = emptyList(),
    /** Gruppe: Personen ohne Geraet mit Saga 2.4 */
    val old: List<CallPeer> = emptyList(),
    /** Gruppe: eigene Einladung (ringing | declined | joined | old | missed) */
    val invite: String? = null,
    /** 2.5: mesh | horn (Gruppenanruf ueber einen Gjallarhorn-Knoten) */
    val topo: String = "mesh",
    /** 2.5 P10: Gruppenanruf ueber Servergrenzen ohne Knoten - Hinweis (einmal anzeigen) */
    @SerialName("horn_mesh") val hornMesh: String? = null,
    /** 2.5: Kandidaten (Knoten mit Medien-Token), nur bei topo horn */
    val horn: JsonElement? = null,
    /** 2.5: dieses Konto hat den Gruppenanruf begonnen (Gastgeber: stummschalten, entfernen) */
    val host: Boolean = false,
    /** 2.5 (`handover2`, E6): "Hierher uebernehmen" geht (auch bei joinable false / full) */
    val takeover: Boolean = false,
    /** Stand der Teilnehmerliste */
    val rv: Double? = null,
    /** 2.5 (L7): Server-Uhr der Antwort (Sekunden) - Abstand zur Geraete-Uhr */
    val now: Double? = null,
    /** 2.5 (L7): Beginn des (letzten) Klingelns der eigenen Einladung (Server-Uhr), nur solange sie klingelt */
    @SerialName("invite_since") val inviteSince: Double? = null,
    /** 2.5 (L7): "Nicht dabei" - Mitglieder ohne Geraet im Anruf; null = aelterer Server (Abschnitt nicht zeigen) */
    val invites: List<CallInvite>? = null,
    @SerialName("invites_more") val invitesMore: Int = 0,
    /** 2.5 (L8): ich darf Personen ausserhalb des Chats dazuholen (Feature call_add) */
    @SerialName("can_add") val canAdd: Boolean = false,
    /** 2.5 (L8): Seiten-Chat - Titel der Seite (Hinweis "Hinzufuegen teilt die Seite") */
    @SerialName("add_page") val addPage: String? = null,
    /** 2.5 (L9): 1:1 ueber Knoten - "Person hinzufuegen" zieht in eine neue Gruppe um (Feature call_move) */
    @SerialName("can_move") val canMove: Boolean = false,
    /** 2.5 (L9): ohne can_move - ringing | direct | fed | ended */
    @SerialName("move_block") val moveBlock: String? = null,
    /** 2.5 (L9): fertiger Hinweis zu move_block in der Sprache des Kontos */
    @SerialName("move_hint") val moveHint: String? = null,
    /** Herkunft (u. a. `chat` = Name des Chats, wenn der Server ihn kennt) */
    val from: kotlinx.serialization.json.JsonObject? = null,
    /** 2.6 (waiting1): Anklopfen - nicht klingeln, Hinweis im laufenden Gespraech (auch fuer die anrufende Seite: "klopft an") */
    val waiting: Boolean = false,
    /** 2.6: zurueckgehalten (Nicht stoeren / Ruhezeit) bzw. stille Einladung */
    val quiet: Boolean = false,
    val silent: Boolean = false,
)

/** 2.5 (L7): Eintrag "Nicht dabei" (Anruf-Objekt `invites`, Ereignis `call.invites`, Antwort von /invite) */
@Serializable
data class CallInvite(
    /** Kennung zum Klingeln (`uids` von /invite) */
    val who: String = "",
    val name: String = "",
    val avatar: String? = null,
    val handle: String? = null,
    val host: String? = null,
    /** ringing | declined | missed | left | none | removed | old (unbekannt = none) */
    val state: String = "none",
    /** Server-Uhr: seit wann der Zustand gilt (ringing: Beginn des Klingelns) */
    val since: Double? = null,
    /** 2.5 (L8): Person dieses Servers - Kennung wie `ref` in GET /api/chat/contacts (Auswahl: ausblenden) */
    val ref: String? = null,
)

/** 2.5 (L7): Antwort auf POST /api/calls/{id}/invite */
@Serializable
data class InviteReply(
    val ok: Boolean = false,
    val n: Int = 0,
    val rv: Double? = null,
    val now: Double? = null,
    val invites: List<CallInvite>? = null,
    @SerialName("invites_more") val invitesMore: Int = 0,
)

@Serializable
data class CallSignalDto(
    val seq: Long = 0,
    @SerialName("from_device") val fromDevice: String = "",
    @SerialName("to_device") val toDevice: String = "",
    val sealed: String = "",
)

@Serializable
data class CallState(val call: CallInfo = CallInfo(), val signals: List<CallSignalDto> = emptyList())

@Serializable
data class CallWrap(
    val ok: Boolean = false,
    val call: CallInfo? = null,
    /** 2.5 (`handover2`): eigene Beitrittsgeneration (join) */
    val gen: Long? = null,
    /** 2.5 (`handover2`): promote - schon Hauptgeraet */
    val already: Boolean = false,
    /** 2.5 (`handover2`): promote ueber Knoten - Kandidaten mit Ton-Recht */
    val horn: JsonElement? = null,
)

@Serializable
data class CallsActive(val calls: List<CallInfo> = emptyList())

@Serializable
data class CallAlive(val state: String = "", val reason: String? = null, val leg: String? = null)

/** Eintrag im Chat (kind "call", body_ct = Klartext-JSON mit Metadaten, die der Server ohnehin kennt) */
@Serializable
data class CallEntry(
    val v: Int = 1,
    val type: String = "call",
    val call: String = "",
    val media: String = "audio",
    val status: String = "",
    val dur: Int? = null,
    val from: String = "",
    val to: String = "",
    /** 2.5 (L9): Anruf ist in diese neue Gruppe umgezogen ("In Gruppenanruf verschoben" + "Zur Gruppe") */
    val moved: Long? = null,
    /** 2.6 (Bugs-DB 2375): Grund der Anruf-Weiche - nur fuer die angerufene Person (dnd | knock | again) */
    val hold: String? = null,
)

/** Reine Regeln fuer Anrufe (Unit-Tests) */
object CallLogic {
    private val json = Json { ignoreUnknownKeys = true; coerceInputValues = true; explicitNulls = false; isLenient = true }
    private val ID_RE = Regex("^[0-9a-f]{32}$")

    /** N-02: so lange darf die Mikrofon-Abfrage beim Annehmen das lokale Klingel-Zeitlimit hoechstens aufhalten */
    const val RING_HOLD_MS = 60_000L

    /** TT 64: Leiste "Gruppenanruf laeuft" so oft nachpruefen, solange sie steht */
    const val RUN_POLL_MS = 30_000L

    /**
     * Wann der Endbildschirm von selbst schliesst: normal 3 s, Fehler 30 s ohne Eingabe (CH-02: Meldung lesen,
     * "Erneut anrufen"); sticky (TT 63/67: Beitritt gescheitert bzw. Knoten nicht vertrauenswuerdig - der Grund ist die
     * Antwort auf "warum bin ich nicht im Anruf?") nie.
     */
    fun endDismissMs(error: Boolean, sticky: Boolean): Long? = if (sticky) null else if (error) END_ERROR_IDLE_MS else 3000L

    const val END_ERROR_IDLE_MS = 30_000L

    /** CH-02: Restzeit bis zum Schliessen nach der letzten Eingabe `touch` (0 = keine); <= 0 heisst schliessen */
    fun endIdleLeft(ms: Long, touch: Long, now: Long): Long = if (touch <= 0) 0 else touch + ms - now

    /**
     * CH-02: Art des Anruf-Endes. CLOSED: aufgelegt (selbst oder Gegenueber) bzw. nach bestehender Verbindung beendet;
     * UNANSWERED: abgelehnt, besetzt, keine Antwort (eigene Texte); FAILED: Verbindung kam nicht zustande (eigener
     * ICE-Fehler oder der des Gegenuebers, gemeldet als Grund "failed"); SECURITY: Sicherheitspruefung gescheitert.
     */
    enum class EndKind { CLOSED, UNANSWERED, FAILED, SECURITY }

    /** CH-02: Ende vom Gegenueber bzw. Server (Grund aus `/end` bzw. Ereignis) - nach bestehender Verbindung immer CLOSED */
    fun remoteEndKind(reason: String?, connected: Boolean): EndKind = when {
        connected -> EndKind.CLOSED
        reason == "failed" -> EndKind.FAILED
        reason == "declined" || reason == "busy" || reason == "timeout" -> EndKind.UNANSWERED
        else -> EndKind.CLOSED
    }

    /**
     * CH-02: Endbildschirm. stays: bleibt mit Aktionen stehen (30 s ohne Eingabe, [END_ERROR_IDLE_MS]) statt nach 3 s
     * zu schliessen; redial: "Erneut anrufen"; failed: Fehler (Meldung in Alltagssprache, Grund unter "Details").
     */
    data class EndScreen(val stays: Boolean, val redial: Boolean, val failed: Boolean)

    /** CH-02: ownDm = selbst gestarteter 1:1-Anruf (siehe [ownDm]) */
    fun endScreen(kind: EndKind, ownDm: Boolean): EndScreen = when (kind) {
        EndKind.FAILED -> EndScreen(stays = true, redial = ownDm, failed = true)
        EndKind.SECURITY -> EndScreen(stays = true, redial = false, failed = true)   // erst Sicherheitsnummer pruefen
        EndKind.UNANSWERED -> EndScreen(stays = ownDm, redial = ownDm, failed = false)
        EndKind.CLOSED -> EndScreen(stays = false, redial = false, failed = false)
    }

    /** CH-02: selbst gestarteter 1:1-Anruf (nicht Raum/Gruppe, nicht ueber den Knoten, nicht "Grund bleibt stehen") */
    fun ownDm(caller: Boolean, dm: Boolean, inRoom: Boolean, horn: Boolean, sticky: Boolean): Boolean =
        caller && dm && !inRoom && !horn && !sticky

    fun validId(id: String?): Boolean = id != null && ID_RE.matches(id)

    fun parseEntry(bodyCt: String): CallEntry? = try {
        json.decodeFromString(CallEntry.serializer(), bodyCt).takeIf { it.type == "call" }
    } catch (_: Exception) {
        null
    }

    /** Dauer "m:ss" bzw. "h:mm:ss" */
    fun duration(sec: Long): String {
        val s = maxOf(0, sec)
        val h = s / 3600
        val m = s % 3600 / 60
        return if (h > 0) "%d:%02d:%02d".format(h, m, s % 60) else "%d:%02d".format(m, s % 60)
    }

    /** Seitenverhaeltnis (Breite/Hoehe) des angezeigten Bildes unter Beruecksichtigung der Drehung; null = unbekannt */
    fun videoAspect(width: Int, height: Int, rotation: Int): Float? {
        if (width <= 0 || height <= 0) return null
        val turned = (rotation % 180 + 180) % 180 == 90
        return if (turned) height.toFloat() / width else width.toFloat() / height
    }

    /** Laeuft der Ton ueber den Lautsprecher? device = Typ des Kommunikationsgeraets (null = unbekannt -> gewuenscht) */
    fun speakerActive(wanted: Boolean, device: Int?): Boolean =
        if (device == null) wanted else device == android.media.AudioDeviceInfo.TYPE_BUILTIN_SPEAKER

    /** Text eines Chat-Eintrags (wie static/chat.js callText): me = eigenes Konto */
    fun entryText(e: CallEntry, me: String): UiText {
        val out = e.from == me
        val video = e.media == "video"
        val what = UiText.Res(if (video) R.string.call_video else R.string.call_entry_audio)
        return when (e.status) {
            "ended" -> if (e.moved != null) UiText.Res(R.string.call_entry_moved, duration((e.dur ?: 0).toLong()))
            else UiText.Res(R.string.call_entry_ended, what, duration((e.dur ?: 0).toLong()))
            "declined" -> UiText.Res(R.string.call_entry_declined, what)
            "busy" -> if (out) UiText.Res(R.string.call_entry_busy) else UiText.Res(R.string.call_entry_busy_missed)
            "failed" -> UiText.Res(R.string.call_entry_failed, what)
            // 2.6: zurueckgehalten (Nicht stoeren bzw. Ruhezeit) bzw. angeklopft, waehrend ich telefoniert habe
            else -> if (!out && e.hold == "dnd") UiText.Res(if (video) R.string.call_entry_missed_video_dnd else R.string.call_entry_missed_dnd)
            else if (!out && (e.hold == "knock" || e.hold == "again")) UiText.Res(R.string.call_entry_missed_knock)
            else if (out) UiText.Res(R.string.call_entry_not_answered, what)
            else UiText.Res(if (video) R.string.call_entry_missed_video else R.string.call_entry_missed)
        }
    }

    /** Eingehend verpasst (rot, "Zurückrufen") */
    fun missed(e: CallEntry, me: String): Boolean = e.from != me && (e.status == "missed" || e.status == "busy")

    /** CH-22: Anruf ohne Verbindung (Fehlerfarbe im Verlauf) */
    fun failed(e: CallEntry): Boolean = e.status == "failed"

    /** CH-02/CH-22: eigener gescheiterter Anruf -> "Erneut anrufen" im Verlauf */
    fun redial(e: CallEntry, me: String): Boolean = e.from == me && failed(e)

    /** CH-22: Richtungs-Symbol statt Unicode-Pfeil: "out", "in", "missed" (eingehend verpasst), "out_failed" */
    fun direction(e: CallEntry, me: String): String = when {
        missed(e, me) -> "missed"
        e.from == me && failed(e) -> "out_failed"
        e.from == me -> "out"
        else -> "in"
    }

    /** Meldung, wenn das Gegenueber/der Server den Anruf beendet (wie calls.js remoteEnded) */
    fun endText(reason: String?, caller: Boolean, peer: String, connectedFor: Long?): UiText = when (reason) {
        "declined" -> if (caller) UiText.Res(R.string.call_declined_by, peer) else UiText.Res(R.string.call_declined)
        "busy" -> UiText.Res(R.string.call_busy_peer, peer)
        "timeout" -> if (caller) UiText.Res(R.string.call_no_answer, peer) else UiText.Res(R.string.call_missed)
        "cancelled" -> UiText.Res(R.string.call_hung_up_by, peer)
        "lost" -> UiText.Res(R.string.call_lost)
        "failed" -> UiText.Res(R.string.call_failed)
        else -> if (connectedFor != null) UiText.Res(R.string.call_ended_dur, duration(connectedFor)) else UiText.Res(R.string.call_ended)
    }

    /** Verbindungsqualitaet aus Verlust (Anteil) und RTT (s): "good" | "mid" | "bad" | "" */
    fun quality(loss: Double, rtt: Double?, received: Long): String = when {
        rtt == null && received <= 0 -> ""
        loss > 0.08 || (rtt ?: 0.0) > 0.6 -> "bad"
        loss > 0.02 || (rtt ?: 0.0) > 0.3 -> "mid"
        else -> "good"
    }

    /**
     * Ziele fuer ein Signal: vor dem Annehmen alle aktiven Geraete des Gegenuebers, danach nur das annehmende
     * (Anrufer) bzw. das anrufende Geraet (Angerufene).
     */
    fun targets(peerDevice: String?, peerDevices: Collection<String>): List<String> =
        if (peerDevice != null) listOf(peerDevice) else peerDevices.toList()

    /** ICE-Kandidaten gebuendelt: hoechstens 40 je Signal */
    fun <T> iceBatches(list: List<T>, max: Int = 40): List<List<T>> = list.chunked(max)
}

/**
 * Laufender Anruf ausserhalb des Anrufbildschirms (wie WhatsApp/Signal): Leiste "Anruf laeuft" oben in der App,
 * Hinweis "Zum Anruf zurueckkehren" im betroffenen Chat. Tippen oeffnet nur die Oberflaeche wieder (CallActivity) -
 * der Anruf selbst (PeerConnection, Medien, Vordergrund-Dienst) lebt im CallManager weiter und wird nicht neu aufgebaut.
 */
object CallReturn {
    /** Was die Anruf-Knoepfe im Chat tun */
    enum class Dial { START, RETURN, BUSY }

    /** Gibt es einen Anruf, zu dem man zurueckkehren kann? (ein beendeter zaehlt nicht mehr) */
    fun active(st: CallUiState?): Boolean = st != null && st.phase != CallPhase.ENDED

    /** Laeuft der Anruf in diesem Chat? */
    fun inChat(st: CallUiState?, chatId: Long): Boolean = active(st) && chatId != 0L && st!!.chatId == chatId

    /**
     * R5-Fix: Band "Zum Anruf zurueckkehren" im Chat nur, wenn die gruene Anrufleiste oben nicht zu sehen ist (sonst stand
     * der Weg zurueck doppelt da: Leiste der Haupt-Activity und Band im Chat).
     */
    fun returnRow(st: CallUiState?, chatId: Long, barShown: Boolean): Boolean = !barShown && inChat(st, chatId)

    /** Anruf-Knopf im Chat: im eigenen Chat zurueckkehren, sonst "telefonierst schon" bzw. neu anrufen */
    fun dial(st: CallUiState?, chatId: Long): Dial = when {
        inChat(st, chatId) -> Dial.RETURN
        active(st) -> Dial.BUSY
        else -> Dial.START
    }

    /** Text der Leiste; null = keine Leiste. nowMs = aktuelle Zeit fuer die Dauer */
    fun barText(st: CallUiState?, nowMs: Long): UiText? {
        if (st == null || !active(st)) return null
        val who = st.peer.shown
        return when {
            st.phase == CallPhase.INCOMING -> UiText.Res(R.string.call_bar_incoming, who)
            st.phase == CallPhase.CONNECTED && st.connectedAt > 0 ->
                UiText.Res(R.string.call_bar_active, CallLogic.duration((nowMs - st.connectedAt) / 1000))
            else -> UiText.Res(R.string.call_bar_connecting, who)
        }
    }

    /**
     * Zurueck (Taste/Geste) im Anrufbildschirm: solange der Anruf laeuft bzw. klingelt nur minimieren (nie auflegen),
     * ein beendeter Anruf wird geschlossen.
     */
    fun backMinimizes(st: CallUiState?): Boolean = active(st)
}
