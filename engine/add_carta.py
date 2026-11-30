from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Adiciona uma carta do leitor à fila canônica da Gazeta.")
    parser.add_argument("--data-dir", default=str(ROOT / "data"))
    parser.add_argument("--autor", required=True)
    parser.add_argument("--texto", required=True)
    args = parser.parse_args(argv)

    cartas_path = Path(args.data_dir) / "cartas.json"
    with cartas_path.open("r", encoding="utf-8") as f:
        cartas = json.load(f)

    next_idx = len(cartas) + 1
    cid = f"carta_{next_idx:03d}"
    cartas.append({
        "id": cid,
        "autor": args.autor.strip(),
        "texto": args.texto.strip(),
        "recebida_em": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "status": "pendente",
        "respondida_na_edicao": None,
        "evento_id": None
    })

    with cartas_path.open("w", encoding="utf-8") as f:
        json.dump(cartas, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"Carta registrada: {cid}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
