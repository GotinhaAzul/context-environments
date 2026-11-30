# CE — Context Environments (MVP)

Runner mínimo para materializar uma receita de ambiente de agente em uma
microVM do [microsandbox](https://github.com/superradcompany/microsandbox).

O `ce` não conhece papéis específicos: `development` é apenas um arquivo de
receita. O binário resolve o arquivo, constrói o artefato **Installs** e
materializa o **Work** por sessão.

## Estado

Funciona:

- resolução de receita por nome de qualquer diretório (cwd, `~/.config/ce`,
  `recipes/` deste repo, `CE_RECIPE_PATH`) ou por caminho;
- build do Installs como imagem OCI (Docker) e import para o microsandbox;
- cache do Installs por hash de `base + tools.system + build + agent`;
- Work por sessão com `projects` vazio, `AGENTS.md` preparado e manifesto;
- adapter OpenCode 2.4.3 (binário fixado por SHA256), contexto global, skills e
  `opencode.json` gerado (modelo, provedores, sem autoupdate/share);
- **logins**: chave do OpenCode Go guardada cifrada no host e entregue à VM só
  como placeholder (ver [Logins](#logins));
- receita `frontend` com Node 24, pnpm, Playwright/Chromium headless e skills;
- modo headless com OpenCode server/API, `exec`, `cp`, `logs`, `stop`, `ls --json`;
- `ce doctor`, `ce recipes`, `ce rm --all`;
- lockfile `context-env.lock` com receita, Installs, agente, camadas e logins
  (só nomes).

Ainda não implementado:

- credenciais de git (mesmo mecanismo de logins serve: `GH_TOKEN@github.com`);
- imports, registry e assinatura;
- volume persistente para `projects`.

## Requisitos

- Docker daemon ativo e usuário no grupo `docker`
  (uma sessão nova depois do `usermod`);
- `msb` (microsandbox) ≥ 0.8 no `PATH` (precisa de `--secret`);
- Python 3 com PyYAML;
- `systemd-creds` (opcional; sem ele a chave fica em arquivo `0600`).

`ce doctor` confere tudo isso. `ce` está no `PATH` via `~/.local/bin/ce`.

## Começo rápido

```bash
ce doctor                 # docker, msb, logins, receitas
ce login                  # cola a chave do OpenCode Go (oculta); valida e guarda cifrada
ce development            # OpenCode numa microVM, já logado
ce frontend --workspace . # idem, montando o diretório atual em /root/projects
```

Se a receita pede um login que ainda não existe e você está num terminal, o
`ce` pergunta a chave na hora. Em `--headless` ele falha com a instrução.

## Uso

```bash
ce recipes                                   # receitas disponíveis
ce build development                         # só constrói/consulta o Installs
ce run development -- sh -c 'git --version'  # comando não interativo
ce development --model opencode-go/glm-5.3   # escolhe o modelo do OpenCode
ce development --no-login                    # sem entregar nenhuma chave
ce run --keep development                    # mantém o sandbox ao sair
ce ls
ce rm ce-development-abc123                  # ou: ce rm --all
```

Camada user: `--user-context DIR` > `$CE_USER_CONTEXT` > `~/.config/ce/user` >
`user/` deste repo.

Lockfile: `--lock PATH` > `<workspace>/context-env.lock` (com `--workspace` rw)
> `~/.cache/ce/sessions/<sandbox>.lock`. Não escreve mais no diretório atual.

## Logins

```bash
ce login                         # = ce login opencode-go; prompt oculto
printf %s "$KEY" | ce login opencode-go --stdin   # para scripts
ce logins                        # estado e origem, sem mostrar a chave
ce logins --check                # testa a chave no provedor
ce logout opencode-go
```

Receita:

```yaml
logins:
  - opencode-go
agent:
  harness: opencode
  version: "2.4.3"
  model: opencode-go/deepseek-v4.1-flash   # opcional; --model sobrepõe
```

Como a chave anda:

1. **No host**: `~/.config/ce/logins/opencode-go.cred`, cifrada com
   `systemd-creds --user` (presa a este host e usuário; cópia do arquivo em
   outra máquina não abre). `$OPENCODE_API_KEY` no ambiente tem precedência.
   Ao salvar, o `ce` testa a chave em `opencode.ai` e recusa se der 401.
2. **Na criação**: o `ce` decifra e passa o valor ao `msb create` pelo
   ambiente do processo filho (nunca no argv), com
   `--secret OPENCODE_API_KEY@opencode.ai`. O msb guarda só a referência.
3. **Na VM**: `OPENCODE_API_KEY=$MSB_OPENCODE_API_KEY`, um placeholder. O
   OpenCode envia o placeholder; o proxy TLS do msb o troca pela chave real
   **só** em headers de pedidos para `opencode.ai`. Para outro host o pedido é
   bloqueado (`secret_policy_denied`).
4. `opencode.json` limita os provedores a `opencode-go`; manifesto e lock
   registram apenas nome, variável e hosts.

Verificado: nenhum arquivo da VM contém a chave; o OpenCode chega a
`opencode.ai` pelo proxy; `curl -H "Authorization: Bearer $OPENCODE_API_KEY"`
para `registry.npmjs.org` é bloqueado; git/HTTPS para GitHub continua normal.

Limites: um processo na VM pode *usar* a chave contra `opencode.ai` enquanto a
sessão vive (é para isso que ela está lá), mas não consegue lê-la. Uma resposta
de `opencode.ai` que ecoasse o header traria o valor para dentro; a API não faz
isso. Novos logins são uma entrada em `LOGINS` no `ce` (nome, env, hosts, URL
de validação).

Dentro da VM:

- `/root/.config/opencode/AGENTS.md` — índice e preferências do usuário
  (adapter OpenCode);
- `/root/.config/opencode/skills/ce-context/SKILL.md` — skill local da receita;
- `/root/ce/context/<source>.md` — camadas `user`, `role`, `project`;
- `/root/ce/manifest.json` — manifesto efetivo;
- `/root/projects` — Work vazio (ou o mount de `--workspace`).

No adapter genérico (sem `agent.harness`), o índice vai para `/root/AGENTS.md`.

## Arquitetura

| Camada | Conteúdo | Ciclo |
|---|---|---|
| Installs | base OCI, pacotes, binário do harness | uma vez por hash; compartilhado |
| Work | `projects`, contexto, skills, manifesto, lock | por sessão; descartável |

O Installs é uma imagem Docker `ce/installs:<hash>` importada via
`msb image load`. O Work é copiado/criado na criação do sandbox. Nada de
`apt` em runtime.

## Adapter OpenCode

A receita declara:

```yaml
agent:
  harness: opencode
  version: "2.4.3"
  entrypoint: ["opencode", "--standalone"]
```

O `ce` instala o binário Linux x64 do release `v2.4.3`, confere o SHA256 e
coloca o contexto em `~/.config/opencode/AGENTS.md`, que o OpenCode carrega
como instrução global. Skills da receita vão para `~/.config/opencode/skills`.
O `--standalone` evita depender do serviço de background do OpenCode.

## Receita `frontend`

`recipes/frontend.yaml` usa Node 24 (Debian bookworm, digest fixo), instala
`pnpm@12.23.0` e `playwright@1.65.1` com Chromium headless em
`/opt/ce-browser`. O build é declarado em `build:` e entra no hash do Installs.

Diretórios criados por sessão além de `/root/projects`:

- `/root/screenshots` — capturas do browser;
- `/root/artifacts` — build/relatórios;
- `/root/.cache/pnpm`, `/root/.local/share/pnpm`, `/root/.npm` — caches.

Skills: `frontend` (qualidade, acessibilidade, responsividade, performance) e
`browser` (Chromium headless, screenshots, erros de console). O browser é
headless; a verificação é por screenshot e DOM, não por janela gráfica.

```bash
# com o dev server escutando em 127.0.0.1:5173
node /root/.config/opencode/skills/browser/scripts/screenshot.cjs \
  http://127.0.0.1:5173 /root/screenshots/home.png 1440 900
```

## Headless

`--headless` cria a mesma sessão, mas não abre a TUI. Ele inicia o OpenCode
server dentro da VM, publica a API em `127.0.0.1` e deixa o sandbox rodando:

```bash
ce frontend --headless
```

O stdout é um JSON com o necessário para um agente externo:

```json
{
  "sandbox": "ce-frontend-55c2a1",
  "api_url": "http://127.0.0.1:4099",
  "api_user": "opencode",
  "api_password": "...",
  "workspace": "/root/projects",
  "screenshots": "/root/screenshots",
  "api_job": "job_..."
}
```

O `api_password` também fica em `~/.cache/ce/sessions/<sandbox>.json` com modo
`0600`. `ce ls --json` lista as sessões mas redige a senha.

API (Basic auth, usuário `opencode`):

```bash
API=http://127.0.0.1:4099
PASS=...

curl -u "opencode:$PASS" "$API/api/info"
curl -u "opencode:$PASS" "$API/api/agent"
curl -u "opencode:$PASS" "$API/api/session"
```

Controles de fora:

```bash
ce exec  ce-frontend-55c2a1 -- sh -c 'ls -la /root/projects'
ce cp    ce-frontend-55c2a1:/root/screenshots/home.png ./home.png
ce cp    ./local.txt ce-frontend-55c2a1:/root/projects/local.txt
ce logs  ce-frontend-55c2a1
ce ls --json
ce inspect ce-frontend-55c2a1
ce stop  ce-frontend-55c2a1
ce rm    ce-frontend-55c2a1
```

A API fica em loopback do host; agentes externos no mesmo host podem usá-la.
Para expor na tailnet, isso precisa ser uma opção explícita futura, com
autenticação própria. O modelo continua sendo um provider do OpenCode: o
sandbox tem o harness e o contexto, não os pesos do modelo.

## Skill para agentes externos

`skills/ce/SKILL.md` ensina outro agente a usar o `ce`: receitas, modo headless,
API, `exec`, `cp`, logs, cleanup e limites. Ela está exposta em
`~/.agents/skills/ce` por symlink, então harnesses que leem skills globais a
descobrem sem duplicação.

## Limitações do MVP

- As receitas usam Ubuntu ou Node/Debian; o build assume `apt`.
- Sem `agent.model`/`--model`, o OpenCode escolhe o modelo padrão do
  provedor (pode ser um modelo grátis); fixe o modelo na receita.
- `msb start` de um sandbox parado não reabastece o segredo; recrie com `ce`.
- A API headless é loopback do host e não tem rate limit próprio; trate a senha
  como segredo.
- A rede é aplicada via `egress deny` + `--net-rule allow@host`; a porta
  publicada da API usa `ingress allow`.
- `--workspace` monta o host; sem ele, `projects` é descartável.
