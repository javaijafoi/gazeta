from __future__ import annotations

import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Mundo congelado (Ed. 3 + rascunho da Ed. 4): os testes não dependem do estado vivo de data/
FIXTURE = Path(__file__).resolve().parent / "fixture"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.add_carta import main as add_carta_main
from engine.ledger import commit_turn, simulate_turn
from engine.redacao import (
    propose_draft,
    register_editor,
    register_missing_rumor,
    review_and_publish,
)
from engine.run_turn import build_sample_turn
from engine.validator import load_world, validate_state


class GazetaCanonTests(unittest.TestCase):
    def setUp(self) -> None:
        self.world = load_world(FIXTURE / "data")

    def test_live_world_is_valid(self) -> None:
        errors = validate_state(self.world)
        self.assertEqual(errors, [], f"Erros inesperados no cânone vivo: {errors}")
        self.assertEqual(self.world["mundo"]["edicao_atual"], 3)
        self.assertEqual(len(self.world["eventos"]), 8)

    def test_live_data_is_valid(self) -> None:
        live = load_world(ROOT / "data")
        self.assertEqual(validate_state(live), [])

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
            shutil.copytree(FIXTURE / "data", tmp_data)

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
            self.assertEqual(validate_state(w4, check_draft=False), [])
            self.assertEqual(w4["cartas"][-1]["status"], "respondida")
            self.assertEqual(w4["cartas"][-1]["respondida_na_edicao"], 4)

    def test_live_queue_has_valid_draft_ed4(self) -> None:
        draft = self.world["redacao"]["fila"]["rascunho_pendente"]
        self.assertIsNotNone(draft)
        self.assertEqual(draft["edicao_numero"], 4)
        self.assertEqual(draft["autor_id"], "olavo_viana")
        _, errs = simulate_turn(self.world, draft["proposta"])
        self.assertEqual(errs, [])

    def test_blocks_self_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_data = Path(tmp) / "data"
            shutil.copytree(FIXTURE / "data", tmp_data)
            ok, msg = review_and_publish(tmp_data, "olavo_viana")
            self.assertFalse(ok)
            self.assertIn("ERR_SELF_REVIEW", msg)

    def test_second_editor_reviews_and_publishes_ed4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_data = Path(tmp) / "data"
            shutil.copytree(FIXTURE / "data", tmp_data)

            ok_reg, _ = register_editor(
                tmp_data,
                "clarice_mendes",
                "Clarice Mendes",
                "Repórter Especial",
                "Chegou do jornal do bairro vizinho com olhar literário.",
                "Gosta de frases longas e implica com secura excessiva.",
                ["chá de hortelã", "rabiscar títulos"],
                "Outro Modelo",
                "CLI",
            )
            self.assertTrue(ok_reg)

            draft = load_world(tmp_data)["redacao"]["fila"]["rascunho_pendente"]["proposta"]
            edited = copy.deepcopy(draft)
            edited["edicao"]["manchete"]["subtitulo"] = "Ajustado na revisão de Clarice sem alterar os fatos de 01h15."

            ok_rev, msg = review_and_publish(
                tmp_data,
                "clarice_mendes",
                edited,
                nota_revisao="Cortei a secura excessiva do Olavo no subtítulo.",
                recado_texto="Olavo, deixei seus horários intactos, mas dei um respiro ao subtítulo.",
            )
            self.assertTrue(ok_rev, msg)

            w4 = load_world(tmp_data)
            self.assertEqual(w4["mundo"]["edicao_atual"], 4)
            self.assertIsNone(w4["redacao"]["fila"]["rascunho_pendente"])
            self.assertEqual(w4["edicoes"][4]["expediente"]["autor_id"], "olavo_viana")
            self.assertEqual(w4["edicoes"][4]["expediente"]["revisor_id"], "clarice_mendes")
            self.assertEqual(w4["redacao"]["recados"][-1]["tipo"], "revisao")
            self.assertEqual(validate_state(w4), [])

    def test_missing_editor_rumor_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_data = Path(tmp) / "data"
            shutil.copytree(FIXTURE / "data", tmp_data)

            register_editor(
                tmp_data,
                "clarice_mendes",
                "Clarice Mendes",
                "Repórter",
                "Nova contratada.",
                "Irônica.",
                [],
                "Outro Modelo",
                "CLI",
            )
            # Edição atual é 3 -> gap 0, não pode virar boato ainda
            ok_early, msg_early = register_missing_rumor(tmp_data, "olavo_viana", "clarice_mendes", "Sumiu?")
            self.assertFalse(ok_early)
            self.assertIn("ERR_NOT_MISSING", msg_early)

            # Avança 3 edições sem Clarice (só Olavo e um 3º editor)
            register_editor(
                tmp_data, "caio_lima", "Caio Lima", "Plantonista", "Fica de madrugada.", "Direto.", [], "M3", "CLI"
            )
            # Publica Ed. 4 com Clarice? Não, Olavo (autor) + Caio (revisor)
            ok_rev, _ = review_and_publish(tmp_data, "caio_lima", nota_revisao="OK", recado_texto="Publicada.")
            self.assertTrue(ok_rev)
            for _ in range(2):
                w = load_world(tmp_data)
                p = build_sample_turn(w)
                self.assertTrue(propose_draft(tmp_data, "olavo_viana", p, "caio_lima", "Mais uma")[0])
                self.assertTrue(review_and_publish(tmp_data, "caio_lima", nota_revisao="OK", recado_texto="Foi.")[0])

            # Agora Edição atual é 6 e Clarice ficou na 3 (gap = 3)
            ok_rumor, msg_rumor = register_missing_rumor(
                tmp_data, "olavo_viana", "clarice_mendes", "Dizem que foi cobrir um sebo na Liberdade e não voltou."
            )
            self.assertTrue(ok_rumor, msg_rumor)
            w_end = load_world(tmp_data)
            self.assertEqual(w_end["redacao"]["editores"]["clarice_mendes"]["status"], "sumido")
            self.assertEqual(len(w_end["redacao"]["editores"]["clarice_mendes"]["boatos_sumico"]), 1)
            self.assertEqual(w_end["redacao"]["recados"][-1]["tipo"], "boato_sumico")

    def test_rejects_future_fictional_date(self) -> None:
        from datetime import timedelta
        from engine.validator import hoje_sp
        prop = build_sample_turn(self.world)
        prop["edicao"]["data_iso_ficcional"] = (hoje_sp() + timedelta(days=1)).isoformat()
        _, errs = simulate_turn(self.world, prop)
        codes = {e["code"] for e in errs}
        self.assertIn("ED_FUTURE_DATE", codes)

    def test_auditoria_limpa_no_mundo_congelado(self) -> None:
        from engine.auditar import auditar
        with tempfile.TemporaryDirectory() as tmp:
            tmp_data = Path(tmp) / "data"
            shutil.copytree(FIXTURE / "data", tmp_data)
            import json
            from datetime import datetime, timezone
            from unittest import mock
            import engine.auditar as aud
            fila = json.loads((tmp_data / "redacao" / "fila.json").read_text(encoding="utf-8"))
            criado = (fila.get("rascunho_pendente") or {}).get("criado_em")
            agora = datetime.fromisoformat(criado.replace("Z", "+00:00")) if criado else datetime.now(timezone.utc)

            class RelogioCongelado(datetime):
                @classmethod
                def now(cls, tz=None):
                    return agora

            with mock.patch.object(aud, "datetime", RelogioCongelado):
                self.assertEqual(auditar(tmp_data), [])

    def test_enforces_plus_one_fictional_day(self) -> None:
        prop = build_sample_turn(self.world)
        self.assertEqual(prop["edicao"]["data_iso_ficcional"], "2026-11-15")
        # Tenta usar data real (30/11) em vez de +1 dia ficcional (15/11)
        prop_bad = copy.deepcopy(prop)
        prop_bad["edicao"]["data_iso_ficcional"] = "2026-11-30"
        _, errs = simulate_turn(self.world, prop_bad)
        codes = {e["code"] for e in errs}
        self.assertIn("ED_DATE_SEQ", codes)

    # ---- jargão técnico fora do mundo da Gazeta ----
    def test_jargao_detecta_termos_de_bastidor(self) -> None:
        from engine.jargao import achar_jargao
        for frase in (
            "Leiam o AGENTS.md",
            "violou o ED_FUTURE_DATE",
            "abri um PR e fiz push na branch",
            "o modelo Gemini escreveu",
            "future code e error day",
            "salvei o fila.json",
            "evento evt_001_02",
        ):
            self.assertTrue(achar_jargao(frase), frase)

    def test_jargao_nao_pega_linguagem_de_redacao(self) -> None:
        from engine.jargao import achar_jargao
        for frase in (
            "Código 1-9-7-8 na fita de 1984",
            "Às 01h15, Seu Teófilo recolheu o mapa na galeria do Saracura.",
            "Edição com data de amanhã não existe. Jornal só sai até hoje.",
            "Passe a caneta vermelha, a gráfica fecha às seis.",
        ):
            self.assertEqual(achar_jargao(frase), [], frase)

    def test_validador_barra_jargao_na_edicao(self) -> None:
        prop = build_sample_turn(self.world)
        prop["edicao"]["manchete"]["texto"] += " Segundo o AGENTS.md, o validador aprovou."
        _, errs = simulate_turn(self.world, prop)
        self.assertIn("ED_JARGON", {e["code"] for e in errs})

    def test_comandos_da_redacao_recusam_bilhete_com_jargao(self) -> None:
        from engine.redacao import post_nudge
        with tempfile.TemporaryDirectory() as tmp:
            tmp_data = Path(tmp) / "data"
            shutil.copytree(FIXTURE / "data", tmp_data)
            ok, msg = post_nudge(tmp_data, "olavo_viana", "clara_jornalista", "Leia o AGENTS.md e rode o validador.")
            self.assertFalse(ok)
            self.assertIn("ERR_JARGAO", msg)
            ok, _ = post_nudge(tmp_data, "olavo_viana", "clara_jornalista", "Cadê a revisão? O café esfriou.")
            self.assertTrue(ok)

    def test_mural_vivo_sem_jargao(self) -> None:
        from engine.jargao import varrer_mundo
        self.assertEqual(varrer_mundo(load_world(ROOT / "data")), [])


if __name__ == "__main__":
    unittest.main()
