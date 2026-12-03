import sys
from pathlib import Path

# The board's modules import each other by bare name (import effects), as they do on the board.
DEVICE = Path(__file__).resolve().parents[1] / "src" / "cheerlights_plasma" / "device"
sys.path.insert(0, str(DEVICE))
