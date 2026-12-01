from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.ledger import commit_turn, simulate_turn
from engine.validator import load_world


def _format_pt_date(d: date) -> str:
    meses = [
        "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
        "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
    ]
    return f"{d.day:02d} de {meses[d.month - 1]} de {d.year} (Madrugada)"


def build_sample_turn(world: dict[str, Any]) -> dict[str, Any]:
    ed_num = int(world["mundo"]["edicao_atual"]) + 1
    prev_iso = world["mundo"].get("data_iso_ficcional_atual", "2026-11-11")
    next_date = date.fromisoformat(prev_iso) + timedelta(days=1)
    next_iso = next_date.isoformat()
    npcs = world["npcs"]
    pendentes = [c for c in world["cartas"] if c.get("status") == "pendente"]

    target_loc = "redacao_gazeta"
    bia = npcs["bia_gazeta"]
    teofilo = npcs["seu_teofilo"]
    deltas_evt1: list[dict[str, Any]] = []
    if bia["local_atual"] != target_loc:
        deltas_evt1.append({"tipo": "deslocamento", "npc_id": "bia_gazeta", "para": target_loc})
    if teofilo["local_atual"] != target_loc:
        deltas_evt1.append({"tipo": "deslocamento", "npc_id": "seu_teofilo", "para": target_loc})

    eid1 = f"evt_{ed_num:03d}_01"
    eid2 = f"evt_{ed_num:03d}_02"

    deltas_evt1.append({
        "tipo": "registrar_memoria",
        "npc_id": "seu_teofilo",
        "origem": "executou",
        "fato_chave": f"balanco_ed_{ed_num}",
        "resumo": f"Organizou as anotações técnicas da redação para a edição {ed_num}."
    })
    deltas_evt1.append({
        "tipo": "registrar_memoria",
        "npc_id": "bia_gazeta",
        "origem": "ouviu_de:seu_teofilo",
        "fato_chave": f"balanco_ed_{ed_num}",
        "resumo": f"Ouviu de Seu Teófilo a revisão técnica dos registros até a edição {ed_num}."
    })

    respostas = []
    if pendentes:
        c = pendentes[0]
        deltas_evt1.append({"tipo": "aplicar_carta", "carta_id": c["id"], "status": "respondida"})
        respostas.append({
            "carta_id": c["id"],
            "titulo": f"Recado de {c['autor']}",
            "texto": f"Registramos a mensagem de {c['autor']} e encaminhamos para a apuração do bairro.",
            "evento_ids": [eid1],
            "npc_ids": ["bia_gazeta"]
        })

    nono = npcs["nono_bar"]
    deltas_evt2: list[dict[str, Any]] = []
    if nono["local_atual"] != "bar_do_nono":
        deltas_evt2.append({"tipo": "deslocamento", "npc_id": "nono_bar", "para": "bar_do_nono"})
    deltas_evt2.append({
        "tipo": "registrar_memoria",
        "npc_id": "nono_bar",
        "origem": "presenciou",
        "fato_chave": f"ronda_bixiga_{ed_num}",
        "resumo": f"Anotou movimento noturno na Rua Treze de Maio na madrugada da edição {ed_num}."
    })

    return {
        "numero": ed_num,
        "eventos": [
            {
                "id": eid1,
                "edicao": ed_num,
                "turno_hora": "21:15",
                "local_id": target_loc,
                "participantes": ["bia_gazeta", "seu_teofilo"],
                "resumo": f"Fechamento da edição {ed_num} na redação com revisão de fichas e cartas.",
                "deltas": deltas_evt1
            },
            {
                "id": eid2,
                "edicao": ed_num,
                "turno_hora": "23:40",
                "local_id": "bar_do_nono",
                "participantes": ["nono_bar"],
                "resumo": "Fechamento do Bar do Nono sob garoa fina e ronda silenciosa na Treze de Maio.",
                "deltas": deltas_evt2
            }
        ],
        "edicao": {
            "numero": ed_num,
            "data_ficcional": _format_pt_date(next_date),
            "data_iso_ficcional": next_iso,
            "manchete": {
                "titulo": f"Redação consolida dossiê do Bixiga na Edição {ed_num:03d}",
                "subtitulo": "Seu Teófilo e Bia da Gazeta cruzam fichas e registros sem deixar ponta solta.",
                "texto": "Na mesa de fechamento da Redação, Seu Teófilo revisou as notas técnicas ao lado de Bia da Gazeta, garantindo que cada fato e cada objeto citado tenha testemunha ou registro no caderno do bairro.",
                "evento_ids": [eid1],
                "npc_ids": ["bia_gazeta", "seu_teofilo"],
                "local_ids": ["redacao_gazeta"],
                "artefato_ids": []
            },
            "notas": [
                {
                    "titulo": "Movimento discreto na Treze de Maio",
                    "texto": "Seu Nono fechou o bar sob garoa fina após anotar movimentação incomum na calçada.",
                    "evento_ids": [eid2],
                    "npc_ids": ["nono_bar"],
                    "local_ids": ["bar_do_nono"]
                }
            ],
            "coluna_radio": {
                "titulo": "Escuta da Madrugada (108.9 MHz)",
                "texto": "Sinal permaneceu em portadora baixa durante a ronda na Treze de Maio.",
                "evento_ids": [eid2],
                "npc_ids": ["nono_bar"],
                "local_ids": ["bar_do_nono"]
            },
            "classificados": [
                {
                    "titulo": "Arquivo Vivo",
                    "texto": "Cartas entregues à redação entram na apuração da edição seguinte.",
                    "evento_ids": [eid1],
                    "npc_ids": ["bia_gazeta"]
                }
            ],
            "respostas_cartas": respostas
        }
    }


def call_gemini_turn(world: dict[str, Any], feedback_errors: list[dict[str, str]] | None = None) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY não definida no ambiente. Use --sample-turn para testar offline "
            "ou defina GEMINI_API_KEY antes de rodar com --llm."
        )
    next_ed = int(world["mundo"]["edicao_atual"]) + 1
    next_iso = (date.fromisoformat(world["mundo"]["data_iso_ficcional_atual"]) + timedelta(days=1)).isoformat()
    prompt = {
        "instrucao": (
            "Gere o JSON da próxima edição da Gazeta do Bixiga no formato {numero, eventos, edicao}. "
            "Use apenas IDs reais existentes de npcs, locais, artefatos e cartas. "
            "Não importa o dia do mundo real: a edição é sempre +1 dia do mundo inventado (data_iso_ficcional exata). Responda apenas JSON válido."
        ),
        "proxima_edicao": next_ed,
        "proxima_data_iso_ficcional": next_iso,
        "npcs": world["npcs"],
        "locais": world["locais"],
        "artefatos": world["artefatos"],
        "tramas": world["tramas"],
        "cartas_pendentes": [c for c in world["cartas"] if c.get("status") == "pendente"],
        "erros_anteriores": feedback_errors or []
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    body = json.dumps({
        "contents": [{"parts": [{"text": json.dumps(prompt, ensure_ascii=False)}]}],
        "generationConfig": {"responseMimeType": "application/json"}
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    txt = data["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(txt)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Orquestrador de turnos canônicos da Gazeta Autônoma")
    parser.add_argument("--data-dir", default=str(ROOT / "data"))
    parser.add_argument("--validate-proposal", help="Valida uma proposta JSON sem alterar o disco")
    parser.add_argument("--apply", help="Valida e aplica uma proposta JSON ao livro-razão")
    parser.add_argument("--sample-turn", action="store_true", help="Gera proposta coerente offline a partir do estado atual")
    parser.add_argument("--commit", action="store_true", help="Grava o turno gerado (use com --sample-turn ou --llm)")
    parser.add_argument("--llm", action="store_true", help="Chama Gemini API (requer GEMINI_API_KEY) com retentativa guiada pelo validador")
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir)
    world = load_world(data_dir)

    if args.validate_proposal:
        with Path(args.validate_proposal).open("r", encoding="utf-8") as f:
            proposal = json.load(f)
        _, errors = simulate_turn(world, proposal)
        if errors:
            for e in errors:
                print(f"[{e['code']}] {e['message']}")
            return 1
        print(f"Proposta válida para edição {proposal.get('numero')}.")
        return 0

    if args.apply:
        with Path(args.apply).open("r", encoding="utf-8") as f:
            proposal = json.load(f)
        errors = commit_turn(data_dir, proposal)
        if errors:
            for e in errors:
                print(f"[{e['code']}] {e['message']}")
            return 1
        print(f"Edição {proposal.get('numero')} aplicada e validada com sucesso.")
        return 0

    if args.sample_turn:
        proposal = build_sample_turn(world)
        if args.commit:
            errors = commit_turn(data_dir, proposal)
            if errors:
                for e in errors:
                    print(f"[{e['code']}] {e['message']}")
                return 1
            print(f"Edição {proposal['numero']} (sample-turn) gravada com sucesso.")
            return 0
        _, errors = simulate_turn(world, proposal)
        if errors:
            for e in errors:
                print(f"[{e['code']}] {e['message']}")
            return 1
        print(json.dumps(proposal, ensure_ascii=False, indent=2))
        return 0

    if args.llm:
        last_errors: list[dict[str, str]] | None = None
        for attempt in range(1, 4):
            try:
                proposal = call_gemini_turn(world, last_errors)
            except RuntimeError as exc:
                print(str(exc), file=sys.stderr)
                return 2
            _, last_errors = simulate_turn(world, proposal)
            if not last_errors:
                if args.commit:
                    commit_turn(data_dir, proposal)
                    print(f"Edição {proposal.get('numero')} gerada via LLM e gravada na tentativa {attempt}.")
                else:
                    print(json.dumps(proposal, ensure_ascii=False, indent=2))
                return 0
            print(f"Tentativa {attempt} rejeitada pelo validador ({len(last_errors)} erros).", file=sys.stderr)
        for e in last_errors or []:
            print(f"[{e['code']}] {e['message']}", file=sys.stderr)
        return 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
