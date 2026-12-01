from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .validator import ABSENT_STATUSES, load_world, validate_state


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _write_jsonl(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for item in items:
            f.write(json.dumps(item, ensure_ascii=False))
            f.write("\n")


def simulate_turn(world: dict[str, Any], proposal: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, str]]]:
    next_world = copy.deepcopy(world)
    errors: list[dict[str, str]] = []

    ed_obj_in = proposal.get("edicao", {})
    ed_num = int(proposal.get("numero") or ed_obj_in.get("numero", 0))
    expected_ed = int(next_world["mundo"]["edicao_atual"]) + 1
    if ed_num != expected_ed:
        errors.append({
            "code": "TURN_ED_SEQ",
            "message": f"Proposta para edição {ed_num}, mas próxima edição esperada é {expected_ed}."
        })

    npcs = next_world["npcs"]
    locais = next_world["locais"]
    artefatos = next_world["artefatos"]
    tramas = next_world["tramas"]
    cartas_by_id = {c["id"]: c for c in next_world["cartas"]}

    for ev in proposal.get("eventos", []):
        eid = ev.get("id", "<sem-id>")
        ev_ed = int(ev.get("edicao", ed_num))
        if ev_ed != ed_num:
            errors.append({"code": "TURN_EVT_ED", "message": f"Evento '{eid}' tem edição {ev_ed} != {ed_num}."})

        loc_id = ev.get("local_id")
        if loc_id not in locais:
            errors.append({"code": "REF_EVT_LOCAL", "message": f"Evento '{eid}' em local inexistente '{loc_id}'."})

        deltas = ev.get("deltas", [])
        presencial = ev.get("presencial", True)

        # Primeiro aplica deslocamentos e reativações explícitas de status do próprio evento
        for d in deltas:
            tipo = d.get("tipo")
            if tipo == "deslocamento":
                nid = d.get("npc_id")
                dest = d.get("para")
                if nid not in npcs:
                    errors.append({"code": "REF_DELTA_NPC", "message": f"Deslocamento cita NPC inexistente '{nid}'."})
                elif dest not in locais:
                    errors.append({"code": "REF_DELTA_LOCAL", "message": f"Deslocamento cita local inexistente '{dest}'."})
                else:
                    npcs[nid]["local_atual"] = dest
            elif tipo == "atualizar_status":
                nid = d.get("npc_id")
                novo_st = d.get("status")
                if nid in npcs and novo_st not in ABSENT_STATUSES:
                    npcs[nid]["status"] = novo_st

        # Verifica presença e status dos participantes antes de executarem a ação
        for pid in ev.get("participantes", []):
            if pid not in npcs:
                errors.append({"code": "REF_EVT_NPC", "message": f"Participante inexistente '{pid}' em '{eid}'."})
                continue
            npc = npcs[pid]
            if presencial and npc.get("status") in ABSENT_STATUSES:
                errors.append({
                    "code": "NPC_ABSENT",
                    "message": f"NPC '{pid}' está com status '{npc.get('status')}' e não pode agir presencialmente em '{eid}'."
                })
            if presencial and npc.get("local_atual") != loc_id:
                errors.append({
                    "code": "NPC_WRONG_LOCAL",
                    "message": f"NPC '{pid}' está em '{npc.get('local_atual')}', mas evento '{eid}' ocorre em '{loc_id}'."
                })

        # Aplica demais deltas
        for d in deltas:
            tipo = d.get("tipo")
            if tipo in ("deslocamento",):
                continue
            elif tipo == "atualizar_status":
                nid = d.get("npc_id")
                if nid not in npcs:
                    errors.append({"code": "REF_DELTA_NPC", "message": f"Status cita NPC inexistente '{nid}'."})
                else:
                    npcs[nid]["status"] = d["status"]
            elif tipo == "atualizar_humor":
                nid = d.get("npc_id")
                if nid in npcs:
                    npcs[nid]["humor"] = d["humor"]
                else:
                    errors.append({"code": "REF_DELTA_NPC", "message": f"Humor cita NPC inexistente '{nid}'."})
            elif tipo == "transferir_artefato":
                aid = d.get("artefato_id")
                para_tipo = d.get("para_tipo")
                para_id = d.get("para_id")
                if aid not in artefatos:
                    errors.append({"code": "REF_DELTA_ART", "message": f"Transferência de artefato inexistente '{aid}'."})
                    continue
                art = artefatos[aid]
                if art.get("estado") == "destruido":
                    errors.append({"code": "ART_DESTROYED", "message": f"Artefato '{aid}' está destruído e não pode ser transferido."})
                    continue
                de_str = f"{art['posse_tipo']}:{art['posse_id']}"
                if art["posse_tipo"] == "npc" and aid in npcs[art["posse_id"]]["inventario"]:
                    npcs[art["posse_id"]]["inventario"].remove(aid)
                if para_tipo == "npc":
                    if para_id not in npcs:
                        errors.append({"code": "REF_ART_NPC", "message": f"Destino npc:{para_id} inexistente."})
                        continue
                    if aid not in npcs[para_id]["inventario"]:
                        npcs[para_id]["inventario"].append(aid)
                elif para_tipo == "local":
                    if para_id not in locais:
                        errors.append({"code": "REF_ART_LOCAL", "message": f"Destino local:{para_id} inexistente."})
                        continue
                else:
                    errors.append({"code": "ART_BAD_POSSE", "message": f"para_tipo inválido: {para_tipo!r}."})
                    continue
                art["posse_tipo"] = para_tipo
                art["posse_id"] = para_id
                if d.get("novo_estado"):
                    art["estado"] = d["novo_estado"]
                art["historico"].append({
                    "edicao": ed_num,
                    "evento_id": eid,
                    "de": de_str,
                    "para": f"{para_tipo}:{para_id}",
                    "nota": d.get("nota", ev.get("resumo", ""))
                })
            elif tipo == "atualizar_artefato":
                aid = d.get("artefato_id")
                if aid not in artefatos:
                    errors.append({"code": "REF_DELTA_ART", "message": f"Artefato inexistente '{aid}'."})
                else:
                    if d.get("estado"):
                        artefatos[aid]["estado"] = d["estado"]
                    if d.get("nota"):
                        artefatos[aid]["propriedades_descobertas"].append(d["nota"])
            elif tipo == "registrar_memoria":
                nid = d.get("npc_id")
                if nid not in npcs:
                    errors.append({"code": "REF_DELTA_NPC", "message": f"Memória para NPC inexistente '{nid}'."})
                else:
                    npcs[nid]["memoria"].append({
                        "edicao": ed_num,
                        "evento_id": eid,
                        "origem": d.get("origem", "presenciou"),
                        "fato_chave": d.get("fato_chave", ""),
                        "resumo": d["resumo"]
                    })
            elif tipo == "registrar_aprendizado":
                nid = d.get("npc_id")
                if nid not in npcs:
                    errors.append({"code": "REF_DELTA_NPC", "message": f"Aprendizado para NPC inexistente '{nid}'."})
                else:
                    npcs[nid]["aprendizados"].append({
                        "edicao": ed_num,
                        "evento_id": eid,
                        "origem": d.get("origem", "executou"),
                        "fato_chave": d.get("fato_chave", ""),
                        "habilidade": d["habilidade"]
                    })
            elif tipo == "atualizar_relacao":
                nid = d.get("npc_id")
                alvo = d.get("alvo_id")
                if nid in npcs and alvo in npcs:
                    npcs[nid].setdefault("relacoes", {})[alvo] = d["relacao"]
                else:
                    errors.append({"code": "REF_NPC_REL", "message": f"Relação inválida {nid} -> {alvo}."})
            elif tipo == "atualizar_trama":
                tid = d.get("trama_id")
                if tid not in tramas:
                    errors.append({"code": "REF_DELTA_TRAMA", "message": f"Trama inexistente '{tid}'."})
                else:
                    if d.get("status"):
                        tramas[tid]["status"] = d["status"]
                    if d.get("etapa"):
                        tramas[tid]["etapas_concluidas"].append({"edicao": ed_num, "evento_id": eid, "texto": d["etapa"]})
                    if d.get("proximo_gancho") is not None:
                        tramas[tid]["proximo_gancho"] = d["proximo_gancho"]
                    if eid not in tramas[tid]["eventos_chave"]:
                        tramas[tid]["eventos_chave"].append(eid)
            elif tipo == "atualizar_local":
                lid = d.get("local_id")
                if lid not in locais:
                    errors.append({"code": "REF_DELTA_LOCAL", "message": f"Local inexistente '{lid}'."})
                elif d.get("estado"):
                    locais[lid]["estado"] = d["estado"]
            elif tipo == "aplicar_carta":
                cid = d.get("carta_id")
                if cid not in cartas_by_id:
                    errors.append({"code": "REF_DELTA_CARTA", "message": f"Carta inexistente '{cid}'."})
                else:
                    cartas_by_id[cid]["status"] = d.get("status", "respondida")
                    cartas_by_id[cid]["respondida_na_edicao"] = ed_num
                    cartas_by_id[cid]["evento_id"] = eid

        next_world["eventos"].append({
            "id": eid,
            "edicao": ed_num,
            "turno_hora": ev.get("turno_hora", "Madrugada"),
            "local_id": loc_id,
            "participantes": ev.get("participantes", []),
            "resumo": ev.get("resumo", ""),
            "deltas": deltas
        })

    # Registra edição proposta (sempre +1 dia ficcional independente da data real)
    ed_obj = copy.deepcopy(proposal["edicao"])
    ed_obj["numero"] = ed_num
    prev_iso = next_world["mundo"].get("data_iso_ficcional_atual")
    if prev_iso:
        expected_iso = (date.fromisoformat(prev_iso) + timedelta(days=1)).isoformat()
        if not ed_obj.get("data_iso_ficcional"):
            ed_obj["data_iso_ficcional"] = expected_iso
    arq = f"edicao_{ed_num:03d}.json"
    next_world["edicoes"][ed_num] = ed_obj
    next_world["indice"]["edicoes"].append({
        "numero": ed_num,
        "data_ficcional": ed_obj["data_ficcional"],
        "data_iso_ficcional": ed_obj.get("data_iso_ficcional"),
        "arquivo": arq,
        "manchete": ed_obj["manchete"]["titulo"]
    })
    next_world["mundo"]["edicao_atual"] = ed_num
    next_world["mundo"]["data_ficcional_atual"] = ed_obj["data_ficcional"]
    if ed_obj.get("data_iso_ficcional"):
        next_world["mundo"]["data_iso_ficcional_atual"] = ed_obj["data_iso_ficcional"]

    errors.extend(validate_state(next_world, check_draft=False))
    return next_world, errors


def commit_turn(data_dir: str | Path, proposal: dict[str, Any]) -> list[dict[str, str]]:
    root = Path(data_dir)
    world = load_world(root)
    next_world, errors = simulate_turn(world, proposal)
    if errors:
        return errors

    ed_obj_in = proposal.get("edicao", {})
    ed_num = int(proposal.get("numero") or ed_obj_in.get("numero", 0))
    arq = f"edicao_{ed_num:03d}.json"
    _write_json(root / "mundo.json", next_world["mundo"])
    _write_json(root / "locais.json", next_world["locais"])
    _write_json(root / "npcs.json", next_world["npcs"])
    _write_json(root / "artefatos.json", next_world["artefatos"])
    _write_json(root / "tramas.json", next_world["tramas"])
    _write_json(root / "cartas.json", next_world["cartas"])
    _write_jsonl(root / "eventos.jsonl", next_world["eventos"])
    _write_json(root / "edicoes" / "indice.json", next_world["indice"])
    _write_json(root / "edicoes" / arq, next_world["edicoes"][ed_num])
    return []
