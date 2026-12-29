"""Runs every test file at once, or only those named: python -m tests [NAME ...]"""
import subprocess, sys
from pathlib import Path

found = sorted(p.stem for p in Path(__file__).parent.glob("test_*.py"))
wanted = [f"test_{name.removeprefix('test_')}" for name in sys.argv[1:]] or found
running = {name: subprocess.Popen([sys.executable, "-m", f"tests.{name}"], cwd=Path(__file__).parents[1], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
           for name in wanted}
failed = 0
for name, process in running.items():
    output = process.communicate()[0]
    failed += process.returncode != 0
    print(f"{'FAILED' if process.returncode else 'ok':6} {name}" + (f"\n{output}" if process.returncode else ""))
sys.exit(1 if failed else 0)
