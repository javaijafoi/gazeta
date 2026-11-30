from __future__ import annotations

import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.add_carta import main as add_carta_main
from engine.ledger import commit_turn, simulate_turn
from engine.run_turn import build_sample_turn
from engine.validator import load_world, validate_state


class GazetaCanonTests(unittest.TestCase):
    def setUp(self) -> None:
        self.world = load_world(ROOT / "data")

    def test_live_world_is_valid(self) -> None:
        errors = validate_state(self.world)
        self.assertEqual(errors, [], f"Erros inesperados no cânone vivo: {errors}")
        self.assertEqual(self.world["mundo"]["edicao_atual"], 3)
        self.assertEqual(len(self.world["eventos"]), 8)

    def test_rejects_duplicate_artifact_in_inventories(self) -> None:
        w = copy.deepcopy(self.world)
        w["npcs"]["bia_gazeta"]["inventario"].append("chave_camarim_4")
        codes = {e["code"] for e in validate_state(w)}
        self.assertIn("ART_DUP_INV", codes)

    def test_rejects_artifact_custody_mismatch(self) -> None:
        w = copy.deepcopy(self.world)
        w["artefatos"]["gravador_olimpia"]["posse_tipo"] = "local"
        w["artefatos"]["gravador_olimpia"]["posse_id"] = "redacao_gazeta"
        codes = {e["code"] for e in validate_state(w)}
        self.assertIn("ART_CUSTODY_MISMATCH", codes)

    def test_rejects_absent_npc_acting_onsite(self) -> None:
        prop = build_sample_turn(self.world)
        prop["eventos"][0]["participantes"].append("lucas_iluminador")
        _, errors = simulate_turn(self.world, prop)
        codes = {e["code"] for e in errors}
        self.assertIn("NPC_ABSENT", codes)

    def test_rejects_npc_wrong_location_without_deslocamento(self) -> None:
        prop = build_sample_turn(self.world)
        # zeca_sebo está no sebo_escadaria, não na redacao_gazeta
        prop["eventos"][0]["participantes"].append("zeca_sebo")
        _, errors = simulate_turn(self.world, prop)
        codes = {e["code"] for e in errors}
        self.assertIn("NPC_WRONG_LOCAL", codes)

    def test_rejects_ungrounded_memory_and_fake_participant(self) -> None:
        w = copy.deepcopy(self.world)
        w["npcs"]["zeca_sebo"]["memoria"].append({
            "edicao": 3,
            "evento_id": "evt_999_99",
            "origem": "presenciou",
            "fato_chave": "inexistente",
            "resumo": "Fato inventado."
        })
        w["npcs"]["nono_bar"]["memoria"].append({
            "edicao": 3,
            "evento_id": "evt_003_01",
            "origem": "presenciou",
            "fato_chave": "nao_foi",
            "resumo": "Nono não estava no Teatro Neblina."
        })
        codes = {e["code"] for e in validate_state(w)}
        self.assertIn("MEM_MISSING_EVT", codes)
        self.assertIn("MEM_NOT_PARTICIPANT", codes)

    def test_rejects_ungrounded_rumor(self) -> None:
        w = copy.deepcopy(self.world)
        w["npcs"]["marcos_motoboy"]["memoria"].append({
            "edicao": 3,
            "evento_id": "evt_003_01",
            "origem": "ouviu_de:zeca_sebo",
            "fato_chave": "caderno_1978_aberto",
            "resumo": "Zeca não estava no Teatro Neblina nem sabia disso."
        })
        codes = {e["code"] for e in validate_state(w)}
        self.assertIn("MEM_UNGROUNDED_RUMOR", codes)

    def test_rejects_edition_without_valid_event(self) -> None:
        w = copy.deepcopy(self.world)
        w["edicoes"][3]["notas"][0]["evento_ids"] = ["evt_fake_000"]
        w["edicoes"][3]["classificados"][0]["evento_ids"] = []
        codes = {e["code"] for e in validate_state(w)}
        self.assertIn("ED_MISSING_EVT", codes)
        self.assertIn("ED_NO_EVIDENCE", codes)

    def test_atomic_commit_and_sample_turn_ed4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_data = Path(tmp) / "data"
            shutil.copytree(ROOT / "data", tmp_data)

            # 1. Falha atômica não muda edição no disco
            bad_prop = build_sample_turn(load_world(tmp_data))
            bad_prop["eventos"][0]["participantes"].append("lucas_iluminador")
            errs = commit_turn(tmp_data, bad_prop)
            self.assertTrue(len(errs) > 0)
            self.assertEqual(load_world(tmp_data)["mundo"]["edicao_atual"], 3)

            # 2. Enfileira nova carta e gera Edição 4 coerente
            rc = add_carta_main(["--data-dir", str(tmp_data), "--autor", "Leitor Teste", "--texto", "Ouvi passos na Vila Itororó."])
            self.assertEqual(rc, 0)

            good_prop = build_sample_turn(load_world(tmp_data))
            errs2 = commit_turn(tmp_data, good_prop)
            self.assertEqual(errs2, [])

            w4 = load_world(tmp_data)
            self.assertEqual(w4["mundo"]["edicao_atual"], 4)
            self.assertEqual(validate_state(w4), [])
            self.assertEqual(w4["cartas"][-1]["status"], "respondida")
            self.assertEqual(w4["cartas"][-1]["respondida_na_edicao"], 4)


if __name__ == "__main__":
    unittest.main()
