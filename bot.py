from pathlib import Path
import runpy

PROJECT_DIR = Path(__file__).resolve().parent / "MOEDSH_Class_Gallery"
runpy.run_path(str(PROJECT_DIR / "main.py"), run_name="__main__")
