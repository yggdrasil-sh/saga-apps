package io.github.yggdrasil_sh.saga.ui.login

import android.content.ActivityNotFoundException
import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import io.github.yggdrasil_sh.saga.R
import io.github.yggdrasil_sh.saga.data.Mfa
import io.github.yggdrasil_sh.saga.data.MfaInfo
import io.github.yggdrasil_sh.saga.data.SagaRepository
import io.github.yggdrasil_sh.saga.ui.settings.SignOutConfirmDialog
import io.github.yggdrasil_sh.saga.ui.theme.SagaButton
import io.github.yggdrasil_sh.saga.ui.theme.SagaOutlinedButton
import io.github.yggdrasil_sh.saga.ui.theme.SagaTextButton
import kotlinx.coroutines.launch

/**
 * 2786: Zustand "Zweiter Faktor noetig" - der Server verlangt die Einrichtung (403 mfa_setup_required, WebSocket 4430).
 * Schluessel und Daten bleiben; "Im Browser einrichten" oeffnet die Adresse des Servers, "Erneut pruefen" versucht
 * /app/resume (geschieht auch beim Zurueckkehren in den Vordergrund), "Abmelden" wie in den Einstellungen.
 */
@Composable
fun MfaSetupScreen(repo: SagaRepository, info: MfaInfo) {
    val context = LocalContext.current
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    val server by repo.server.collectAsState()
    val accountKey by repo.settings.accountKey.collectAsState()
    var busy by remember { mutableStateOf(false) }
    var stillOpen by remember { mutableStateOf(false) }
    var confirmOut by remember { mutableStateOf(false) }
    val minApp by repo.minApp.collectAsState()
    val minAppStrict by repo.minAppStrict.collectAsState()
    val tooOld = repo.tooOldNeeded(minApp, minAppStrict) != null

    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
    // 2882: ist die App zu alt, steht das der Sperre voran (statt "Server nicht erreichbar"); Einrichtung und Abmelden bleiben darunter
    io.github.yggdrasil_sh.saga.ui.common.AppTooOldBanner(repo)
    Column(
        Modifier.fillMaxWidth().weight(1f)
            .then(if (tooOld) Modifier.consumeWindowInsets(WindowInsets.statusBars) else Modifier)
            .safeDrawingPadding()
            .verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Column(Modifier.widthIn(max = 420.dp), verticalArrangement = Arrangement.spacedBy(14.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                stringResource(R.string.mfa_title), style = MaterialTheme.typography.headlineSmall, textAlign = TextAlign.Center,
                modifier = Modifier.semantics { heading() },
            )
            Text(
                info.text ?: stringResource(R.string.mfa_text), style = MaterialTheme.typography.bodyLarge, textAlign = TextAlign.Center,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (stillOpen) {
                Text(stringResource(R.string.mfa_still_open), style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.error)
            }
            Spacer(Modifier.padding(2.dp))
            SagaButton(
                onClick = {
                    val u = Mfa.setupUrl(server, info.url, Mfa.userOf(accountKey))
                    if (u != null) try {
                        context.startActivity(Intent(Intent.ACTION_VIEW, u.toUri()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    } catch (_: ActivityNotFoundException) {
                    }
                },
                modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp),
            ) { Text(stringResource(R.string.mfa_setup_browser)) }
            SagaOutlinedButton(
                onClick = {
                    if (busy) return@SagaOutlinedButton
                    busy = true
                    scope.launch {
                        try {
                            repo.recheckMfa()
                            stillOpen = repo.mfa.active
                        } finally {
                            busy = false
                        }
                    }
                },
                enabled = !busy,
                modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp),
            ) {
                if (busy) CircularProgressIndicator(Modifier.padding(end = 8.dp).heightIn(max = 18.dp), strokeWidth = 2.dp)
                Text(stringResource(R.string.mfa_recheck))
            }
            SagaTextButton(onClick = { confirmOut = true }, modifier = Modifier.heightIn(min = 48.dp)) {
                Text(stringResource(R.string.sign_out), color = MaterialTheme.colorScheme.error)
            }
        }
    }
    }
    if (confirmOut) SignOutConfirmDialog(repo) { confirmOut = false }
}
