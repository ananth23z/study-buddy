/**
 * app.config.ts - The app's "providers": services Angular can hand to any
 * component or service that asks for them (with inject(...)).
 *
 * MSAL (Microsoft sign-in) is only added in AZURE mode. In DUMMY mode the app
 * runs with no sign-in at all.
 */

// ---- Angular building blocks
import { ApplicationConfig, Provider, provideZonelessChangeDetection } from '@angular/core';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { provideRouter } from '@angular/router';

// ---- MSAL: Microsoft's sign-in library (Angular wrapper + browser core)
import { MSAL_INSTANCE, MsalService } from '@azure/msal-angular';
import { BrowserCacheLocation, IPublicClientApplication, PublicClientApplication } from '@azure/msal-browser';

// ---- Our own files
import { environment } from '../environments/environment';
import { authInterceptor } from './auth/auth.interceptor';

/** Creates the MSAL client with our Entra ID app registration details. */
function msalInstanceFactory(): IPublicClientApplication {
  return new PublicClientApplication({
    auth: {
      // Which app is signing in (the FRONTEND app registration).
      clientId: environment.msal.clientId,
      // Which Entra ID tenant to sign in to.
      authority: `https://login.microsoftonline.com/${environment.msal.tenantId}`,
      // Where Microsoft sends the user back after signing in / out.
      redirectUri: window.location.origin,
      postLogoutRedirectUri: window.location.origin,
    },
    cache: {
      // sessionStorage: tokens are cleared when the browser tab closes (safer than localStorage).
      cacheLocation: BrowserCacheLocation.SessionStorage,
    },
  });
}

// Dummy mode: no MSAL providers at all. Azure mode: the MSAL client + MsalService.
const msalProviders: Provider[] = environment.useDummyServices
  ? []
  : [{ provide: MSAL_INSTANCE, useFactory: msalInstanceFactory }, MsalService];

// Everything the app needs, used by main.ts.
export const appConfig: ApplicationConfig = {
  providers: [
    // Update the page using Angular signals (no zone.js library needed).
    provideZonelessChangeDetection(),
    // No pages yet; also provides `Location`, which MsalService needs.
    provideRouter([]),
    // HttpClient for API calls, with our interceptor that adds the sign-in token.
    provideHttpClient(withInterceptors([authInterceptor])),
    // MSAL, only in Azure mode.
    ...msalProviders,
  ],
};
