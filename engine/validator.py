from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any

ABSENT_STATUSES = {"sumido", "detido", "viajando", "morto"}
VALID_STATUSES = {"ativo", "ocupado", "sumido", "detido", "viajando", "morto"}
VALID_TRAMA_STATUSES = {"aberta", "escalando", "resolvida", "arquivada"}


def hoje_sp() -> date:
    """Dia de hoje no mundo real (São Paulo): teto da data ficcional."""
    try:
        return datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    except Exception:
        return (datetime.utcnow() - timedelta(hours=3)).date()


def _read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    items: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


def load_world(data_dir: str | Path) -> dict[str, Any]:
    root = Path(data_dir)
    indice = _read_json(root / "edicoes" / "indice.json")
    edicoes: dict[int, dict[str, Any]] = {}
    for meta in indice.get("edicoes", []):
        num = int(meta["numero"])
        arq = meta["arquivo"]
        ed_path = root / "edicoes" / arq
        if ed_path.exists():
            edicoes[num] = _read_json(ed_path)

    redacao_dir = root / "redacao"
    redacao: dict[str, Any] = {}
    if redacao_dir.exists():
        ed_file = redacao_dir / "editores.json"
        fila_file = redacao_dir / "fila.json"
        rec_file = redacao_dir / "recados.jsonl"
        if ed_file.exists():
            redacao["editores"] = _read_json(ed_file)
        if fila_file.exists():
            redacao["fila"] = _read_json(fila_file)
        redacao["recados"] = _read_jsonl(rec_file)

    return {
        "mundo": _read_json(root / "mundo.json"),
        "locais": _read_json(root / "locais.json"),
        "npcs": _read_json(root / "npcs.json"),
        "artefatos": _read_json(root / "artefatos.json"),
        "tramas": _read_json(root / "tramas.json"),
        "cartas": _read_json(root / "cartas.json"),
        "eventos": _read_jsonl(root / "eventos.jsonl"),
        "indice": indice,
        "edicoes": edicoes,
        "redacao": redacao,
    }


def _err(errors: list[dict[str, str]], code: str, message: str) -> None:
    errors.append({"code": code, "message": message})


def validate_state(world: dict[str, Any], check_draft: bool = True) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    mundo = world["mundo"]
    locais = world["locais"]
    npcs = world["npcs"]
    artefatos = world["artefatos"]
    tramas = world["tramas"]
    cartas = world["cartas"]
    eventos = world["eventos"]
    indice = world["indice"]
    edicoes = world["edicoes"]

    local_ids = set(locais.keys())
    npc_ids = set(npcs.keys())
    art_ids = set(artefatos.keys())
    carta_ids = {c["id"] for c in cartas}

    # 1. Log de eventos (eventos.jsonl)
    eventos_by_id: dict[str, dict[str, Any]] = {}
    last_ed = 0
    for idx, ev in enumerate(eventos):
        eid = ev.get("id")
        if not eid:
            _err(errors, "LOG_NO_ID", f"Evento na linha {idx + 1} sem 'id'.")
            continue
        if eid in eventos_by_id:
            _err(errors, "LOG_DUP_EVT", f"Evento duplicado: '{eid}'.")
        eventos_by_id[eid] = ev

        ed = ev.get("edicao")
        if not isinstance(ed, int) or ed < 1:
            _err(errors, "LOG_BAD_ED", f"Evento '{eid}' com edição inválida: {ed!r}.")
        elif ed < last_ed:
            _err(errors, "LOG_ORDER", f"Evento '{eid}' (ed {ed}) fora de ordem após ed {last_ed}.")
        else:
            last_ed = ed

        loc_id = ev.get("local_id")
        if loc_id not in local_ids:
            _err(errors, "REF_EVT_LOCAL", f"Evento '{eid}' referencia local inexistente '{loc_id}'.")

        parts = ev.get("participantes", [])
        if not parts:
            _err(errors, "LOG_NO_PARTS", f"Evento '{eid}' sem participantes.")
        for pid in parts:
            if pid not in npc_ids:
                _err(errors, "REF_EVT_NPC", f"Evento '{eid}' referencia NPC inexistente '{pid}'.")

    # 2. Mundo e índice de edições
    ed_metas = indice.get("edicoes", [])
    max_indice = max((int(m["numero"]) for m in ed_metas), default=0)
    if mundo.get("edicao_atual") != max_indice:
        _err(
            errors,
            "LOG_WORLD_ED",
            f"mundo.edicao_atual={mundo.get('edicao_atual')} difere do índice ({max_indice}).",
        )

    for meta in ed_metas:
        num = int(meta["numero"])
        if num not in edicoes:
            _err(errors, "ED_MISSING_FILE", f"Edição {num} listada no índice não tem arquivo carregado.")

    # 3. Locais
    for lid, loc in locais.items():
        for viz in loc.get("conexoes", []):
            if viz not in local_ids:
                _err(errors, "REF_LOCAL_CONN", f"Local '{lid}' aponta para conexão inexistente '{viz}'.")

    # 4. Artefatos e conservação de posse
    inv_owners: dict[str, list[str]] = {}
    for nid, npc in npcs.items():
        if npc.get("local_atual") not in local_ids:
            _err(errors, "REF_NPC_LOCAL", f"NPC '{nid}' está em local inexistente '{npc.get('local_atual')}'.")
        st = npc.get("status")
        if st not in VALID_STATUSES:
            _err(errors, "NPC_BAD_STATUS", f"NPC '{nid}' com status inválido '{st}'.")
        for aid in npc.get("inventario", []):
            if aid not in art_ids:
                _err(errors, "REF_NPC_INV", f"NPC '{nid}' carrega artefato inexistente '{aid}'.")
            else:
                inv_owners.setdefault(aid, []).append(nid)
        for rel_id in npc.get("relacoes", {}).keys():
            if rel_id not in npc_ids:
                _err(errors, "REF_NPC_REL", f"NPC '{nid}' tem relação com NPC inexistente '{rel_id}'.")

    for aid, art in artefatos.items():
        holders = inv_owners.get(aid, [])
        if len(holders) > 1:
            _err(errors, "ART_DUP_INV", f"Artefato '{aid}' duplicado no inventário de {holders}.")
        ptipo = art.get("posse_tipo")
        pid = art.get("posse_id")
        if ptipo == "npc":
            if pid not in npc_ids:
                _err(errors, "REF_ART_NPC", f"Artefato '{aid}' aponta para dono inexistente '{pid}'.")
            elif holders != [pid]:
                _err(
                    errors,
                    "ART_CUSTODY_MISMATCH",
                    f"Artefato '{aid}' indica posse npc:{pid}, mas está nos inventários {holders}.",
                )
        elif ptipo == "local":
            if pid not in local_ids:
                _err(errors, "REF_ART_LOCAL", f"Artefato '{aid}' aponta para local inexistente '{pid}'.")
            if holders:
                _err(
                    errors,
                    "ART_CUSTODY_MISMATCH",
                    f"Artefato '{aid}' indica posse local:{pid}, mas aparece em inventários {holders}.",
                )
        else:
            _err(errors, "ART_BAD_POSSE", f"Artefato '{aid}' com posse_tipo inválido '{ptipo}'.")

        hist = art.get("historico", [])
        if hist:
            last_dest = hist[-1].get("para")
            expected = f"{ptipo}:{pid}"
            if last_dest != expected:
                _err(
                    errors,
                    "ART_HIST_MISMATCH",
                    f"Último histórico de '{aid}' ({last_dest}) difere da posse atual ({expected}).",
                )
            for h in hist:
                hev = h.get("evento_id")
                if hev != "passado_inicial" and hev not in eventos_by_id:
                    _err(errors, "REF_ART_HIST_EVT", f"Histórico de '{aid}' cita evento inexistente '{hev}'.")

    # 5. Memórias e aprendizados rastreáveis
    npc_known_facts: dict[str, list[dict[str, Any]]] = {nid: [] for nid in npc_ids}
    for nid, npc in npcs.items():
        for entry in npc.get("memoria", []) + npc.get("aprendizados", []):
            npc_known_facts[nid].append(entry)

    for nid, npc in npcs.items():
        for kind, lst in (("memoria", npc.get("memoria", [])), ("aprendizados", npc.get("aprendizados", []))):
            for entry in lst:
                origem = entry.get("origem", "")
                if origem == "passado_inicial":
                    continue
                ev_id = entry.get("evento_id")
                ed = entry.get("edicao")
                if ev_id not in eventos_by_id:
                    _err(errors, "MEM_MISSING_EVT", f"{kind} de '{nid}' cita evento inexistente '{ev_id}'.")
                    continue
                ev = eventos_by_id[ev_id]
                if ev.get("edicao") != ed:
                    _err(
                        errors,
                        "MEM_ED_MISMATCH",
                        f"{kind} de '{nid}' diz edicao={ed}, mas '{ev_id}' é da edicao={ev.get('edicao')}.",
                    )
                if origem in ("presenciou", "executou"):
                    if nid not in ev.get("participantes", []):
                        _err(
                            errors,
                            "MEM_NOT_PARTICIPANT",
                            f"{kind} de '{nid}' afirma '{origem}' em '{ev_id}', mas NPC não participou.",
                        )
                elif origem.startswith("ouviu_de:"):
                    src = origem.split(":", 1)[1]
                    if src not in npc_ids:
                        _err(errors, "MEM_BAD_SOURCE", f"{kind} de '{nid}' ouviu de NPC inexistente '{src}'.")
                    else:
                        src_in_evt = src in ev.get("participantes", [])
                        fkey = entry.get("fato_chave")
                        src_knew = any(
                            (e.get("edicao", 0) <= ed) and (
                                (fkey and e.get("fato_chave") == fkey) or e.get("evento_id") == ev_id
                            )
                            for e in npc_known_facts[src]
                        )
                        if not (src_in_evt or src_knew):
                            _err(
                                errors,
                                "MEM_UNGROUNDED_RUMOR",
                                f"{kind} de '{nid}' diz ouviu_de:{src} em '{ev_id}', mas '{src}' não presenciou nem tinha o fato.",
                            )
                else:
                    _err(errors, "MEM_BAD_ORIGIN", f"{kind} de '{nid}' com origem inválida '{origem}'.")

    # 6. Tramas e cartas
    for tid, tr in tramas.items():
        if tr.get("status") not in VALID_TRAMA_STATUSES:
            _err(errors, "TRAMA_STATUS", f"Trama '{tid}' com status inválido '{tr.get('status')}'.")
        for nid in tr.get("npcs_envolvidos", []):
            if nid not in npc_ids:
                _err(errors, "REF_TRAMA_NPC", f"Trama '{tid}' cita NPC inexistente '{nid}'.")
        for aid in tr.get("artefatos_chave", []):
            if aid not in art_ids:
                _err(errors, "REF_TRAMA_ART", f"Trama '{tid}' cita artefato inexistente '{aid}'.")
        for ev_id in tr.get("eventos_chave", []):
            if ev_id not in eventos_by_id:
                _err(errors, "REF_TRAMA_EVT", f"Trama '{tid}' cita evento inexistente '{ev_id}'.")

    for carta in cartas:
        resp_ed = carta.get("respondida_na_edicao")
        if carta.get("status") == "respondida" and resp_ed not in edicoes:
            _err(errors, "REF_CARTA_ED", f"Carta '{carta['id']}' diz respondida na edição {resp_ed}, que não existe.")

    # 7. Edições (regra Nada Inventado + avanço estrito de +1 dia ficcional)
    prev_iso_date: date | None = None
    prev_num: int | None = None
    latest_iso_str: str | None = None
    for num, ed in sorted(edicoes.items()):
        iso_str = ed.get("data_iso_ficcional")
        if not iso_str:
            _err(errors, "ED_DATE_SEQ", f"Edição {num} sem 'data_iso_ficcional' (YYYY-MM-DD).")
        else:
            try:
                cur_date = date.fromisoformat(iso_str)
            except ValueError:
                _err(errors, "ED_DATE_SEQ", f"Edição {num} com 'data_iso_ficcional' inválida: {iso_str!r}.")
                cur_date = None
            if cur_date is not None:
                if cur_date > hoje_sp():
                    _err(
                        errors,
                        "ED_FUTURE_DATE",
                        f"Edição {num} usa data ficcional {cur_date.isoformat()}, depois de hoje ({hoje_sp().isoformat()}). O jornal nunca publica o futuro.",
                    )
                if prev_iso_date is not None and prev_num is not None:
                    expected = prev_iso_date + timedelta(days=1)
                    if cur_date != expected:
                        _err(
                            errors,
                            "ED_DATE_SEQ",
                            f"Edição {num} usa data ficcional {cur_date.isoformat()}, mas deve ser exatamente {expected.isoformat()} (+1 dia após edição {prev_num}).",
                        )
                prev_iso_date = cur_date
                prev_num = num
                latest_iso_str = iso_str

        blocos: list[tuple[str, dict[str, Any]]] = []
        if ed.get("manchete"):
            blocos.append(("manchete", ed["manchete"]))
        for i, n in enumerate(ed.get("notas", [])):
            blocos.append((f"notas[{i}]", n))
        if ed.get("coluna_radio"):
            blocos.append(("coluna_radio", ed["coluna_radio"]))
        for i, c in enumerate(ed.get("classificados", [])):
            blocos.append((f"classificados[{i}]", c))
        for i, r in enumerate(ed.get("respostas_cartas", [])):
            blocos.append((f"respostas_cartas[{i}]", r))
            cid = r.get("carta_id")
            if cid not in carta_ids:
                _err(errors, "REF_ED_CARTA", f"Edição {num} resposta cita carta inexistente '{cid}'.")

        for bname, bloco in blocos:
            ev_ids = bloco.get("evento_ids", [])
            if not ev_ids:
                _err(errors, "ED_NO_EVIDENCE", f"Edição {num} ({bname}) não cita evento_ids de lastro.")
            for eid in ev_ids:
                if eid not in eventos_by_id:
                    _err(errors, "ED_MISSING_EVT", f"Edição {num} ({bname}) cita evento inexistente '{eid}'.")
                elif eventos_by_id[eid].get("edicao", 9999) > num:
                    _err(errors, "ED_FUTURE_EVT", f"Edição {num} ({bname}) cita evento futuro '{eid}'.")
            for nid in bloco.get("npc_ids", []):
                if nid not in npc_ids:
                    _err(errors, "REF_ED_NPC", f"Edição {num} ({bname}) cita NPC inexistente '{nid}'.")
            for aid in bloco.get("artefato_ids", []):
                if aid not in art_ids:
                    _err(errors, "REF_ED_ART", f"Edição {num} ({bname}) cita artefato inexistente '{aid}'.")
            for lid in bloco.get("local_ids", []):
                if lid not in local_ids:
                    _err(errors, "REF_ED_LOCAL", f"Edição {num} ({bname}) cita local inexistente '{lid}'.")

    if latest_iso_str and mundo.get("data_iso_ficcional_atual") != latest_iso_str:
        _err(
            errors,
            "ED_DATE_SEQ",
            f"mundo.data_iso_ficcional_atual={mundo.get('data_iso_ficcional_atual')!r} difere da última edição ({latest_iso_str!r}).",
        )

    # 8. Redação, Expediente e Fila de Revisão
    redacao = world.get("redacao") or {}
    editores = redacao.get("editores") or {}
    editor_ids = set(editores.keys())
    if editores:
        for num, ed in sorted(edicoes.items()):
            exp = ed.get("expediente")
            if exp:
                aid = exp.get("autor_id")
                rid = exp.get("revisor_id")
                if aid not in editor_ids:
                    _err(errors, "RED_REF_EDITOR", f"Edição {num} expediente cita autor inexistente '{aid}'.")
                if rid not in editor_ids:
                    _err(errors, "RED_REF_EDITOR", f"Edição {num} expediente cita revisor inexistente '{rid}'.")
                if aid and rid and aid == rid:
                    _err(errors, "RED_SELF_REVIEW", f"Edição {num} tem o mesmo editor como autor e revisor ('{aid}').")

        for idx, rec in enumerate(redacao.get("recados", [])):
            de_id = rec.get("de")
            para_id = rec.get("para")
            if de_id not in editor_ids:
                _err(errors, "RED_REF_EDITOR", f"Recado {idx + 1} cita remetente inexistente '{de_id}'.")
            if para_id and para_id not in editor_ids and para_id != "novo_contratado":
                _err(errors, "RED_REF_EDITOR", f"Recado {idx + 1} cita destinatário inexistente '{para_id}'.")

        fila = redacao.get("fila") or {}
        draft = fila.get("rascunho_pendente")
        if draft:
            d_autor = draft.get("autor_id")
            if d_autor not in editor_ids:
                _err(errors, "RED_REF_EDITOR", f"Rascunho pendente cita autor inexistente '{d_autor}'.")
            if check_draft and draft.get("proposta"):
                from .ledger import simulate_turn
                _, draft_errs = simulate_turn(world, draft["proposta"])
                for de in draft_errs:
                    _err(errors, "RED_DRAFT_INVALID", f"Rascunho pendente inválido [{de['code']}]: {de['message']}")

    _check_jargao(world, errors)
    return errors


def _check_jargao(world: dict[str, Any], errors: list[dict[str, str]]) -> None:
    """Barra termos técnicos (AGENTS.md, códigos de erro, git, IA...) em qualquer texto publicável."""
    from .jargao import varrer_mundo

    for a in varrer_mundo(world):
        _err(
            errors,
            "ED_JARGON",
            f"Jargão técnico em {a['onde']}: «{a['trecho']}» ({a['tipo']}). "
            "Os personagens são jornalistas do Bixiga e não conhecem isso; reescreva em linguagem de redação.",
        )
