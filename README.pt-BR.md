# Bucket Explorer OCI

[English](README.md) | **Português (Brasil)**

Administrador gráfico para buckets do OCI Object Storage, com gerenciador de credenciais.

## Finalidade

Gerenciar arquivos em buckets do **Oracle Cloud Infrastructure (OCI) Object Storage** por uma interface web local, sem precisar do console da Oracle nem da linha de comando (`oci os object ...`).

## Objetivo

- Navegar, enviar, baixar, editar, renomear e apagar objetos de forma simples e segura.
- Trabalhar com várias contas/tenancies e alternar entre elas.
- Guardar as credenciais (incluindo a chave privada da API) num **cofre local criptografado**, protegido por uma senha mestra, em vez de arquivos `.pem` e `~/.oci/config` em texto puro.
- Evitar perda de dados: confirmação antes de apagar, opção de não sobrescrever no upload e proteção contra edição concorrente (ETag).

O app roda só na sua máquina (escuta em `127.0.0.1`), feito em Python com [NiceGUI](https://nicegui.io) e o [SDK oficial da OCI](https://docs.oracle.com/iaas/tools/python/latest/).

## Pré-requisitos

- Linux ou macOS com **Python 3** e o módulo `venv` (testado com Python 3.10). No Debian/Ubuntu: `sudo apt install python3-venv`.
- **Git**, para clonar o repositório.
- Acesso à internet para instalar as dependências na primeira execução e para falar com a OCI.
- Uma **chave de API** de um usuário OCI: user OCID, tenancy OCID, região, fingerprint e a chave privada `.pem` (Console OCI → *Perfil* → *Chaves de API*). Se você já usa o OCI CLI, dá para importar do `~/.oci/config`.
- Policies IAM que deem ao usuário acesso aos buckets (veja [Permissões necessárias](#permissões-necessárias-policy-iam)).

## Como rodar

```bash
git clone https://github.com/judsonra/Bucket-Explorer-OCI.git
cd Bucket-Explorer-OCI
chmod +x run.sh   # só na primeira vez, se necessário
./run.sh
```

Na primeira execução o `run.sh` cria o ambiente virtual `.venv` e instala as dependências de `requirements.txt` (`nicegui`, `oci`, `cryptography`). Nas próximas, só inicia o app.

Abre o navegador em http://127.0.0.1:8085. No primeiro acesso, defina a **senha mestra** do cofre. Para encerrar, tecle `Ctrl+C` no terminal.

Sem o script, o equivalente manual é:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Exemplo com outra porta e sem abrir o navegador:

```bash
BUCKET_OCI_PORT=9000 BUCKET_OCI_NOBROWSER=1 ./run.sh
```

Variáveis de ambiente opcionais:

| Variável | Padrão | Para quê |
|---|---|---|
| `BUCKET_OCI_PORT` | `8085` | porta HTTP |
| `BUCKET_OCI_HOST` | `127.0.0.1` | só aceita conexões locais (não mude sem motivo) |
| `BUCKET_OCI_NATIVE` | — | `1` abre numa janela nativa (requer `pip install pywebview`) |
| `BUCKET_OCI_NOBROWSER` | — | `1` não abre o navegador sozinho |
| `BUCKET_OCI_VAULT` | `~/.config/app-bucket-oci/vault.json` | caminho do cofre |

## Primeiro uso, passo a passo

1. Rode `./run.sh` e abra http://127.0.0.1:8085.
2. Crie a **senha mestra** (ela protege o cofre e não pode ser recuperada).
3. Clique no **ícone de chave** e cadastre uma conexão, ou use **Importar do ~/.oci/config**.
4. Clique em **Testar** para validar a credencial.
5. Escolha a conexão e o bucket na barra superior e navegue pelos objetos.
6. Ao terminar, clique no **cadeado** para bloquear o cofre.

## Gerenciador de credenciais (ícone de chave)

- Cadastre quantas conexões quiser: user OCID, tenancy, região, fingerprint, chave privada (colar ou carregar o `.pem`), passphrase, namespace, compartment e bucket padrão.
- **Calcular fingerprint** lê a chave e preenche o fingerprint.
- **Testar** autentica e, se houver bucket padrão, confere o acesso a ele.
- **Importar do ~/.oci/config** traz todos os perfis do OCI CLI.
- O cofre é um único arquivo criptografado (Fernet/AES + HMAC, chave derivada da senha mestra com scrypt), com permissão `600`. A chave privada é copiada para dentro do cofre; o app não depende mais do arquivo `.pem` original.
- O cadeado no topo bloqueia o cofre. Não existe recuperação da senha mestra: se esquecer, apague o `vault.json` e recadastre as conexões.

Listagem de buckets: sem **Compartment OCID** na conexão, o app usa o OCI Resource Search e mostra todos os buckets que a credencial enxerga, em qualquer compartment. Com o compartment preenchido, lista só os buckets dele. Também dá para digitar o nome de um bucket no seletor e teclar Enter.

## Idioma e tema

- O **ícone de tradução** alterna a interface entre inglês (padrão) e português do Brasil.
- O **ícone de sol/lua** alterna entre tema claro e escuro.
- As duas preferências ficam em `.nicegui/`, dentro da pasta do projeto.

Para adicionar um idioma, crie `locales/<código>.json` a partir de `locales/pt-BR.json` e inclua o código em `LANGUAGES`, no `i18n.py`. O código precisa ser um idioma aceito pelo NiceGUI/Quasar (por exemplo, `es`).

## Operações

- Navegar por pastas (prefixos), com migalhas e filtro.
- **Enviar arquivos**: arraste e solte, vários de uma vez, upload multipart para arquivos grandes. Se o objeto já existir: perguntar, sobrescrever ou pular.
- **Baixar**, **ver detalhes** (cabeçalhos/metadados).
- **Editar** objetos de texto (UTF-8 até 5 MB) num editor com realce de sintaxe. Ao salvar, usa `If-Match` com o ETag: se alguém alterou o objeto nesse meio-tempo, o app recusa em vez de sobrescrever.
- **Novo texto**, **Nova pasta**, **Renomear/mover**.
- **Apagar** um objeto, vários selecionados ou uma pasta inteira (mostra a lista e pede confirmação).
- **Criar bucket** (ícone ao lado do seletor de bucket).

Erros de permissão aparecem como mensagem clara (o OCI responde `404 NotAuthorizedOrNotFound` quando falta policy).

## Permissões necessárias (policy IAM)

| Operação | Permissão |
|---|---|
| listar | `OBJECT_INSPECT` |
| baixar / editar (ler) | `OBJECT_READ` |
| enviar / criar / editar (gravar) | `OBJECT_CREATE`, `OBJECT_OVERWRITE` |
| renomear | `OBJECT_OVERWRITE` (+ `OBJECT_READ`) |
| apagar | `OBJECT_DELETE` |
| listar buckets | `BUCKET_INSPECT` no compartment |
| criar bucket | `BUCKET_CREATE` |

## Estrutura do projeto

| Arquivo | Conteúdo |
|---|---|
| `run.sh` | Cria o `.venv` na primeira vez, instala as dependências e inicia o app |
| `app.py` | Interface web (NiceGUI): tela de bloqueio, gerenciador de conexões, navegador de objetos |
| `oci_client.py` | Operações no Object Storage via SDK da OCI e mensagens de erro amigáveis |
| `vault.py` | Cofre criptografado de conexões e importação do `~/.oci/config` |
| `i18n.py` | Seleção de idioma e tradução dos textos da interface |
| `locales/` | Catálogos de tradução (o inglês fica no próprio código) |
| `requirements.txt` | Dependências Python |
| `.claude/skills/sync-readme/` | Skill do Claude Code que mantém os READMEs sincronizados |
| `.claude/settings.json`, `.claude/hooks/` | Hook que lembra o Claude de sincronizar após editar um README |
