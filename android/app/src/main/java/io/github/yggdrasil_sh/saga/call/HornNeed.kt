package io.github.yggdrasil_sh.saga.call

/**
 * Nachforderung des Gruppenschluessels (docs/HORN-E2E.md §4, Bugs-DB 2441/2784), rein und ohne Android: Uhr (now in ms)
 * und Zufall (rnd in [0, 1)) kommen vom Aufrufer, damit die Tests sie einspeisen koennen. Gleiches Verhalten wie das Web
 * (static/frame-e2e.js needDue, static/horn.js ResendQueue).
 */
object HornNeed {
    /** Frist seit dem ersten Unlesbaren, erstes Fenster, Streuung, Deckel des Fensters (wie Web C.NEED_*) */
    const val NEED_MS = 2000L
    const val NEED_EVERY = 5000L
    const val NEED_JIT = 1000L
    const val NEED_MAX = 30000L

    /** Sender: Sammelzeit, Streuung, kleinster Abstand zwischen zwei Antworten je Empfaenger (wie Web RESEND) */
    const val RESEND_MS = 250L
    const val RESEND_JIT = 250L
    const val RESEND_EVERY = 2000L

    /** Bytes, ab denen ein Sender als "sendet etwas" gilt (kein Rauschen) */
    const val MIN_BYTES = 2000L

    /** Sitzung eines Senders ohne jeden fkey (n = -1) */
    const val NO_SID = "0000000000000000"

    /** Zustand je Sender beim Empfaenger (Web: Horn.peers) */
    class Peer {
        var ok = 0L
        var bad = 0L
        var needAt = 0L
        var needN = 0
        var needJ = -1L

        /** Ein lesbarer Rahmen: alles zuruecksetzen (Web: p.ok = now; p.bad = 0; p.needN = 0) */
        fun readable(now: Long) {
            ok = now
            bad = 0
            needN = 0
        }

        /**
         * Der Sender liefert Unlesbares (nokey ODER auth). true = jetzt fkey-ack ok:false senden. Je Sender hoechstens
         * eine Anforderung je Fenster 5 -> 10 -> 20 -> 30 s, Streuung 0..1 s je Anforderung neu.
         */
        fun unreadable(now: Long, rnd: () -> Double): Boolean {
            if (bad == 0L) bad = now
            if (needJ < 0) needJ = jit(rnd)
            val since = maxOf(ok, bad)
            val every = minOf(NEED_MAX, NEED_EVERY * (1L shl minOf(maxOf(0, needN - 1), 10)))
            if (now - since < NEED_MS + needJ) return false
            if (needAt != 0L && now - needAt < every + needJ) return false
            needAt = now
            needN++
            needJ = jit(rnd)
            return true
        }

        private fun jit(rnd: () -> Double): Long = (rnd().coerceIn(0.0, 0.999999) * NEED_JIT).toLong()
    }

    /**
     * Android liest die Rahmen im nativen FrameCryptor und sieht deshalb weder nokey noch auth (failureTolerance -1),
     * sondern nur getStats je Sender (Summe der eingehenden Bild-Spuren): Bytes kommen, aber keine Bilder gehen auf.
     * Beides - fehlender Schluessel und falscher Schluessel - sieht so gleich aus und fordert nach.
     */
    class Watch {
        private var bytes = -1L
        private var frames = -1L

        /** true = lesbar, false = unlesbar, null = nichts zu sagen (kein Bild unterwegs, z. B. Kamera aus) */
        fun sample(b: Long, f: Long): Boolean? {
            val first = bytes < 0 || b < bytes || f < frames       // erste Messung oder Zaehler zurueck (neue Spur)
            val db = if (first) b else b - bytes
            val df = if (first) f else f - frames
            bytes = b
            frames = f
            return when {
                df > 0 -> true
                db > MIN_BYTES -> false
                else -> null
            }
        }
    }

    /**
     * Sender: Nachforderungen (fkey-ack ok:false) sammeln und in einer Anfrage beantworten, je Empfaenger hoechstens
     * eine Antwort je RESEND_EVERY. [add] liefert die Wartezeit bis zum Termin (RESEND_MS + Streuung), 0 = Termin steht
     * schon, null = zu frueh/verworfen; [take] holt die Anfragenden zum Termin.
     */
    class ResendQueue {
        private val q = LinkedHashSet<String>()
        private val at = HashMap<String, Long>()
        private var due = false

        @Synchronized
        fun add(d: String, now: Long, rnd: () -> Double): Long? {
            if (d.isEmpty()) return null
            val last = at[d]
            if (last != null && now - last < RESEND_EVERY) return null
            q.add(d)
            if (due) return 0L
            due = true
            return RESEND_MS + (rnd().coerceIn(0.0, 0.999999) * RESEND_JIT).toLong()
        }

        @Synchronized
        fun take(now: Long): List<String> {
            val out = q.toList()
            for (d in out) at[d] = now
            q.clear()
            due = false
            return out
        }

        /** Gegangenes Geraet: nichts mehr vormerken */
        @Synchronized
        fun forget(d: String) {
            q.remove(d)
            at.remove(d)
        }
    }
}
