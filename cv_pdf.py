#!/usr/bin/env python3
"""Renderiza o CV em PDF e ACERTA O NUMERO DE PAGINAS SOZINHO.

Por que existe: gerar um CV direcionado a uma vaga levava tres rodadas manuais —
renderiza, descobre que vazou para a segunda pagina, corta texto, renderiza de
novo. O conteudo e a parte que exige julgamento; caber numa pagina e busca
binaria. Automatizar a segunda devolve o tempo todo para a primeira.

Uso:
    python3 cv_pdf.py cv_da_vaga.html CV_Empresa.pdf [--paginas 1]
"""
import argparse, os, re, subprocess, sys, tempfile

CHROME = "/opt/pw-browsers/chromium-1194/chrome-linux/chrome"


def render(html_path, pdf_path):
    subprocess.run([CHROME, "--headless", "--disable-gpu", "--no-sandbox",
                    "--no-pdf-header-footer", f"--print-to-pdf={pdf_path}",
                    f"file://{os.path.abspath(html_path)}"],
                   capture_output=True, check=True)
    out = subprocess.run(["pdfinfo", pdf_path], capture_output=True, text=True).stdout
    m = re.search(r"Pages:\s+(\d+)", out)
    return int(m.group(1)) if m else 0


def escalar(html, k):
    """k=1.0 e o tamanho de referencia. Escala corpo, entrelinha e respiro dos
    blocos juntos — mexer so na fonte aperta o texto e deixa o espaco em branco
    intacto, que e o oposto do que se quer."""
    def f(match, unidade):
        return f"{round(float(match) * k, 2)}{unidade}"
    html = re.sub(r"font-size:\s*([\d.]+)pt", lambda m: "font-size: " + f(m.group(1), "pt"), html)
    html = re.sub(r"line-height:\s*([\d.]+)\b(?!pt|px|%)", lambda m: "line-height: " + str(round(float(m.group(1)) * (1 + (k - 1) * .5), 3)), html)
    html = re.sub(r"margin:\s*([\d.]+)px 0 0", lambda m: "margin: " + f(m.group(1), "px") + " 0 0", html)
    html = re.sub(r"margin-bottom:\s*([\d.]+)px", lambda m: "margin-bottom: " + f(m.group(1), "px"), html)
    return html


def ajustar(html_path, pdf_path, alvo=1, minimo=0.80):
    base = open(html_path, encoding="utf-8").read()
    tmp = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
    tentativas = []
    lo, hi, melhor = minimo, 1.06, None
    for _ in range(7):
        k = round((lo + hi) / 2, 3)
        tmp.seek(0); tmp.truncate()
        tmp.write(escalar(base, k)); tmp.flush()
        n = render(tmp.name, pdf_path)
        tentativas.append((k, n))
        if n <= alvo:
            melhor = k; lo = k          # coube: tenta maior, para nao encolher a toa
        else:
            hi = k                      # vazou: encolhe
        if hi - lo < 0.008:
            break
    if melhor is None:
        raise SystemExit(f"não coube em {alvo} página(s) nem a {minimo:.0%} — corte conteúdo. "
                         f"tentativas: {tentativas}")
    tmp.seek(0); tmp.truncate(); tmp.write(escalar(base, melhor)); tmp.flush()
    n = render(tmp.name, pdf_path)
    os.unlink(tmp.name)
    return melhor, n, tentativas


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("html"); ap.add_argument("pdf")
    ap.add_argument("--paginas", type=int, default=1)
    a = ap.parse_args()
    k, n, t = ajustar(a.html, a.pdf, a.paginas)
    print(f"{a.pdf}  ·  {n} página(s)  ·  escala {k:.0%}  ·  {len(t)} render(s) automáticos")
