#!/usr/bin/env python3
"""Gera o painel HTML de vagas a partir do resultado do ranking."""
import json, html, datetime, sys, re
from collections import Counter

PAISES = {
    "portugal": ("Portugal", "🇵🇹"), "lisbon": ("Portugal", "🇵🇹"), "lisboa": ("Portugal", "🇵🇹"),
    "porto": ("Portugal", "🇵🇹"), "spain": ("Espanha", "🇪🇸"), "madrid": ("Espanha", "🇪🇸"),
    "barcelona": ("Espanha", "🇪🇸"), "valencia": ("Espanha", "🇪🇸"),
    "germany": ("Alemanha", "🇩🇪"), "berlin": ("Alemanha", "🇩🇪"), "munich": ("Alemanha", "🇩🇪"),
    "hamburg": ("Alemanha", "🇩🇪"), "cologne": ("Alemanha", "🇩🇪"),
    "netherlands": ("Holanda", "🇳🇱"), "amsterdam": ("Holanda", "🇳🇱"), "utrecht": ("Holanda", "🇳🇱"),
    "ireland": ("Irlanda", "🇮🇪"), "dublin": ("Irlanda", "🇮🇪"),
    "poland": ("Polônia", "🇵🇱"), "warsaw": ("Polônia", "🇵🇱"), "krakow": ("Polônia", "🇵🇱"),
    "bulgaria": ("Bulgária", "🇧🇬"), "sofia": ("Bulgária", "🇧🇬"),
    "greece": ("Grécia", "🇬🇷"), "athens": ("Grécia", "🇬🇷"),
    "romania": ("Romênia", "🇷🇴"), "bucharest": ("Romênia", "🇷🇴"),
    "france": ("França", "🇫🇷"), "paris": ("França", "🇫🇷"),
    "italy": ("Itália", "🇮🇹"), "milan": ("Itália", "🇮🇹"),
    "sweden": ("Suécia", "🇸🇪"), "stockholm": ("Suécia", "🇸🇪"),
    "denmark": ("Dinamarca", "🇩🇰"), "copenhagen": ("Dinamarca", "🇩🇰"),
    "czech": ("Tchéquia", "🇨🇿"), "prague": ("Tchéquia", "🇨🇿"),
    "austria": ("Áustria", "🇦🇹"), "vienna": ("Áustria", "🇦🇹"),
    "london": ("Reino Unido", "🇬🇧"), "uk": ("Reino Unido", "🇬🇧"),
    "estonia": ("Estônia", "🇪🇪"), "tallinn": ("Estônia", "🇪🇪"),
}
# Rotas de visto viáveis hoje (ver estrategia_internacional no experiencia.json)
ROTA = {"Holanda": "HSM sub-30 · aberta", "Portugal": "limiar mais baixo da UE",
        "Espanha": "Blue Card · diploma pode travar", "Alemanha": "bloqueada até 03/2027",
        "Polônia": "Blue Card", "Irlanda": "Critical Skills"}


def pais(loc):
    l = (loc or "").lower()
    for k, v in PAISES.items():
        if k in l:
            return v
    if any(w in l for w in ("remote", "anywhere", "america", "global")):
        return ("Remoto", "🌐")
    return ("Outro", "•")


VEREDITO_COR = {"PRIORIDADE 1":"#0ca30c","PRIORIDADE 2":"#1c5cab","AVALIAR":"#fab219",
                "BAIXA":"#898781","DESCARTAR":"#d03b3b","(não triada)":"#c3c2b7"}
VEREDITO_ICONE = {"PRIORIDADE 1":"●","PRIORIDADE 2":"●","AVALIAR":"◐","BAIXA":"○",
                  "DESCARTAR":"✕","(não triada)":"–"}


def meter(score):
    # Azul sequencial (ordinal): na superfície clara nunca mais claro que o passo 250.
    # Score pode ser NEGATIVO (penalidade eliminatória de -60 do impedimento).
    # A lista antiga parava em 0 e o next() estourava StopIteration, derrubando o
    # painel inteiro por causa de uma vaga. O último passo agora é aberto embaixo.
    steps = [(75, "#1c5cab"), (65, "#256abf"), (55, "#3987e5"), (float("-inf"), "#86b6ef")]
    return next(c for lim, c in steps if score >= lim)


def build(jobs, coletadas, empresas):
    hoje = datetime.date.today().strftime("%d/%m/%Y")
    por_pais = Counter(pais(j.get("location"))[0] for j in jobs)
    remotas = sum(1 for j in jobs if j.get("remoto"))
    maxc = max(por_pais.values()) if por_pais else 1

    triadas = sum(1 for j in jobs if j.get("triagem"))
    linhas = []
    for j in jobs:
        p, flag = pais(j.get("location"))
        rota = ROTA.get(p, "")
        motivos = "".join(f'<li>{html.escape(m)}</li>' for m in j.get("motivos", [])[:3])
        alertas = "".join(
            f'<li><span class="ic" aria-hidden="true">▲</span> <span class="sr">Alerta:</span> {html.escape(a)}</li>'
            for a in j.get("alertas", [])[:3])
        t = j.get("triagem") or {}
        ver = t.get("_veredito", "(não triada)")
        linhas.append(f'''<tr data-pais="{html.escape(p)}" data-empresa="{html.escape(j.get("company_slug",""))}"
   data-remoto="{'1' if j.get('remoto') else '0'}" data-ver="{html.escape(ver)}">
  <td class="vd"><span class="vi" style="color:{VEREDITO_COR.get(ver,'#898781')}" aria-hidden="true">{VEREDITO_ICONE.get(ver,'–')}</span>
      <span class="vt">{html.escape(ver)}</span>
      {f'<div class="ve">{html.escape(t.get("_elegibilidade",""))} · {html.escape(t.get("_encaixe",""))}</div>' if t else ''}</td>
  <td class="sc"><span class="bar" style="--w:{max(0, min(j['score'],100))}%;--c:{meter(j['score'])}"></span><b>{j['score']}</b></td>
  <td class="ti"><a href="{html.escape(j.get('url') or '#')}" target="_blank" rel="noopener">{html.escape(j.get('title') or '')}</a>
      <div class="co">{html.escape(j.get('company_slug',''))}</div></td>
  <td class="lo"><span class="fl">{flag}</span> {html.escape(str(j.get('location') or '—'))}
      {f'<div class="rt">{html.escape(rota)}</div>' if rota else ''}</td>
  <td class="wh">{f'<div class="lida"><b>Lido:</b> {html.escape(t.get("one_line",""))}</div>' if t.get("one_line") else ''}
      {f'<div class="cit">{html.escape(t.get("_porque",""))}</div>' if t.get("_porque") else ''}
      <ul class="pos">{motivos}</ul>{f'<ul class="neg">{alertas}</ul>' if alertas else ''}</td>
</tr>''')

    barras = "".join(
        f'''<div class="pb"><span class="pn">{html.escape(k)}</span>
        <span class="pt" style="--w:{v/maxc*100:.0f}%"></span><span class="pv">{v}</span></div>'''
        for k, v in por_pais.most_common(8))

    empresas_opts = "".join(f'<option value="{html.escape(e)}">{html.escape(e)}</option>'
                            for e in sorted({j.get("company_slug", "") for j in jobs}))
    paises_opts = "".join(f'<option value="{html.escape(k)}">{html.escape(k)}</option>'
                          for k in sorted(por_pais))

    return f'''<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vagas — o candidato</title>
<style>
:root{{color-scheme:light dark;
 --surface:#fcfcfb; --plane:#f9f9f7; --ink:#0b0b0b; --ink2:#52514e; --muted:#898781;
 --grid:#e1e0d9; --axis:#c3c2b7; --ring:rgba(11,11,11,.10);
 --warn:#ec835a; --good:#006300;}}
@media (prefers-color-scheme:dark){{:root{{
 --surface:#1a1a19; --plane:#0d0d0d; --ink:#fff; --ink2:#c3c2b7; --muted:#898781;
 --grid:#2c2c2a; --axis:#383835; --ring:rgba(255,255,255,.10);
 --warn:#ec835a; --good:#0ca30c;}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--plane);color:var(--ink);
 font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;padding:22px}}
.wrap{{max-width:1080px;margin:0 auto}}
h1{{font-size:19px;margin:0 0 2px}}
.sub{{color:var(--ink2);font-size:13px;margin-bottom:18px}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin-bottom:18px}}
.tile{{background:var(--surface);border:1px solid var(--ring);border-radius:9px;padding:12px 14px}}
.tile .n{{font-size:26px;font-weight:650;letter-spacing:-.5px;font-variant-numeric:tabular-nums}}
.tile .l{{color:var(--muted);font-size:11.5px;text-transform:uppercase;letter-spacing:.5px;margin-top:2px}}
.card{{background:var(--surface);border:1px solid var(--ring);border-radius:9px;padding:14px 16px;margin-bottom:16px}}
.card h2{{font-size:12px;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);margin:0 0 11px;font-weight:600}}
.pb{{display:grid;grid-template-columns:112px 1fr 34px;align-items:center;gap:9px;margin-bottom:5px}}
.pn{{font-size:12.5px;color:var(--ink2)}}
.pt{{height:9px;border-radius:0 4px 4px 0;background:#3987e5;width:var(--w)}}
.pv{{font-size:12.5px;color:var(--ink2);text-align:right;font-variant-numeric:tabular-nums}}
.filters{{display:flex;gap:9px;flex-wrap:wrap;margin-bottom:12px;align-items:center}}
select,input{{background:var(--surface);color:var(--ink);border:1px solid var(--axis);
 border-radius:7px;padding:6px 9px;font:inherit;font-size:13px}}
table{{width:100%;border-collapse:collapse;background:var(--surface);
 border:1px solid var(--ring);border-radius:9px;overflow:hidden}}
th{{text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);
 padding:9px 12px;border-bottom:1px solid var(--grid);font-weight:600}}
td{{padding:11px 12px;border-bottom:1px solid var(--grid);vertical-align:top}}
tr:last-child td{{border-bottom:0}}
.vd{{width:118px}}
.vi{{font-size:13px;margin-right:4px}}
.vt{{font-size:11.5px;font-weight:600;letter-spacing:.2px}}
.ve{{color:var(--muted);font-size:10.5px;margin-top:2px;margin-left:17px}}
.lida{{margin-bottom:4px}}
.lida b{{color:var(--muted);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.4px}}
.cit{{color:var(--muted);font-size:11.5px;margin-bottom:4px;font-style:italic}}
.sc{{width:64px;position:relative;font-variant-numeric:tabular-nums}}
.sc b{{font-size:15px}}
.bar{{display:block;height:5px;width:var(--w);background:var(--c);border-radius:0 4px 4px 0;margin-bottom:4px}}
.ti a{{color:var(--ink);text-decoration:none;font-weight:600}}
.ti a:hover{{text-decoration:underline}}
.co{{color:var(--muted);font-size:12px;margin-top:2px}}
.lo{{font-size:12.5px;color:var(--ink2);width:210px}}
.fl{{margin-right:3px}}
.rt{{color:var(--muted);font-size:11.5px;margin-top:2px}}
.wh{{font-size:12.5px;color:var(--ink2)}}
.wh ul{{margin:0;padding-left:15px}}
.pos li{{margin-bottom:2px}}
.neg{{margin-top:4px!important;color:var(--warn)}}
.ic{{font-size:10px}}
.sr{{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}}
footer{{color:var(--muted);font-size:11.5px;margin-top:16px;line-height:1.6}}
</style></head><body><div class="wrap">

<h1>Vagas compatíveis</h1>
<div class="sub">Atualizado em {hoje} · prioridade: pagamento em moeda forte, depois realocação para a Europa</div>

<div class="tiles">
 <div class="tile"><div class="n">{coletadas}</div><div class="l">Coletadas</div></div>
 <div class="tile"><div class="n">{len(jobs)}</div><div class="l">Aprovadas</div></div>
 <div class="tile"><div class="n">{empresas}</div><div class="l">Empresas</div></div>
 <div class="tile"><div class="n">{remotas}</div><div class="l">Remotas</div></div>
 <div class="tile"><div class="n">{triadas}</div><div class="l">Lidas por IA</div></div>
</div>

<div class="card"><h2>Por país</h2>{barras}</div>

<div class="filters">
 <select id="fp"><option value="">Todos os países</option>{paises_opts}</select>
 <select id="fe"><option value="">Todas as empresas</option>{empresas_opts}</select>
 <select id="fv"><option value="">Todos os vereditos</option><option>PRIORIDADE 1</option><option>PRIORIDADE 2</option><option>AVALIAR</option><option>BAIXA</option><option>DESCARTAR</option><option>(não triada)</option></select>
 <label style="font-size:13px;color:var(--ink2)"><input type="checkbox" id="fr" style="vertical-align:-2px"> só remotas</label>
 <span id="cnt" style="color:var(--muted);font-size:12.5px"></span>
</div>

<table><thead><tr><th>Veredito</th><th>Score</th><th>Vaga</th><th>Local</th><th>Por que apareceu</th></tr></thead>
<tbody id="tb">{"".join(linhas)}</tbody></table>

<footer>
<b>Veredito</b> vem da leitura do anúncio por IA (estágio 2), em dois eixos: elegibilidade
(ele pode ser contratado?) e encaixe (o cargo é o que ele faz?). Elegibilidade manda.
Vaga marcada "(não triada)" ainda não foi lida — a rodada semanal completa.<br>
O <b>score</b> é do filtro determinístico e combina geografia e moeda, menção a visto ou realocação, casamento de stack e
senioridade contra ~2,5 anos de experiência. Não é probabilidade de contratação — é ordem de leitura.<br>
Vagas de fora da Europa só aparecem quando o remoto não está restrito a um país onde você
não pode trabalhar. Alemanha destrava em março de 2027.
</footer>

</div><script>
const tb=document.getElementById('tb'),fp=document.getElementById('fp'),
      fe=document.getElementById('fe'),fr=document.getElementById('fr'),
      fv=document.getElementById('fv'),cnt=document.getElementById('cnt');
function ap(){{let n=0;
 [...tb.rows].forEach(r=>{{
   const ok=(!fp.value||r.dataset.pais===fp.value)&&(!fe.value||r.dataset.empresa===fe.value)
          &&(!fr.checked||r.dataset.remoto==='1')&&(!fv.value||r.dataset.ver===fv.value);
   r.style.display=ok?'':'none'; if(ok)n++;}});
 cnt.textContent=n+' de '+tb.rows.length;}}
[fp,fe,fr,fv].forEach(e=>e.addEventListener('change',ap)); ap();
</script></body></html>'''


if __name__ == "__main__":
    jobs = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "resultado.json"))
    col = int(sys.argv[2]) if len(sys.argv) > 2 else len(jobs)
    emp = int(sys.argv[3]) if len(sys.argv) > 3 else len({j.get("company_slug") for j in jobs})
    open("painel.html", "w", encoding="utf-8").write(build(jobs, col, emp))
    print(f"painel.html gerado com {len(jobs)} vagas")
