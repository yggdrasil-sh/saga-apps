package io.github.yggdrasil_sh.saga.util

/** Versionsvergleich wie in der iOS-App: "1.2.0" < "1.10.0" (SemVer, Zusaetze wie -beta werden ignoriert). */
object Versions {
    fun parts(s: String): List<Int> {
        val core = s.trim().trim('v', 'V', ' ').substringBefore('-').substringBefore('+')
        val n = core.split('.').take(3).map { it.trim().toIntOrNull() ?: 0 }
        return n + List(maxOf(0, 3 - n.size)) { 0 }
    }

    /** true, wenn a aelter als b ist */
    fun isLess(a: String, b: String): Boolean {
        val pa = parts(a)
        val pb = parts(b)
        for (i in 0 until 3) {
            if (pa[i] != pb[i]) return pa[i] < pb[i]
        }
        return false
    }

    private val STRICT = Regex("^[vV]?([0-9]{1,9})(?:\\.([0-9]{1,9}))?(?:\\.([0-9]{1,9}))?(?:[-+][0-9A-Za-z.+-]*)?$")

    /** Streng gelesen: nur x[.y[.z]] (mit optionalem -rc.N/-debug-Anhang); alles andere (leer, "abc", "dev") -> null */
    fun strict(s: String?): String? {
        val m = STRICT.matchEntire(s?.trim() ?: return null) ?: return null
        val g = m.groupValues
        return "${g[1].toInt()}.${(g[2].ifEmpty { "0" }).toInt()}.${(g[3].ifEmpty { "0" }).toInt()}"
    }

    /**
     * 2882: Mindestversion, die der Server verlangt = Maximum aus min_app und min_app_strict (nur lesbare Werte).
     * Null, wenn keine lesbar ist.
     */
    fun required(minApp: String?, minAppStrict: String?): String? =
        listOfNotNull(strict(minApp), strict(minAppStrict)).reduceOrNull { a, b -> if (isLess(a, b)) b else a }

    /**
     * 2882: nötige Version, wenn diese App zu alt ist - sonst null. Im Zweifel null: unlesbare eigene Version
     * (kein Tag, "dev"), unlesbare Anforderung, nichts bekannt (offline). -rc.N zählt als x.y.z (kein Fehlalarm).
     */
    fun tooOldFor(app: String?, minApp: String?, minAppStrict: String?): String? {
        val a = strict(app) ?: return null
        val need = required(minApp, minAppStrict) ?: return null
        return need.takeIf { isLess(a, it) }
    }

    /** Version v (z. B. vom Server) mindestens min? Unbekannt (null/leer) -> false */
    fun atLeast(v: String?, min: String): Boolean = !v.isNullOrBlank() && !isLess(v, min)
}
