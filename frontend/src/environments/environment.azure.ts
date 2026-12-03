/**
 * environment.azure.ts - AZURE MODE settings.
 * Used by `npm run start:azure` and `npm run build:azure` (see angular.json "fileReplacements").
 *
 * All values below are EXAMPLES. Replace them with your own (see SETUP-AZURE.md):
 *   clientId  - Application (client) ID of the FRONTEND (SPA) app registration
 *   tenantId  - Directory (tenant) ID
 *   apiScope  - The scope exposed by the API app registration, e.g. api://<api-client-id>/access_as_user
 *   apiBaseUrl - Your Front Door URL (which forwards /api to the Container App)
 */
export const environment = {
  useDummyServices: false,
  apiBaseUrl: 'https://example-frontdoor.azurefd.net',
  msal: {
    clientId: '00000000-0000-0000-0000-000000000000',
    tenantId: '00000000-0000-0000-0000-000000000000',
    apiScope: 'api://00000000-0000-0000-0000-000000000000/access_as_user',
  },
};
