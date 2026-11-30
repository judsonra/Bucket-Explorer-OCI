"""Camada fina sobre o SDK do OCI Object Storage."""
from __future__ import annotations

from dataclasses import dataclass
from typing import BinaryIO

import oci
from oci.object_storage import ObjectStorageClient, UploadManager
from oci.object_storage.models import CreateBucketDetails, RenameObjectDetails

from i18n import t
from vault import Connection


@dataclass
class Entry:
    name: str           # caminho completo
    label: str          # nome exibido (relativo ao prefixo atual)
    is_dir: bool
    size: int = 0
    modified: str = ""
    etag: str = ""
    tier: str = ""


def friendly_error(exc: Exception) -> str:
    if isinstance(exc, oci.exceptions.ServiceError):
        if exc.status == 404 and exc.code in ("NotAuthorizedOrNotFound", "BucketNotFound"):
            return t("Not found or not authorized (404 NotAuthorizedOrNotFound). Check the user's policy for this operation.")
        if exc.status == 401:
            return t("Authentication failed (401): check the user OCID, fingerprint and private key.")
        if exc.status == 412:
            return t("The object was changed by someone else since you opened it (412). Reload and try again.")
        return f"{exc.status} {exc.code}: {exc.message}"
    if isinstance(exc, (oci.exceptions.InvalidPrivateKey, oci.exceptions.MissingPrivateKeyPassphrase)):
        return t("Invalid private key: {error}", error=exc)
    if isinstance(exc, oci.exceptions.InvalidConfig):
        return t("Invalid configuration: {error}", error=exc)
    return f"{type(exc).__name__}: {exc}"


class BucketClient:
    def __init__(self, conn: Connection):
        self.conn = conn
        cfg = conn.oci_config()
        oci.config.validate_config(cfg)
        self.client = ObjectStorageClient(cfg, retry_strategy=oci.retry.DEFAULT_RETRY_STRATEGY)
        self.namespace = conn.namespace or self.client.get_namespace().data

    # ---------- buckets ----------
    def list_buckets(self) -> list[str]:
        """Lista buckets do compartment configurado; sem compartment (ou se falhar),
        descobre pelo Resource Search todos os buckets que a credencial enxerga."""
        if self.conn.compartment_id:
            try:
                resp = oci.pagination.list_call_get_all_results(
                    self.client.list_buckets, self.namespace, self.conn.compartment_id)
                return sorted(b.name for b in resp.data)
            except oci.exceptions.ServiceError:
                pass
        return self._search_buckets()

    def _search_buckets(self) -> list[str]:
        from oci.resource_search import ResourceSearchClient
        from oci.resource_search.models import StructuredSearchDetails

        search = ResourceSearchClient(self.conn.oci_config(), retry_strategy=oci.retry.DEFAULT_RETRY_STRATEGY)
        resp = oci.pagination.list_call_get_all_results(
            search.search_resources,
            StructuredSearchDetails(query="query bucket resources", type="Structured",
                                    matching_context_type="NONE"))
        return sorted({i.display_name for i in resp.data})

    def create_bucket(self, name: str) -> None:
        cid = self.conn.compartment_id or self.conn.tenancy
        self.client.create_bucket(self.namespace, CreateBucketDetails(name=name, compartment_id=cid))

    def test(self, bucket: str | None = None) -> str:
        msg = t("Authenticated. Namespace: {namespace}.", namespace=self.namespace)
        if bucket:
            self.client.list_objects(self.namespace, bucket, limit=1)
            msg += " " + t("Bucket '{bucket}' is accessible.", bucket=bucket)
        return msg

    # ---------- objetos ----------
    def list(self, bucket: str, prefix: str = "") -> list[Entry]:
        entries: list[Entry] = []
        start = None
        while True:
            r = self.client.list_objects(
                self.namespace, bucket, prefix=prefix or None, delimiter="/", start=start,
                limit=1000, fields="name,size,timeModified,etag,storageTier").data
            for p in r.prefixes or []:
                entries.append(Entry(name=p, label=p[len(prefix):], is_dir=True))
            for o in r.objects:
                if o.name == prefix:  # marcador da própria "pasta"
                    continue
                entries.append(Entry(
                    name=o.name, label=o.name[len(prefix):], is_dir=False, size=o.size or 0,
                    modified=o.time_modified.strftime("%Y-%m-%d %H:%M:%S") if o.time_modified else "",
                    etag=o.etag or "", tier=o.storage_tier or ""))
            start = r.next_start_with
            if not start:
                break
        entries.sort(key=lambda e: (not e.is_dir, e.label.lower()))
        return entries

    def list_all_under(self, bucket: str, prefix: str) -> list[str]:
        names, start = [], None
        while True:
            r = self.client.list_objects(self.namespace, bucket, prefix=prefix, start=start, limit=1000).data
            names += [o.name for o in r.objects]
            start = r.next_start_with
            if not start:
                return names

    def exists(self, bucket: str, name: str) -> bool:
        try:
            self.client.head_object(self.namespace, bucket, name)
            return True
        except oci.exceptions.ServiceError as e:
            if e.status == 404:
                return False
            raise

    def head(self, bucket: str, name: str) -> dict:
        h = self.client.head_object(self.namespace, bucket, name).headers
        return {k: v for k, v in h.items() if k.lower() not in ("opc-request-id", "opc-client-request-id")}

    def upload(self, bucket: str, name: str, stream: BinaryIO, content_type: str | None = None) -> None:
        kwargs = {"content_type": content_type} if content_type else {}
        UploadManager(self.client, allow_parallel_uploads=True).upload_stream(
            self.namespace, bucket, name, stream, **kwargs)

    def put_bytes(self, bucket: str, name: str, data: bytes, if_match: str | None = None,
                  content_type: str | None = None) -> None:
        kwargs = {}
        if if_match:
            kwargs["if_match"] = if_match
        if content_type:
            kwargs["content_type"] = content_type
        self.client.put_object(self.namespace, bucket, name, data, **kwargs)

    def get_bytes(self, bucket: str, name: str) -> tuple[bytes, str]:
        r = self.client.get_object(self.namespace, bucket, name)
        return r.data.content, r.headers.get("etag", "")

    def download_to(self, bucket: str, name: str, path: str) -> None:
        r = self.client.get_object(self.namespace, bucket, name)
        with open(path, "wb") as f:
            for chunk in r.data.raw.stream(1024 * 1024, decode_content=False):
                f.write(chunk)

    def rename(self, bucket: str, src: str, dst: str) -> None:
        self.client.rename_object(self.namespace, bucket,
                                  RenameObjectDetails(source_name=src, new_name=dst))

    def delete(self, bucket: str, name: str) -> None:
        self.client.delete_object(self.namespace, bucket, name)
