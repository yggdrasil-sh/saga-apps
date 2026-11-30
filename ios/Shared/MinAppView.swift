import SwiftUI

/// 2882: auffaelliger, nicht wegklickbarer Hinweis oben, solange die App zu alt fuer den Server ist.
/// Kein sicherer Link zum Update-Weg (Verteilung ueber Geraeteverwaltung/TestFlight/App Store): nur Text.
/// Verdeckt weder Abmelden noch die Einrichtung des zweiten Faktors (steht ueber dem Inhalt, kein Vollbild).
struct MinAppBanner: View {
    let needed: String
    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Label {
                Text("Diese App ist zu alt für den Server (nötig: \(needed)). Bitte jetzt aktualisieren.").fontWeight(.semibold)
            } icon: { Image(systemName: "exclamationmark.triangle.fill") }
            Text("Bitte über die Geräteverwaltung bzw. den App Store aktualisieren.").font(.footnote)
        }
        .font(.subheadline)
        .foregroundStyle(.white)
        .padding(.vertical, 8).padding(.horizontal, 12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.red)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isStaticText)
    }
}
