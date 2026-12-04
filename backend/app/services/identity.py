"""
services/identity.py - The one Entra ID credential the whole API uses.

DefaultAzureCredential tries several sign-in methods in order. In Azure it
uses the Container App's MANAGED IDENTITY (no passwords anywhere). On a
developer laptop it would use `az login`.

Each Azure resource must give this identity a role (see SETUP-AZURE.md).
"""

from azure.identity.aio import DefaultAzureCredential

# Created once when this module is first imported; shared by every client.
credential = DefaultAzureCredential()

# The "audience" Azure AI services (OpenAI, Content Safety) expect in tokens.
COGNITIVE_SERVICES_SCOPE = "https://cognitiveservices.azure.com/.default"
