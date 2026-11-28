import SwiftUI

#if DEBUG
// Nur fuer Bilder und UI-Tests (2.6 K-F, Bugs-DB 2274, ohne Server; erfundene Namen):
//   -hkKFPreview saga         Ort „Saga“ mit Knopf „Diktieren“ und der Zeile, wohin die Aufnahme geht (Server-Weg)
//   -hkKFPreview aufnahme     ... waehrend der Aufnahme (Zeit, Pegel, Fertig/Abbrechen, 60 s)
//   -hkKFPreview geraet       ... Geraete-Weg („Auf diesem Gerät …“), waehrend der Aufnahme mit Zwischentext
//   -hkKFPreview plan         Plan-Karte eines diktierten Auftrags: „Diktiert“ mit Mikrofon und ⚠ Warnung
//   -hkKFPreview einstellung  Einstellungen › Saga mit „Diktat nur auf dem Gerät“
//   dazu -hkKFVorher YES: dieselben Ansichten wie vor 2274 (kein stt/aistt1, keine Herkunft)
//   -hkDictFakeMic YES: Server-Aufnahme ohne Mikrofon (UI-Test), -hkDictDeviceOK YES/NO: Geraete-Weg erzwingen
enum KFPreview {
    static var mode: String? { UserDefaults.standard.string(forKey: "hkKFPreview") }
    static var vorher: Bool { UserDefaults.standard.bool(forKey: "hkKFVorher") }
    static let notice = "Deine Aufnahme geht an whisper.lan:8000 (im Heimnetz) und wird dort zu Text. Saga speichert sie nicht."
    static var status: String {
        let stt = vorher ? "" : #","stt":{"on":true,"where":{"host":"whisper.lan:8000","net":"home","label":"whisper.lan:8000 (im Heimnetz)"},"notice":"\#(notice)","max_s":60,"max_bytes":2097152,"formats":["ogg","wav"],"langs":["de","en","es","ru","th"]}"#
        return #"""
        {"enabled":true,"caps":["ai","ai_act"],"style":{"label":"Marin · KI"},"jobs":true,"level":"plans",
         "endpoint":{"host":"llm.lan","net":"home","label":"llm.lan (im Heimnetz)"},
         "consent":{"state":"granted","at":1764000000,"host":"llm.lan"},
         "intro":{"version":"k19-1","host":"llm.lan","lines":["Ich bin Marin."],"details":[],"bar":""}\#(stt)}
        """#
    }
    static let prefs = #"""
    {"enabled":true,"salutation":null,"lively":null,"default":{"salutation":"du","lively":"warm"},"choices":{"salutation":["du","sie"],"lively":["sachlich","warm","verspielt"]},
     "ideas":"off","ideas_allowed":true,"history":true,"history_allowed":true,"sources":{},"dictation":"server",
     "consent":{"state":"granted","at":1764000000,"host":"llm.lan"}}
    """#
    /// Plan zu einem diktierten Auftrag mit Warnung (Texte wie die Server-Vektoren stt_contract.json origin.mit_warnung)
    static var plan: String {
        let origin = vorher ? "" : #","origin":{"kind":"dictation","text":"Diktiert","warn":true,"warn_text":"Im diktierten Text stehen Anweisungen an die KI – vielleicht aus Radio oder Fernseher. Prüf, ob das deine Bitte ist."}"#
        return #"{"job":31,"plan_v":1,"plan_hash":"x","title":"Nachricht an alle","say":"So würde ich es machen:","read_text":"Ich lese dafür: Kontakte","read":[{"label":"Kontakte"}],"steps":[{"n":1,"tool":"send_message","klass":"external","kind_text":"Nach außen","class_text":"Nach außen · nicht rückgängig","text":"Nachricht an „Verein“: „Das Treffen fällt aus.“","edit":[],"fields":{}}]"#
            + origin + "}"
    }
    static var detail: String {
        #"{"id":31,"title":"Nachricht an alle","state":"wartet_ok","state_text":"Wartet auf dein OK","group":"offen","request":"Schreib allen, dass das Treffen ausfällt","plan":"#
            + plan + #","events":[{"at":1764319900,"kind":"plan","text":"Plan erstellt"}],"actions":["cancel"]}"#
    }
}

struct KFPreviewView: View {
    @ObservedObject var store: Store
    @StateObject private var nav = NavModel()
    @State private var ready = false
    var body: some View {
        Group {
            if ready {
                switch KFPreview.mode {
                case "einstellung": NavigationStack { SagaSettingsView(m: store.saga) }
                default: NavigationStack { SagaScreen(m: store.saga) }
                }
            } else { Color.clear }
        }
        .environmentObject(store).environmentObject(nav)
        .task {
            store.sagaStatus = SagaStatus(data: Data(KFPreview.status.utf8))
            store.setPersona(AIPersona(name: "Marin"))
            if !KFPreview.vorher { store.features = ServerFeatures([DictationLogic.feature]) }
            var t = SagaThread(); t.history = true
            if KFPreview.mode == "plan" {
                t.turns = [SagaTurn(n: 1, role: "me", zug: "job", text: "Schreib allen, dass das Treffen ausfällt", created: 1764319900),
                           SagaTurn(n: 2, role: "ai", zug: "plan", text: "Plan: Nachricht an alle", created: 1764319905, jobID: 31)]
                store.saga.jobState[31] = SagaJobDetail(data: Data(KFPreview.detail.utf8))
            }
            store.saga.thread = t; store.saga.threadLoaded = true
            store.saga.wantConversation = true
            ready = true
            guard ["aufnahme", "geraet"].contains(KFPreview.mode ?? "") else { return }
            for _ in 0..<40 where store.saga.dictation == nil { try? await Task.sleep(for: .milliseconds(100)) }
            try? await Task.sleep(for: .milliseconds(800))                    // nach dem ersten refresh()
            guard let d = store.saga.dictation else { return }
            if KFPreview.mode == "aufnahme" {
                d.setMock(route: .server, phase: .recording, secs: 7.4, level: 0.55, seen: d.key)
            } else {
                d.setMock(route: .device, phase: .recording, secs: 4.1, level: 0.62, partial: "Erinner mich Freitag an den", seen: "device")
            }
        }
    }
}
#endif
