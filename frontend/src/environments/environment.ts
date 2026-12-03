/**
 * environment.ts - DUMMY MODE settings (used by `npm start` / `ng serve`).
 *
 * useDummyServices: true  ->  no sign-in; the backend treats you as "local-user".
 * The backend must also run in dummy mode (USE_DUMMY_SERVICES=true).
 */
export const environment = {
  useDummyServices: true,
  apiBaseUrl: 'http://localhost:8000',
  msal: {
    clientId: '',
    tenantId: '',
    apiScope: '',
  },
};
