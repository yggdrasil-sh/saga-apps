package io.github.yggdrasil_sh.saga.ai

import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognitionSupport
import android.speech.RecognitionSupportCallback
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import androidx.annotation.RequiresApi
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import io.github.yggdrasil_sh.saga.R
import io.github.yggdrasil_sh.saga.chat.voice.MicSource
import io.github.yggdrasil_sh.saga.chat.voice.PcmSource
import io.github.yggdrasil_sh.saga.chat.voice.VoiceLogic
import io.github.yggdrasil_sh.saga.chat.voice.VoiceRecording
import io.github.yggdrasil_sh.saga.data.SagaRepository
import io.github.yggdrasil_sh.saga.util.UiText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.Call
import okhttp3.Callback
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import java.io.IOException
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/**
 * Diktat im Ort "Saga" (2.6, Bugs-DB 2274 K-F, APP-API-KI 15) - Android-Teil; Regeln in DictationLogic.
 *
 * Geraet: NUR SpeechRecognizer.createOnDeviceSpeechRecognizer (API 31+) - der Ton verlaesst das Geraet nicht. Bewusst nie
 * der normale Erkenner oder der Offline-Wunsch per Intent-Extra: beide duerfen den Ton in die Cloud schicken (Test
 * DictationTest prueft den Quelltext). API 33+: Sprachliste (checkRecognitionSupport) und Nachladen des Sprachpakets.
 *
 * Server: Aufnahme nur im Speicher (Ogg/Opus ueber VoiceRecording ab API 29, sonst WAV 16 kHz mono), roh an
 * POST /api/ai/transcribe?lang=..; nie eine Datei, nie ein Cache; danach wird der Puffer ueberschrieben.
 * Erkannter Text geht nur an onText (Einfuegen an der Schreibmarke) - gesendet wird nie von hier.
 */
class Dictation(private val app: Context, private val repo: SagaRepository, private val scope: CoroutineScope) {
    enum class Phase { IDLE, LOADING, RECORDING, WORKING }

    var phase by mutableStateOf(Phase.IDLE)
        private set
    var secs by mutableDoubleStateOf(0.0)
        private set
    var level by mutableFloatStateOf(0f)
        private set
    /** bei 60 s selbst gestoppt */
    var limitHit by mutableStateOf(false)
        private set
    /** Vorschau des Geraete-Erkenners (nicht ins Feld) */
    var partial by mutableStateOf("")
        private set
    /** Fehler/Hinweis unter dem Feld (Text des Servers oder ui.*) */
    var message by mutableStateOf<UiText?>(null)
    /** Server-Weg: erster Tipp hat den Hinweis gezeigt */
    var primed by mutableStateOf(false)
        private set
    /** Schluessel des zuletzt gestarteten Weges (Hinweis vor dem ersten Start, je Geraet) */
    var ackKey by mutableStateOf<String?>(null)
        private set

    // ---- Geraet
    var onDevice by mutableStateOf(false)
        private set
    var probe by mutableStateOf<DictationLogic.Probe?>(null)
        private set
    /** Tag des Erkenners aus der Sprachliste (API 33+) */
    private var deviceTag: String? = null
    /**
     * Sprache der letzten Pruefung - Compose-Zustand: way() kehrt vorher frueh zurueck, ohne probe/deviceFailed/pref zu
     * lesen; als einfaches Feld haette das Ende der Pruefung nie neu gezeichnet (Knopf erst nach der naechsten Bedienung)
     */
    private var probedLang by mutableStateOf<String?>(null)
    /** Geraete-Weg beim Start ausgefallen (unavailable) - fuer diese Sitzung neu entschieden ohne Geraet (Geraetetest setzt es) */
    var deviceFailed by mutableStateOf(false)
        internal set

    // ---- Schalter der Person (GET /api/ai/prefs dictation), null = noch nicht geladen -> Standard server
    var pref by mutableStateOf<String?>(null)

    private val prefs = app.getSharedPreferences("saga_dictation", Context.MODE_PRIVATE)
    private fun ackPref() = "ack|" + repo.server.value

    init {
        ackKey = prefs.getString(ackPref(), null)
    }

    private var recognizer: SpeechRecognizer? = null
    private var ticker: Job? = null
    private var serverRec: ServerRecording? = null
    private var work: Job? = null
    private var onText: (String) -> Unit = {}
    private var ready = false
    private var finished = AtomicBoolean(false)

    /** Weg fuer jetzt (15.3) */
    fun way(st: AiStatus?, features: Set<String>, lang: String): DictationLogic.Way {
        val sdk = Build.VERSION.SDK_INT
        // Geraet zuerst: solange die Pruefung fuer diese Sprache fehlt, noch kein Weg (nie vorschnell der Server)
        if (probedLang != lang) return DictationLogic.Way.NONE
        val deviceOk = DictationLogic.deviceOk(sdk, onDevice, probe, deviceFailed)
        val aistt1 = DictationLogic.FEATURE in features
        val stt = st?.stt
        val w = DictationLogic.decide(
            deviceOk, aistt1, DictationLogic.serverOn(aistt1, stt, lang), pref,
            DictationLogic.format(stt?.formats, sdk) != null,
        )
        // Server-Weg erst, wenn der Schalter der Person bekannt ist und der Satz "wohin" vom Server da ist
        return if (w == DictationLogic.Way.SERVER && (pref == null || stt?.notice.isNullOrBlank())) DictationLogic.Way.NONE else w
    }

    /** Geraet pruefen (einmal je Sprache): API < 31 nie; 31/32 nur isOnDeviceRecognitionAvailable; 33+ Sprachliste */
    suspend fun probe(lang: String) {
        if (probedLang == lang && probe != null && probe != DictationLogic.Probe.PENDING) return
        val sdk = Build.VERSION.SDK_INT
        if (DictationLogic.deviceApi(sdk) == DictationLogic.DeviceApi.NONE) {
            onDevice = false
            probe = DictationLogic.Probe.UNAVAILABLE
            probedLang = lang
            return
        }
        onDevice = withContext(Dispatchers.Main) { DeviceSupport.available(app) }
        val p = if (!onDevice) DictationLogic.Probe.UNAVAILABLE
            else if (sdk >= DictationLogic.SUPPORT_MIN_SDK) DeviceSupport.check(app, lang).also { deviceTag = it.second }.first
            else DictationLogic.Probe.UNKNOWN
        probedLang = lang
        probe = p
    }

    /** Server-Weg: der erste Tipp zeigt nur den Hinweis (true = nicht starten) */
    fun tapOnlyNotice(way: DictationLogic.Way, key: String): Boolean {
        // primed gilt nur fuer den Hinweis, der gezeigt wurde (anderer Host/Netz -> wieder zuerst der Hinweis)
        if (!DictationLogic.tapOnlyShowsNotice(way, ackKey, key, primed && primedKey == key)) return false
        primed = true
        primedKey = key
        return true
    }

    private var primedKey: String? = null

    /** Weg und Hinweis beim Start - gelten, solange die Aufnahme laeuft (auch wenn sich Status/Schalter inzwischen aendern) */
    var pinned by mutableStateOf<DictationLogic.NoticeLine?>(null)
        private set

    /**
     * Start nach dem Tipp der Person (Mikrofon-Recht ist da). DEVICE mit fehlendem Sprachpaket -> nachladen (Zeile
     * ui.loading), gestartet wird dann erst beim naechsten Tipp.
     */
    fun start(way: DictationLogic.Way, lang: String, st: AiStatus?, key: String, onText: (String) -> Unit) {
        if (phase != Phase.IDLE) return
        message = null
        this.onText = onText
        pinned = DictationLogic.NoticeLine(way, if (way == DictationLogic.Way.SERVER) st?.stt?.notice?.trim() else null)
        when (way) {
            DictationLogic.Way.DEVICE -> {
                if (probe == DictationLogic.Probe.DOWNLOAD || probe == DictationLogic.Probe.PENDING) {
                    loadModel(lang)
                    return
                }
                if (Build.VERSION.SDK_INT >= 31) startDevice(lang) else return
            }
            DictationLogic.Way.SERVER -> {
                val fmt = DictationLogic.format(st?.stt?.formats, Build.VERSION.SDK_INT) ?: return
                startServer(fmt, lang)
            }
            DictationLogic.Way.NONE -> return
        }
        if (phase == Phase.IDLE) pinned = null                         // nicht gestartet
        if (phase == Phase.RECORDING) {
            ackKey = key
            primed = false
            prefs.edit().putString(ackPref(), key).apply()
        }
    }

    /** "Fertig" (bzw. 60 s erreicht) */
    fun done() {
        when (phase) {
            Phase.RECORDING -> {
                ticker?.cancel()
                phase = Phase.WORKING
                recognizer?.let { r ->
                    r.stopListening()
                    armResultFallback(r)
                } ?: serverRec?.let { stopServer(it) }
            }
            else -> {}
        }
    }

    /**
     * Erkenner meldet nach dem Ende (Fertig, 60 s oder onEndOfSpeech) kein Ergebnis (Dienst haengt): nach
     * DictationLogic.RESULT_WAIT_MS mit der Vorschau beenden - nie in "Wird zu Text …" haengen bleiben.
     */
    private fun armResultFallback(r: SpeechRecognizer) {
        work?.cancel()
        work = scope.launch {
            delay(DictationLogic.RESULT_WAIT_MS)
            if (recognizer === r) finishDevice(partial)
        }
    }

    /** "Abbrechen": Aufnahme verwerfen, keine Anfrage */
    fun cancel() {
        ticker?.cancel()
        work?.cancel()
        recognizer?.let { r ->
            recognizer = null
            try { r.cancel() } catch (_: Exception) {}
            try { r.destroy() } catch (_: Exception) {}
        }
        serverRec?.let { r ->
            serverRec = null
            scope.launch(Dispatchers.IO) { r.cancel() }
        }
        reset()
    }

    private fun reset() {
        pinned = null
        phase = Phase.IDLE
        secs = 0.0
        level = 0f
        partial = ""
        ready = false
    }

    // ------------------------------------------------------------------ Geraet

    @RequiresApi(31)
    private fun startDevice(lang: String) {
        val r = try {
            SpeechRecognizer.createOnDeviceSpeechRecognizer(app)
        } catch (_: Exception) {
            deviceUnavailable()
            return
        }
        recognizer = r
        finished = AtomicBoolean(false)
        ready = false
        limitHit = false
        r.setRecognitionListener(object : RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) { ready = true }
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rmsdB: Float) { level = DictationLogic.level(rmsdB) }
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() {
                if (recognizer === r && phase == Phase.RECORDING) {
                    ticker?.cancel()
                    phase = Phase.WORKING
                    armResultFallback(r)                                  // dieselbe Frist wie nach "Fertig"
                }
            }
            override fun onError(error: Int) {
                if (recognizer !== r) return
                val e = DictationLogic.deviceError(error, ready)
                closeRecognizer()
                reset()
                when (e) {
                    DictationLogic.DeviceError.UNAVAILABLE -> deviceUnavailable()
                    DictationLogic.DeviceError.DENIED -> message = UiText.Res(R.string.kf_mic_denied)
                    DictationLogic.DeviceError.NOTHING -> message = UiText.Res(R.string.kf_nothing)
                    DictationLogic.DeviceError.FAILED -> message = UiText.Res(R.string.kf_failed)
                }
            }
            override fun onResults(results: Bundle?) {
                if (recognizer !== r) return
                finishDevice(results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.takeIf { it.isNotBlank() } ?: partial)
            }
            override fun onPartialResults(partialResults: Bundle?) {
                if (recognizer !== r) return
                partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.let { partial = it }
            }
            override fun onEvent(eventType: Int, params: Bundle?) {}
        })
        try {
            r.startListening(DeviceSupport.intent(app, deviceTag ?: DictationLogic.recognizerTag(lang)))
        } catch (_: Exception) {
            closeRecognizer()
            deviceUnavailable()
            return
        }
        phase = Phase.RECORDING
        secs = 0.0
        ticker = scope.launch {
            val t0 = System.currentTimeMillis()
            while (phase == Phase.RECORDING) {
                delay(100)
                secs = (System.currentTimeMillis() - t0) / 1000.0
                if (secs >= DictationLogic.MAX_S) {
                    limitHit = true
                    done()
                }
            }
        }
    }

    private fun finishDevice(text: String) {
        if (!finished.compareAndSet(false, true)) return
        work?.cancel()
        closeRecognizer()
        reset()
        val t = text.trim().take(DictationLogic.TEXT_MAX)
        if (t.isEmpty()) message = UiText.Res(R.string.kf_nothing) else onText(t)
    }

    private fun closeRecognizer() {
        ticker?.cancel()
        recognizer?.let { r ->
            recognizer = null
            try { r.destroy() } catch (_: Exception) {}
        }
    }

    /** 15.3: Geraete-Weg faellt aus -> neu entscheiden ohne Geraet; ein jetziger Server-Weg zeigt zuerst stt.notice */
    private fun deviceUnavailable() {
        deviceFailed = true
        ackKey = null          // nur im Speicher: der naechste Tipp auf dem Server-Weg zeigt zuerst den Hinweis
        primed = false
    }

    /** API 33+: Sprachpaket nachladen, dann warten (Zeile ui.loading), bis es da ist - gestartet wird nicht von selbst */
    private fun loadModel(lang: String) {
        if (Build.VERSION.SDK_INT < 33) return
        phase = Phase.LOADING
        work = scope.launch {
            try {
                if (probe == DictationLogic.Probe.DOWNLOAD) DeviceSupport.download(app, deviceTag ?: DictationLogic.recognizerTag(lang))
                val t0 = System.currentTimeMillis()
                while (System.currentTimeMillis() - t0 < 180_000) {
                    delay(3_000)
                    val (p, tag) = DeviceSupport.check(app, lang)
                    probe = p
                    deviceTag = tag ?: deviceTag
                    if (p == DictationLogic.Probe.READY || p == DictationLogic.Probe.UNAVAILABLE) break
                }
                // 15.3: Sprachpaket doch nicht verfuegbar -> wie ein Ausfall beim Start (Server-Weg zeigt zuerst stt.notice)
                if (probe == DictationLogic.Probe.UNAVAILABLE) deviceUnavailable()
                if (probe != DictationLogic.Probe.READY) message = UiText.Res(R.string.kf_failed)
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                message = UiText.Res(R.string.kf_failed)
            } finally {
                if (phase == Phase.LOADING) {
                    phase = Phase.IDLE
                    pinned = null
                }
            }
        }
    }

    // ------------------------------------------------------------------ Server

    private fun startServer(format: String, lang: String) {
        val rec = ServerRecording(format, onTick = { s, l ->
            scope.launch { secs = s; level = l }
        }, onLimit = {
            scope.launch {
                limitHit = true
                done()
            }
        })
        try {
            rec.start()
        } catch (_: Exception) {
            message = UiText.Res(R.string.kf_failed)
            return
        }
        serverRec = rec
        limitHit = false
        secs = 0.0
        phase = Phase.RECORDING
        this.lang = lang
    }

    private var lang = "en"

    private fun stopServer(rec: ServerRecording) {
        work = scope.launch {
            var audio: ByteArray? = null
            try {
                audio = withContext(Dispatchers.IO) { rec.stop() }
                if (serverRec !== rec) return@launch            // inzwischen abgebrochen
                if (!DictationLogic.sendable(rec.format, audio, repo.ai.status.value?.stt?.maxBytes ?: DictationLogic.MAX_BYTES)) {
                    message = UiText.Res(if (audio.size > DictationLogic.MAX_BYTES) R.string.kf_too_big else R.string.kf_nothing)
                    return@launch
                }
                when (val r = transcribe(audio, rec.format, lang)) {
                    is DictationLogic.Result.Text -> onText(r.text)
                    DictationLogic.Result.Nothing -> message = UiText.Res(R.string.kf_nothing)
                    DictationLogic.Result.TooBig -> message = UiText.Res(R.string.kf_too_big)
                    is DictationLogic.Result.Error -> {
                        message = r.message?.let { UiText.Raw(it) } ?: UiText.Res(R.string.kf_failed)
                        if (DictationLogic.reloadAfter(r)) reloadAfterError()
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                message = UiText.Res(R.string.kf_failed)
            } finally {
                audio?.fill(0)                                     // best effort: Ton nicht im Speicher liegen lassen
                if (serverRec === rec) serverRec = null
                reset()
            }
        }
    }

    private suspend fun reloadAfterError() {
        try {
            repo.ai.loadStatus()
            pref = repo.saga.prefs().dictation
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
        }
    }

    /** POST /api/ai/transcribe?lang=.. mit rohem Koerper (kein Multipart); nur lang in der Adresse */
    private suspend fun transcribe(audio: ByteArray, format: String, lang: String): DictationLogic.Result {
        val client = repo.api.client.newBuilder()
            .readTimeout(DictationLogic.CLIENT_TIMEOUT_S, TimeUnit.SECONDS)
            .writeTimeout(DictationLogic.CLIENT_TIMEOUT_S, TimeUnit.SECONDS)
            .callTimeout(DictationLogic.CLIENT_TIMEOUT_S + 15, TimeUnit.SECONDS)
            .build()
        val req = Request.Builder().url(repo.api.url("api/ai/transcribe?lang=$lang"))
            .post(audio.toRequestBody(DictationLogic.contentType(format).toMediaType()))
            .header("X-Saga", "1")
            .header("Cache-Control", "no-store")
            .build()
        return suspendCancellableCoroutine { cont ->
            val call = client.newCall(req)
            cont.invokeOnCancellation { call.cancel() }
            call.enqueue(object : Callback {
                override fun onFailure(call: Call, e: IOException) {
                    if (cont.isActive) cont.resumeWithException(e)
                }

                override fun onResponse(call: Call, response: Response) {
                    val r = try {
                        response.use { DictationLogic.result(it.code, if (it.code == 413) "" else it.body.string()) }
                    } catch (e: IOException) {
                        if (cont.isActive) cont.resumeWithException(e)
                        return
                    }
                    if (cont.isActive) cont.resume(r)
                }
            })
        }
    }
}

/** Geraete-Erkennung: Verfuegbarkeit, Sprachliste und Nachladen (API 33+) - immer auf dem Haupt-Thread */
object DeviceSupport {
    fun available(context: Context): Boolean =
        Build.VERSION.SDK_INT >= 31 && try {
            SpeechRecognizer.isOnDeviceRecognitionAvailable(context)
        } catch (_: Exception) {
            false
        }

    /** Intent fuer den on-device-Erkenner (freie Sprache, Zwischenergebnisse, eine Antwort) */
    fun intent(context: Context, tag: String): Intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
        .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        .putExtra(RecognizerIntent.EXTRA_LANGUAGE, tag)
        .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
        .putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
        .putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, context.packageName)
        // Diktat: Pausen beim Nachdenken nicht gleich als Ende werten (Hinweis an den Dienst)
        .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 4_000L)
        .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 3_000L)

    /** API 33+: Stand der App-Sprache (READY/PENDING/DOWNLOAD/UNAVAILABLE) und der passende Tag; ohne Antwort UNKNOWN */
    suspend fun check(context: Context, lang: String): Pair<DictationLogic.Probe, String?> {
        if (Build.VERSION.SDK_INT < 33) return DictationLogic.Probe.UNKNOWN to null
        return withContext(Dispatchers.Main) {
            // Erkenner laesst sich nicht anlegen o. Ae.: wie API 31/32 erst beim Start pruefen (kein Absturz im LaunchedEffect)
            try {
                withTimeoutOrNull(5_000) { check33(context, lang) }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                null
            } ?: (DictationLogic.Probe.UNKNOWN to null)
        }
    }

    @RequiresApi(33)
    private suspend fun check33(context: Context, lang: String): Pair<DictationLogic.Probe, String?> = suspendCancellableCoroutine { cont ->
        val r = SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
        val done = AtomicBoolean(false)
        fun finish(v: Pair<DictationLogic.Probe, String?>) {
            if (!done.compareAndSet(false, true)) return
            try { r.destroy() } catch (_: Exception) {}
            if (cont.isActive) cont.resume(v)
        }
        cont.invokeOnCancellation { if (done.compareAndSet(false, true)) ContextCompat.getMainExecutor(context).execute { try { r.destroy() } catch (_: Exception) {} } }
        try {
            r.checkRecognitionSupport(
                intent(context, DictationLogic.recognizerTag(lang)), ContextCompat.getMainExecutor(context),
                object : RecognitionSupportCallback {
                    override fun onSupportResult(s: RecognitionSupport) {
                        val p = DictationLogic.probe(lang, s.installedOnDeviceLanguages, s.pendingOnDeviceLanguages, s.supportedOnDeviceLanguages)
                        val tag = DictationLogic.matchTag(lang, s.installedOnDeviceLanguages)
                            ?: DictationLogic.matchTag(lang, s.pendingOnDeviceLanguages)
                            ?: DictationLogic.matchTag(lang, s.supportedOnDeviceLanguages)
                        finish(p to tag)
                    }

                    // ERROR_CANNOT_CHECK_SUPPORT u. a.: Dienst kann es nicht sagen -> wie API 31/32 beim Start pruefen
                    override fun onError(error: Int) = finish(DictationLogic.Probe.UNKNOWN to null)
                },
            )
        } catch (_: Exception) {
            finish(DictationLogic.Probe.UNKNOWN to null)
        }
    }

    /** API 33+: Sprachpaket anfordern (das System laedt es; Fortschritt per check) */
    suspend fun download(context: Context, tag: String) {
        if (Build.VERSION.SDK_INT < 33) return
        withContext(Dispatchers.Main) {
            val r = SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
            try {
                r.triggerModelDownload(intent(context, tag))
            } finally {
                r.destroy()
            }
        }
    }
}

/**
 * Aufnahme fuer den Server-Weg - nur im Speicher: "ogg" ueber VoiceRecording (Opus, ab API 29, wie Sprachnachrichten),
 * "wav" ueber WavRecording (16 kHz mono). Beide stoppen selbst nach 60 s (onLimit).
 */
class ServerRecording(val format: String, private val onTick: (Double, Float) -> Unit, private val onLimit: () -> Unit) {
    private var ogg: VoiceRecording? = null
    private var wav: WavRecording? = null

    fun start() {
        if (format == "ogg" && Build.VERSION.SDK_INT >= 29) {
            ogg = newOgg().also { it.start() }
        } else {
            wav = WavRecording(MicSource(DictationLogic.WAV_RATE), DictationLogic.MAX_S.toDouble(), onTick, onLimit).also { it.start() }
        }
    }

    @RequiresApi(29)
    private fun newOgg() = VoiceRecording(MicSource(), 24, DictationLogic.MAX_S.toDouble(), onTick, onLimit)

    /** Ende -> Bytes im Speicher (blockiert kurz) */
    fun stop(): ByteArray {
        ogg?.let { if (Build.VERSION.SDK_INT >= 29) return stopOgg(it) }
        return wav?.stop() ?: ByteArray(0)
    }

    @RequiresApi(29)
    private fun stopOgg(r: VoiceRecording): ByteArray = r.stop().ogg

    fun cancel() {
        ogg?.let { if (Build.VERSION.SDK_INT >= 29) cancelOgg(it) }
        wav?.cancel()
    }

    @RequiresApi(29)
    private fun cancelOgg(r: VoiceRecording) = r.cancel()
}

/** PCM 16 Bit mono in einen festen Puffer (hoechstens maxS), Pegel je 100 ms; stop() -> WAV-Bytes, Puffer wird geloescht */
class WavRecording(
    private val source: PcmSource,
    private val maxS: Double,
    private val onTick: (Double, Float) -> Unit = { _, _ -> },
    private val onLimit: () -> Unit = {},
) {
    private val running = AtomicBoolean(false)
    private val buf = ShortArray((source.rate * maxS).toInt())
    private var n = 0
    private var thread: Thread? = null
    private var error: Throwable? = null

    fun start() {
        source.start()
        running.set(true)
        thread = Thread({ loop() }, "saga-dictation-wav").apply { start() }
    }

    private fun loop() {
        val win = source.rate * VoiceLogic.LEVEL_MS / 1000
        try {
            while (running.get() && n < buf.size) {
                val from = n
                var idle = 0
                while (n - from < win && n < buf.size && running.get()) {
                    val k = source.read(buf, n, minOf(win - (n - from), buf.size - n))
                    if (k < 0) {
                        running.set(false)
                        break
                    }
                    if (k == 0 && ++idle > 200) throw IllegalStateException("no audio")
                    n += k
                }
                if (n == from) break
                onTick(n / source.rate.toDouble(), minOf(1f, VoiceLogic.rms(buf, from, n) * 4))
                if (n >= buf.size) {
                    running.set(false)
                    onLimit()
                }
            }
        } catch (t: Throwable) {
            error = t
            running.set(false)
        }
    }

    fun stop(): ByteArray {
        running.set(false)
        thread?.join(3_000)
        source.close()
        try {
            error?.let { throw it }
            return DictationLogic.wav(buf, n, source.rate)
        } finally {
            buf.fill(0)
        }
    }

    fun cancel() {
        running.set(false)
        thread?.join(3_000)
        source.close()
        buf.fill(0)
    }
}
