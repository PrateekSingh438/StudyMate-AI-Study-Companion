"""No account keys outside the isolated loopback emulator."""
from functools import lru_cache

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError, ServiceRequestError, ServiceResponseError
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import ContainerClient, ContentSettings
from azure.storage.queue import QueueClient

from ..config import settings


@lru_cache(maxsize=8)
def _client(kind, account, client_id, name, emulator):
    cls = ContainerClient if kind == "blob" else QueueClient
    options = dict(connection_timeout=3, read_timeout=10, retry_total=1, retry_backoff_factor=1)
    if emulator:
        port = 10000 if kind == "blob" else 10001
        return cls(f"http://127.0.0.1:{port}/phasefive", name,
                   credential={"account_name": "phasefive", "account_key": "c3ludGhldGljLXRlc3Qtb25seQ=="},
                   **options)
    if not account or not client_id:
        raise ValueError("Missing storage account or managed identity")
    return cls(f"https://{account}.{kind}.core.windows.net", name,
               credential=ManagedIdentityCredential(client_id=client_id), **options)


def container():
    return _client("blob", settings.azure_account, settings.azure_client_id,
                   settings.blob_container, settings.azurite)


def queue():
    return _client("queue", settings.azure_account, settings.azure_client_id,
                   settings.queue_name, settings.azurite)


class Azure:
    transport_errors = (ServiceRequestError, ServiceResponseError)

    def create(self, key, data, mime):
        client = container().get_blob_client(key)
        try:
            return client.upload_blob(data, overwrite=False, max_concurrency=1,
                                      content_settings=ContentSettings(content_type=mime))["etag"]
        except ResourceExistsError:
            return client.get_blob_properties().etag

    def read(self, key, etag, limit):
        client = container().get_blob_client(key)
        props = client.get_blob_properties()
        if props.size > limit:
            raise ValueError
        return client.download_blob(etag=etag, match_condition=MatchConditions.IfNotModified,
                                    max_concurrency=1).readall()

    def remove(self, key):
        try:
            container().delete_blob(key)
        except ResourceNotFoundError:
            pass
