#!/usr/bin/env python3
"""
Rastreador de candidaturas.

O buraco que ninguém vê até doer: daqui a dois meses, com 84 empresas na base e
vagas entrando toda semana, o candidato não vai lembrar onde já se candidatou, quando,
nem o que respondeu. Pior: pode se candidatar duas vezes na mesma empresa com
respostas diferentes.

Estado de cada candidatura:
    pendente      dossiê montado, ainda não enviado
    enviada       candidatura submetida
    triagem       recrutador respondeu, processo em andamento
    entrevista    já teve pelo menos uma conversa
    oferta
    rejeitada
    silencio      sem resposta há mais de 21 dias

Uso:
    python3 tracker.py add <pasta-do-dossie>        registra como pendente
    python3 tracker.py enviei <id> [--data AAAA-MM-DD]
    python3 tracker.py status <id> <estado> [nota]
    python3 tracker.py lista                        situação atual
    python3 tracker.py cobrar                       o que precisa de follow-up hoje
    python3 tracker.py html                         gera candidaturas.html
"""
import json, os, sys, datetime

AQUI = os.path.dirname(os.path.abspath(__file__))
ARQ = os.path.join(AQUI, "candidaturas.json")
DIAS_SILENCIO = 21          # depois disso, cobrar ou considerar perdida
DIAS_FOLLOWUP = 7           # primeiro follow-up após envio

ESTADOS = ["pendente", "enviada", "triagem", "entrevista", "oferta", "rejeitada", "silencio"]


def hoje():
    return datetime.date.today().isoformat()


def carregar():
    if os.path.exists(ARQ):
        return json.load(open(ARQ, encoding="utf-8"))
    return {"_meta": {"criado": hoje()}, "candidaturas": {}}


def salvar(db):
    json.dump(db, open(ARQ, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def add(pasta):
    db = carregar()
    cid = os.path.basename(pasta.rstrip("/"))
    if cid in db["candidaturas"]:
        return cid, False
    vaga = os.path.join(pasta, "vaga.md")
    titulo, link, local = cid, "", ""
    if os.path.exists(vaga):
        for l in open(vaga, encoding="utf-8"):
            if l.startswith("# "):
                titulo = l[2:].strip()
            elif l.startswith("- **Link:**"):
                link = l.split("**Link:**")[1].strip()
            elif l.startswith("- **Local:**"):
                local = l.split("**Local:**")[1].strip()
    db["candidaturas"][cid] = {
        "titulo": titulo, "link": link, "local": local, "pasta": pasta,
        "estado": "pendente", "criada_em": hoje(), "enviada_em": None,
        "historico": [{"data": hoje(), "evento": "dossiê montado"}], "notas": []}
    salvar(db)
    return cid, True


def enviei(cid, data=None):
    db = carregar()
    c = db["candidaturas"][cid]
    c["estado"] = "enviada"
    c["enviada_em"] = data or hoje()
    c["historico"].append({"data": c["enviada_em"], "evento": "candidatura enviada"})
    salvar(db)
    return c


def status(cid, novo, nota=None):
    db = carregar()
    c = db["candidaturas"][cid]
    c["estado"] = novo
    ev = {"data": hoje(), "evento": f"estado → {novo}"}
    if nota:
        ev["nota"] = nota
    c["historico"].append(ev)
    salvar(db)
    return c


def dias_desde(iso):
    if not iso:
        return None
    return (datetime.date.today() - datetime.date.fromisoformat(iso)).days


def cobrar():
    """Quem precisa de ação hoje."""
    db = carregar()
    pend, follow, silencio = [], [], []
    for cid, c in db["candidaturas"].items():
        if c["estado"] == "pendente":
            pend.append((cid, dias_desde(c["criada_em"])))
        elif c["estado"] == "enviada":
            d = dias_desde(c["enviada_em"])
            if d is not None and d >= DIAS_SILENCIO:
                silencio.append((cid, d))
            elif d is not None and d >= DIAS_FOLLOWUP:
                follow.append((cid, d))
    return pend, follow, silencio


def gerar_html():
    db = carregar()
    cs = db["candidaturas"]
    COR = {"pendente": "#898781", "enviada": "#3987e5", "triagem": "#fab219",
           "entrevista": "#0ca30c", "oferta": "#0ca30c", "rejeitada": "#d03b3b",
           "silencio": "#ec835a"}
    ICONE = {"pendente": "○", "enviada": "→", "triagem": "◐", "entrevista": "●",
             "oferta": "★", "rejeitada": "✕", "silencio": "…"}
    linhas = []
    for cid, c in sorted(cs.items(), key=lambda x: (ESTADOS.index(x[1]["estado"]), x[0])):
        d = dias_desde(c["enviada_em"]) if c["enviada_em"] else dias_desde(c["criada_em"])
        e = c["estado"]
        linhas.append(f"""<tr>
 <td><span style="color:{COR[e]}">{ICONE[e]}</span> <b>{e}</b></td>
 <td><a href="{c['link']}" target="_blank" rel="noopener">{c['titulo']}</a>
     <div class="lo">{c['local']}</div></td>
 <td class="n">{c['enviada_em'] or '—'}</td>
 <td class="n">{d if d is not None else '—'}</td>
 <td>{'<br>'.join(h.get('nota') or h['evento'] for h in c['historico'][-2:])}</td></tr>""")
    from collections import Counter
    cont = Counter(c["estado"] for c in cs.values())
    tiles = "".join(f'<div class="t"><div class="n">{cont.get(e,0)}</div><div class="l">{e}</div></div>'
                    for e in ESTADOS if cont.get(e))
    return f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Candidaturas — o candidato</title><style>
:root{{color-scheme:light dark;--s:#fcfcfb;--p:#f9f9f7;--i:#0b0b0b;--i2:#52514e;--m:#898781;--g:#e1e0d9;--r:rgba(11,11,11,.10)}}
@media(prefers-color-scheme:dark){{:root{{--s:#1a1a19;--p:#0d0d0d;--i:#fff;--i2:#c3c2b7;--g:#2c2c2a;--r:rgba(255,255,255,.10)}}}}
body{{margin:0;background:var(--p);color:var(--i);font:14px/1.45 system-ui,sans-serif;padding:22px}}
.w{{max-width:900px;margin:0 auto}} h1{{font-size:19px;margin:0 0 14px}}
.ts{{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:18px}}
.t{{background:var(--s);border:1px solid var(--r);border-radius:9px;padding:11px 15px;min-width:92px}}
.t .n{{font-size:24px;font-weight:650;font-variant-numeric:tabular-nums}}
.t .l{{color:var(--m);font-size:11px;text-transform:uppercase;letter-spacing:.5px}}
table{{width:100%;border-collapse:collapse;background:var(--s);border:1px solid var(--r);border-radius:9px;overflow:hidden}}
th{{text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--m);padding:9px 12px;border-bottom:1px solid var(--g)}}
td{{padding:10px 12px;border-bottom:1px solid var(--g);vertical-align:top;font-size:13px}}
tr:last-child td{{border-bottom:0}} a{{color:var(--i);font-weight:600}}
.lo{{color:var(--m);font-size:11.5px;margin-top:2px}} .n{{font-variant-numeric:tabular-nums;color:var(--i2)}}
</style></head><body><div class="w">
<h1>Candidaturas</h1><div class="ts">{tiles}</div>
<table><thead><tr><th>Estado</th><th>Vaga</th><th>Enviada</th><th>Dias</th><th>Último evento</th></tr></thead>
<tbody>{''.join(linhas)}</tbody></table>
<p style="color:var(--m);font-size:11.5px;margin-top:14px">
Follow-up sugerido em {DIAS_FOLLOWUP} dias; sem resposta em {DIAS_SILENCIO} dias vira "silencio".</p>
</div></body></html>"""


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "lista"
    if cmd == "add":
        for p in sys.argv[2:]:
            cid, novo = add(p)
            print(("+ " if novo else "= ") + cid)
    elif cmd == "enviei":
        c = enviei(sys.argv[2], sys.argv[4] if len(sys.argv) > 4 else None)
        print(f"{sys.argv[2]} → enviada em {c['enviada_em']}")
    elif cmd == "status":
        status(sys.argv[2], sys.argv[3], " ".join(sys.argv[4:]) or None)
        print(f"{sys.argv[2]} → {sys.argv[3]}")
    elif cmd == "cobrar":
        pend, follow, sil = cobrar()
        if pend:
            print(f"PENDENTES ({len(pend)}) — dossiê pronto, não enviado:")
            for cid, d in pend: print(f"  {cid}  há {d}d")
        if follow:
            print(f"\nFOLLOW-UP ({len(follow)}):")
            for cid, d in follow: print(f"  {cid}  enviada há {d}d")
        if sil:
            print(f"\nSILÊNCIO ({len(sil)}) — mais de {DIAS_SILENCIO}d:")
            for cid, d in sil: print(f"  {cid}  há {d}d")
        if not (pend or follow or sil):
            print("nada pendente hoje")
    elif cmd == "html":
        open(os.path.join(AQUI, "candidaturas.html"), "w", encoding="utf-8").write(gerar_html())
        print("candidaturas.html gerado")
    else:
        db = carregar()
        for cid, c in db["candidaturas"].items():
            print(f"  [{c['estado']:<10}] {cid}")
        print(f"\n{len(db['candidaturas'])} candidaturas")
