"""Offline metadata inspection does not require initializing a model runtime."""
from pathlib import Path
import subprocess
import sys


def test_no_torch_on_metadata_import():
    code = """
import sys
sys.path.insert(0, sys.argv[1])
from binquery.clip_local import load_index, resolve_cache_dir, LocalCLIP
assert 'torch' not in sys.modules and 'open_clip' not in sys.modules
"""
    src = Path(__file__).resolve().parents[1] / "src"
    subprocess.run([sys.executable, "-IB", "-c", code, str(src)], check=True, timeout=30)
