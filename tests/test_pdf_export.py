import pytest
from pathlib import Path
from jobhunt.core.pdf_export import compile_latex, check_tex_installed


def test_check_tex_installed():
    result = check_tex_installed()
    assert isinstance(result, bool)


def test_compile_latex_simple(tmp_path):
    source = r"""\documentclass{article}
\begin{document}
Hello World
\end{document}"""
    result = compile_latex(source, tmp_path)
    if check_tex_installed():
        assert result is not None
        assert Path(result).exists()
        assert result.endswith(".pdf")
    else:
        assert result is None


def test_compile_latex_invalid(tmp_path):
    source = r"\documentclass{article}\begin{document}\invalidcommand\end{document}"
    result = compile_latex(source, tmp_path)
    # Either TeX not installed (None) or compilation fails (None)
    # In both cases, result should be None
    assert result is None
