# Bucket Explorer OCI

**English** | [Português (Brasil)](README.pt-BR.md)

Graphical manager for OCI Object Storage buckets, with a credential manager.

## Purpose

Manage files in **Oracle Cloud Infrastructure (OCI) Object Storage** buckets through a local web interface, without the Oracle console or the command line (`oci os object ...`).

## Goals

- Browse, upload, download, edit, rename and delete objects simply and safely.
- Work with several accounts/tenancies and switch between them.
- Keep credentials (including the API private key) in an **encrypted local vault**, protected by a master password, instead of plain-text `.pem` files and `~/.oci/config`.
- Prevent data loss: confirmation before deleting, the option not to overwrite on upload, and protection against concurrent edits (ETag).

The app runs only on your machine (it listens on `127.0.0.1`) and is built in Python with [NiceGUI](https://nicegui.io) and the [official OCI SDK](https://docs.oracle.com/iaas/tools/python/latest/).

## Prerequisites

- Linux or macOS with **Python 3** and the `venv` module (tested with Python 3.10). On Debian/Ubuntu: `sudo apt install python3-venv`.
- **Git**, to clone the repository.
- Internet access to install the dependencies on the first run and to talk to OCI.
- An **API key** for an OCI user: user OCID, tenancy OCID, region, fingerprint and the `.pem` private key (OCI Console → *Profile* → *API Keys*). If you already use the OCI CLI, you can import from `~/.oci/config`.
- IAM policies that give the user access to the buckets (see [Required permissions](#required-permissions-iam-policy)).

## How to run

```bash
git clone https://github.com/judsonra/Bucket-Explorer-OCI.git
cd Bucket-Explorer-OCI
chmod +x run.sh   # first time only, if needed
./run.sh
```

On the first run, `run.sh` creates the `.venv` virtual environment and installs the dependencies from `requirements.txt` (`nicegui`, `oci`, `cryptography`). After that, it just starts the app.

It opens the browser at http://127.0.0.1:8085. On first access, set the vault's **master password**. To stop, press `Ctrl+C` in the terminal.

Without the script, the manual equivalent is:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Example with another port and without opening the browser:

```bash
BUCKET_OCI_PORT=9000 BUCKET_OCI_NOBROWSER=1 ./run.sh
```

Optional environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `BUCKET_OCI_PORT` | `8085` | HTTP port |
| `BUCKET_OCI_HOST` | `127.0.0.1` | accepts local connections only (do not change without a reason) |
| `BUCKET_OCI_NATIVE` | — | `1` opens a native window (requires `pip install pywebview`) |
| `BUCKET_OCI_NOBROWSER` | — | `1` does not open the browser automatically |
| `BUCKET_OCI_VAULT` | `~/.config/app-bucket-oci/vault.json` | vault path |

## First use, step by step

1. Run `./run.sh` and open http://127.0.0.1:8085.
2. Create the **master password** (it protects the vault and cannot be recovered).
3. Click the **key icon** and register a connection, or use **Import from ~/.oci/config**.
4. Click **Test** to validate the credential.
5. Choose the connection and the bucket in the top bar and browse the objects.
6. When finished, click the **padlock** to lock the vault.

## Credential manager (key icon)

- Register as many connections as you like: user OCID, tenancy, region, fingerprint, private key (paste it or load the `.pem`), passphrase, namespace, compartment and default bucket.
- **Calculate fingerprint** reads the key and fills in the fingerprint.
- **Test** authenticates and, if there is a default bucket, checks access to it.
- **Import from ~/.oci/config** brings in all OCI CLI profiles.
- The vault is a single encrypted file (Fernet/AES + HMAC, key derived from the master password with scrypt), with `600` permissions. The private key is copied into the vault; the app no longer depends on the original `.pem` file.
- The padlock at the top locks the vault. The master password cannot be recovered: if you forget it, delete `vault.json` and register the connections again.

Bucket listing: without a **Compartment OCID** in the connection, the app uses OCI Resource Search and shows every bucket the credential can see, in any compartment. With the compartment filled in, it lists only that compartment's buckets. You can also type a bucket name in the selector and press Enter.

## Language and theme

- The **translate icon** switches the interface between English (default) and Brazilian Portuguese.
- The **sun/moon icon** switches between the light and dark themes.
- Both preferences are stored in `.nicegui/`, inside the project folder.

To add a language, create `locales/<code>.json` based on `locales/pt-BR.json` and add the code to `LANGUAGES` in `i18n.py`. The code must be a language supported by NiceGUI/Quasar (for example, `es`).

## Operations

- Browse folders (prefixes), with breadcrumbs and a filter.
- **Upload files**: drag and drop, several at once, multipart upload for large files. If the object already exists: ask, overwrite or skip.
- **Download**, **view details** (headers/metadata).
- **Edit** text objects (UTF-8 up to 5 MB) in an editor with syntax highlighting. Saving uses `If-Match` with the ETag: if someone changed the object in the meantime, the app refuses instead of overwriting.
- **New text**, **New folder**, **Rename/move**.
- **Delete** one object, several selected ones or an entire folder (shows the list and asks for confirmation).
- **Create bucket** (icon next to the bucket selector).

Permission errors appear as a clear message (OCI responds with `404 NotAuthorizedOrNotFound` when a policy is missing).

## Required permissions (IAM policy)

| Operation | Permission |
|---|---|
| list | `OBJECT_INSPECT` |
| download / edit (read) | `OBJECT_READ` |
| upload / create / edit (write) | `OBJECT_CREATE`, `OBJECT_OVERWRITE` |
| rename | `OBJECT_OVERWRITE` (+ `OBJECT_READ`) |
| delete | `OBJECT_DELETE` |
| list buckets | `BUCKET_INSPECT` in the compartment |
| create bucket | `BUCKET_CREATE` |

## Project structure

| File | Contents |
|---|---|
| `run.sh` | Creates `.venv` on the first run, installs the dependencies and starts the app |
| `app.py` | Web interface (NiceGUI): lock screen, connection manager, object browser |
| `oci_client.py` | Object Storage operations through the OCI SDK and friendly error messages |
| `vault.py` | Encrypted connection vault and `~/.oci/config` import |
| `i18n.py` | Language selection and translation of interface text |
| `locales/` | Translation catalogs (English lives in the code itself) |
| `requirements.txt` | Python dependencies |
| `.claude/skills/sync-readme/` | Claude Code skill that keeps the READMEs in sync |
| `.claude/settings.json`, `.claude/hooks/` | Hook that reminds Claude to sync after a README edit |
