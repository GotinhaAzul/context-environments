# CE — estado

**Goal:** runner de Context Environments: receita YAML → Installs OCI cacheado →
Work por sessão → microVM com contexto preparado.

**Status:** MVP funcional + logins. `ce login` guarda a chave do OpenCode Go
cifrada (systemd-creds) e a VM recebe só um placeholder que o proxy do msb troca
pela chave em pedidos a opencode.ai (verificado com chave falsa: sem vazamento,
exfil bloqueado). `ce doctor`, `ce recipes`, `ce rm --all`, `--model`, `ce` no
PATH, receitas resolvidas de qualquer diretório, lock fora do cwd.

**Next:** dono roda `ce login` com a chave real e escolhe `agent.model` padrão;
credenciais de git pelo mesmo mecanismo (`GH_TOKEN@github.com`); API na tailnet
com autenticação própria.
