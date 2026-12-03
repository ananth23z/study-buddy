/**
 * auth.service.ts - Sign-in for the whole app.
 *
 * DUMMY MODE: always "signed in" as Local User; getAccessToken() returns null
 *             (the backend doesn't ask for a token in dummy mode).
 * AZURE MODE: uses MSAL Angular to sign in with Microsoft Entra ID and to get an
 *             ACCESS TOKEN for our API (scope = environment.msal.apiScope).
 */

// ---- Imports
import { Injectable, inject, signal } from '@angular/core';
import { MsalService } from '@azure/msal-angular';
import { InteractionRequiredAuthError } from '@azure/msal-browser';

import { environment } from '../../environments/environment';

// providedIn: 'root' = one shared AuthService for the whole app.
@Injectable({ providedIn: 'root' })
export class AuthService {
  // MsalService is only provided in Azure mode, so it's optional (null in dummy mode).
  private readonly msal = inject(MsalService, { optional: true });

  // ---- Public state the page reads
  readonly isDummy = environment.useDummyServices;   // Which mode we're in
  readonly ready = signal(false);                    // True once sign-in status is known
  readonly userName = signal<string | null>(null);   // Shown in the header

  /** Called once when the app starts (from AppComponent). */
  async init(): Promise<void> {
    // ---- Dummy mode: nothing to do, we're the local user.
    if (this.isDummy || !this.msal) {
      this.userName.set('Local User (dummy mode)');
      this.ready.set(true);
      return;
    }

    // ---- Azure mode.
    const msal = this.msal.instance;
    // MSAL must be initialized before any other call.
    await msal.initialize();
    // If we just came back from the Microsoft sign-in page, this finishes the sign-in.
    const result = await msal.handleRedirectPromise();
    // Use the account from that sign-in, or one remembered from earlier in this tab.
    const account = result?.account ?? msal.getAllAccounts()[0] ?? null;
    if (account) {
      msal.setActiveAccount(account);
      this.userName.set(account.name ?? account.username);
    }
    this.ready.set(true);
  }

  /** True when the page can be used. */
  get signedIn(): boolean {
    return this.isDummy || this.userName() !== null;
  }

  /** Sends the browser to the Microsoft sign-in page, then back to this app. */
  async signIn(): Promise<void> {
    await this.msal?.instance.loginRedirect({ scopes: [environment.msal.apiScope] });
  }

  /** Signs out of Microsoft and comes back to this app. */
  async signOut(): Promise<void> {
    await this.msal?.instance.logoutRedirect();
  }

  /**
   * Returns a fresh access token for our API, or null in dummy mode.
   * MSAL caches tokens and refreshes them silently when they expire.
   */
  async getAccessToken(): Promise<string | null> {
    // Dummy mode: no token.
    if (this.isDummy || !this.msal) {
      return null;
    }
    const msal = this.msal.instance;
    const account = msal.getActiveAccount();
    // Not signed in yet.
    if (!account) {
      return null;
    }
    try {
      // Get a token from the cache, or refresh it in the background.
      const result = await msal.acquireTokenSilent({ scopes: [environment.msal.apiScope], account });
      return result.accessToken;
    } catch (error) {
      // The user must sign in again (e.g. consent needed or session expired).
      if (error instanceof InteractionRequiredAuthError) {
        await msal.acquireTokenRedirect({ scopes: [environment.msal.apiScope] });
      }
      throw error;
    }
  }
}
