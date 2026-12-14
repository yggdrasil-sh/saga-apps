import SwiftUI
import WebKit
import AuthenticationServices
import WidgetKit
import CoreSpotlight
import UserNotifications

/// Nativer App-Rahmen wie bei Notion: Seitenliste/Suche/Heute nativ, die Seite selbst als Editor (Web, eingebettet).
struct RootView: View {
    @ObservedObject var store: Store
    @State private var selection: Int?
    @State private var query = ""
    @State private var results: [Page] = []
    @State private var showSettings = false
    @State private var showPalette = false
    @State private var showTrash = false
    #if os(macOS)
    @Environment(\.openSettings) private var openSettings
    #endif
    @StateObject private var nav = NavModel()
    @Environment(\.scenePhase) private var phase
    @Environment(\.openURL) private var openURL
    /// Vordergrund fuer den Minutentakt: als @State, damit die lang laufende .task den AKTUELLEN Stand liest
    /// (`phase` wird dort beim Start der Aufgabe eingefroren - war die App da noch nicht aktiv, fiel der Takt aus)
    @State private var foreground = false
    #if DEBUG
    static let forceActive = UserDefaults.standard.bool(forKey: "hkForceActive")   // nur fuer Messungen: headless Simulator wird nie "aktiv"
    #else
    static let forceActive = false
    #endif
    @AppStorage("hk.peekWidth") private var peekWidth: Double = 520
    @FocusState private var searchFocused: Bool
    @State private var newAsk: URL?                                  // fremder Link "neuen Eintrag anlegen": erst nach Rueckfrage
    @State private var openChat: Int?                                // Chats (2.0): geoeffnete Unterhaltung
    @State private var showNotifs = false                            // Glocke (1.4)
    @State private var showAssistant = false                         // KI-Assistent ohne Seite (1.6)
    @State private var gallery: GalleryRequest?                      // 2.5: "Aus Vorlage …" (oberste Ebene)

    #if os(iOS)
    @Environment(\.horizontalSizeClass) private var rootHSC
    #endif
    /// 2.5 Notion-Gefuehl: Seitenleiste wie am Schreibtisch (Mac immer, iPad in normaler Breite; iPhone wie bisher)
    private var deskSidebar: Bool {
        #if os(macOS)
        return true
        #else
        return WritingLogic.padRegular(rootHSC)
        #endif
    }

    @State private var columns: NavigationSplitViewVisibility = {
        #if DEBUG && os(macOS)
        if UserDefaults.standard.bool(forKey: "hkDetailOnly") { return .detailOnly }    // nur fuer Test-Bilder (Seitenleiste ist "vibrant")
        #endif
        return .automatic
    }()

    /// Oberflaeche ohne Ereignisse und Blaetter (body ist dreigeteilt: eine lange Kette sprengt die Typpruefung im CI-Xcode)
    private var core: some View {
        NavigationSplitView(columnVisibility: $columns) {
            Sidebar(store: store, selection: $selection, query: query, results: results, sharedJump: nav.sharedJump, desk: deskSidebar)
                .navigationSplitViewColumnWidth(min: 220, ideal: 260, max: 380)      // wie Notion, nicht abgeschnitten
                .navigationTitle("Saga")
                #if os(macOS)
                .searchable(text: $query, placement: .sidebar, prompt: "Seiten durchsuchen")    // Mac: Feld in der Seitenleiste, keine zweite Lupe oben rechts
                #else
                .searchable(text: $query, prompt: "Seiten durchsuchen")
                #endif
                .searchFocused($searchFocused)
                .task(id: query) {
                    try? await Task.sleep(for: .milliseconds(250))          // erst nach kurzer Tipp-Pause suchen
                    results = await store.search(query)
                }
                .refreshable { await store.refresh() }
                .toolbar {
                    #if os(iOS)
                    ToolbarItem(placement: .primaryAction) {
                        if store.galleryOffered {                    // 2.5 (fix27 #9): Tippen oeffnet das Menue (Neue Seite · Aus Vorlage …) wie Android
                            Menu {
                                Button { Task { if let id = await store.newPage() { selection = id } } } label: { Label("Neue Seite", systemImage: "doc.badge.plus") }
                                Button { gallery = GalleryRequest() } label: { Label("Aus Vorlage …", systemImage: "square.grid.2x2") }
                            } label: { Label("Neue Seite", systemImage: "square.and.pencil") }
                        } else {
                            Button { Task { if let id = await store.newPage() { selection = id } } } label: { Label("Neue Seite", systemImage: "square.and.pencil") }
                        }
                    }
                    ToolbarItem(placement: .primaryAction) {
                        if store.notifs.supported { BellButton(notifs: store.notifs) { showNotifs = true } }
                    }
                    ToolbarItem(placement: .topBarLeading) {
                        Button { showSettings = true } label: {
                            if store.myAvatar != nil { AvatarView(name: store.accountName ?? "", avatar: store.myAvatar, size: 28) }   // eigenes Profilbild (2.1)
                            else { Label("Einstellungen", systemImage: "gearshape") }
                        }
                        .overlay(alignment: .bottomTrailing) { MyStatusDot(model: store.ustatus).offset(x: 3, y: 3).allowsHitTesting(false) }   // 2.6: eigener Status
                        .accessibilityLabel(Text("Einstellungen"))
                        .modifier(MyStatusA11y(model: store.ustatus))
                    }
                    #endif
                }
        } detail: {
            ZStack(alignment: .trailing) {                       // Peek liegt UEBER der Seite (wie im Web) - die Seite bleibt, wie sie ist
                NavigationStack(path: $nav.path) {
                    Group {
                        if selection == -1 { TasksScreen() } else if selection == -2 { EventsScreen() } else if selection == -3 { ServicesScreen() }
                    else if selection == FedLogic.chatsTag { ChatsScreen(chat: store.chat, openChat: $openChat) }
                    else if selection == SagaLogic.tag { SagaScreen(m: store.saga) }                                    // 2.6 (2269): Ort "Saga"
                    else if selection == FedLogic.graphTag { GraphScreen(store: store, focusID: store.recent.first, onOpen: { selection = $0 }) }   // 2.5
                    else if let id = selection, FedLogic.isPageID(id) { NativePageScreen(id: id).id(id) } else { TodayScreen(store: store) }
                    }
                    #if os(macOS)
                    .modifier(SidebarAnimationFreeze(trigger: columns))   // Seitenleiste ein/aus: Inhalt nicht je Bild neu setzen
                    #endif
                    .navigationDestination(for: PageRoute.self) { r in
                        if r.web { PageScreen(id: r.id, store: store, block: r.block) } else { NativePageScreen(id: r.id).id(r.id) }
                    }
                }
                if let p = nav.peek, !p.center {                 // Peek rechts: feste Breite (kein Inspector -> kein Layout-Kreislauf)
                    HStack(spacing: 0) {
                        PeekResizer(width: $peekWidth)
                        PeekView(id: p.id).environmentObject(store).environmentObject(nav)
                            .frame(width: CGFloat(peekWidth))
                            .background(.background)                 // deckend: die Seite darunter scheint nicht durch
                    }
                    .compositingGroup()
                    .shadow(color: .black.opacity(0.35), radius: 18, x: -6)
                    .transition(.move(edge: .trailing))
                }
            }
            .animation(.snappy(duration: 0.25), value: nav.peek)
            #if os(macOS)
            .toolbar {                                           // Mac: Glocke im Inhaltsbereich - auch bei eingeklappter Seitenleiste sichtbar
                // "Neue Seite" ebenfalls hier: in der schmalen Seitenleisten-Leiste landete der Knopf im unbeschrifteten Ueberlauf ">>"
                ToolbarItem(placement: .navigation) {
                    if store.galleryOffered {                        // 2.5: Klick = neue Seite, Pfeil = Menue mit "Aus Vorlage …"
                        Menu {
                            Button { Task { if let id = await store.newPage() { selection = id } } } label: { Label("Neue Seite", systemImage: "doc.badge.plus") }
                            Button { gallery = GalleryRequest() } label: { Label("Aus Vorlage …", systemImage: "square.grid.2x2") }
                        } label: { Label("Neue Seite", systemImage: "doc.badge.plus") } primaryAction: {
                            Task { if let id = await store.newPage() { selection = id } }
                        }
                        .help(Text("Neue Seite"))
                    } else {
                        Button { Task { if let id = await store.newPage() { selection = id } } } label: { Label("Neue Seite", systemImage: "doc.badge.plus") }
                            .help(Text("Neue Seite"))                       // eigenes Symbol: "Neuer Chat" nutzt das Stift-Symbol
                    }
                }
                ToolbarItem(placement: .primaryAction) {
                    if store.notifs.supported { BellButton(notifs: store.notifs) { showNotifs = true } }
                }
            }
            #endif
        }
        .onChange(of: selection, initial: true) { _, v in
            nav.path = []; nav.peek = nil; if v != FedLogic.chatsTag { openChat = nil }
            ClientLog.shared.view(ClientLogScreen.of(selection: v))          // 2.5 clientlog1: grober Ort, keine ID
        }
        .onChange(of: store.sagaStatus == nil) { _, gone in if gone && selection == SagaLogic.tag { selection = nil } }   // 2.6: Ort "Saga" entzogen
        .onChange(of: nav.sharedJump) { _, _ in nav.peek = nil; nav.path = []; selection = nil }   // "Zu „Mit mir geteilt“" (Kein Zugriff)
        .onChange(of: nav.peek) { old, new in if old != nil && new == nil { store.dataChanged() } }   // Peek zu -> Ansichten auffrischen
        // Seite in den Papierkorb (Seitenmenue): offene Ansicht dieser Seite schliessen - als Hauptseite (Auswahl/Deep-Link)
        // half dismiss() nicht, sie blieb offen und bearbeitbar (F20)
        .onChange(of: store.undo?.id) { _, v in
            guard let v else { return }
            if selection == v { selection = nil }
            if nav.path.contains(where: { $0.id == v }) { nav.path.removeAll { $0.id == v } }
        }
        // Peek mittig als Fenster (rechts: eigene Seitenleiste im detail-Bereich)
        .sheet(item: Binding(get: { nav.peek.flatMap { $0.center ? $0 : nil } }, set: { if $0 == nil { nav.peek = nil } })) { p in
            PeekView(id: p.id).environmentObject(store).environmentObject(nav)
                #if os(macOS)
                .frame(minWidth: 760, idealWidth: 900, minHeight: 600, idealHeight: 760)
                #endif
        }
        .overlay(alignment: .bottom) {
            if let u = store.undo {
                HStack(spacing: 14) {
                    Text("„\(u.title)“ in den Papierkorb verschoben").lineLimit(2)
                    Button("Rückgängig") { Task { await store.restore(u.id) } }.bold().fixedSize()
                }
                .font(.subheadline).padding(.horizontal, 16).padding(.vertical, 10)
                .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 22)).padding(.horizontal, 16)
                #if os(iOS)
                .padding(.bottom, 76)                                     // ueber der Suchleiste unten (iOS 26), nicht darauf
                #else
                .padding(.bottom, 24)
                #endif
                .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
        .animation(.snappy, value: store.undo?.id)
        .environmentObject(store)
        .environmentObject(nav)
        .environment(\.openURL, OpenURLAction { url in          // Seitenverweise im Text -> nativ oeffnen
            if url.scheme == "hkpage", let id = Int(url.host ?? "") { nav.push(PageRoute(id: id)); return .handled }
            if url.scheme == "hkdate" || url.scheme == "hkna" { return .handled }   // @-Datum, Seite ohne Zugriff: nichts oeffnen
            // pt2 A2: nur http(s)/mailto ans System; tel:, sms:, hlidskjalf://, saga://pair ... aus fremden Inhalten verwerfen
            return LinkPolicy.external(url) ? .systemAction : .discarded
        })
        .focusedSceneValue(\.hk, HKCommands(                            // Menue-Befehle (Mac/iPad-Tastatur)
            back: { nav.peek = nil; nav.back() }, forward: { nav.goForward() },
            newPage: { Task { if let id = await store.newPage() { selection = id } } },
            search: { showPalette = true },
            copyLink: { if let id = currentPageID { copyPageLink(id) } }, hasPage: currentPageID != nil,
            today: { selection = deskSidebar ? SidebarLayout.todayTag : nil }, tasks: { selection = -1 }, events: { selection = -2 },
            graph: store.graphSupported ? { selection = FedLogic.graphTag } : nil,
            fromTemplate: store.galleryOffered ? { gallery = GalleryRequest() } : nil,
            toggleSidebar: deskSidebar ? { withAnimation(.snappy(duration: 0.2)) { columns = SidebarLayout.toggled(columns == .detailOnly) ? .detailOnly : .all } } : nil))
        .galleryPicker($gallery, store: store) { root in nav.peek = nil; nav.path = []; selection = root }
    }

    /// Ereignisse, Takt und Hinweisleisten
    private var withEvents: some View {
        core
        .onReceive(NotificationCenter.default.publisher(for: .hkCaptured)) { _ in Task { await store.refresh() } }   // Menueleiste
        .onOpenURL { url in openAfterCallUI { openLink(url) } }          // Links aus den Widgets / Kurzbefehlen
        .onContinueUserActivity(CSSearchableItemActionType) { a in        // Spotlight-Treffer
            if let id = SpotlightIndex.pageID(a) { nav.peek = nil; nav.path = []; selection = id }
        }
        .onChange(of: phase, initial: true) { _, p in
            foreground = p == .active || RootView.forceActive
            store.chat.setAppActive(p == .active || RootView.forceActive)  // 2.4: Gelesen/Online nur im Vordergrund
        }
        .onChange(of: phase) { _, p in
            if p == .active || p == .background { ClientLog.shared.life(p == .active ? "visible" : "hidden") }   // 2.5 clientlog1
            // 2786: zweiter Faktor verlangt: nur /app/resume erneut versuchen (Store.recheckMfaGate), sonst nichts anfassen
            if p == .active, store.mfaGate != nil { Task { await store.recheckMfaGate() } }
            else if p == .active { Task { await store.refresh(); store.live.start(); await store.calls.checkActive(); await FirstStepsModel.shared.check(store) }; store.push.languageCheck() }
            if p == .active, store.mfaGate == nil { Task { await store.saga.resync() } }
            // 2.6 K-G (2275): Entwurf der Teilen-Erweiterung liegt bereit (Mitteilung nicht erlaubt bzw. nicht angetippt) - still,
            // wenn keiner da ist
            if p == .active, ShareDraftLogic.platformOK,
               ShareDraftLogic.peek(in: AppConfig.store, now: Date().timeIntervalSince1970, server: AppConfig.serverOrigin) != nil {
                openSaga(.share)
            }       // 2515: Auftragsstand nachholen (verpasstes ai.job.changed)   // 2.5: Push-Sprache       // im Web angelegte Seiten; Live nur im Vordergrund; 2031: Erste Schritte (gedrosselt)
            // 2.6 (2029-6): waehrend eines Gespraechs bleibt der Live-Kanal offen (die App laeuft per Audio weiter) - sonst
            // kaeme Anklopfen (waiting1, ohne Push) bei gesperrtem Bildschirm nie an; CallManager.finish schliesst ihn danach
            if p == .background { WidgetCenter.shared.reloadAllTimelines(); store.calls.liveFollow(background: true) }   // Widgets zeigen sofort den neuen Stand
            #if os(iOS)
            if p == .background { Task { await WidgetPush.report(store) } }     // 2188: eingerichtete Widgets dem Server melden (nur bei Aenderung)
            #endif
        }
        .onChange(of: store.needsLogin) { _, v in
            if v { store.live.stop(); FirstStepsModel.shared.reset() }
            else { store.live.start(); store.push.appStarted(); Task { await store.chat.load(); await FirstStepsModel.shared.check(store, force: true) } }   // 2031
        }
        .onChange(of: store.accountSwitches) { _, _ in Task { await FirstStepsModel.shared.accountSwitched(store) } }   // 2031: Kopplung auf ein anderes Konto
        .onReceive(NotificationCenter.default.publisher(for: .hkOpenTarget)) { n in if let t = n.object as? NotifTarget { PushModel.pending = nil; openAfterCallUI { openTarget(t) } } }
        // 2.6 K-G (2275/2508): Siri bzw. "soll sich kümmern …" -> Ort "Saga", Gespraech (auch nach einem Start im Hintergrund)
        .onReceive(NotificationCenter.default.publisher(for: .hkSagaOpen)) { _ in if let t = SagaOpen.pending { openAfterCallUI { openSaga(t) } } }
        .onAppear { if let t = SagaOpen.pending { openSaga(t) } }
        .onReceive(NotificationCenter.default.publisher(for: .hkOpenSettings)) { n in
            if CloudNav.pendingSection == nil, let s = n.object as? String { CloudNav.pendingSection = s }   // Bereich (2.5: Konto/Einstellungen/Info)
            #if os(macOS)
            openSettings()
            #else
            showSettings = true
            #endif
        }
        .modifier(ChatApprovalPresenter(chat: store.chat))
        .modifier(CallPresenter(calls: store.calls))                     // Anrufe (2.1)
        .sheet(isPresented: $showNotifs) {
            NotificationsSheet(notifs: store.notifs, open: { t in openTarget(t) }, settings: {
                #if os(macOS)
                openSettings()
                #else
                showSettings = true
                #endif
            })
        }
        .sheet(isPresented: $showAssistant) {
            AssistantSheet(pageID: nil, openPage: { id in nav.peek = nil; nav.push(PageRoute(id: id)) }).environmentObject(store)
        }
        .task {                                                          // alle 60 s, solange die App vorne ist (ein Takt fuer alle Fenster)
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(60))
                if foreground { await store.periodicRefresh() }
            }
        }
        .task { await startup() }                                        // Start: laden, Live/Push/Chat, Testparameter
        .sheet(isPresented: $showPalette) { CommandPalette(actions: paletteActions) { id in nav.peek = nil; nav.path = []; selection = id }.environmentObject(store) }
        .safeAreaInset(edge: .top, spacing: 0) {                         // Server ist neuer, als diese App kann
            if let m = store.requiredApp { MinAppBanner(needed: m) }        // 2882: auffaellig, nicht wegklickbar
            if store.loginPostponed && !store.needsLogin {              // Anmeldung abgebrochen: Zwischenspeicher, Anmelden jederzeit
                HStack {
                    Label("Nicht angemeldet", systemImage: "person.crop.circle.badge.exclamationmark")
                    Button("Anmelden") { store.loginPostponed = false; store.needsLogin = true }
                }
                .font(.footnote).padding(.vertical, 6).frame(maxWidth: .infinity).background(.yellow.opacity(0.25))
            }
        }
    }

    /// 2031: Frage "Erste Schritte" nicht ueber Blaettern/Dialogen, nicht waehrend Anmeldung, Kopplung, Chat-Einrichtung, Anruf
    private var firstStepsBlockers: FirstStepsLogic.Blockers {
        var call = false
        #if os(iOS)
        call = store.calls.showsFullScreen
        #endif
        return FirstStepsLogic.Blockers(
            login: store.needsLogin || store.loginPostponed, pairing: store.pendingPair != nil,
            sheet: showSettings || showNotifs || showAssistant || showPalette || showTrash || newAsk != nil || gallery != nil
                || nav.peek != nil || store.chat.approval != nil,
            chatSetup: selection == FedLogic.chatsTag && [.setup, .newDevice].contains(store.chat.state),
            call: call)
    }

    var body: some View {
        withEvents
        .overlay(alignment: .topLeading) { LiveLamp(live: store.live, store: store).padding(.leading, 2) }   // 3.11.: gruen live, rot gespeicherter Stand
        .overlay {                                                       // 2786: zweiter Faktor verlangt (strenge Sperre)
            if let g = store.mfaGate {
                MfaGateView(message: g.message, checking: store.mfaChecking,
                            setup: { if let u = store.mfaSetupURL { openURL(u) } },
                            recheck: { Task { await store.recheckMfaGate(force: true) } },
                            signOut: { Task { await store.logout() } }, tooOld: store.requiredApp)
                    .background { Rectangle().fill(.background).ignoresSafeArea() }
            }
        }
        .sheet(isPresented: $showTrash) { TrashSheet().environmentObject(store) }
        // Kopplungslink: Rueckfrage hier - oder im Anmeldebildschirm, solange der vorne liegt
        // (nur hier zuruecksetzen, solange die Rueckfrage hier liegt: sonst loescht das Ausblenden beim Wechsel zum
        // Anmeldebildschirm den Link - Kaltstart per QR-Code im abgemeldeten Zustand zeigte dann gar nichts)
        .modifier(FirstStepsAsk(model: FirstStepsModel.shared, calls: store.calls, chat: store.chat, store: store,
                                blockers: { firstStepsBlockers }) { id in   // 2031
            nav.peek = nil; nav.path = []
            Task { await store.refresh(quiet: true); selection = id }
        })
        .modifier(PairConfirm(ask: Binding(get: { store.needsLogin ? nil : store.pendingPair }, set: { if !store.needsLogin { store.pendingPair = $0 } }), store: store))
        .confirmationDialog("Neuen Eintrag anlegen?", isPresented: Binding(get: { newAsk != nil }, set: { if !$0 { newAsk = nil } }), titleVisibility: .visible) {
            Button("Anlegen") { if let u = newAsk { newAsk = nil; createFromLink(u) } }
            Button("Abbrechen", role: .cancel) { newAsk = nil }
        } message: { Text("Ein Link möchte in Saga einen neuen Eintrag anlegen.") }
        .sheet(isPresented: $showSettings) {
            SettingsView(onLogout: { Task { await store.logout() } }).environmentObject(store)   // eigener Stapel bzw. Tabs (2.5)
                #if os(macOS)
                .frame(minWidth: 560, idealWidth: 600, minHeight: 480, idealHeight: 640, maxHeight: 720)   // Mac: "Fertig" unten bleibt sichtbar
                #endif
        }
        #if os(iOS)
        .fullScreenCover(isPresented: $store.needsLogin) { LoginScreen(store: store) { Task { await store.refresh() } } }
        #else
        .sheet(isPresented: $store.needsLogin) {                 // Blatt in der Groesse veraenderbar, Inhalt scrollt
            LoginScreen(store: store) { Task { await store.refresh() } }
                .frame(minWidth: 420, idealWidth: 480, maxWidth: .infinity, minHeight: 360, idealHeight: 560, maxHeight: .infinity)
                .presentationSizing(.fitted)
        }
        #endif
    }
}

/// Link zur Seite (Web-Adresse) in die Zwischenablage
func HlidskjalfApp_copyPageLink(_ id: Int) {
    let u = AppConfig.server.absoluteString + "/notes#\(id)"
    #if os(macOS)
    NSPasteboard.general.clearContents(); NSPasteboard.general.setString(u, forType: .string)
    #else
    UIPasteboard.general.string = u
    #endif
}

extension RootView {
    /// Startablauf (ausgelagert: ein grosser .task-Block sprengt sonst die Typpruefung im CI-Xcode)
    @MainActor func startup() async {
        #if DEBUG
        if UserDefaults.standard.bool(forKey: "hkAskNotif") {                  // nur fuer Tests (Tests/NotifTap): Mitteilungen erlauben
            _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])
        }
        #endif
        let startHome = store.homePage
        if selection == nil, let home = startHome { selection = home }        // Startseite sofort (aus dem Zwischenspeicher)
        await store.refresh()
        // gehoerte einem anderen Konto (BUG-060) bzw. Konto-Startseite (fix27 E2) anders/neu: Auswahl nachziehen, solange
        // noch nichts anderes geoeffnet ist
        if case .some(let s) = StartPageLogic.reselect(selection: selection, before: startHome, after: store.homePage) { selection = s }
        if !store.needsLogin { store.live.start(); store.push.appStarted(); Task { await store.chat.load() } }
        Task { await FirstStepsModel.shared.check(store) }                    // 2031: Erste Schritte - fragt ggf. einmal
        UpdateHintModel.shared.appStarted()                                    // Update-Hinweis: hoechstens alle 12 h
        if let t = PushModel.pending { PushModel.pending = nil; openAfterCallUI { openTarget(t) } }   // Kaltstart per Mitteilung
        if !store.startPageSupported, let home = store.homePage, !store.pages.isEmpty, store.page(home) == nil { store.setHome(nil); if selection == home { selection = nil } }   // geloescht -> vergessen (Konto-Startseite: prueft der Server)
        #if DEBUG
        if let v = UserDefaults.standard.string(forKey: "hkOpen"), let id = Int(v.replacingOccurrences(of: "m", with: "-")) { selection = id }   // nur fuer Tests (Startparameter -hkOpen <id>, m2049 = -2049)
        if UserDefaults.standard.string(forKey: "hkSettings") != nil { showSettings = true }            // nur fuer Tests: Einstellungen oeffnen
        if UserDefaults.standard.bool(forKey: "hkChats") { selection = FedLogic.chatsTag }             // nur fuer Tests: Chats
        if let c = UserDefaults.standard.string(forKey: "hkChat"), let cid = Int(c) { selection = FedLogic.chatsTag; try? await Task.sleep(for: .seconds(2)); openChat = cid }
        if UserDefaults.standard.bool(forKey: "hkNotifs") { try? await Task.sleep(for: .seconds(2)); showNotifs = true }
        if UserDefaults.standard.bool(forKey: "hkAssistant") { try? await Task.sleep(for: .seconds(2)); showAssistant = true }
        if let l = UserDefaults.standard.string(forKey: "hkPairLink"), store.needsLogin || !AppConfig.hasServer,   // nur fuer Tests: ohne Rueckfrage koppeln
           let (srv, code) = Store.parsePairLink(l) { AppConfig.server = srv; try? await store.pair(server: srv, code: code) }   // gleicher Server: kein Abmelden vorher
        if let l = UserDefaults.standard.string(forKey: "hkNewLink"), let u = URL(string: l) {    // nur fuer Messungen: Eintrag wie per
            let wait = UserDefaults.standard.double(forKey: "hkNewLinkDelay")                          // Widget-Link anlegen (nach N s)
            Task { try? await Task.sleep(for: .seconds(wait)); createFromLink(u) }
        }
        if let v = UserDefaults.standard.string(forKey: "hkPeek"), let id = Int(v) {                 // nur fuer Tests: Peek oeffnen
            try? await Task.sleep(for: .seconds(2)); nav.open(id, mode: UserDefaults.standard.string(forKey: "hkPeekMode") ?? "side")
    }
    #endif
    }

    /// Befehle der Palette (⌘K, mit ">" nur Befehle) - wie im Web
    var paletteActions: [CommandPalette.Action] {
        var a: [CommandPalette.Action] = [
            .init(id: "new", icon: "doc.badge.plus", title: String(localized: "Neue Seite")) { Task { if let id = await store.newPage() { selection = id } } },
            .init(id: "today", icon: "sun.max", title: String(localized: "Heute")) { selection = nil },
            .init(id: "tasks", icon: "checklist", title: String(localized: "Aufgaben")) { selection = -1 },
            .init(id: "events", icon: "calendar", title: String(localized: "Termine")) { selection = -2 },
            .init(id: "trash", icon: "trash", title: String(localized: "Papierkorb")) { showTrash = true },
            .init(id: "services", icon: "square.grid.3x3", title: String(localized: "Dienste")) { selection = -3 },
            .init(id: "chats", icon: "bubble.left.and.bubble.right", title: String(localized: "Chats")) { selection = FedLogic.chatsTag },
            .init(id: "graph", icon: "point.3.connected.trianglepath.dotted", title: GT("Graph")) { selection = FedLogic.graphTag },
            .init(id: "notifs", icon: "bell", title: String(localized: "Benachrichtigungen")) { showNotifs = true },
            .init(id: "refresh", icon: "arrow.clockwise", title: String(localized: "Aktualisieren")) { Task { await store.refresh() } },
            .init(id: "back", icon: "chevron.left", title: String(localized: "Zurück")) { nav.peek = nil; nav.back() },
            .init(id: "fwd", icon: "chevron.right", title: String(localized: "Vor")) { nav.goForward() },
            .init(id: "search", icon: "sidebar.left", title: String(localized: "In der Seitenleiste suchen")) { searchFocused = true },
        ]
        if store.galleryOffered { a.insert(.init(id: "gallery", icon: "square.grid.2x2", title: String(localized: "Aus Vorlage …")) { gallery = GalleryRequest() }, at: 1) }
        if let id = currentPageID { a.append(.init(id: "link", icon: "link", title: String(localized: "Link zur Seite kopieren")) { copyPageLink(id) }) }
        if store.aiEnabled { a.append(.init(id: "ai", icon: "sparkles", title: store.aiAskLabel) { showAssistant = true }) }
        #if os(iOS)
        if store.sagaStatus != nil { a.append(.init(id: "saga", icon: "sparkles.rectangle.stack", title: "Saga") { selection = SagaLogic.tag }) }   // 2.6 (2269)
        #endif
        #if os(macOS)
        a.append(.init(id: "settings", icon: "gearshape", title: String(localized: "Einstellungen")) { openSettings() })
        #else
        a.append(.init(id: "settings", icon: "gearshape", title: String(localized: "Einstellungen")) { showSettings = true })
        #endif
        return a
    }

    /// Seite, die gerade vorne ist: Peek, sonst oberste im Stapel, sonst die gewaehlte
    var currentPageID: Int? { nav.peek?.id ?? nav.path.last?.id ?? (selection.flatMap { FedLogic.isPageID($0) ? $0 : nil }) }

    /// Navigation von aussen (Mitteilung, Link): liegt die Anruf-Oberflaeche im Vollbild darueber, erst verkleinern und
    /// warten, bis sie weg ist - Navigationsstapel unter einem offenen Vollbild umzubauen brachte die App zum Absturz
    /// (und mit ihr den Anruf). Der Anruf laeuft weiter, oben steht die Leiste "Anruf laeuft".
    func openAfterCallUI(_ go: @escaping @MainActor () -> Void) {
        #if os(iOS)
        if store.calls.showsFullScreen { Task { await store.calls.minimizeUI(); go() }; return }
        #endif
        go()
    }

    /// Benachrichtigung/Mitteilung/Seiten-Chat: Ziel oeffnen
    func openTarget(_ t: NotifTarget) {
        switch t {
        case .chat(let id):
            nav.peek = nil; nav.path = []; showNotifs = false
            store.chat.pendingOpen = id                                     // die Chat-Liste oeffnet ihn, sobald sie bereit ist
            if CallLogic.chatOpenNeedsTwoSteps(chatsVisible: selection == FedLogic.chatsTag) {
                selection = FedLogic.chatsTag                               // erst den Bereich, dann den Chat (eigener Stapel)
            }
        case .page(let id, let block):
            nav.peek = nil
            if let b = block { nav.showComments(id, block: b) }       // Seite schon offen: sie reagiert auf commentsJump
            if selection == id { nav.path = [] } else { selection = id }
        case .settings(let section):                                    // 2.3: "Mein Backup" fehlgeschlagen -> Einstellungen
            CloudNav.pendingSection = section
            #if os(macOS)
            openSettings()
            #else
            showSettings = true
            #endif
            NotificationCenter.default.post(name: .hkOpenBackup, object: nil)   // Einstellungen schon offen
        case .web(let s):                                               // Admin-Bereich (Backups) im Browser
            if let u = CloudLogic.httpURL(s) {
                #if os(macOS)
                NSWorkspace.shared.open(u)
                #else
                UIApplication.shared.open(u)
                #endif
            }
        case .tasks:                                                    // Bugs-DB 2187: Erinnerung an faellige Aufgaben
            nav.peek = nil; nav.path = []; showNotifs = false
            selection = -1
        case .job(let id):                                              // 2270: Mitteilung eines Auftrags -> Ort "Saga", Auftraege
            openJob(id)
        case .events:                                                   // 2.6 (2271): Tageszeile, Teil "Termin"
            nav.peek = nil; nav.path = []; showNotifs = false
            selection = -2
        case .sagaJobs:                                                 // 2.6 (2271): "Wartet auf dich" -> Saga › Aufträge
            nav.peek = nil; nav.path = []; showNotifs = false
            store.saga.wantJobs = true
            selection = SagaLogic.tag
        case .none: break
        }
    }
    func copyPageLink(_ id: Int) { HlidskjalfApp_copyPageLink(id) }
    /// 2270: Ort "Saga", Bereich "Auftraege", ggf. mit geoeffnetem Auftrag (nur mit Ort "Saga" - sonst nichts)
    func openJob(_ id: Int?) {
        guard store.sagaStatus != nil else {
            // Kaltstart per Mitteilung: /api/ai/status laeuft noch (refresh startet ihn nur) - einmal abwarten, dann oeffnen
            Task { await store.loadAIStatus(); if store.sagaStatus != nil { openJob(id) } }
            return
        }
        nav.peek = nil; nav.path = []; showNotifs = false
        JobPush.wantJobsTab = true
        selection = SagaLogic.tag
        NotificationCenter.default.post(name: .hkSagaJobs, object: id)
        if let id { Task { await store.saga.open(id); await JobPush.remove(job: id) } }
    }
    /// 2.6 K-G: Ort "Saga", Gespraech (mit "Als Auftrag" und Seite bei .note) - nur mit Ort "Saga", sonst nichts
    func openSaga(_ t: SagaOpen.Target, retry: Bool = true) {
        guard store.sagaStatus != nil else {
            if retry { Task { await store.loadAIStatus(); if store.sagaStatus != nil { openSaga(t, retry: false) } else { SagaOpen.pending = nil; shareOff(t) } } }
            else { shareOff(t) }
            return
        }
        SagaOpen.pending = nil
        nav.peek = nil; nav.path = []; showNotifs = false; showAssistant = false
        JobPush.wantJobsTab = false
        selection = SagaLogic.tag
        store.saga.close()
        store.saga.wantConversation = true
        if case .note(let id) = t { Task { await store.saga.startForNote(id) } }
        if t == .share {                                                   // 2275: Status frisch (Admin kann umstellen), dann uebernehmen
            Task { await store.loadAIStatus(); store.takeShareDraft() }
        }
    }
    /// 2275: Entwurf da, aber kein Ort "Saga" (KI aus, abgemeldet) - verwerfen und sagen (2600: nie still); Server nicht
    /// erreichbar: Entwurf bleibt fuer spaeter (24 h), nur der Hinweis
    private func shareOff(_ t: SagaOpen.Target) {
        guard t == .share else { return }
        let had = ShareDraftLogic.takeWithoutPlace(reachable: store.reachable, in: AppConfig.store, now: Date().timeIntervalSince1970,
                                                   server: AppConfig.serverOrigin) != nil
        store.error = had ? String(localized: "\(store.sagaName) kann gerade nichts Geteiltes übernehmen.")
                          : String(localized: "Nichts Geteiltes mehr da – bitte teile es noch einmal.")
    }
    /// hlidskjalf:// bzw. saga:// - page/12 · today · tasks · events · new-task · new?db=7&view=tab · new?parent=12 · pair?u=…&c=…
    func openLink(_ url: URL) {
        guard url.scheme == "hlidskjalf" || url.scheme == "saga" else { return }
        let arg = url.pathComponents.first { $0 != "/" }
        nav.peek = nil; nav.path = []
        switch url.host {
        case "pair":                                                       // QR-Code mit der Kamera-App gescannt: erst nachfragen
            if let (srv, code) = Store.parsePairLink(url.absoluteString) { store.pendingPair = PairRequest(server: srv, code: code) }
            else { let t = String(localized: "Das ist kein Saga-QR-Code."); store.error = t; store.linkError = t }   // Anmeldung zeigt linkError
        case "page": if let id = Int(arg ?? "") { selection = id }
        case "chats": selection = FedLogic.chatsTag
        case "tasks": selection = -1
        case "events": selection = -2
        case "new-task": selection = -1; nav.wantQuickAdd = true
        case "saga": openSaga(.conversation)                                // 2.6 K-G: Gespraech (wie die Mac-Huelle)
        case ShareDraftLogic.linkHost: openSaga(.share)                     // 2.6 K-G (2275): Entwurf aus der Teilen-Erweiterung
        case "jobs": openJob(nil)                                           // 2270 (K-C)
        case "job": openJob(PushJobLogic.jobTarget(url: PushJobLogic.linkRoute(host: "job", arg: arg))?.job)
        case "new":                                                        // eigene Widgets duerfen ohne Rueckfrage anlegen
            let k = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first { $0.name == "k" }?.value
            if k == AppConfig.linkSecret { createFromLink(url) } else { newAsk = url }
        default: selection = nil                                          // "today" (und alte Links)
        }
    }

    /// new?db=7&view=tab (Eintrag passend zu den Filtern der Ansicht) · new?parent=12 (Unterseite)
    func createFromLink(_ url: URL) {
        let q = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        func qi(_ n: String) -> String? { q.first { $0.name == n }?.value }
        Task {
            if let db = qi("db").flatMap(Int.init) {
                let m = DBModel(dbID: db); await m.load(store)
                let view = m.views.first { ($0["id"] as? String) == qi("view") } ?? m.views.first
                if let id = await m.add(store, props: m.defaults(for: view)) { selection = id }
            } else if let p = qi("parent").flatMap(Int.init), let id = await store.newPage(parent: p) {
                selection = id
            }
        }
    }
}

/// Kopplungslink (QR-Code, Link in Mail/Webseite): nie still koppeln - Zielserver zeigen, Wechsel deutlich machen
struct PairRequest: Identifiable, Equatable {
    let server: URL; let code: String
    var id: String { code }
    var host: String { AppConfig.displayHost(server) }
}

struct PairConfirm: ViewModifier {
    @Binding var ask: PairRequest?
    @ObservedObject var store: Store
    /// Der Wartehinweis gehoert zu genau einer Ebene (Anmeldebildschirm oder Hauptansicht), nicht zu beiden
    var onLogin = false
    @State private var error: String?
    @State private var shown: PairRequest?
    @Environment(\.scenePhase) private var scenePhase
    private var waiting: Bool { store.pairingDevice != nil && store.needsLogin == onLogin }
    func body(content: Content) -> some View {
        content
            // 3660: im Hintergrund pausiert die Abfrage (zum Zulassen im Browser auf demselben Geraet), die Frist laeuft weiter
            .onChange(of: scenePhase) { _, p in store.pairingPaused(p == .background) }
            .alert("Bitte im Browser bestätigen", isPresented: Binding(get: { waiting }, set: { if !$0 { store.cancelPairing() } })) {
                Button("Abbrechen", role: .cancel) { store.cancelPairing() }
            } message: {
                Text("Gerät „\(store.pairingDevice ?? "")“ wartet auf die Zulassung. Öffne Saga im Browser unter Einstellungen → „Apps & Geräte“ und tippe auf „Zulassen“.")
            }
            // Kurz warten, bevor die Rueckfrage erscheint: beim Start per Link entscheidet sich erst noch, ob der
            // Anmeldebildschirm nach vorne kommt - eine Rueckfrage mitten in diesem Wechsel ging verloren.
            .task(id: ask) {
                shown = nil
                guard let a = ask else { return }
                try? await Task.sleep(for: .milliseconds(500))
                if !Task.isCancelled { shown = a }
            }
            .alert("Mit diesem Server koppeln?", isPresented: Binding(get: { shown != nil }, set: { if !$0 { shown = nil; ask = nil } }), presenting: shown) { r in
                // Wer angemeldet ist, wird abgemeldet: "Koppeln" dann destruktiv (rot), sonst als Hauptaktion hervorgehoben
                Button("Koppeln", role: store.pairNotice(for: r.server) == PairNotice.none ? ButtonRole.confirm : ButtonRole.destructive) {
                    ask = nil; Task { do { try await store.pair(server: r.server, code: r.code) } catch { self.error = error.localizedDescription } }
                }
                .keyboardShortcut(.defaultAction)
                Button("Abbrechen", role: .cancel) { ask = nil }
            } message: { r in
                Text(verbatim: Self.message(r, store.pairNotice(for: r.server)))
            }
            .alert("Kopplung fehlgeschlagen", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
                Button("OK", role: .cancel) { error = nil }
            } message: { Text(error ?? "") }
    }
    /// Texte wie im Glossar ("Einheitliche Dialoge") und auf Android; die Abmelde-Warnung mit Warnzeichen
    /// (Alert-Texte lassen sich nicht einfaerben - rot ist dafuer der "Koppeln"-Knopf)
    static func message(_ r: PairRequest, _ notice: PairNotice) -> String {
        var parts = [String(localized: "Saga meldet sich bei \(r.host) an.")]
        switch notice {
        case .none: break
        case .otherServer(let h): parts.append("⚠️ " + String(localized: "Du bist gerade bei \(h) angemeldet und wirst dort abgemeldet."))
        case .sameServer(let name?): parts.append("⚠️ " + String(localized: "Du wirst als „\(name)“ abgemeldet und mit dem Konto aus dem QR-Code angemeldet."))
        case .sameServer(nil): parts.append("⚠️ " + String(localized: "Du wirst abgemeldet und mit dem Konto aus dem QR-Code angemeldet."))
        }
        parts.append(String(localized: "Kopple nur, wenn du diesen QR-Code oder Link gerade selbst in Saga erzeugt hast (Einstellungen → Apps & Geräte)."))
        return parts.joined(separator: "\n\n")
    }
}

struct TreeNode: Identifiable, Hashable {
    let page: Page; var children: [TreeNode]?
    var id: Int { page.id }
}

struct Sidebar: View {
    @ObservedObject var store: Store
    @Binding var selection: Int?
    let query: String
    let results: [Page]
    /// "Zu „Mit mir geteilt“" gewaehlt (zaehlt hoch): Bereich zeigen (auch leer) und dorthin scrollen
    var sharedJump = 0
    /// 2.5 Notion-Gefuehl: Mac/iPad (normale Breite) - Heute/Chats/Aufgaben/Termine oben fest, Seitenbaum darunter, "Mehr" unten einklappbar
    var desk = false
    @AppStorage("hk.sidebarToolsOpen") private var moreOpen = false
    @State private var moveID: MoveTarget?
    @State private var showTrash = false
    @State private var todayTask: OpenTask?                              // Bugs-DB 2200: Editor-Blaetter aus "Heute" an der Liste
    @State private var todayEvent: CalEvent?

    private func sharedTree(_ parent: Int?) -> [TreeNode] {
        store.sharedChildren(of: parent).map { p in
            let kids = sharedTree(p.id)
            return TreeNode(page: p, children: kids.isEmpty ? nil : kids)
        }
    }
    private func tree(_ parent: Int?) -> [TreeNode] {
        store.children(of: parent).map { p in
            let kids = p.isDatabase ? [] : tree(p.id)
            return TreeNode(page: p, children: kids.isEmpty ? nil : kids)
        }
    }

    var body: some View {
        ScrollViewReader { proxy in
        List(selection: $selection) {
            if !query.trimmingCharacters(in: .whitespaces).isEmpty {
                Section("Treffer") {
                    if results.isEmpty { Text("Keine Treffer").foregroundStyle(.secondary) }
                    ForEach(results) { p in
                        VStack(alignment: .leading, spacing: 2) {
                            if p.role != nil && p.role != "owner" {                    // fremder Treffer (1.3): ohne Seiten-Aktionen
                                PageRow(page: p, store: store)
                                if let o = p.owner?.name { Text("Geteilt von \(o)").font(.caption).foregroundStyle(.secondary) }
                            } else {
                                PageRow(page: p, store: store).pageActions(p, store: store, selection: $selection, moveID: $moveID)
                            }
                            if let s = p.snippet, !s.isEmpty { Text(s).font(.caption).foregroundStyle(.secondary).lineLimit(2) }
                        }.tag(p.id)
                    }
                }
            } else {
                ForEach(SidebarLayout.parts(desk: desk), id: \.self) { part($0) }
            }
            if let e = store.error { Text(e).font(.caption).foregroundStyle(.red) }
        }
        .modifier(SidebarListStyle(desk: desk))                          // 2.5: iPad (normale Breite) wie Mac als Seitenleiste
        .overlay { if store.loading && store.pages.isEmpty { ProgressView() } }
        .sheet(isPresented: $showTrash) { TrashSheet().environmentObject(store) }
        .sheet(item: $moveID) { m in MoveSheet(id: m.id) }
        .modifier(TodayEditors(store: store, task: $todayTask, event: $todayEvent))
        .onChange(of: sharedJump) { _, _ in
            Task { await store.refresh(quiet: true); try? await Task.sleep(for: .milliseconds(350)); withAnimation { proxy.scrollTo(Self.sharedAnchor, anchor: .top) } }
        }
        }
    }
    static let sharedAnchor = "hk-shared-section"
}

/// Listenstil der Seitenleiste: Mac und iPad (normale Breite) `.sidebar`, iPhone wie bisher `.insetGrouped`
private struct SidebarListStyle: ViewModifier {
    let desk: Bool
    func body(content: Content) -> some View {
        #if os(macOS)
        content.listStyle(.sidebar)
        #else
        if desk { content.listStyle(.sidebar) } else { content.listStyle(.insetGrouped) }
        #endif
    }
}

extension Sidebar {
    /// Ein Teil der Seitenleiste (Reihenfolge: SidebarLayout.parts)
    @ViewBuilder func part(_ p: SidebarLayout.Part) -> some View {
        switch p {
        case .tools: toolsSection
        case .today: TodaySection(store: store, editingTask: $todayTask, editingEvent: $todayEvent)
        case .deskTop:
            Section { ForEach(SidebarLayout.deskTopRows, id: \.self) { deskRow($0) } }
        case .favorites: favoritesSection
        case .recent: recentSection
        case .pages: pagesSection
        case .shared: sharedSection
        case .moreFolded:
            Section(isExpanded: $moreOpen) {
                ForEach(SidebarLayout.moreRows(graph: store.graphSupported), id: \.self) { deskRow($0) }
            } header: { Text("Mehr") }
        case .archive: archiveSection
        case .trash: trashSection
        }
    }
    /// Termine heute + offene Aufgaben (heute/ueberfaellig/ohne Datum)
    private var todayCount: Int {
        let today = DateFormatter.isoDay().string(from: .now)
        let open = store.features.has("tasksrc1")
            ? store.taskItems.filter { t in let d = t.due ?? ""; return d.isEmpty || d <= today }.count
            : store.tasks.filter { t in let d = t.due ?? ""; return d.isEmpty || d <= today }.count
        return SidebarLayout.todayCount(events: store.events.count, tasksDueTodayOrUndated: open)
    }
    /// Eine Zeile der Mac/iPad-Teile (Tags wie auf dem iPhone, damit Befehle und Palette gleich bleiben)
    @ViewBuilder private func deskRow(_ r: SidebarLayout.Row) -> some View {
        switch r {
        case .today: Label("Heute", systemImage: "sun.max").badge(todayCount).tag(SidebarLayout.todayTag)
        case .saga: SagaSidebarRow(store: store)
        case .chats: ChatsSidebarRow(chat: store.chat).tag(FedLogic.chatsTag)
        case .tasks: tasksRow
        case .events: eventsRow
        case .services: servicesRow
        case .graph: graphRow
        }
    }
    private var tasksRow: some View {
        Label("Aufgaben", systemImage: "checklist").badge(store.features.has("tasksrc1") ? store.taskItems.count : store.tasks.count).tag(-1)
    }
    private var eventsRow: some View { Label("Termine", systemImage: "calendar").tag(-2) }
    private var servicesRow: some View { Label("Dienste", systemImage: "square.grid.3x3").tag(-3) }
    private var graphRow: some View {
        Label { Text("Graph", tableName: "Graph") } icon: { Image(systemName: "point.3.connected.trianglepath.dotted") }.tag(FedLogic.graphTag)
    }
    /// iPhone: Reihenfolge wie bisher
    @ViewBuilder private var toolRows: some View {
                    SagaSidebarRow(store: store)                         // 2.6 (2269): Ort "Saga" (nur mit Faehigkeit, nicht in der Chat-Liste)
                    tasksRow
                    eventsRow
                    servicesRow
                    ChatsSidebarRow(chat: store.chat).tag(FedLogic.chatsTag)
                    if store.graphSupported { graphRow }
    }
    private var toolsSection: some View {
        Section { toolRows }
    }
    @ViewBuilder private var favoritesSection: some View {
                if !store.favorites.isEmpty {
                    Section("Favoriten") { ForEach(store.favorites) { PageRow(page: $0, store: store).pageActions($0, store: store, selection: $selection, moveID: $moveID).tag($0.id) } }
                }
    }
    @ViewBuilder private var recentSection: some View {
                // offene Seite nicht doppelt markieren (steht schon unter "Seiten")
                let recent = store.recent.filter { $0 != selection }.compactMap { store.page($0) }.prefix(5)
                if !recent.isEmpty {
                    Section("Zuletzt") {
                        ForEach(Array(recent)) { p in
                            if p.role != nil && p.role != "owner" { PageRow(page: p, store: store).tag(p.id) }   // fremde Seite (1.3): ohne Eigentuemer-Aktionen
                            else { PageRow(page: p, store: store).pageActions(p, store: store, selection: $selection, moveID: $moveID).tag(p.id) }
                        }
                    }
                }
    }
    @ViewBuilder private var pagesSection: some View {
                Section {
                    let top = tree(nil)
                    OutlineGroup(top, children: \.children) { n in
                        PageRow(page: n.page, store: store).pageActions(n.page, store: store, selection: $selection, moveID: $moveID).tag(n.page.id)
                            .draggable(String(n.page.id))                                    // ziehen: auf eine Seite = darunter einsortieren
                            .dropDestination(for: String.self) { ids, _ in dropPages(ids, into: n.page.id) }
                    }
                    if top.isEmpty && !store.loading {                                  // statt leerer Ueberschrift
                        // 2031: was hier erscheint + "Erste Seite anlegen"
                        EmptyHint(text: Text("Noch keine Seiten. Seiten können Überschriften, Listen, Checklisten, Zitate und Code enthalten – und beliebig viele Unterseiten."),
                                  action: Text("Erste Seite anlegen")) { Task { if let id = await store.newPage() { selection = id } } }
                    }
                } header: {
                    Text("Seiten").frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
                        .dropDestination(for: String.self) { ids, _ in dropPages(ids, into: nil) }        // auf "Seiten" = oberste Ebene
                }
    }
    @ViewBuilder private var sharedSection: some View {
                if !store.shared.isEmpty || !store.fedShared.isEmpty || store.shareOffHint || sharedJump > 0 {     // Mit mir geteilt (1.3, 2.0: auch andere Saga-Instanzen)
                    Section {
                        if store.shareOffHint {
                            Text("Teilen ist auf diesem Server zurzeit abgeschaltet – mit dir geteilte Seiten sind nicht erreichbar.").font(.caption).foregroundStyle(.secondary)
                        } else if store.shared.isEmpty && store.fedShared.isEmpty {
                            Text("Zurzeit ist nichts mit dir geteilt. Gibt dir jemand eine Seite frei, erscheint sie hier.").foregroundStyle(.secondary)   // 2031
                        }
                        ForEach(store.fedUnreachable, id: \.self) { h in                  // dezent, kein Fehler
                            Label("\(h) gerade nicht erreichbar", systemImage: "wifi.exclamationmark").font(.caption).foregroundStyle(.secondary)
                        }
                        OutlineGroup(sharedTree(nil), children: \.children) { n in
                            PageRow(page: n.page, store: store, ownerLine: n.page.root == true).tag(n.page.id)
                        }
                    } header: {
                        HStack(spacing: 6) {
                            Text("Mit mir geteilt")
                            let n = store.shared.filter { $0.unread == true }.count
                            if n > 0 {
                                Text(verbatim: "\(n)").font(.caption2.bold()).foregroundStyle(Color("OnAccent"))
                                    .padding(.horizontal, 6).padding(.vertical, 1).background(Color.accentColor, in: Capsule())
                                    .accessibilityLabel(n == 1 ? Text("1 Seite mit neuen Kommentaren") : Text("\(n) Seiten mit neuen Kommentaren"))
                            }
                        }
                        .id(Self.sharedAnchor)
                    }
                }
    }
    @ViewBuilder private var archiveSection: some View {
                if !store.archivedPages.isEmpty {
                    Section {
                        DisclosureGroup("📦 Archiv (\(store.archivedPages.count))") {
                            ForEach(store.archivedPages) { p in
                                PageRow(page: p, store: store).tag(p.id)
                                    .contextMenu { Button { Task { await store.setArchived(p.id, false) } } label: { Label("Zurückholen", systemImage: "arrow.uturn.backward") } }
                            }
                        }
                    }
                }
    }
    @ViewBuilder private var trashSection: some View {
                Section {
                    Button { showTrash = true } label: {
                        Label("Papierkorb", systemImage: "trash").frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())   // ganze Zeile (N5)
                    }.buttonStyle(.plain).foregroundStyle(.secondary)
                }
                }
}

extension Sidebar {
    /// Seiten im Baum verschieben (wie Ziehen im Web); der Server lehnt Unsinn ab (in sich selbst, in Datenbanken)
    @discardableResult
    func dropPages(_ ids: [String], into parent: Int?) -> Bool {
        let list = ids.compactMap(Int.init).filter { $0 != parent }
        guard !list.isEmpty else { return false }
        Task { for id in list { do { try await store.move(id, to: parent) } catch { store.error = error.localizedDescription } } }
        return true
    }
}

struct PageRow: View {
    let page: Page
    @ObservedObject var store: Store
    /// "Mit mir geteilt", oberste Seite: Eigentuemer klein darunter
    var ownerLine = false
    var body: some View {
        Label {
            HStack(spacing: 6) {
                VStack(alignment: .leading, spacing: 0) {
                    Text(page.label).lineLimit(1)
                    if ownerLine, let o = page.owner?.name { Text(verbatim: o).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
                }
                Spacer(minLength: 0)
                if page.unread == true {                                    // neue Kommentare von anderen
                    Circle().fill(Color.accentColor).frame(width: 7, height: 7).accessibilityLabel(Text("Neue Kommentare"))
                }
                if page.shared == true && page.role == nil {                // eigene Seite mit Freigaben
                    Image(systemName: "person.2.fill").font(.caption2).foregroundStyle(.secondary).accessibilityLabel(Text("Geteilt"))
                }
            }
        } icon: { PageIcon(icon: page.icon, store: store, fallback: page.isDatabase ? "🗃️" : "📄") }
    }
}

/// Emoji oder eigenes Bild (/files/..., auch GIF - hier das erste Bild) als Seiten-Icon
struct PageIcon: View {
    let icon: String?
    @ObservedObject var store: Store
    var fallback = "📄"
    @State private var data: Data?
    var body: some View {
        Group {
            if let icon, FedLogic.isImagePath(icon) {
                if let data, let img = platformImage(data) { img.resizable().scaledToFill() } else { Color.secondary.opacity(0.2) }
            } else {
                Text(icon?.isEmpty == false ? icon! : fallback)
            }
        }
        .frame(width: 22, height: 22).clipShape(RoundedRectangle(cornerRadius: 4))
        .task(id: icon) { if let icon, FedLogic.isImagePath(icon) { data = await store.imageData(RemoteImage.sized(icon, 160)) } }
    }
    private func platformImage(_ d: Data) -> Image? {
        #if os(iOS)
        return UIImage(data: d).map { Image(uiImage: $0) }
        #else
        return NSImage(data: d).map { Image(nsImage: $0) }
        #endif
    }
}

struct TodaySection: View {
    @ObservedObject var store: Store
    /// Abschnittskopf "Heute" (Seitenleiste); in der Ansicht "Heute" steht er schon als Titel darueber
    var header = true
    /// Bugs-DB 2200: die Editor-Blaetter haengen einmal an der umgebenden Liste (TodayEditors), nicht an diesem Section -
    /// SwiftUI verteilte sie dort auf jede Zeile (mehrere Blaetter auf einen Tipp, der Editor schloss sich nach ~1 s)
    @Binding var editingTask: OpenTask?
    @Binding var editingEvent: CalEvent?
    var body: some View {
        Section {
            let src = store.features.has("tasksrc1")              // 2.5: Zeilen aus Aufgabenquellen (Server-Reihenfolge)
            if store.events.isEmpty && (src ? todayItems.isEmpty : store.tasks.isEmpty) {
                // 2031: noch nie eine Aufgabe -> was hier erscheint + "Aufgabe notieren" (Aufgaben mit Eingabe bereit)
                if EmptyStateLogic.tasks(open: src ? store.taskItems.count : store.tasks.count, done: store.doneTasks.count) == .never {
                    EmptyHint(text: Text("Hier stehen deine Aufgaben – mit Fälligkeit, Priorität und Wiederholung."), action: Text("Aufgabe notieren")) {
                        NotificationCenter.default.post(name: .hkOpenTarget, object: NotifTarget.tasks)
                        nav.wantQuickAdd = true
                    }
                } else { Text("Nichts geplant 🎉").foregroundStyle(.secondary) }
            }
            ForEach(store.events.prefix(4)) { e in Button { editingEvent = e } label: { EventRow(e: e) }.buttonStyle(.plain) }
            if src {
                if let u = store.taskUndo { TaskUndoBar(undo: u) }
                ForEach(todayItems) { it in
                    SourceTaskRow(item: it) {
                        if it.isRow { nav.open(it.id, mode: "side") } else if let t = store.tasks.first(where: { $0.id == it.id }) { editingTask = t }
                    }
                    #if DEBUG
                    .task { await previewTap(it) }
                    #endif
                }
            } else {
                ForEach(todayTasks) { t in TaskRow(task: t) { editingTask = t } }
            }
        } header: { if header { Text("Heute") } }
    }
    @EnvironmentObject private var nav: NavModel
    /// 2.5: heute/ueberfaellig + ohne Datum (hoechstens 5) aus der gemeinsamen Liste
    private var todayItems: [TaskItem] {
        let today = isoToday()
        return Array(store.taskItems.filter { t in let d = t.due ?? ""; return d.isEmpty || d <= today }.prefix(5))
    }
    /// Heute/ueberfaellig + ohne Datum (hoechstens 5)
    private var todayTasks: [OpenTask] {
        let today = isoToday()
        return Array(store.tasks.filter { t -> Bool in let d = t.due ?? ""; return d.isEmpty || d <= today }.prefix(5))
    }
    private func isoToday() -> String { let f = DateFormatter.isoDay(); return f.string(from: .now) }
    #if DEBUG
    /// nur fuer Bilder (Bugs-DB 2200, -hkTodayTap YES): nach 2 s die erste Aufgabe antippen wie mit dem Finger
    private func previewTap(_ it: TaskItem) async {
        guard UserDefaults.standard.bool(forKey: "hkTodayTap"), it.key == todayItems.first(where: { !$0.isRow })?.key,
              let t = store.tasks.first(where: { $0.id == it.id }) else { return }
        try? await Task.sleep(for: .seconds(2))
        if !Task.isCancelled { editingTask = t }
    }
    #endif
}

/// Bugs-DB 2200: Aufgaben- und Termin-Editor aus "Heute" - einmal an der Liste, die TodaySection enthaelt
struct TodayEditors: ViewModifier {
    @ObservedObject var store: Store
    @Binding var task: OpenTask?
    @Binding var event: CalEvent?
    func body(content: Content) -> some View {
        content
            .sheet(item: $task) { t in TaskEditor(task: t).environmentObject(store) }
            .sheet(item: $event) { e in EventEditor(event: e).environmentObject(store) }
    }
}

/// Eine Seite: Editor als Web-Ansicht im schlanken Einbettungsmodus (ohne Web-Kopfzeile/-Seitenleiste)
struct PageScreen: View {
    let id: Int
    @ObservedObject var store: Store
    @StateObject private var model: WebModel
    init(id: Int, store: Store, block: String? = nil) {
        self.id = id; self.store = store
        _model = StateObject(wrappedValue: WebModel(path: GestaltenLogic.webPath(note: id, block: block), padTop: false))
    }
    var body: some View {
        WebView(model: model)
            .navigationTitle(store.page(id)?.label ?? "")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            .ignoresSafeArea(.container, edges: .bottom)
            #endif
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    Menu {
                        Button { model.reload() } label: { Label("Neu laden", systemImage: "arrow.clockwise") }
                        if let u = URL(string: AppConfig.server.absoluteString + "/notes#\(id)") {
                            ShareLink(item: u) { Label("Link teilen", systemImage: "square.and.arrow.up") }
                            Link(destination: u) { Label("Im Browser öffnen", systemImage: "safari") }
                        }
                    } label: { Image(systemName: "ellipsis.circle") }.accessibilityLabel("Seitenmenü")
                }
            }
            .onAppear { store.visited(id) }
            .onDisappear { Task { await store.refresh() } }     // Titel/Icon-Aenderungen in die Liste uebernehmen
    }
}

struct TodayScreen: View {
    @ObservedObject var store: Store
    @State private var reading: BookOrbitLogic.Reading?   // 2.5 bookorbit1: Karte "Lesen"
    @State private var editingTask: OpenTask?             // Bugs-DB 2200: Blaetter an der Liste
    @State private var editingEvent: CalEvent?
    @EnvironmentObject private var nav: NavModel
    var body: some View {
        List {
            // 2.6 (2271): Tageszeile „Kurz gesagt“ oben - nur mit aitoday1 und Faehigkeit "ai"
            TodayLineSection(m: store.todayLine, jobsReachable: store.sagaStatus != nil) { openLine($0) }
            TodaySection(store: store, header: false, editingTask: $editingTask, editingEvent: $editingEvent)
            ReadingTodaySection(store: store, reading: reading)   // nur mit Verbindung
        }
            .modifier(TodayEditors(store: store, task: $editingTask, event: $editingEvent))
            .task(id: store.features.has(BookOrbitLogic.feature)) { reading = await ReadingTodaySection.load(store, keeping: reading) }
            .task(id: store.features.has(TodayLineLogic.feature)) {   // auch bei jedem Erscheinen
                await store.todayLine.load()
                #if DEBUG
                if store.features.has(TodayLineLogic.feature) { await TodayLineDebug.run(store.todayLine) }
                #endif
            }
            .refreshable { await store.todayLine.load(); await store.refresh(quiet: true) }
            .navigationTitle("Heute")
    }
    /// Tipp auf einen Teil der Tageszeile bzw. „Wartet auf dich“: nur oeffnen (nie abhaken)
    private func openLine(_ n: TodayLineNav) {
        switch n {
        case .task(let id):
            if let t = store.tasks.first(where: { $0.id == id }) { editingTask = t }
            else { NotificationCenter.default.post(name: .hkOpenTarget, object: NotifTarget.tasks) }
        case .row(let id): nav.open(id, mode: "side")
        case .tasks: NotificationCenter.default.post(name: .hkOpenTarget, object: NotifTarget.tasks)
        case .events: NotificationCenter.default.post(name: .hkOpenTarget, object: NotifTarget.events)
        case .jobs: NotificationCenter.default.post(name: .hkOpenTarget, object: NotifTarget.sagaJobs)
        }
    }
}

/// Anmeldung ueber das System-Anmeldefenster (Passkey, Face ID/Touch ID, Passwort + TOTP)
struct LoginScreen: View {
    @ObservedObject var store: Store
    var onDone: () -> Void
    @Environment(\.webAuthenticationSession) private var webAuth
    @State private var busy = false
    @State private var error = ""
    @State private var server = AppConfig.serverString
    @State private var showScanner = false
    @State private var pairLink = ""
    @State private var askSwitch: URL?                     // anderer Server vorgemerkt, bisherige Anmeldung vorhanden
    @FocusState private var serverFocused: Bool            // Tastatur offen: Sprachknopf ausblenden (lag ueber dem Hinweis, F16)
    /// Abbrechen erlaubt, sobald ein Server bekannt ist (Zwischenspeicher bleibt lesbar); beim allerersten Start nicht
    private var canCancel: Bool { AppConfig.hasServer }
    var body: some View {
        // scrollbar: kleine Fenster/Blaetter schneiden sonst den unteren Teil (Sprachwahl) ab
        GeometryReader { geo in ScrollView {
        VStack(spacing: 18) {
            Spacer()
            Image("AppLogo").resizable().scaledToFit().frame(width: 88, height: 88)
                .clipShape(RoundedRectangle(cornerRadius: 20, style: .continuous)).accessibilityHidden(true)
            Text("Saga").font(.largeTitle.bold())
            Text("Anmelden mit Passkey, Face ID oder Passwort").foregroundStyle(.secondary).multilineTextAlignment(.center)
            Text("Bei aktivierter Zwei-Faktor-Anmeldung fragt Saga im Browserfenster nach Passkey oder Code.")
                .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: 360)
            VStack(alignment: .leading, spacing: 4) {
                Text("Server").font(.caption).foregroundStyle(.secondary)
                TextField("https://saga.example.org", text: $server)
                    #if os(iOS)
                    .keyboardType(.URL).textInputAutocapitalization(.never)
                    #endif
                    .autocorrectionDisabled().textFieldStyle(.roundedBorder)
                    .focused($serverFocused)
                    .onSubmit { Task { await login() } }
                // Fehler direkt unter dem Feld: weiter unten lag er unter der Tastatur (F16)
                if !error.isEmpty { Text(error).font(.footnote).foregroundStyle(.red).fixedSize(horizontal: false, vertical: true) }
            }.frame(maxWidth: 320)
            Button { Task { await login() } } label: { Text(busy ? "Anmelden …" : "Anmelden").frame(maxWidth: 260) }
                .prominentGold().controlSize(.large).disabled(busy)
            #if os(iOS)
            Button { showScanner = true } label: { Label("Mit QR-Code anmelden", systemImage: "qrcode.viewfinder").frame(maxWidth: 260) }
                .buttonStyle(.bordered).controlSize(.large).disabled(busy)
            Text("Den QR-Code zeigt Saga im Browser unter 👤 → Einstellungen → „Apps & Geräte“.").font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
            #else
            HStack {
                TextField("Kopplungslink aus dem QR-Code (…/app/pair?c=…)", text: $pairLink).textFieldStyle(.roundedBorder)
                Button("Koppeln") { Task { await pair(pairLink) } }.disabled(pairLink.isEmpty || busy)
            }.frame(maxWidth: 420)
            #endif
            if error.isEmpty, store.error == Store.keychainFailedText { Text(Store.keychainFailedText).font(.footnote).foregroundStyle(.red).multilineTextAlignment(.center) }   // BUG-104
            Spacer()
        }
        .padding(.horizontal, 30).padding(.vertical, 16)
        .frame(maxWidth: .infinity, minHeight: geo.size.height)
        }.scrollBounceBehavior(.basedOnSize) }
        .safeAreaInset(edge: .top, spacing: 0) {
            if canCancel {                                       // schliessbar, ausser beim allerersten Start (noch kein Server)
                HStack {
                    Button("Abbrechen") { store.loginPostponed = true; store.needsLogin = false }.keyboardShortcut(.cancelAction).disabled(busy)
                    Spacer()
                }.padding(.horizontal, 16).padding(.top, 12)
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {             // immer sichtbar, auch wenn der Inhalt scrollt
            #if os(iOS)
            if !serverFocused { LanguageQuickSwitch().padding(.vertical, 12) }   // bei offener Tastatur nicht ueber dem Inhalt
            #else
            LanguageQuickSwitch().padding(.vertical, 12)         // Sprache schon vor der Anmeldung waehlbar (fremder Rechner)
            #endif
        }
        .interactiveDismissDisabled(!canCancel)
        .modifier(PairConfirm(ask: $store.pendingPair, store: store, onLogin: true))
        .confirmationDialog("Server wechseln?", isPresented: Binding(get: { askSwitch != nil }, set: { if !$0 { askSwitch = nil } }), titleVisibility: .visible) {
            // abgemeldet wird erst, wenn die Anmeldung beim neuen Server geklappt hat
            Button("Abmelden und wechseln", role: .destructive) { if let u = askSwitch { askSwitch = nil; Task { await signIn(u) } } }
            Button("Abbrechen", role: .cancel) { askSwitch = nil; server = AppConfig.serverString }
        } message: {
            Text("Du wirst vom bisherigen Server abgemeldet. Anmeldung, Schlüssel und Zwischenspeicher auf diesem Gerät werden gelöscht.")
        }
        .onChange(of: store.needsLogin) { _, v in if !v { server = AppConfig.serverString } }
        // 2.5: kaputter Kopplungslink von aussen (saga://pair?...) - sichtbar melden statt still ignorieren
        .onChange(of: store.linkError, initial: true) { _, e in
            if let e { error = e; store.linkError = nil; if store.error == e { store.error = nil } }
        }
        #if os(iOS)
        .onChange(of: error) { _, e in if !e.isEmpty { serverFocused = false } }   // Tastatur zu: QR-Knopf und Sprachwahl wieder sichtbar
        #endif
        #if os(iOS)
        .sheet(isPresented: $showScanner) {
            QRScannerSheet { text in showScanner = false; Task { await pair(text) } }
        }
        #endif
    }
    /// Server aus dem Feld nur vormerken - uebernommen wird er erst nach erfolgreicher Anmeldung (Store.exchange).
    /// Bisher bei einem anderen Server angemeldet (Schluessel vorhanden) -> vorher nachfragen.
    private func login() async {
        error = ""
        switch LoginStep.plan(server, currentOrigin: AppConfig.serverOrigin, hasKeys: DeviceKey.stored() != nil || AppConfig.hasToken) {
        case .invalid: error = String(localized: "Bitte eine https-Adresse eingeben, z. B. https://saga.example.org")
        case .confirmSwitch(let u): server = u.absoluteString; askSwitch = u
        case .signIn(let u): server = u.absoluteString; await signIn(u)
        }
    }
    /// Gescannter/eingefuegter Kopplungslink: Ziel zeigen und bestaetigen lassen (wie beim Link von aussen)
    private func pair(_ text: String) async {
        error = ""
        guard let (srv, code) = Store.parsePairLink(text) else { error = String(localized: "Das ist kein Saga-QR-Code."); return }
        store.pendingPair = PairRequest(server: srv, code: code)
    }
    /// Browser-Anmeldung gegen den vorgemerkten Server; Server + PKCE-Geheimnis gehoeren zu genau diesem Versuch
    private func signIn(_ target: URL) async {
        busy = true; error = ""; defer { busy = false }
        // erst pruefen, ob dort ein Saga-Server antwortet - sonst kam gleich das System-Anmeldefenster mit einer
        // Browser-Fehlerseite bzw. einer fremden Seite (BUG-063)
        switch await LoginScreen.probe(target) {
        case .unreachable: error = String(localized: "Server nicht erreichbar – bitte die Adresse prüfen."); return
        case .notSaga: error = String(localized: "Unter dieser Adresse antwortet kein Saga-Server – bitte die Adresse prüfen."); return
        case .ok: break
        }
        let (verifier, challenge) = Store.pkce()
        guard let url = URL(string: target.absoluteString + "/app/login?challenge=" + challenge
                                 + "&lang=" + AppConfig.appLanguage) else { return }   // Anmeldefenster in der App-Sprache (Server ohne lang: ignoriert)
        do {
            let cb = try await webAuth.authenticate(using: url, callbackURLScheme: "hlidskjalf", preferredBrowserSession: .shared)
            let items = URLComponents(url: cb, resolvingAgainstBaseURL: false)?.queryItems ?? []
            if items.first(where: { $0.name == "error" })?.value == "cancelled" { return }   // im Browser abgebrochen
            guard let code = items.first(where: { $0.name == "code" })?.value else {
                error = String(localized: "Keine Antwort vom Server"); return
            }
            try await store.exchange(server: target, code: code, verifier: verifier)   // erst hier wird der Server gewechselt
            onDone()
        } catch let e as ASWebAuthenticationSessionError where e.code == .canceledLogin {
            // abgebrochen - nichts tun
        } catch { self.error = error.localizedDescription }
    }
    /// Vorab-Pruefung der Server-Adresse: /api/version (oeffentlich), fuer alte Server /app/login ohne Challenge (400)
    static func probe(_ target: URL) async -> ServerProbe.Result {
        func status(_ path: String) async -> (Int, Data)? {
            guard let u = URL(string: target.absoluteString + path) else { return nil }
            var req = URLRequest(url: u, timeoutInterval: 8); req.httpShouldHandleCookies = false
            guard let (d, r) = try? await URLSession.shared.data(for: req), let h = r as? HTTPURLResponse else { return nil }
            return (h.statusCode, d)
        }
        let v = await status("/api/version")
        let saga = v.map { $0.0 == 200 && ServerProbe.isSagaVersion($0.1) } ?? false
        var login: Int?
        if v != nil && !saga { login = await status("/app/login")?.0 }
        return ServerProbe.classify(versionCode: v?.0, versionIsSaga: saga, loginCode: login)
    }
}


struct MoveTarget: Identifiable {
    let id: Int
    var key = ""
    init(id: Int) { self.id = id }
    init(idString: String) { self.id = idString.hashValue; self.key = idString }
}

extension View {
    /// Aktionen fuer eine Seite in der Liste: Rechtsklick / langes Druecken, auf dem iPhone auch Wischen
    func pageActions(_ p: Page, store: Store, selection: Binding<Int?>, moveID: Binding<MoveTarget?>) -> some View {
        self
            .contextMenu {
                Button { Task { try? await store.patch(p.id, ["pinned": !(p.pinned ?? false)]) } } label: {
                    Label(p.pinned == true ? "Aus Favoriten entfernen" : "Zu Favoriten", systemImage: p.pinned == true ? "star.slash" : "star")
                }
                if !p.isDatabase {
                    Button { Task { if let n = await store.newPage(parent: p.id) { selection.wrappedValue = n } } } label: { Label("Neue Unterseite", systemImage: "doc.badge.plus") }
                }
                Button { moveID.wrappedValue = MoveTarget(id: p.id) } label: { Label("Verschieben nach …", systemImage: "arrow.turn.up.right") }
                Button { Task { if let n = await store.duplicate(p.id) { selection.wrappedValue = n } } } label: { Label("Duplizieren", systemImage: "plus.square.on.square") }
                Button { Task { if selection.wrappedValue == p.id { selection.wrappedValue = nil }; await store.setArchived(p.id, true) } } label: { Label("Archivieren", systemImage: "archivebox") }
                Divider()
                Button(role: .destructive) { Task { if selection.wrappedValue == p.id { selection.wrappedValue = nil }; _ = await store.trash(p.id) } } label: { Label("In den Papierkorb", systemImage: "trash") }
            }
            #if os(iOS)
            .swipeActions(edge: .trailing) {
                Button(role: .destructive) { Task { if selection.wrappedValue == p.id { selection.wrappedValue = nil }; _ = await store.trash(p.id) } } label: { Label("Papierkorb", systemImage: "trash") }
            }
            .swipeActions(edge: .leading) {
                Button { Task { try? await store.patch(p.id, ["pinned": !(p.pinned ?? false)]) } } label: { Label("Favorit", systemImage: p.pinned == true ? "star.slash" : "star.fill") }.tint(.yellow)
            }
            #endif
    }
}


/// Seite als Peek (rechts oder mittig): eigene Kopfzeile im Inhalt, KEINE eigene Fensterleiste/Navigation
struct PeekView: View {
    let id: Int
    var body: some View {
        NativePageScreen(id: id, inPeek: true).id(id)
            .frame(maxHeight: .infinity)
    }
}


/// Trennlinie zwischen Seite und Peek - ziehen aendert die Breite (360-900 pt, wird gemerkt)
struct PeekResizer: View {
    @Binding var width: Double
    @State private var start: Double?
    var body: some View {
        Rectangle().fill(.separator).frame(width: 1)
            .overlay {
                Color.clear.frame(width: 9).contentShape(Rectangle())
                    #if os(macOS)
                    .onHover { inside in if inside { NSCursor.resizeLeftRight.push() } else { NSCursor.pop() } }
                    #endif
                    .gesture(DragGesture(minimumDistance: 1)
                        .onChanged { g in let b = start ?? width; if start == nil { start = width }; width = min(900, max(360, b - Double(g.translation.width))) }
                        .onEnded { _ in start = nil })
            }
    }
}

#if os(macOS)
/// Beim Ein-/Ausblenden der Seitenleiste aendert sich die Breite des Inhalts in jedem Animationsbild; ohne Bremse rechnet
/// SwiftUI dann die ganze Seite (Titelbild, Widgets, Tabellen, Spalten) jedes Mal neu - das ruckelt. Waehrenddessen bleibt
/// der Inhalt deshalb auf der alten Breite stehen (links ausgerichtet, abgeschnitten) und springt am Ende einmal um.
struct SidebarAnimationFreeze: ViewModifier {
    let trigger: NavigationSplitViewVisibility
    @State private var width: CGFloat = 0
    @State private var frozen: CGFloat?
    @State private var gen = 0
    func body(content: Content) -> some View {
        content
            .frame(width: frozen, alignment: .topLeading)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .clipped()
            .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { width = $0 }
            .onChange(of: trigger) { _, _ in
                guard width > 0 else { return }
                frozen = width; gen += 1
                let g = gen
                Task { @MainActor in
                    try? await Task.sleep(for: .milliseconds(450))   // Dauer der Seitenleisten-Animation (+ Puffer)
                    if g == gen { frozen = nil }
                }
            }
    }
}
#endif

/// Seitenleiste: Ort "Saga" (K10, M1) - nur iPhone/iPad (Mac: Desktop-Huelle), nur mit Faehigkeit; Zaehler = wartet auf dich
struct SagaSidebarRow: View {
    @ObservedObject var store: Store
    @ObservedObject private var m: SagaModel
    init(store: Store) { self.store = store; self.m = store.saga }
    var body: some View {
        #if os(iOS)
        if store.sagaStatus != nil {
            let waiting = m.jobs.groups.first { $0.key == "wartet_auf_dich" }?.items.count ?? 0
            Label { Text(verbatim: "Saga") } icon: { AIAvatarView(persona: store.aiPersona, size: 22) }
                .badge(waiting)
                .tag(SagaLogic.tag)
        }
        #endif
    }
}
