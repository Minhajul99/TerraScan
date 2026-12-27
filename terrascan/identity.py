"""Who we are in Azure (ADR 0035). There are no keys, passwords or client secrets."""

import os
from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from azure.core.credentials import TokenCredential


@lru_cache(maxsize=1)
def credential() -> "TokenCredential":
    """The managed identity of the app. On a developer's machine, their own "az login".

    Not DefaultAzureCredential: that one also accepts a client secret from the environment.
    """
    # Imported here, because it takes long and local work does not need it.
    from azure.identity import AzureCliCredential, ManagedIdentityCredential

    if "IDENTITY_ENDPOINT" in os.environ:  # set by Container Apps
        # An app with an identity that was assigned to it has to say which one.
        return ManagedIdentityCredential(client_id=os.environ.get("AZURE_CLIENT_ID"))
    return AzureCliCredential()
