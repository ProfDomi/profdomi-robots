import sys
from pathlib import Path

# Les modules s'importent depuis la racine du dépôt (video.*, voix.mbeta.*), comme dans le workflow.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
