import os
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HIER))      # raum/ (Paket saga_raum)
sys.path.insert(0, HIER)                       # attrappe
