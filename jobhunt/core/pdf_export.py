from __future__ import annotations

import subprocess
import shutil
from pathlib import Path


def check_tex_installed() -> bool:
    return shutil.which("pdflatex") is not None


def compile_latex(source: str, output_dir: Path) -> str | None:
    if not check_tex_installed():
        return None

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    tex_file = output_dir / "document.tex"
    tex_file.write_text(source, encoding="utf-8")

    try:
        result = subprocess.run(
            ["pdflatex", "-interaction=nonstopmode", "-output-directory", str(output_dir), str(tex_file)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        pdf_path = output_dir / "document.pdf"
        if pdf_path.exists():
            return str(pdf_path)
        return None
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None
