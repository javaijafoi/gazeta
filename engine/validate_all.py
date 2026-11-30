from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.validator import load_world, validate_state


def main() -> int:
    data_dir = ROOT / "data"
    world = load_world(data_dir)
    errors = validate_state(world)
    if errors:
        print(f"FALHA CANÔNICA: {len(errors)} erro(s) encontrado(s):")
        for e in errors:
            print(f"  - [{e['code']}] {e['message']}")
        return 1

    red = world.get("redacao") or {}
    editores = red.get("editores") or {}
    draft = (red.get("fila") or {}).get("rascunho_pendente")
    fila_msg = f"rascunho Ed. {draft['edicao_numero']:03d} ({draft['autor_id']})" if draft else "fila livre"
    print(
        f"CÂNONE ÍNTEGRO: edição {world['mundo']['edicao_atual']}, "
        f"{len(world['npcs'])} NPCs, {len(world['artefatos'])} artefatos, "
        f"{len(world['locais'])} locais, {len(world['eventos'])} eventos, "
        f"{len(editores)} editores, {fila_msg}, 0 erros."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
