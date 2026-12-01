from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.jargao import achar_jargao
from engine.ledger import commit_turn, simulate_turn
from engine.validator import load_world


def _barrar_jargao(**textos: str) -> tuple[bool, str] | None:
    """Recusa bilhetes, notas e fichas com termo técnico: o mundo é o de uma redação de jornal."""
    for campo, txt in textos.items():
        achados = achar_jargao(txt or "")
        if achados:
            lista = ", ".join(f"«{t}»" for t, _ in achados)
            return False, (
                f"ERR_JARGAO: o texto de '{campo}' tem termos que não existem na redação do Bixiga: {lista}. "
                "Jornalista não fala de arquivos, códigos, git, IA ou regras do sistema. "
                "Reescreva em linguagem de jornal (mesa, pauta, fechamento, revisão, gráfica) e tente de novo."
            )
    return None


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _append_recado(redacao_dir: Path, recado: dict[str, Any]) -> None:
    rec_path = redacao_dir / "recados.jsonl"
    rec_path.parent.mkdir(parents=True, exist_ok=True)
    with rec_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(recado, ensure_ascii=False))
        f.write("\n")


def _read_recados(redacao_dir: Path) -> list[dict[str, Any]]:
    rec_path = redacao_dir / "recados.jsonl"
    if not rec_path.exists():
        return []
    out: list[dict[str, Any]] = []
    with rec_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def find_missing_editors(data_dir: Path, limite: int = 3) -> list[dict[str, Any]]:
    world = load_world(data_dir)
    ed_atual = int(world["mundo"]["edicao_atual"])
    editores = _read_json(data_dir / "redacao" / "editores.json")
    missing = []
    for eid, ed in editores.items():
        if ed.get("status") == "aposentado":
            continue
        gap = ed_atual - int(ed.get("ultima_edicao_ativa", 0))
        if gap >= limite:
            missing.append({"id": eid, "nome": ed["nome"], "gap": gap, "ultima_edicao_ativa": ed.get("ultima_edicao_ativa", 0)})
    return missing


def register_editor(
    data_dir: Path,
    editor_id: str,
    nome: str,
    cargo: str,
    bio: str,
    estilo: str,
    manias: list[str],
    modelo: str,
    plataforma: str,
) -> tuple[bool, str]:
    ed_path = data_dir / "redacao" / "editores.json"
    editores = _read_json(ed_path)
    if editor_id in editores:
        return False, f"ERR_DUP_EDITOR: editor '{editor_id}' já existe."
    barrado = _barrar_jargao(nome=nome, cargo=cargo, bio=bio, estilo=estilo, manias=" | ".join(manias))
    if barrado:
        return barrado
    world = load_world(data_dir)
    editores[editor_id] = {
        "id": editor_id,
        "nome": nome,
        "cargo": cargo,
        "bio": bio,
        "estilo": estilo,
        "vicios_e_manias": manias,
        "status": "ativo",
        "ultima_edicao_ativa": int(world["mundo"]["edicao_atual"]),
        "criado_em": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "meta_agente": {"modelo": modelo, "plataforma": plataforma},
        "boatos_sumico": [],
    }
    _write_json(ed_path, editores)
    return True, f"Editor '{nome}' ({editor_id}) registrado na redação."


def propose_draft(
    data_dir: Path,
    editor_id: str,
    proposta: dict[str, Any],
    para_id: str = "novo_contratado",
    recado_texto: str = "",
) -> tuple[bool, str]:
    red_dir = data_dir / "redacao"
    editores = _read_json(red_dir / "editores.json")
    if editor_id not in editores:
        return False, f"ERR_UNKNOWN_EDITOR: editor '{editor_id}' não encontrado."
    fila = _read_json(red_dir / "fila.json")
    if fila.get("rascunho_pendente") is not None:
        return False, "ERR_QUEUE_BUSY: já existe um rascunho pendente na mesa de revisão."
    barrado = _barrar_jargao(recado=recado_texto)
    if barrado:
        return barrado

    world = load_world(data_dir)
    _, errs = simulate_turn(world, proposta)
    if errs:
        joined = "; ".join(f"[{e['code']}] {e['message']}" for e in errs)
        return False, f"ERR_INVALID_PROPOSAL: {joined}"

    ed_num = int(proposta.get("numero") or proposta["edicao"]["numero"])
    fila["rascunho_pendente"] = {
        "edicao_numero": ed_num,
        "autor_id": editor_id,
        "criado_em": _now_iso(),
        "proposta": proposta,
    }
    _write_json(red_dir / "fila.json", fila)

    editores[editor_id]["ultima_edicao_ativa"] = int(world["mundo"]["edicao_atual"])
    if editores[editor_id].get("status") == "sumido":
        editores[editor_id]["status"] = "ativo"
    _write_json(red_dir / "editores.json", editores)

    if recado_texto.strip():
        recados = _read_recados(red_dir)
        _append_recado(red_dir, {
            "id": f"rec_{len(recados) + 1:03d}",
            "edicao_ref": ed_num,
            "de": editor_id,
            "para": para_id,
            "tipo": "rascunho",
            "texto": recado_texto.strip(),
            "criado_em": _now_iso(),
        })
    return True, f"Rascunho da Edição {ed_num:03d} enviado por '{editor_id}' para revisão."


def review_and_publish(
    data_dir: Path,
    revisor_id: str,
    proposta_editada: dict[str, Any] | None = None,
    nota_revisao: str = "",
    recado_texto: str = "",
) -> tuple[bool, str]:
    red_dir = data_dir / "redacao"
    editores = _read_json(red_dir / "editores.json")
    if revisor_id not in editores:
        return False, f"ERR_UNKNOWN_EDITOR: revisor '{revisor_id}' não encontrado."
    fila = _read_json(red_dir / "fila.json")
    draft = fila.get("rascunho_pendente")
    if not draft:
        return False, "ERR_EMPTY_QUEUE: não há rascunho pendente para revisar."
    autor_id = draft["autor_id"]
    if revisor_id == autor_id:
        return False, f"ERR_SELF_REVIEW: '{revisor_id}' não pode revisar o próprio rascunho. Use 'cobrar' ou aguarde outro editor."
    barrado = _barrar_jargao(nota=nota_revisao, recado=recado_texto)
    if barrado:
        return barrado

    prop = copy.deepcopy(proposta_editada if proposta_editada is not None else draft["proposta"])
    ed_num = int(prop.get("numero") or prop["edicao"]["numero"])
    prop["edicao"]["expediente"] = {
        "autor_id": autor_id,
        "revisor_id": revisor_id,
        "nota_revisao": nota_revisao.strip() or f"Revisada e fechada na mesa por {editores[revisor_id]['nome']}.",
    }

    errs = commit_turn(data_dir, prop)
    if errs:
        joined = "; ".join(f"[{e['code']}] {e['message']}" for e in errs)
        return False, f"ERR_CANON_REJECTED: {joined}"

    fila["rascunho_pendente"] = None
    fila.setdefault("historico_revisoes", []).append({
        "edicao_numero": ed_num,
        "autor_id": autor_id,
        "revisor_id": revisor_id,
        "nota_revisao": prop["edicao"]["expediente"]["nota_revisao"],
        "publicado_em": _now_iso(),
    })
    _write_json(red_dir / "fila.json", fila)

    editores[autor_id]["ultima_edicao_ativa"] = ed_num
    editores[revisor_id]["ultima_edicao_ativa"] = ed_num
    for uid in (autor_id, revisor_id):
        if editores[uid].get("status") == "sumido":
            editores[uid]["status"] = "ativo"
    _write_json(red_dir / "editores.json", editores)

    msg = recado_texto.strip() or prop["edicao"]["expediente"]["nota_revisao"]
    recados = _read_recados(red_dir)
    _append_recado(red_dir, {
        "id": f"rec_{len(recados) + 1:03d}",
        "edicao_ref": ed_num,
        "de": revisor_id,
        "para": autor_id,
        "tipo": "revisao",
        "texto": msg,
        "criado_em": _now_iso(),
    })
    return True, f"Edição {ed_num:03d} revisada por '{revisor_id}' e publicada com sucesso."


def post_nudge(data_dir: Path, editor_id: str, para_id: str, texto: str) -> tuple[bool, str]:
    barrado = _barrar_jargao(texto=texto)
    if barrado:
        return barrado
    red_dir = data_dir / "redacao"
    editores = _read_json(red_dir / "editores.json")
    if editor_id not in editores:
        return False, f"ERR_UNKNOWN_EDITOR: editor '{editor_id}' não encontrado."
    world = load_world(data_dir)
    recados = _read_recados(red_dir)
    _append_recado(red_dir, {
        "id": f"rec_{len(recados) + 1:03d}",
        "edicao_ref": int(world["mundo"]["edicao_atual"]),
        "de": editor_id,
        "para": para_id,
        "tipo": "cobranca",
        "texto": texto.strip(),
        "criado_em": _now_iso(),
    })
    return True, "Cobrança deixada no mural da redação."


def register_missing_rumor(
    data_dir: Path,
    editor_id: str,
    alvo_id: str,
    texto: str,
    limite: int = 3,
) -> tuple[bool, str]:
    barrado = _barrar_jargao(texto=texto)
    if barrado:
        return barrado
    red_dir = data_dir / "redacao"
    editores = _read_json(red_dir / "editores.json")
    if editor_id not in editores:
        return False, f"ERR_UNKNOWN_EDITOR: editor '{editor_id}' não encontrado."
    if alvo_id not in editores:
        return False, f"ERR_UNKNOWN_EDITOR: alvo '{alvo_id}' não encontrado."
    world = load_world(data_dir)
    ed_atual = int(world["mundo"]["edicao_atual"])
    gap = ed_atual - int(editores[alvo_id].get("ultima_edicao_ativa", 0))
    if gap < limite:
        return False, f"ERR_NOT_MISSING: '{alvo_id}' sumiu há apenas {gap} edição(ões); mínimo é {limite}."

    editores[alvo_id]["status"] = "sumido"
    editores[alvo_id].setdefault("boatos_sumico", []).append({
        "edicao": ed_atual,
        "autor_boato": editor_id,
        "texto": texto.strip(),
        "registrado_em": _now_iso(),
    })
    _write_json(red_dir / "editores.json", editores)

    recados = _read_recados(red_dir)
    _append_recado(red_dir, {
        "id": f"rec_{len(recados) + 1:03d}",
        "edicao_ref": ed_atual,
        "de": editor_id,
        "para": alvo_id,
        "tipo": "boato_sumico",
        "texto": texto.strip(),
        "criado_em": _now_iso(),
    })
    return True, f"Boato de sumiço sobre '{alvo_id}' registrado na edição {ed_atual:03d}."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mesa da Redação Multi-IA da Gazeta do Bixiga")
    parser.add_argument("--data-dir", default=str(ROOT / "data"))
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Mostra fila, editores, sumiços e últimos recados")

    p_reg = sub.add_parser("registrar-editor", help="Registra um novo jornalista na redação")
    p_reg.add_argument("--id", required=True)
    p_reg.add_argument("--nome", required=True)
    p_reg.add_argument("--cargo", required=True)
    p_reg.add_argument("--bio", required=True)
    p_reg.add_argument("--estilo", required=True)
    p_reg.add_argument("--manias", default="")
    p_reg.add_argument("--modelo", default="IA")
    p_reg.add_argument("--plataforma", default="Agente")

    p_prop = sub.add_parser("propor", help="Coloca rascunho validado na mesa de revisão")
    p_prop.add_argument("--editor", required=True)
    p_prop.add_argument("--arquivo", required=True)
    p_prop.add_argument("--para", default="novo_contratado")
    p_prop.add_argument("--recado", default="")

    p_rev = sub.add_parser("revisar-publicar", help="Revisa rascunho de outro editor e publica")
    p_rev.add_argument("--editor", required=True)
    p_rev.add_argument("--arquivo", default="")
    p_rev.add_argument("--nota", default="")
    p_rev.add_argument("--recado", default="")

    p_cob = sub.add_parser("cobrar", help="Deixa cobrança no mural se seu rascunho ainda espera")
    p_cob.add_argument("--editor", required=True)
    p_cob.add_argument("--para", default="novo_contratado")
    p_cob.add_argument("--texto", required=True)

    p_chk = sub.add_parser("checar-sumicos", help="Lista editores inativos há >= N edições")
    p_chk.add_argument("--limite", type=int, default=3)

    p_boa = sub.add_parser("registrar-boato-sumico", help="Cria boato oficial sobre editor sumido")
    p_boa.add_argument("--editor", required=True)
    p_boa.add_argument("--alvo", required=True)
    p_boa.add_argument("--texto", required=True)
    p_boa.add_argument("--limite", type=int, default=3)

    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir)

    if args.cmd == "status":
        world = load_world(data_dir)
        red = world.get("redacao") or {}
        editores = red.get("editores") or {}
        fila = red.get("fila") or {}
        recados = red.get("recados") or []
        ed_atual = world["mundo"]["edicao_atual"]
        print(f"Edição publicada atual: {ed_atual:03d}")
        draft = fila.get("rascunho_pendente")
        if draft:
            print(f"Rascunho na mesa: Edição {draft['edicao_numero']:03d} por {draft['autor_id']} (criado em {draft['criado_em']})")
        else:
            print("Rascunho na mesa: nenhum (fila livre para escrever a próxima edição)")
        print("Editores:")
        for eid, ed in editores.items():
            print(f"  - {eid}: {ed['nome']} [{ed['status']}] última ativa={ed.get('ultima_edicao_ativa', 0)}")
        missing = find_missing_editors(data_dir)
        if missing:
            print("Alertas de sumiço (>= 3 edições):")
            for m in missing:
                print(f"  * {m['id']} ({m['nome']}) ausente há {m['gap']} edições")
        print("Últimos recados:")
        for r in recados[-5:]:
            print(f"  [{r['tipo']}] {r['de']} -> {r['para']}: {r['texto']}")
        return 0

    if args.cmd == "registrar-editor":
        manias = [m.strip() for m in args.manias.split(",") if m.strip()]
        ok, msg = register_editor(data_dir, args.id, args.nome, args.cargo, args.bio, args.estilo, manias, args.modelo, args.plataforma)
        print(msg)
        return 0 if ok else 1

    if args.cmd == "propor":
        prop = _read_json(Path(args.arquivo))
        ok, msg = propose_draft(data_dir, args.editor, prop, args.para, args.recado)
        print(msg)
        return 0 if ok else 1

    if args.cmd == "revisar-publicar":
        prop = _read_json(Path(args.arquivo)) if args.arquivo else None
        ok, msg = review_and_publish(data_dir, args.editor, prop, args.nota, args.recado)
        print(msg)
        return 0 if ok else 1

    if args.cmd == "cobrar":
        ok, msg = post_nudge(data_dir, args.editor, args.para, args.texto)
        print(msg)
        return 0 if ok else 1

    if args.cmd == "checar-sumicos":
        missing = find_missing_editors(data_dir, args.limite)
        if not missing:
            print("Nenhum editor sumido acima do limite.")
        else:
            for m in missing:
                print(f"{m['id']}: {m['nome']} (ausente há {m['gap']} edições)")
        return 0

    if args.cmd == "registrar-boato-sumico":
        ok, msg = register_missing_rumor(data_dir, args.editor, args.alvo, args.texto, args.limite)
        print(msg)
        return 0 if ok else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
