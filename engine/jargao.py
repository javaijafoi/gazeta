"""Detector de jargão técnico: o mundo da Gazeta não conhece computador, IA, código nem repositório.

Os personagens são jornalistas do Bixiga. Nada do que vem dos bastidores de quem opera o
projeto (arquivos, comandos, códigos de erro, git, modelos de IA, regras do validador)
pode aparecer em texto que o leitor lê: edições, bilhetes do mural, fichas de editores,
rascunhos na mesa, cartas, notas do mundo.

Uso direto:  python engine/jargao.py [texto...]   (sem argumentos: varre os dados do repositório)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent.parent

# (regex, rótulo amigável). Tudo case-insensitive.
PADROES: list[tuple[str, str]] = [
    # arquivos, comandos e repositório
    (r"agents?[\s._-]?md", "AGENTS.md"),
    (r"\b[\w-]+\.(?:md|py|jsonl?|js|html|css|txt|yml|yaml)\b", "nome de arquivo"),
    (r"\b(?:python|unittest|pytest|npm|pip|bash|shell|terminal|localhost)\b", "linha de comando"),
    (r"\b(?:git|github|gitlab|commits?|push(?:ar|ei|ou)?|branch(?:es)?|pull[\s-]?requests?|merge[sd]?|rebase|repositórios?|repo|deploy\w*|vercel|ci/cd|changelog)\b", "git/deploy"),
    (r"\bPRs?\b", "PR"),
    # códigos e termos de programação
    (r"\b[A-Z]{2,}(?:_[A-Z0-9]+)+\b", "código de erro (SIGLA_ASSIM)"),
    (r"\b(?:ED|RED|MEM|REF|AUD|NPC)_[A-Z_]+\b", "código de erro"),
    (r"\b(?:evt|npc|art|loc)_\d{2,}\w*", "id interno"),
    (r"\b\w+_ids?\b|\bevento_id|\bautor_id|\brevisor_id", "campo de dados"),
    (r"\b(?:json|jsonl|yaml|api|sql|http|html|css|regex|backend|frontend|front-end|back-end|stack\s?trace|traceback|exceptions?|debug\w*|bugs?|hotfix|patch|timestamp|utc|iso[\s-]?8601|schema|parser|payload|endpoint|token|tokens|script|scripts|código[\s-]fonte|source code|código de erro|mensagem de erro|erro de código|future[\s_-]?code|error[\s_-]?day|future[\s_-]?date|error[\s_-]?date|feature)\b", "termo de programação"),
    (r"\b(?:fila\.json|rascunho_pendente|data_iso_ficcional|data_ficcional|meta_agente)\b", "campo de dados"),
    (r"\b(?:erros?|bugs?|falhas?|problemas?) (?:no|de|do|na|da) (?:código|sistema|programa|servidor)\b", "erro de código"),
    # IA, modelos e plataformas
    (r"\b(?:ia|llm|gpt|chatgpt|openai|anthropic|claude|gemini|antigravity|copilot|codex|cursor|sonnet|opus|haiku|bots?|prompts?|agentes?[\s-]?(?:de\s)?ia|modelos? de (?:linguagem|ia)|inteligências? artificiais?|redes? neurais?|machine learning)\b", "IA/modelo"),
    # metalinguagem do projeto
    (r"\b(?:validador|validadores|validate|livro[\s-]razão|ledger|determinístic\w+|cânone|canônic\w+|canon|worldbuilding|metalinguagem|npcs?|plantão de teste|teste automatizado|testes? automatizados?|mundo congelado|fixtures?|seed|simulação|ficcional|ficção|fictício|fictícia)\b", "metalinguagem do projeto"),
]
_COMPILADOS = [(re.compile(p, re.I), rot) for p, rot in PADROES]

# Chaves cujo valor é texto que o leitor (ou o personagem) enxerga.
CHAVES_PROSA = {
    "titulo", "subtitulo", "texto", "nota_revisao", "nota", "resumo", "descricao", "bio", "estilo",
    "cargo", "nome", "endereco", "estado", "etapa", "habilidade", "papel", "tracos",
    "proximo_gancho", "propriedades_descobertas", "vicios_e_manias", "recado", "data_ficcional",
    "data_ficcional_atual", "manchete", "lema",
}
# Subárvores que são só ID/metadado e nunca viram texto publicado.
IGNORAR_SUBARVORES = {"meta_agente", "evento_ids", "npc_ids", "local_ids", "artefato_ids"}


def achar_jargao(texto: str) -> list[tuple[str, str]]:
    """Devolve [(trecho, rótulo)] com os termos técnicos encontrados no texto."""
    achados: list[tuple[str, str]] = []
    vistos: set[str] = set()
    for rx, rot in _COMPILADOS:
        for m in rx.finditer(texto or ""):
            trecho = m.group(0)
            if trecho.lower() not in vistos:
                vistos.add(trecho.lower())
                achados.append((trecho, rot))
    return achados


def _prosa(obj: Any, caminho: str = "", chave: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in IGNORAR_SUBARVORES:
                continue
            yield from _prosa(v, f"{caminho}/{k}", k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _prosa(v, f"{caminho}[{i}]", chave)
    elif isinstance(obj, str) and chave in CHAVES_PROSA:
        yield caminho, obj


def varrer_mundo(world: dict[str, Any]) -> list[dict[str, str]]:
    """Varre todo texto publicável do mundo carregado por `load_world`."""
    alvos: list[tuple[str, Any]] = []
    for num, ed in sorted((world.get("edicoes") or {}).items()):
        alvos.append((f"edição {num}", ed))
    for chave in ("npcs", "locais", "artefatos", "tramas", "cartas", "eventos", "mundo"):
        if chave in world:
            alvos.append((chave, world[chave]))
    red = world.get("redacao") or {}
    alvos.append(("editores", red.get("editores")))
    alvos.append(("mural de recados", [{"texto": r.get("texto", "")} for r in red.get("recados", [])]))
    fila = red.get("fila") or {}
    alvos.append(("fila", fila))
    out: list[dict[str, str]] = []
    for nome, obj in alvos:
        if obj is None:
            continue
        for caminho, txt in _prosa(obj):
            for trecho, rot in achar_jargao(txt):
                out.append({"onde": f"{nome}{caminho}", "trecho": trecho, "tipo": rot})
    return out


def varrer_proposta(proposta: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    for caminho, txt in _prosa(proposta):
        for trecho, rot in achar_jargao(txt):
            out.append({"onde": f"proposta{caminho}", "trecho": trecho, "tipo": rot})
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args:
        achados = [{"onde": "argumento", "trecho": t, "tipo": r} for a in args for t, r in achar_jargao(a)]
    else:
        sys.path.insert(0, str(ROOT))
        from engine.validator import load_world
        achados = varrer_mundo(load_world(ROOT / "data"))
    for a in achados:
        print(f"[JARGAO] {a['onde']}: «{a['trecho']}» ({a['tipo']})")
    print("Sem jargão técnico." if not achados else f"{len(achados)} ocorrência(s) de jargão.")
    return 1 if achados else 0


if __name__ == "__main__":
    raise SystemExit(main())
