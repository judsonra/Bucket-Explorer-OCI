"""Bucket OCI - administrador gráfico de buckets do OCI Object Storage."""
from __future__ import annotations

import atexit
import hashlib
import mimetypes
import os
import shutil
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from nicegui import app, events, run, ui

from oci_client import BucketClient, Entry, friendly_error
from vault import Connection, Vault, VaultError, import_oci_profiles

TMP = Path(tempfile.mkdtemp(prefix="app-bucket-oci-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)

EDIT_LIMIT = 5 * 1024 * 1024
REGIONS = ["sa-saopaulo-1", "sa-vinhedo-1", "us-ashburn-1", "us-phoenix-1",
           "us-sanjose-1", "eu-frankfurt-1", "eu-amsterdam-1", "uk-london-1"]

vault = Vault()


class State:
    client: BucketClient | None = None
    conn_id: str | None = None
    bucket: str | None = None
    prefix: str = ""
    entries: list[Entry] = []
    bucket_options: list[str] = []


S = State()


# ======================================================================
# utilidades
# ======================================================================
def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def fingerprint_of(key_pem: str, passphrase: str = "") -> str:
    key = serialization.load_pem_private_key(key_pem.encode(), passphrase.encode() or None)
    der = key.public_key().public_bytes(serialization.Encoding.DER,
                                        serialization.PublicFormat.SubjectPublicKeyInfo)
    h = hashlib.md5(der).hexdigest()
    return ":".join(h[i:i + 2] for i in range(0, 32, 2))


def err(exc: Exception) -> None:
    ui.notify(friendly_error(exc), type="negative", multi_line=True, timeout=10000, close_button=True)


async def confirm(text: str, ok: str = "Confirmar", color: str = "negative") -> bool:
    with ui.dialog() as d, ui.card().classes("min-w-[360px]"):
        ui.markdown(text)
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancelar", on_click=lambda: d.submit(False)).props("flat")
            ui.button(ok, color=color, on_click=lambda: d.submit(True))
    result = await d
    d.clear()
    return bool(result)


async def ask(title: str, label: str, value: str = "") -> str | None:
    with ui.dialog() as d, ui.card().classes("min-w-[480px]"):
        ui.label(title).classes("text-lg font-bold")
        inp = ui.input(label, value=value).classes("w-full").props("autofocus")
        inp.on("keydown.enter", lambda: d.submit(inp.value))
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancelar", on_click=lambda: d.submit(None)).props("flat")
            ui.button("OK", on_click=lambda: d.submit(inp.value))
    result = await d
    d.clear()
    return result.strip() if isinstance(result, str) and result.strip() else None


def need_bucket() -> bool:
    if not (S.client and S.bucket):
        ui.notify("Selecione uma conexão e um bucket primeiro.", type="warning")
        return False
    return True


# ======================================================================
# tema claro / escuro
# ======================================================================
# O Quasar grava as cores da marca inline no <body>, por isso o !important.
DARK_CSS = """
body.body--dark {
  --q-primary: #7cb7f5 !important;   /* links, ícones e botões flat */
  --q-negative: #ff8a80 !important;
  --q-dark: #1a222d !important;      /* cards, tabelas e diálogos */
  --q-dark-page: #11171f !important; /* fundo da página */
  --line: #2f3b4a;
  background: #11171f !important;
  color: #dbe3ec;
  color-scheme: dark;
}
/* superfícies sólidas mantêm texto branco, então usam tons mais fechados */
body.body--dark .bg-primary { background: #2563a8 !important; }
body.body--dark .bg-negative { background: #b3372f !important; }
body.body--dark .q-header { background: #16202c !important; border-bottom: 1px solid var(--line); }
body.body--dark .q-card { background: #1a222d; color: #dbe3ec; }
body.body--dark .q-dialog .q-card { background: #1e2834; border: 1px solid var(--line); }
body.body--dark .q-menu { background: #243040; border: 1px solid var(--line); }
body.body--dark .q-table__card { background: #1a222d; color: #dbe3ec; }
body.body--dark .q-table--bordered,
body.body--dark .q-table th,
body.body--dark .q-table td,
body.body--dark .q-card--bordered,
body.body--dark .q-uploader { border-color: var(--line) !important; }
body.body--dark .q-table th { color: #9fb0c3; }
body.body--dark .text-gray-400,
body.body--dark .text-gray-500 { color: #9fb0c3 !important; }
body.body--dark code { background: #2a3645; color: #dbe3ec; }
"""


def is_dark() -> bool:
    return bool(app.storage.general.get("dark", False))


def apply_theme() -> ui.dark_mode:
    ui.add_css(DARK_CSS)
    return ui.dark_mode(value=is_dark())


def theme_button(theme: ui.dark_mode, color: str = "primary") -> ui.button:
    """Botão sol/lua: mostra o tema para o qual o clique vai mudar."""
    def refresh() -> None:
        label = "Mudar para tema claro" if theme.value else "Mudar para tema escuro"
        btn.props(f'icon={"light_mode" if theme.value else "dark_mode"} aria-label="{label}"')
        tip.text = label

    def toggle() -> None:
        theme.value = not theme.value
        app.storage.general["dark"] = theme.value
        refresh()

    btn = ui.button(icon="dark_mode", on_click=toggle).props(f"flat round color={color}")
    with btn:
        tip = ui.tooltip("")
    refresh()
    return btn


# ======================================================================
# tela de bloqueio
# ======================================================================
def lock_screen(theme: ui.dark_mode) -> None:
    creating = not vault.exists
    theme_button(theme).classes("absolute-top-right q-ma-md")
    with ui.card().classes("absolute-center w-[420px]"):
        ui.label("Bucket OCI").classes("text-2xl font-bold")
        if creating:
            ui.label("Primeiro acesso: defina a senha mestra que protege o cofre de conexões.") \
                .classes("text-sm text-gray-500")
        pw = ui.input("Senha mestra", password=True, password_toggle_button=True).classes("w-full")
        pw2 = ui.input("Repita a senha", password=True).classes("w-full") if creating else None

        def go() -> None:
            try:
                if creating:
                    if pw.value != pw2.value:
                        ui.notify("As senhas não conferem.", type="warning")
                        return
                    vault.create(pw.value)
                else:
                    vault.unlock(pw.value)
            except VaultError as e:
                ui.notify(str(e), type="negative")
                return
            ui.navigate.reload()

        pw.on("keydown.enter", go)
        if pw2:
            pw2.on("keydown.enter", go)
        ui.button("Criar cofre" if creating else "Desbloquear", on_click=go).classes("w-full")
        ui.label(f"Cofre: {vault.path}").classes("text-xs text-gray-400")


# ======================================================================
# gerenciador de credenciais
# ======================================================================
def connection_form(conn: Connection | None, on_saved) -> None:
    c = conn or Connection(name="", user="", tenancy="", fingerprint="", region="sa-saopaulo-1", key_content="")
    with ui.dialog() as d, ui.card().classes("w-[720px] max-w-full"):
        ui.label("Editar conexão" if conn else "Nova conexão").classes("text-lg font-bold")
        name = ui.input("Nome da conexão *", value=c.name).classes("w-full")
        with ui.grid(columns=2).classes("w-full"):
            user = ui.input("User OCID *", value=c.user)
            tenancy = ui.input("Tenancy OCID *", value=c.tenancy)
            region = ui.select(sorted(set(REGIONS + [c.region])), value=c.region, label="Região *",
                               with_input=True, new_value_mode="add-unique")
            fp = ui.input("Fingerprint *", value=c.fingerprint)
            namespace = ui.input("Namespace (opcional, detecta sozinho)", value=c.namespace)
            default_bucket = ui.input("Bucket padrão (opcional)", value=c.default_bucket)
        compartment = ui.input("Compartment OCID para listar buckets (opcional; vazio = tenancy)",
                               value=c.compartment_id).classes("w-full")

        ui.label("Chave privada da API (PEM)").classes("mt-2 font-medium")
        key = ui.textarea(value=c.key_content, placeholder="-----BEGIN PRIVATE KEY-----") \
            .classes("w-full font-mono text-xs").props("rows=6")
        passphrase = ui.input("Passphrase da chave (se tiver)", value=c.pass_phrase,
                              password=True, password_toggle_button=True).classes("w-full")

        def on_key_file(e: events.UploadEventArguments) -> None:
            key.value = e.content.read().decode()
            ui.notify(f"Chave carregada de {e.name}.")
            e.sender.reset()

        def calc_fp() -> None:
            try:
                fp.value = fingerprint_of(key.value, passphrase.value)
                ui.notify("Fingerprint calculado a partir da chave.", type="positive")
            except Exception as ex:  # noqa: BLE001
                ui.notify(f"Não foi possível ler a chave: {ex}", type="negative")

        with ui.row().classes("items-center"):
            ui.upload(label="Carregar arquivo .pem", auto_upload=True, on_upload=on_key_file) \
                .props('accept=".pem,.key" flat bordered').classes("w-64")
            ui.button("Calcular fingerprint", icon="fingerprint", on_click=calc_fp).props("flat")

        def collect() -> Connection | None:
            fields = {"Nome": name.value, "User OCID": user.value, "Tenancy OCID": tenancy.value,
                      "Região": region.value, "Fingerprint": fp.value, "Chave privada": key.value}
            missing = [k for k, v in fields.items() if not (v or "").strip()]
            if missing:
                ui.notify("Preencha: " + ", ".join(missing), type="warning")
                return None
            return Connection(
                id=c.id, name=name.value.strip(), user=user.value.strip(), tenancy=tenancy.value.strip(),
                region=region.value.strip(), fingerprint=fp.value.strip(), key_content=key.value.strip() + "\n",
                pass_phrase=passphrase.value, namespace=namespace.value.strip(),
                compartment_id=compartment.value.strip(), default_bucket=default_bucket.value.strip())

        async def test() -> None:
            nc = collect()
            if not nc:
                return
            n = ui.notification("Testando conexão...", spinner=True, timeout=None)
            try:
                bc = await run.io_bound(BucketClient, nc)
                msg = await run.io_bound(bc.test, nc.default_bucket or None)
                ui.notify(msg, type="positive", multi_line=True)
            except Exception as ex:  # noqa: BLE001
                err(ex)
            finally:
                n.dismiss()

        def save() -> None:
            nc = collect()
            if not nc:
                return
            try:
                vault.upsert(nc)
            except VaultError as ex:
                ui.notify(str(ex), type="negative")
                return
            ui.notify(f"Conexão '{nc.name}' salva no cofre.", type="positive")
            d.close()
            on_saved()

        with ui.row().classes("w-full justify-end"):
            ui.button("Cancelar", on_click=d.close).props("flat")
            ui.button("Testar", icon="network_check", on_click=test).props("outline")
            ui.button("Salvar", icon="save", on_click=save)
    d.open()


def connection_manager() -> None:
    with ui.dialog() as d, ui.card().classes("w-[860px] max-w-full"):
        ui.label("Gerenciador de credenciais").classes("text-lg font-bold")
        ui.label("As conexões ficam criptografadas no cofre, protegido pela senha mestra.") \
            .classes("text-sm text-gray-500")

        @ui.refreshable
        def listing() -> None:
            conns = vault.sorted()
            if not conns:
                ui.label("Nenhuma conexão cadastrada ainda.").classes("italic text-gray-500 my-4")
            for c in conns:
                with ui.card().classes("w-full min-w-0").props("flat bordered"):
                    with ui.row().classes("w-full items-center no-wrap"):
                        ui.icon("key").classes("text-2xl text-primary")
                        with ui.column().classes("gap-0 grow min-w-0"):
                            ui.label(c.name).classes("font-bold")
                            ui.label(c.user).classes("text-xs text-gray-500 font-mono truncate w-full")
                            ui.label(f"{c.region}  ·  fp {c.fingerprint}") \
                                .classes("text-xs text-gray-500 font-mono truncate w-full")
                            if c.default_bucket:
                                ui.label(f"bucket padrão: {c.default_bucket}").classes("text-xs")
                        ui.button(icon="edit", on_click=lambda c=c: connection_form(c, changed)) \
                            .props("flat round").tooltip("Editar")
                        ui.button(icon="content_copy", on_click=lambda c=c: duplicate(c)) \
                            .props("flat round").tooltip("Duplicar")
                        ui.button(icon="delete", color="negative", on_click=lambda c=c: remove(c)) \
                            .props("flat round").tooltip("Excluir")

        def changed() -> None:
            listing.refresh()
            toolbar.refresh()

        def duplicate(c: Connection) -> None:
            from dataclasses import replace
            import uuid
            connection_form(replace(c, id=uuid.uuid4().hex, name=c.name + " (cópia)"), changed)

        async def remove(c: Connection) -> None:
            if await confirm(f"Excluir a conexão **{c.name}** do cofre?", "Excluir"):
                vault.delete(c.id)
                if S.conn_id == c.id:
                    S.client = S.conn_id = S.bucket = None
                    browser.refresh()
                changed()

        def import_profiles() -> None:
            found = import_oci_profiles()
            existing = {c.name for c in vault.connections.values()}
            added = 0
            for c in found:
                if c.name not in existing:
                    vault.upsert(c)
                    added += 1
            ui.notify(f"{added} perfil(is) importado(s) de ~/.oci/config "
                      f"({len(found) - added} já existiam).", type="positive" if added else "info")
            changed()

        with ui.column().classes("w-full max-h-[420px] overflow-y-auto overflow-x-hidden pr-2 no-wrap"):
            listing()
        with ui.row().classes("w-full justify-between"):
            ui.button("Importar do ~/.oci/config", icon="download", on_click=import_profiles).props("outline")
            with ui.row():
                ui.button("Trocar senha mestra", icon="password", on_click=change_master).props("flat")
                ui.button("Nova conexão", icon="add", on_click=lambda: connection_form(None, changed))
                ui.button("Fechar", on_click=d.close).props("flat")
    d.open()


def change_master() -> None:
    with ui.dialog() as d, ui.card().classes("w-[400px]"):
        ui.label("Trocar senha mestra").classes("text-lg font-bold")
        old = ui.input("Senha atual", password=True).classes("w-full")
        new = ui.input("Nova senha", password=True).classes("w-full")
        new2 = ui.input("Repita a nova senha", password=True).classes("w-full")

        def go() -> None:
            if new.value != new2.value:
                ui.notify("As senhas novas não conferem.", type="warning")
                return
            try:
                vault.change_password(old.value, new.value)
            except VaultError as e:
                ui.notify(str(e), type="negative")
                return
            ui.notify("Senha mestra alterada.", type="positive")
            d.close()

        with ui.row().classes("w-full justify-end"):
            ui.button("Cancelar", on_click=d.close).props("flat")
            ui.button("Alterar", on_click=go)
    d.open()


# ======================================================================
# conexão / bucket
# ======================================================================
async def select_connection(conn_id: str | None) -> None:
    S.client, S.conn_id, S.bucket, S.prefix, S.entries = None, conn_id, None, "", []
    if not conn_id:
        toolbar.refresh()
        browser.refresh()
        return
    conn = vault.connections[conn_id]
    n = ui.notification(f"Conectando em '{conn.name}'...", spinner=True, timeout=None)
    try:
        S.client = await run.io_bound(BucketClient, conn)
    except Exception as ex:  # noqa: BLE001
        n.dismiss()
        err(ex)
        toolbar.refresh()
        return
    buckets: list[str] = []
    try:
        buckets = await run.io_bound(S.client.list_buckets)
    except Exception:  # noqa: BLE001 - usuário pode não ter permissão para listar buckets
        pass
    n.dismiss()
    S.bucket_options = sorted(set(buckets + ([conn.default_bucket] if conn.default_bucket else [])))
    S.bucket = conn.default_bucket or (S.bucket_options[0] if len(S.bucket_options) == 1 else None)
    if not S.bucket_options:
        ui.notify("Nenhum bucket visível para esta credencial. Digite o nome do bucket no seletor "
                  "e tecle Enter.", type="info", multi_line=True)
    toolbar.refresh()
    await load()


async def select_bucket(name: str | None) -> None:
    S.bucket, S.prefix = name, ""
    await load()


async def create_bucket() -> None:
    if not S.client:
        ui.notify("Selecione uma conexão primeiro.", type="warning")
        return
    name = await ask("Novo bucket", "Nome do bucket")
    if not name:
        return
    try:
        await run.io_bound(S.client.create_bucket, name)
        ui.notify(f"Bucket '{name}' criado.", type="positive")
        S.bucket_options = sorted(set(getattr(S, "bucket_options", []) + [name]))
        S.bucket, S.prefix = name, ""
        toolbar.refresh()
        await load()
    except Exception as ex:  # noqa: BLE001
        err(ex)


# ======================================================================
# operações com objetos
# ======================================================================
async def load() -> None:
    S.entries = []
    if S.client and S.bucket:
        try:
            S.entries = await run.io_bound(S.client.list, S.bucket, S.prefix)
        except Exception as ex:  # noqa: BLE001
            err(ex)
    browser.refresh()


async def go_to(prefix: str) -> None:
    S.prefix = prefix
    await load()


async def download(name: str) -> None:
    dest = TMP / hashlib.sha1(name.encode()).hexdigest()
    n = ui.notification(f"Baixando {name}...", spinner=True, timeout=None)
    try:
        await run.io_bound(S.client.download_to, S.bucket, name, str(dest))
        ui.download(dest, name.rsplit("/", 1)[-1])
    except Exception as ex:  # noqa: BLE001
        err(ex)
    finally:
        n.dismiss()


async def edit(name: str | None, size: int = 0) -> None:
    """Abre o editor de texto. name=None cria um arquivo novo."""
    content, etag = "", None
    if name:
        if size > EDIT_LIMIT:
            ui.notify(f"Arquivo grande demais para editar aqui (limite {human(EDIT_LIMIT)}).", type="warning")
            return
        try:
            data, etag = await run.io_bound(S.client.get_bytes, S.bucket, name)
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            ui.notify("O objeto não é texto UTF-8. Use download/upload para substituí-lo.", type="warning")
            return
        except Exception as ex:  # noqa: BLE001
            err(ex)
            return

    with ui.dialog().props("maximized") as d, ui.card().classes("w-full h-full"):
        with ui.row().classes("w-full items-center"):
            ui.label("Editar objeto" if name else "Novo arquivo de texto").classes("text-lg font-bold")
            target = ui.input("Nome do objeto", value=name or S.prefix).classes("grow font-mono")
            if name:
                target.props("readonly")
        editor = ui.codemirror(content, language=_lang(name or ""),
                               theme="vscodeDark" if is_dark() else "basicLight").classes("w-full grow")

        async def save() -> None:
            tgt = (target.value or "").strip()
            if not tgt or tgt.endswith("/"):
                ui.notify("Informe um nome de objeto válido.", type="warning")
                return
            try:
                if not name and await run.io_bound(S.client.exists, S.bucket, tgt):
                    if not await confirm(f"**{tgt}** já existe. Sobrescrever?", "Sobrescrever"):
                        return
                ctype = mimetypes.guess_type(tgt)[0] or "text/plain"
                await run.io_bound(S.client.put_bytes, S.bucket, tgt, editor.value.encode("utf-8"),
                                   etag, ctype)
                ui.notify(f"'{tgt}' salvo.", type="positive")
                d.close()
                await load()
            except Exception as ex:  # noqa: BLE001
                err(ex)

        with ui.row().classes("w-full justify-end"):
            ui.button("Cancelar", on_click=d.close).props("flat")
            ui.button("Salvar no bucket", icon="save", on_click=save)
    d.open()


def _lang(name: str) -> str | None:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return {"json": "JSON", "yaml": "YAML", "yml": "YAML", "xml": "XML", "html": "HTML",
            "js": "JavaScript", "py": "Python", "sql": "SQL", "md": "Markdown", "css": "CSS",
            "sh": "Shell", "properties": "Properties files", "ini": "Properties files"}.get(ext)


async def rename(entry: dict) -> None:
    src = entry["name"]
    dst = await ask("Renomear / mover objeto", "Novo nome (caminho completo)", src)
    if not dst or dst == src:
        return
    try:
        if await run.io_bound(S.client.exists, S.bucket, dst):
            if not await confirm(f"**{dst}** já existe e será sobrescrito. Continuar?", "Sobrescrever"):
                return
        await run.io_bound(S.client.rename, S.bucket, src, dst)
        ui.notify(f"Renomeado para '{dst}'.", type="positive")
        await load()
    except Exception as ex:  # noqa: BLE001
        err(ex)


async def delete(rows: list[dict]) -> None:
    if not rows:
        ui.notify("Nada selecionado.", type="info")
        return
    n = ui.notification("Verificando objetos...", spinner=True, timeout=None)
    names: list[str] = []
    try:
        for r in rows:
            if r["is_dir"]:
                names += await run.io_bound(S.client.list_all_under, S.bucket, r["name"])
            else:
                names.append(r["name"])
    except Exception as ex:  # noqa: BLE001
        n.dismiss()
        err(ex)
        return
    n.dismiss()
    names = sorted(set(names))
    if not names:
        ui.notify("Nenhum objeto encontrado para apagar.", type="info")
        return
    preview = "\n".join(f"- `{x}`" for x in names[:10]) + (f"\n- … e mais {len(names) - 10}" if len(names) > 10 else "")
    if not await confirm(f"Apagar **{len(names)} objeto(s)** do bucket **{S.bucket}**? "
                         f"Isso não pode ser desfeito.\n\n{preview}", "Apagar"):
        return
    n = ui.notification("Apagando...", spinner=True, timeout=None)
    ok, fails = 0, []
    for x in names:
        try:
            await run.io_bound(S.client.delete, S.bucket, x)
            ok += 1
            n.message = f"Apagando... {ok}/{len(names)}"
        except Exception as ex:  # noqa: BLE001
            fails.append((x, ex))
            if len(fails) == 1 and getattr(ex, "status", None) == 404:
                break  # provavelmente sem permissão OBJECT_DELETE: não insiste
    n.dismiss()
    if ok:
        ui.notify(f"{ok} objeto(s) apagado(s).", type="positive")
    if fails:
        err(fails[0][1])
    await load()


async def new_folder() -> None:
    if not need_bucket():
        return
    name = await ask("Nova pasta", f"Nome da pasta dentro de /{S.prefix}")
    if not name:
        return
    try:
        await run.io_bound(S.client.put_bytes, S.bucket, S.prefix + name.strip("/") + "/", b"")
        ui.notify("Pasta criada.", type="positive")
        await load()
    except Exception as ex:  # noqa: BLE001
        err(ex)


async def info(name: str) -> None:
    try:
        h = await run.io_bound(S.client.head, S.bucket, name)
    except Exception as ex:  # noqa: BLE001
        err(ex)
        return
    with ui.dialog() as d, ui.card().classes("w-[640px] max-w-full"):
        ui.label(name).classes("font-mono font-bold break-all")
        ui.table(columns=[{"name": "k", "label": "Cabeçalho", "field": "k", "align": "left"},
                          {"name": "v", "label": "Valor", "field": "v", "align": "left"}],
                 rows=[{"k": k, "v": v} for k, v in sorted(h.items())]).classes("w-full").props("dense flat")
        ui.button("Fechar", on_click=d.close).props("flat")
    d.open()


def upload_dialog() -> None:
    if not need_bucket():
        return
    pending: list[tuple[str, Path, str]] = []

    def received(e: events.UploadEventArguments) -> None:
        tmp = TMP / os.urandom(8).hex()
        with open(tmp, "wb") as f:
            shutil.copyfileobj(e.content, f)
        pending.append((e.name, tmp, e.type))
        count.text = f"{len(pending)} arquivo(s) pronto(s) para enviar"

    with ui.dialog() as d, ui.card().classes("w-[620px] max-w-full"):
        ui.label("Enviar arquivos").classes("text-lg font-bold")
        dest = ui.input("Pasta de destino no bucket", value=S.prefix).classes("w-full font-mono")
        ui.label("Se o objeto já existir:").classes("text-sm")
        policy = ui.radio({"ask": "Perguntar", "overwrite": "Sobrescrever", "skip": "Pular"},
                          value="ask").props("inline")
        ui.upload(multiple=True, auto_upload=True, on_upload=received,
                  label="Arraste os arquivos aqui ou clique em +").classes("w-full").props("bordered")
        count = ui.label("").classes("text-sm text-gray-500")

        async def send() -> None:
            if not pending:
                ui.notify("Adicione arquivos primeiro.", type="info")
                return
            prefix = dest.value.strip().lstrip("/")
            if prefix and not prefix.endswith("/"):
                prefix += "/"
            d.close()
            sent = skipped = 0
            for fname, tmp, ctype in list(pending):
                obj = prefix + fname
                try:
                    if policy.value != "overwrite" and await run.io_bound(S.client.exists, S.bucket, obj):
                        if policy.value == "skip" or not await confirm(
                                f"**{obj}** já existe. Sobrescrever?", "Sobrescrever", "warning"):
                            skipped += 1
                            continue
                    n = ui.notification(f"Enviando {obj}...", spinner=True, timeout=None)
                    try:
                        def _up(tmp=tmp, obj=obj, ctype=ctype):
                            with open(tmp, "rb") as f:
                                S.client.upload(S.bucket, obj, f, ctype or mimetypes.guess_type(obj)[0])
                        await run.io_bound(_up)
                        sent += 1
                    finally:
                        n.dismiss()
                except Exception as ex:  # noqa: BLE001
                    err(ex)
                    break
                finally:
                    tmp.unlink(missing_ok=True)
            ui.notify(f"{sent} enviado(s), {skipped} pulado(s).", type="positive" if sent else "info")
            await load()

        with ui.row().classes("w-full justify-end"):
            ui.button("Cancelar", on_click=d.close).props("flat")
            ui.button("Enviar para o bucket", icon="cloud_upload", on_click=send)
    d.open()


# ======================================================================
# layout
# ======================================================================
@ui.refreshable
def toolbar() -> None:
    conns = {c.id: c.name for c in vault.sorted()}
    with ui.row().classes("items-center gap-2 no-wrap"):
        ui.select(conns, value=S.conn_id if S.conn_id in conns else None, label="Conexão",
                  on_change=lambda e: select_connection(e.value)).classes("w-56").props("dense outlined dark")
        ui.select(getattr(S, "bucket_options", []), value=S.bucket, label="Bucket", with_input=True,
                  new_value_mode="add-unique", on_change=lambda e: select_bucket(e.value)) \
            .classes("w-64").props("dense outlined dark")
        ui.button(icon="create_new_folder", on_click=create_bucket).props("flat round color=white") \
            .tooltip("Criar bucket")


@ui.refreshable
def browser() -> None:
    if not vault.connections:
        with ui.column().classes("absolute-center items-center"):
            ui.icon("key_off").classes("text-6xl text-gray-400")
            ui.label("Nenhuma conexão cadastrada.").classes("text-lg")
            ui.button("Abrir gerenciador de credenciais", icon="key", on_click=connection_manager)
        return
    if not (S.client and S.bucket):
        with ui.column().classes("absolute-center items-center"):
            ui.icon("cloud").classes("text-6xl text-gray-400")
            ui.label("Selecione uma conexão e um bucket no topo.").classes("text-lg")
        return

    # migalhas
    with ui.row().classes("items-center gap-1"):
        ui.icon("inventory_2").classes("text-primary")
        ui.link(S.bucket, "#").on("click.prevent", lambda: go_to("")).classes("font-bold")
        acc = ""
        for part in [p for p in S.prefix.split("/") if p]:
            acc += part + "/"
            ui.label("/")
            ui.link(part, "#").on("click.prevent", lambda a=acc: go_to(a))

    columns = [
        {"name": "label", "label": "Nome", "field": "label", "align": "left", "sortable": True},
        {"name": "size", "label": "Tamanho", "field": "size_h", "align": "right", "sortable": True,
         ":sort": "(a, b, rowA, rowB) => rowA.size - rowB.size"},
        {"name": "modified", "label": "Modificado (UTC)", "field": "modified", "align": "left", "sortable": True},
        {"name": "tier", "label": "Tier", "field": "tier", "align": "left"},
        {"name": "actions", "label": "", "field": "name", "align": "right"},
    ]
    rows = [{"name": e.name, "label": e.label, "is_dir": e.is_dir, "size": e.size,
             "size_h": "" if e.is_dir else human(e.size), "modified": e.modified, "tier": e.tier}
            for e in S.entries]

    with ui.row().classes("w-full items-center gap-2"):
        ui.button("Voltar", icon="arrow_upward",
                  on_click=lambda: go_to("/".join(S.prefix.rstrip("/").split("/")[:-1]) + "/"
                                         if "/" in S.prefix.rstrip("/") else "")) \
            .props("flat dense").set_enabled(bool(S.prefix))
        ui.button("Atualizar", icon="refresh", on_click=load).props("flat dense")
        ui.button("Enviar arquivos", icon="upload", on_click=upload_dialog).props("dense")
        ui.button("Novo texto", icon="note_add", on_click=lambda: edit(None)).props("flat dense")
        ui.button("Nova pasta", icon="create_new_folder", on_click=new_folder).props("flat dense")
        ui.button("Apagar selecionados", icon="delete", color="negative",
                  on_click=lambda: delete(list(table.selected))).props("flat dense")
        ui.space()
        flt = ui.input(placeholder="Filtrar nesta pasta").props("dense clearable").classes("w-64")
        ui.label(f"{sum(e.is_dir for e in S.entries)} pasta(s), "
                 f"{sum(not e.is_dir for e in S.entries)} objeto(s), "
                 f"{human(sum(e.size for e in S.entries))}").classes("text-sm text-gray-500")

    table = ui.table(columns=columns, rows=rows, row_key="name", selection="multiple",
                     pagination={"rowsPerPage": 50, "sortBy": None}).classes("w-full").props("flat bordered dense")
    flt.bind_value_to(table, "filter")

    table.add_slot("body-cell-label", r"""
        <q-td :props="props">
          <span v-if="props.row.is_dir" class="cursor-pointer text-primary"
                @click="$parent.$emit('open_dir', props.row)">
            <q-icon name="folder" color="amber" size="sm" class="q-mr-xs"/>{{ props.value }}
          </span>
          <span v-else><q-icon name="description" color="grey" size="sm" class="q-mr-xs"/>{{ props.value }}</span>
        </q-td>""")
    table.add_slot("body-cell-actions", r"""
        <q-td :props="props" auto-width>
          <template v-if="!props.row.is_dir">
            <q-btn flat dense round size="sm" icon="download" @click="$parent.$emit('download', props.row)"><q-tooltip>Baixar</q-tooltip></q-btn>
            <q-btn flat dense round size="sm" icon="edit" @click="$parent.$emit('edit', props.row)"><q-tooltip>Editar (texto)</q-tooltip></q-btn>
            <q-btn flat dense round size="sm" icon="drive_file_rename_outline" @click="$parent.$emit('rename', props.row)"><q-tooltip>Renomear / mover</q-tooltip></q-btn>
            <q-btn flat dense round size="sm" icon="info" @click="$parent.$emit('info', props.row)"><q-tooltip>Detalhes</q-tooltip></q-btn>
          </template>
          <q-btn flat dense round size="sm" icon="delete" color="negative" @click="$parent.$emit('delete', props.row)"><q-tooltip>Apagar</q-tooltip></q-btn>
        </q-td>""")
    table.on("open_dir", lambda e: go_to(e.args["name"]))
    table.on("download", lambda e: download(e.args["name"]))
    table.on("edit", lambda e: edit(e.args["name"], e.args["size"]))
    table.on("rename", lambda e: rename(e.args))
    table.on("info", lambda e: info(e.args["name"]))
    table.on("delete", lambda e: delete([e.args]))


def lock() -> None:
    vault.lock()
    S.client = S.conn_id = S.bucket = None
    S.entries = []
    ui.navigate.reload()


def root() -> None:
    theme = apply_theme()
    if not vault.unlocked:
        lock_screen(theme)
        return
    with ui.header().classes("items-center gap-4 py-2"):
        ui.icon("cloud_circle").classes("text-3xl")
        ui.label("Bucket OCI").classes("text-xl font-bold")
        ui.space()
        toolbar()
        ui.button(icon="key", on_click=connection_manager).props("flat round color=white") \
            .tooltip("Gerenciador de credenciais")
        theme_button(theme, "white")
        ui.button(icon="lock", on_click=lock).props("flat round color=white").tooltip("Bloquear cofre")
    with ui.column().classes("w-full"):
        browser()


@ui.page("/")
def index() -> None:
    ui.page_title("Bucket OCI")
    root()


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(
        host=os.environ.get("BUCKET_OCI_HOST", "127.0.0.1"),
        port=int(os.environ.get("BUCKET_OCI_PORT", "8085")),
        native=os.environ.get("BUCKET_OCI_NATIVE") == "1",
        title="Bucket OCI",
        reload=False,
        show=os.environ.get("BUCKET_OCI_NOBROWSER") != "1",
    )
