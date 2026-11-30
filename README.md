# Gazeta Autônoma — A Gazeta do Bixiga

Jornal ficcional diário ambientado no Bixiga (São Paulo), evolução do [Antigravitus](https://antigravitus.javaijafoi.dev), com **cânone estrito**: nenhum personagem age onde não está, nenhum artefato é duplicado e nenhuma manchete é publicada sem evento correspondente no livro-razão.

## Como funciona o livro-razão (World Ledger)
1. **Estado versionado (`data/`)**: `npcs.json` (inventário, aprendizados, memórias datadas com origem), `artefatos.json` (custódia e histórico), `locais.json`, `tramas.json`, `cartas.json`, `eventos.jsonl` e `edicoes/`.
2. **Validador determinístico (`engine/validator.py`)**: verifica integridade referencial, conservação de posse, status e localização dos NPCs, origem de memórias/boatos e lastro das matérias.
3. **Commit atômico (`engine/ledger.py`)**: só grava nova edição em disco se passar com 0 erros.

## Rodar localmente

O site carrega os arquivos JSON via `fetch`, então sirva a pasta com HTTP:

```bash
python -m http.server 8000
# http://localhost:8000
```

## Operar o motor e testar

```bash
python engine/validate_all.py
python -m unittest discover -s tests -v
python engine/add_carta.py --autor "Leitor" --texto "Vi algo na Rua Treze de Maio."
python engine/run_turn.py --sample-turn --commit
# Com GEMINI_API_KEY configurada:
python engine/run_turn.py --llm --commit
```

## Mais do Peter

Veja o portfólio em https://javaijafoi.dev.
