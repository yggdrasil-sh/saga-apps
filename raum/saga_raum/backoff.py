"""Wachsende Wartezeiten mit Zufallsanteil (viele Displays sollen nach einer Stoerung nicht im Gleichschritt fragen)."""
import random


class Backoff:
    """naechste() -> basis * faktor^n, gedeckelt bei deckel, davon zufaellig 50-100 % ("equal jitter")."""

    def __init__(self, basis, deckel, faktor=2.0, rng=None):
        if basis <= 0 or deckel < basis or faktor < 1:
            raise ValueError("Backoff-Werte")
        self.basis, self.deckel, self.faktor = float(basis), float(deckel), float(faktor)
        self.rng = rng or random.SystemRandom()
        self.n = 0

    def obergrenze(self):
        return min(self.deckel, self.basis * self.faktor ** min(self.n, 64))

    def naechste(self):
        g = self.obergrenze()
        self.n += 1
        return g * (0.5 + 0.5 * self.rng.random())

    def zuruecksetzen(self):
        self.n = 0
