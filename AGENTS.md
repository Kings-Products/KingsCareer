# KingsCareer — instruções pra IA

- **O que é e como instalar:** [README.md](README.md).

## Regras do repo

- Conteúdo do plugin e README em **inglês**.
- **Nada pessoal ou de empresa** — o repo é público; dados do candidato ficam no perfil privado.
- **Toda revisão de PR confere isso** no diff, na wiki e no texto do PR: nome real de recrutador ou contato, empresa de um
  processo seletivo, valor de proposta ou dado do candidato. Achou, o PR não entra até sair. Exemplo e teste usam pessoa
  fictícia e `example.com`. A lista `private-names` do KingsActions é opcional e aqui fica vazia de propósito.

## Versionamento

- **Uma versão por plugin**, no `version` do `.claude-plugin/plugin.json`, escrita pelo bot da release — não editar à mão. Tag `x.y.z-<sigla>` (ex.: `1.0.1-career`): número primeiro, sigla no mapa `suffixes` do `release.yml`.
- O tipo vem do **título do PR**: `[KTK-1][MINOR] Título` (card opcional), `MAJOR|MINOR|PATCH|NONE`, ou label `no-version`. O merge é **squash** (o assunto do commit é o título).
- O `release.yml` (KingsActions `plugin-release`) versiona só os plugins que o push mudou: um **único** commit de bot na `main` com os `plugin.json` e o `RELEASES.md`, e uma release por plugin nesse commit.
- **CI no PR:** um workflow só, o `pr.yml`: `Verify` (título, validação, lint, testes, auditoria) → `Eval` → `Result`, o único check obrigatório. Depois do `Result`, o `Self-update` mergeia sozinho um PR do Kings Agent que só mexe em `.github/` e não pede release. Padrão em [KingsActions](https://github.com/Kings-Platform/KingsActions/blob/main/.github/workflows/README.md).
- **Eval:** roda no `pr.yml` quando o PR mexe no plugin (skills, agentes, hooks, lib, template do perfil, schedules, evals, manifesto) e não está em draft, depois que o `Verify` passa. Pra repetir, "Re-run" do job; avulso, o `eval.yml` manual. Gasta a cota da assinatura Claude do dono do repo; a anotação *Eval usage* mostra tokens e o equivalente em US$.

## Git

- **PR sempre aberto como draft.** Nenhum workflow automático roda em draft. Só passa pra *ready for review* quando estiver tudo ok: sair do draft inicia o pipeline e, se o PR mexe em plugin, o eval automático, que gasta a cota da assinatura Claude do dono do repo. Cada push com o PR fora do draft roda de novo. Eval que falha deixa o `Result` vermelho e bloqueia o merge.
- **Nunca mergear com check vermelho ou pendente**, eval incluído. O `Result` trava o merge; a regra é esperar a pipe terminar e tratar a falha: corrigir o código, corrigir o teste ou, se for problema da CI, corrigir a CI. Só então mergear.
- Trunk-based: branch curta a partir do `main`, PR pra `main`.
- Commit e PR em inglês, curtos e diretos.
- **Wiki junto com o PR:** mudança que afeta um guia (o que a skill ou o agente não conta sozinho) leva a atualização da wiki na branch
  `pr-<número do PR>` de `KingsCareer.wiki.git`, nunca direto na `master`; o `wiki-sync` publica e apaga a branch no merge.
- **Site de documentação:** https://kings-products.github.io/KingsCareer/, gerado pelo Agents Atlas a cada release. Skills e
  agentes saem do próprio repo; a wiki só tem os guias (o que não dá pra gerar), na ordem do `_Sidebar.md`. Sem
  release (só wiki, ou PR `NONE`): rodar o `site-publish` à mão.
- **README é resumo.** Alguns testes leem trechos dele (`tests/test_plugin_contracts.py`).
