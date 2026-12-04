"""
identity.py - The Function App's Entra ID credential (its MANAGED IDENTITY in Azure).
Every Azure resource this service uses must grant it a role (see SETUP-AZURE.md).
"""

from azure.identity.aio import DefaultAzureCredential

credential = DefaultAzureCredential()

COGNITIVE_SERVICES_SCOPE = "https://cognitiveservices.azure.com/.default"
