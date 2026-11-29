package io.github.yggdrasil_sh.saga

import io.github.yggdrasil_sh.saga.call.CallEntry
import io.github.yggdrasil_sh.saga.call.CallLogic
import io.github.yggdrasil_sh.saga.chat.ChatMessage
import io.github.yggdrasil_sh.saga.chat.ChatPerson
import io.github.yggdrasil_sh.saga.chat.ListPreview
import io.github.yggdrasil_sh.saga.chat.ListPreviewLogic
import io.github.yggdrasil_sh.saga.util.UiText
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * Bugs-DB 2382: Vorschau der Chat-Liste bei Anrufen mit Ergebnis wie der Eintrag im Chat (und wie static/chat.js callText) -
 * nicht nur "Anruf"/"Verpasster Anruf".
 */
class ChatPreviewCall2382Test {
    private val labels = ListPreviewLogic.Labels(
        you = "Du", message = "Nachricht", photo = "Foto", video = "Video", voice = "Sprachnachricht",
        voiceDur = "Sprachnachricht %1\$s", file = "Datei", call = "Anruf", videoCall = "Videoanruf", missed = "Verpasster Anruf",
        missedVideo = "Verpasster Videoanruf", page = "Seite",
    )

    private fun msg(call: CallEntry) = ChatMessage(
        seq = 1, id = "m1", sender = ChatPerson(username = call.from, name = call.from), senderDevice = "d", ts = 1000,
        expiresAt = null, replyTo = null, content = null, verified = true, mine = call.from == "alex", call = call, sys = null,
    )

    private fun pv(call: CallEntry): ListPreview = ListPreviewLogic.of(listOf(msg(call)), "alex", 1, false, { "" })!!

    private fun ct(e: CallEntry): UiText? = ListPreviewLogic.callText(pv(e))

    private fun res(id: Int, vararg a: Any) = UiText.Res(id, *a)

    private val audio = res(R.string.call_entry_audio)
    private val video = res(R.string.call_video)

    @Test
    fun incomingByStatus() {
        val inc = CallEntry(call = "c", status = "missed", from = "bruno", to = "alex")
        assertEquals(res(R.string.call_entry_missed), ct(inc))
        assertEquals(res(R.string.call_entry_missed_video), ct(inc.copy(media = "video")))
        // Nicht stoeren/Ruhezeit bzw. angeklopft (hold nur fuer die angerufene Person)
        assertEquals(res(R.string.call_entry_missed_dnd), ct(inc.copy(hold = "dnd")))
        assertEquals(res(R.string.call_entry_missed_video_dnd), ct(inc.copy(hold = "dnd", media = "video")))
        assertEquals(res(R.string.call_entry_missed_knock), ct(inc.copy(hold = "knock")))
        assertEquals(res(R.string.call_entry_busy_missed), ct(inc.copy(status = "busy")))
        assertEquals(res(R.string.call_entry_declined, audio), ct(inc.copy(status = "declined")))
        assertEquals(res(R.string.call_entry_failed, video), ct(inc.copy(status = "failed", media = "video")))
        assertEquals(res(R.string.call_entry_ended, audio, "1:05"), ct(inc.copy(status = "ended", dur = 65)))
    }

    @Test
    fun outgoingByStatus() {
        val out = CallEntry(call = "c", status = "missed", from = "alex", to = "bruno")
        assertEquals(res(R.string.call_entry_not_answered, audio), ct(out))
        assertEquals(res(R.string.call_entry_busy), ct(out.copy(status = "busy")))
        assertEquals(res(R.string.call_entry_declined, video), ct(out.copy(status = "declined", media = "video")))
        val vEnded = out.copy(status = "ended", media = "video", dur = 30)
        assertEquals(res(R.string.call_entry_ended, video, "0:30"), ct(vEnded))
        assertEquals(res(R.string.call_entry_moved, "0:42"), ct(out.copy(status = "ended", dur = 42, moved = 9)))
    }

    @Test
    fun sameAsChatEntry() {
        // Liste und Chat-Eintrag sagen dasselbe - fuer alle Ergebnisse, beide Richtungen, Ton/Video, mit/ohne hold
        val holds = listOf(null, "dnd", "knock", "again")
        for (st in listOf("missed", "busy", "declined", "failed", "ended", "")) for (from in listOf("alex", "bruno"))
            for (media in listOf("audio", "video")) for (hold in holds) for (moved in listOf(null, 3L)) {
                val e = CallEntry(call = "c", status = st, media = media, from = from, to = "x", dur = 7, hold = hold,
                                  moved = moved)
                val p = pv(e)
                if (st.isEmpty()) assertNull(ListPreviewLogic.callText(p))
                else assertEquals("$e", CallLogic.entryText(e, "alex"), ListPreviewLogic.callText(p))
            }
    }

    @Test
    fun renderUsesCallText() {
        val p = pv(CallEntry(call = "c", status = "missed", from = "bruno", to = "alex", hold = "dnd"))
        val t = "Verpasster Anruf (Nicht stören)"
        assertEquals(t, ListPreviewLogic.render(p, ListPreviewLogic.Mode.TEXT, labels, t))
        assertEquals(t, ListPreviewLogic.render(p, ListPreviewLogic.Mode.KIND, labels, t))   // Metadaten, kein Nachrichtentext
        assertEquals("Verpasster Anruf", ListPreviewLogic.render(p, ListPreviewLogic.Mode.TEXT, labels))
        // eigener, nicht angenommener Anruf: frueher nur "Anruf"
        val out = pv(CallEntry(call = "c", status = "missed", from = "alex", to = "bruno"))
        val na = "Anruf – nicht angenommen"
        assertEquals(na, ListPreviewLogic.render(out, ListPreviewLogic.Mode.TEXT, labels, na))
        // "Nur Art" verwirft Texte, nicht das Anruf-Ergebnis
        val kindOnly = ListPreviewLogic.forMode(p, ListPreviewLogic.Mode.KIND)!!
        assertEquals(ListPreviewLogic.callText(p), ListPreviewLogic.callText(kindOnly))
    }

    @Test
    fun oldStoredPreviewFallsBack() {
        // vor 2382 gemerkt: ohne status -> wie bisher "Verpasster Anruf"/"Anruf"
        val j = Json { ignoreUnknownKeys = true }
        val old = j.decodeFromString(ListPreview.serializer(), """{"seq":3,"upTo":3,"kind":"missed","video":true}""")
        assertNull(ListPreviewLogic.callText(old))
        assertEquals("Verpasster Videoanruf", ListPreviewLogic.render(old, ListPreviewLogic.Mode.TEXT, labels, null))
        val call = j.decodeFromString(ListPreview.serializer(), """{"seq":3,"upTo":3,"kind":"call"}""")
        assertNull(ListPreviewLogic.callText(call))
        assertEquals("Anruf", ListPreviewLogic.render(call, ListPreviewLogic.Mode.TEXT, labels))
        // keine Anruf-Vorschau -> kein Anruf-Text
        assertNull(ListPreviewLogic.callText(ListPreview(kind = "text", status = "missed")))
    }
}
