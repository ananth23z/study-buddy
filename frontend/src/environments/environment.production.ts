/**
 * environment.production.ts - PRODUCTION settings (`npm run build`).
 *
 * apiBaseUrl is '' because Front Door serves the site AND forwards /api/* to the
 * API, so the browser calls the API on the same address ("same origin").
 *
 * EXAMPLE values - replace with your own (see SETUP-AZURE.md).
 * These are public identifiers, not secrets: they're visible in the browser anyway.
 */
export const environment = {
  production: true,
  apiBaseUrl: '',
  msal: {
    clientId: '00000000-0000-0000-0000-000000000000',
    tenantId: '00000000-0000-0000-0000-000000000000',
    apiScope: 'api://00000000-0000-0000-0000-000000000000/access_as_user',
  },
};
