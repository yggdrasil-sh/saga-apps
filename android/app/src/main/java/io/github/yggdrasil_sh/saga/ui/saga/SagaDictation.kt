package io.github.yggdrasil_sh.saga.ui.saga

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import kotlinx.coroutines.launch
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import io.github.yggdrasil_sh.saga.R
import io.github.yggdrasil_sh.saga.ai.AiStatus
import io.github.yggdrasil_sh.saga.ai.Dictation
import io.github.yggdrasil_sh.saga.ai.DictationLogic
import io.github.yggdrasil_sh.saga.ai.SagaLogic
import io.github.yggdrasil_sh.saga.ai.SagaPrefs
import io.github.yggdrasil_sh.saga.data.SagaRepository
import io.github.yggdrasil_sh.saga.ui.common.appLocale
import io.github.yggdrasil_sh.saga.ui.theme.SagaButton
import io.github.yggdrasil_sh.saga.ui.theme.SagaIcon
import io.github.yggdrasil_sh.saga.ui.theme.SagaIcons
import io.github.yggdrasil_sh.saga.ui.theme.SagaTextButton
import io.github.yggdrasil_sh.saga.util.AppLanguage
import io.github.yggdrasil_sh.saga.util.UiText
import io.github.yggdrasil_sh.saga.util.resolve
import kotlinx.coroutines.CancellationException
import kotlinx.serialization.json.JsonObject

/** Diktat am Eingabefeld des Ortes "Saga" (2.6, Bugs-DB 2274 K-F, APP-API-KI 15.4) */
class DictationUi(val ctl: Dictation, val way: DictationLogic.Way, val key: String, val lang: String, val st: AiStatus)

/**
 * Zustand fuer das Feld: Geraet pruefen (je App-Sprache), Schalter der Person laden (nur mit aistt1), Weg entscheiden.
 * Geht die App in den Hintergrund bzw. verlaesst die Person das Gespraech, wird eine laufende Aufnahme verworfen.
 */
@Composable
fun rememberDictation(repo: SagaRepository, session: SagaSession, st: AiStatus): DictationUi {
    val ctx = LocalContext.current
    val ctl = remember(session) { session.dictation(ctx) }
    val features by repo.serverFeatures.collectAsState()
    val lang = DictationLogic.lang(AppLanguage.current(ctx), appLocale().language)
    LaunchedEffect(ctl, lang) { ctl.probe(lang) }
    val aistt1 = DictationLogic.FEATURE in features
    // Schalter der Person bei jedem Betreten des Ortes neu laden (auf einem anderen Geraet geaendert) - bis dahin gilt der
    // letzte Stand; noch nie geladen (null) -> kein Server-Weg
    val scope = rememberCoroutineScope()
    val reloadPref: () -> Unit = {
        if (DictationLogic.FEATURE in repo.serverFeatures.value) scope.launch {
            try {
                ctl.pref = repo.saga.prefs().dictation ?: "server"
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
            }
        }
    }
    LaunchedEffect(ctl, aistt1) { reloadPref() }
    val owner = LocalLifecycleOwner.current
    DisposableEffect(owner, ctl) {
        val obs = LifecycleEventObserver { _, e ->
            if (e == Lifecycle.Event.ON_STOP && ctl.phase == Dictation.Phase.RECORDING) ctl.cancel()
            if (e == Lifecycle.Event.ON_START) reloadPref()                // zurueck in den Vordergrund
        }
        owner.lifecycle.addObserver(obs)
        onDispose {
            owner.lifecycle.removeObserver(obs)
            if (ctl.phase == Dictation.Phase.RECORDING) ctl.cancel()
        }
    }
    val way = ctl.way(st, features, lang)
    return DictationUi(ctl, way, DictationLogic.noticeKey(way, st.stt), lang, st)
}

/** Zeile "wohin die Aufnahme geht": Geraet ui.device, Server stt.notice (fertig vom Server, nie selbst gebildet) */
@Composable
internal fun DictationNotice(ctl: Dictation, way: DictationLogic.Way, st: AiStatus, key: String) {
    val active = ctl.phase != Dictation.Phase.IDLE
    // aktiv: Weg + Satz vom Start (nicht der inzwischen neu geladene Status)
    val line = DictationLogic.noticeLine(active, ctl.pinned, way, st.stt?.notice?.trim())
    if (!DictationLogic.noticeShown(line.way, ctl.ackKey, key, active)) return
    val text = when (line.way) {
        DictationLogic.Way.DEVICE -> stringResource(R.string.kf_device)
        DictationLogic.Way.SERVER -> line.serverText.orEmpty()
        DictationLogic.Way.NONE -> ""
    }
    if (text.isEmpty()) return
    val strong = ctl.primed && !active
    Row(
        Modifier.fillMaxWidth().padding(start = 4.dp, top = 2.dp, bottom = 4.dp).testTag("kf-notice")
            .semantics(mergeDescendants = true) { if (strong) liveRegion = LiveRegionMode.Polite },
        verticalAlignment = Alignment.Top,
    ) {
        SagaIcon(SagaIcons.mic, null, modifier = Modifier.padding(end = 6.dp, top = 1.dp).size(16.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(
            text, style = MaterialTheme.typography.bodySmall,
            color = if (strong) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant,
            fontWeight = if (strong) FontWeight.Medium else null,
        )
    }
}

/**
 * Mikro-Knopf (48 dp, "Diktieren"). Server-Weg: der erste Tipp zeigt nur den Hinweis. Mikrofon-Recht zur Laufzeit; ohne
 * Recht ui.mic_denied (kein Rueckfall auf einen anderen Weg).
 */
@Composable
internal fun DictationButton(d: DictationUi, way: DictationLogic.Way, onText: (String) -> Unit) {
    val ctx = LocalContext.current
    val ctl = d.ctl
    val perm = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) ctl.start(way, d.lang, d.st, d.key, onText) else ctl.message = UiText.Res(R.string.kf_mic_denied)
    }
    val label = stringResource(R.string.kf_button)
    IconButton(
        onClick = {
            ctl.message = null
            if (ctl.tapOnlyNotice(way, d.key)) return@IconButton
            if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                ctl.start(way, d.lang, d.st, d.key, onText)
            } else {
                perm.launch(Manifest.permission.RECORD_AUDIO)
            }
        },
        enabled = ctl.phase == Dictation.Phase.IDLE,
        modifier = Modifier.size(48.dp).testTag("kf-mic"),
    ) { SagaIcon(SagaIcons.mic, label) }
}

/** Waehrend der Aufnahme: Zeit, Pegel, Fertig/Abbrechen, Grenze; danach "Wird zu Text …"; Fehler/Hinweise */
@Composable
internal fun DictationPanel(ctl: Dictation) {
    when (ctl.phase) {
        Dictation.Phase.LOADING -> Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
            Text(
                stringResource(R.string.kf_loading), style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(start = 8.dp).semantics { liveRegion = LiveRegionMode.Polite },
            )
        }
        Dictation.Phase.RECORDING -> Column(Modifier.fillMaxWidth().padding(top = 4.dp).testTag("kf-recording")) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("●", color = MaterialTheme.colorScheme.error, modifier = Modifier.clearAndSetSemantics {})
                Text(
                    stringResource(R.string.kf_recording) + " · " + DictationLogic.clock(ctl.secs),
                    style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium,
                )
                LinearProgressIndicator(progress = { ctl.level }, modifier = Modifier.weight(1f).height(6.dp).clearAndSetSemantics {})
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    stringResource(R.string.kf_limit), style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f),
                )
                SagaTextButton(onClick = { ctl.cancel() }, modifier = Modifier.heightIn(min = 48.dp).testTag("kf-cancel")) { Text(stringResource(R.string.kf_cancel)) }
                SagaButton(onClick = { ctl.done() }, modifier = Modifier.heightIn(min = 48.dp).testTag("kf-done")) { Text(stringResource(R.string.kf_done)) }
            }
            if (ctl.partial.isNotBlank()) {
                Text(ctl.partial, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        }
        Dictation.Phase.WORKING -> Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
            Text(
                stringResource(R.string.kf_working), style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.weight(1f).padding(start = 8.dp).semantics { liveRegion = LiveRegionMode.Polite },
            )
            SagaTextButton(onClick = { ctl.cancel() }, modifier = Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.kf_cancel)) }
        }
        Dictation.Phase.IDLE -> {}
    }
    ctl.message?.let {
        Text(
            it.resolve(), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error,
            modifier = Modifier.padding(top = 4.dp).testTag("kf-message").semantics { liveRegion = LiveRegionMode.Polite },
        )
    }
}

/** Einstellungen › Saga: "Diktat nur auf dem Geraet" (an = device), nur mit aistt1 (15.7) */
@Composable
internal fun DictationSwitch(repo: SagaRepository, p: SagaPrefs, busy: Boolean, put: (JsonObject) -> Unit) {
    val features by repo.serverFeatures.collectAsState()
    if (DictationLogic.FEATURE !in features) return
    val on = p.dictation == "device"
    Row(
        Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("kf-setting")
            .toggleable(on, enabled = !busy, role = Role.Switch) { put(SagaLogic.prefBody("dictation", if (it) "device" else "server")) },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(stringResource(R.string.kf_setting), style = MaterialTheme.typography.bodyLarge)
            Text(stringResource(R.string.kf_setting_hint), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Switch(checked = on, onCheckedChange = null)
    }
}
