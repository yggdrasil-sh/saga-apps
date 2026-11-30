package io.github.yggdrasil_sh.saga.ui.common

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.yggdrasil_sh.saga.R
import io.github.yggdrasil_sh.saga.data.SagaRepository
import io.github.yggdrasil_sh.saga.ui.settings.UpdateHintModel
import io.github.yggdrasil_sh.saga.ui.theme.SagaButton
import io.github.yggdrasil_sh.saga.util.UpdateHint

/**
 * 2882: deutlicher, nicht wegklickbarer Hinweis "App zu alt fuer den Server" (nötig = Maximum aus min_app und
 * min_app_strict) mit Knopf zum vorhandenen Update-Weg (APK bzw. Release-Seite aus dem Update-Hinweis der Info-Seite).
 * Nur Anzeige; nimmt die Statusleiste ein. Zeigt nichts, wenn die App nicht zu alt ist (auch offline/unlesbar).
 */
@Composable
fun AppTooOldBanner(repo: SagaRepository, modifier: Modifier = Modifier) {
    val minApp by repo.minApp.collectAsState()
    val strict by repo.minAppStrict.collectAsState()
    val need = repo.tooOldNeeded(minApp, strict) ?: return
    val context = LocalContext.current
    val enabled by UpdateHintModel.enabled.collectAsState()
    val release by UpdateHintModel.release.collectAsState()
    LaunchedEffect(need) { UpdateHintModel.infoOpened() }       // Update-Info auffrischen, damit der Knopf direkt zur APK fuehrt
    Column(
        modifier.fillMaxWidth().background(MaterialTheme.colorScheme.errorContainer)
            .statusBarsPadding().padding(horizontal = 16.dp, vertical = 10.dp)
            .semantics { liveRegion = LiveRegionMode.Polite },
        verticalArrangement = Arrangement.spacedBy(8.dp),
        horizontalAlignment = Alignment.Start,
    ) {
        Text(
            stringResource(R.string.app_too_old_banner, need),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onErrorContainer,
        )
        SagaButton(onClick = {
            val url = UpdateHintModel.available(enabled, release)?.let(UpdateHint::action)
                ?: "https://github.com/${UpdateHint.REPO}/releases/latest"
            openUrl(context, url)
        }) { Text(stringResource(R.string.app_too_old_button)) }
    }
}
