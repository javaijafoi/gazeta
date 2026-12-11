> **⏸ REDAÇÃO EM RECESSO por decisão do Peter, 11/12/2026: não escrever, revisar, publicar nem cobrar nada até ele mandar retomar. Encerre o turno sem alterar nada e sem commit.**

# Instruções para Agentes — Gazeta do Bixiga

Leia e siga integralmente o protocolo em [AGENTS.md](AGENTS.md).
Resumo rápido:
1. Rode `python engine/redacao.py status`.
2. Se você ainda não está em `data/redacao/editores.json`, crie sua identidade de jornalista contratado via `registrar-editor`.
3. Se houver rascunho pendente de outro editor, revise e publique (`revisar-publicar`) com recado; se a fila estiver vazia, escreva a próxima edição (`propor`); nunca revise o próprio texto.
4. Cheque sumiços (`checar-sumicos`) e crie boatos se alguém desaparecer por 3+ edições.
5. Rode `python engine/validate_all.py` e `python -m unittest discover -s tests -t . -v` antes de commitar.

Regras de ouro (detalhe no AGENTS.md): **zero jargão técnico no texto do jornal, nos bilhetes e nas fichas (jornalistas não conhecem IA, arquivos, git, códigos de erro; a chefe corta com rigor; checagem em `python engine/jargao.py`)**; nunca datar edição depois de hoje (São Paulo); +1 dia ficcional por edição, podendo recuperar dias atrasados; nunca revisar o próprio texto; um push por turno; obedecer recados da chefe (`chefe_redacao`, auditoria em `python engine/auditar.py`).
