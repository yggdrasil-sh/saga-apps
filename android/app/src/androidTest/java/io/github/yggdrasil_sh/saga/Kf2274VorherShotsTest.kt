package io.github.yggdrasil_sh.saga

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertTrue
import org.junit.FixMethodOrder
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.MethodSorters

/**
 * 2.6 K-F: dieselben Ansichten ohne Pruefungen - auf dem Stand vor K-F (Vorher-Bilder) und danach lauffaehig. Nur APIs, die
 * es vor K-F schon gab. Bilder: kf-<ansicht>-<stand>.png (stand per -e stand vorher|nachher, Standard vorher).
 */
@RunWith(AndroidJUnit4::class)
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
class Kf2274VorherShotsTest : Kf2274Base() {
    private val stand get() = androidx.test.platform.app.InstrumentationRegistry.getArguments().getString("stand") ?: "vorher"

    @Test fun a_ortSaga() {
        launchMain().use {
            assertTrue(openSaga())
            click(text("Als Auftrag")!!)
            snap("saga-$stand")
        }
    }

    @Test fun b_planDetail() {
        detailShot(7, "plan-detail-$stand")
    }

    @Test fun c_einstellung() {
        settingsShot("einstellung-$stand")
    }
}
