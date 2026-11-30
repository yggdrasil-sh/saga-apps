import SwiftUI

/// 2786: Zustand "Zweiter Faktor noetig" (strenge Sperre des Servers). Gemeinsam fuer iOS-App und Mac-Huelle.
/// Nichts wird geloescht; "Im Browser einrichten" oeffnet die Einrichtung, "Abmelden" meldet das Geraet ab (/app/forget).
struct MfaGateView: View {
    let message: String
    var checking: Bool
    let setup: () -> Void
    let recheck: () -> Void
    let signOut: () -> Void
    /// 2882: noetige App-Version, wenn diese App zu alt ist (Hinweis oben; die Sperre deckt sonst das ganze Fenster)
    var tooOld: String? = nil

    var body: some View {
        VStack(spacing: 0) {
            if let t = tooOld { MinAppBanner(needed: t) }
            content
        }
    }

    private var content: some View {
        VStack(spacing: 18) {
            Image(systemName: "lock.shield").font(.system(size: 48)).foregroundStyle(.tint)
            Text("Zweiter Faktor nötig").font(.title2.weight(.semibold)).multilineTextAlignment(.center)
            Text(message.isEmpty ? String(localized: "Dein Konto verlangt einen zweiten Faktor (Passkey oder Authenticator-App). Richte ihn im Browser ein, danach geht es hier weiter.") : message)
                .font(.callout).foregroundStyle(.secondary).multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            VStack(spacing: 10) {
                Button(action: setup) { Text("Im Browser einrichten").frame(maxWidth: 280) }
                    .buttonStyle(.borderedProminent).controlSize(.large)
                Button(action: recheck) {
                    HStack(spacing: 6) { if checking { ProgressView().controlSize(.small) }; Text("Erneut prüfen") }.frame(maxWidth: 280)
                }
                .buttonStyle(.bordered).controlSize(.large).disabled(checking)
                Button(role: .destructive, action: signOut) { Text("Abmelden").frame(maxWidth: 280) }
                    .buttonStyle(.borderless).controlSize(.large)
            }
        }
        .padding(28)
        .frame(maxWidth: 460, maxHeight: .infinity)
        .frame(maxWidth: .infinity)
        .background(Color.gray.opacity(0.001))
    }
}
