/**
 * environment.ts - DEVELOPMENT settings (`npm start` / `ng serve`).
 * Production builds (`npm run build`) use environment.production.ts instead
 * (see "fileReplacements" in angular.json).
 *
 * EXAMPLE values - replace with your own (see SETUP-AZURE.md):
 *   msal.clientId  - Application (client) ID of the FRONTEND (SPA) app registration
 *   msal.tenantId  - Directory (tenant) ID
 *   msal.apiScope  - api://<api-client-id>/access_as_user
 */
export const environment = {
  production: false,
  apiBaseUrl: 'http://localhost:8000',
  msal: {
    clientId: '00000000-0000-0000-0000-000000000000',
    tenantId: '00000000-0000-0000-0000-000000000000',
    apiScope: 'api://00000000-0000-0000-0000-000000000000/access_as_user',
  },
};
