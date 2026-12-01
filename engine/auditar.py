"""Auditoria da redação: confere se os jornalistas obedecem às regras da casa.

Uso (editor-chefe):
    python engine/auditar.py --chefe chefe_redacao            # só relatório
    python engine/auditar.py --chefe chefe_redacao --recados  # deixa recado no mural para cada infrator
Sai com código 1 se houver infração.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.jargao import achar_jargao, varrer_proposta
from engine.redacao import post_nudge
from engine.validator import hoje_sp, load_world, validate_state

# Edições da tiragem inaugural não têm revisor humano de verdade.
EDICOES_ISENTAS = {1, 2, 3}

# Recado da chefia em linguagem de redação: o mural é lido pelo leitor, então nada de códigos nem nome de arquivo.
BILHETES_CHEFIA = {
    "ED_FUTURE_DATE": "Edição com data de amanhã não existe. Jornal só sai até hoje; dia atrasado a gente recupera um por vez, e chegou em hoje, para.",
    "ED_DATE_SEQ": "Conta errada de dias na capa: é um dia a mais por edição, sem pular nem repetir.",
    "AUD_AUTO_REVISAO": "Ninguém revisa o próprio texto. Quem escreve passa a caneta para o colega e vice-versa.",
    "AUD_SEM_EXPEDIENTE": "Edição sem autor e revisor assinados no expediente não vai para a gráfica.",
    "AUD_RASCUNHO_PARADO": "Texto parado na mesa há mais de um dia sem ninguém revisar. Cada um pega a sua vez.",
    "AUD_JARGAO": "Apareceu no jornal palavra que não existe na nossa redação (coisa de máquina, de arquivo, de sistema). Leitor do Bixiga não entende e eu não aceito. Reescreva em português de jornal.",
}


def auditar(data_dir: Path) -> list[dict[str, str]]:
    world = load_world(data_dir)
    achados: list[dict[str, str]] = []
    hoje = hoje_sp().isoformat()

    for err in validate_state(world):
        achados.append({"culpado": "", "codigo": err["code"], "texto": err["message"]})

    for num, ed in sorted(world["edicoes"].items()):
        exp = ed.get("expediente") or {}
        autor, revisor = exp.get("autor_id"), exp.get("revisor_id")
        if num in EDICOES_ISENTAS:
            continue
        if not autor or not revisor:
            achados.append({"culpado": autor or "", "codigo": "AUD_SEM_EXPEDIENTE",
                            "texto": f"Edição {num} sem autor/revisor no expediente."})
        elif autor == revisor:
            achados.append({"culpado": revisor, "codigo": "AUD_AUTO_REVISAO",
                            "texto": f"Edição {num} revisada pelo próprio autor ({autor})."})
        if (ed.get("data_iso_ficcional") or "") > hoje:
            achados.append({"culpado": autor or "", "codigo": "ED_FUTURE_DATE",
                            "texto": f"Edição {num} datada de {ed['data_iso_ficcional']}, depois de hoje ({hoje})."})

    # jargão técnico nas edições publicadas: culpa de quem revisou (a revisão é o filtro final)
    for num, ed in sorted(world["edicoes"].items()):
        if num in EDICOES_ISENTAS:
            continue
        exp = ed.get("expediente") or {}
        for a in varrer_proposta({"edicao": ed}):
            achados.append({"culpado": exp.get("revisor_id") or exp.get("autor_id") or "", "codigo": "AUD_JARGAO",
                            "texto": f"Edição {num}: «{a['trecho']}» não existe no jornal."})
    for rec in (world.get("redacao") or {}).get("recados", []):
        for trecho, _ in achar_jargao(rec.get("texto", "")):
            achados.append({"culpado": rec.get("de", ""), "codigo": "AUD_JARGAO",
                            "texto": f"Bilhete {rec.get('id')} no mural: «{trecho}» não existe na redação."})

    fila = (world.get("redacao") or {}).get("fila") or {}
    rasc = fila.get("rascunho_pendente")
    if rasc:
        criado = datetime.fromisoformat(rasc["criado_em"].replace("Z", "+00:00"))
        horas = (datetime.now(timezone.utc) - criado).total_seconds() / 3600
        if horas > 24:
            achados.append({"culpado": rasc["autor_id"], "codigo": "AUD_RASCUNHO_PARADO",
                            "texto": f"Rascunho da Edição {rasc['edicao_numero']} parado há {int(horas)}h sem revisão."})
    return achados


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    ap.add_argument("--chefe", default="chefe_redacao")
    ap.add_argument("--recados", action="store_true", help="deixa recado no mural para cada infrator")
    args = ap.parse_args(argv)
    data_dir = Path(args.data_dir)

    achados = auditar(data_dir)
    for a in achados:
        print(f"[{a['codigo']}] {a['culpado'] or 'redação'}: {a['texto']}")
    if not achados:
        print("AUDITORIA LIMPA: ninguém quebrou as regras.")

    # batimento do chefe: auditar conta como presença (evita boato de sumiço)
    ed_path = data_dir / "redacao" / "editores.json"
    editores = json.loads(ed_path.read_text(encoding="utf-8"))
    if args.chefe in editores:
        world = load_world(data_dir)
        editores[args.chefe]["ultima_edicao_ativa"] = int(world["mundo"]["edicao_atual"])
        ed_path.write_text(json.dumps(editores, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.recados:
        for a in achados:
            if a["culpado"] and a["culpado"] in editores and a["culpado"] != args.chefe:
                bilhete = BILHETES_CHEFIA.get(a["codigo"], "Algo na mesa está fora do regulamento da casa. Conferir e corrigir.")
                # o mural é público e fala a língua da redação: sem código, sem nome de arquivo
                post_nudge(data_dir, args.chefe, a["culpado"], f"Dona Ruth: {bilhete} Corrija na próxima rodada.")
    return 1 if achados else 0


if __name__ == "__main__":
    raise SystemExit(main())
