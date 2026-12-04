/**
 * app.config.ts - The app's providers (services Angular can inject).
 */
import { ApplicationConfig, provideZonelessChangeDetection } from '@angular/core';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { provideRouter } from '@angular/router';
import { MSAL_INSTANCE, MsalService } from '@azure/msal-angular';
import { BrowserCacheLocation, IPublicClientApplication, PublicClientApplication } from '@azure/msal-browser';

import { environment } from '../environments/environment';
import { authInterceptor } from './auth/auth.interceptor';

/** The MSAL client for our Entra ID app registration. */
function msalInstanceFactory(): IPublicClientApplication {
  return new PublicClientApplication({
    auth: {
      clientId: environment.msal.clientId,                                         // The SPA app registration
      authority: `https://login.microsoftonline.com/${environment.msal.tenantId}`, // Our tenant only
      redirectUri: window.location.origin,                                         // Back here after sign-in
      postLogoutRedirectUri: window.location.origin,
    },
    cache: {
      // sessionStorage: tokens disappear when the tab closes (safer than localStorage).
      cacheLocation: BrowserCacheLocation.SessionStorage,
    },
  });
}

export const appConfig: ApplicationConfig = {
  providers: [
    provideZonelessChangeDetection(),                       // Page updates driven by signals
    provideRouter([]),                                      // Also provides `Location`, needed by MsalService
    provideHttpClient(withInterceptors([authInterceptor])), // Adds the access token to API calls
    { provide: MSAL_INSTANCE, useFactory: msalInstanceFactory },
    MsalService,
  ],
};
