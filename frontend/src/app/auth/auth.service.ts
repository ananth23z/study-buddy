/**
 * auth.service.ts - Sign-in with Microsoft Entra ID (MSAL Angular), and
 * access tokens for our API (scope = environment.msal.apiScope).
 */
import { Injectable, inject, signal } from '@angular/core';
import { MsalService } from '@azure/msal-angular';
import { InteractionRequiredAuthError } from '@azure/msal-browser';

import { environment } from '../../environments/environment';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly msal = inject(MsalService);

  readonly ready = signal(false);                    // True once the sign-in state is known
  readonly userName = signal<string | null>(null);   // Shown in the header

  /** Called once at startup. Finishes a sign-in redirect if we just came back from Microsoft. */
  async init(): Promise<void> {
    const msal = this.msal.instance;
    await msal.initialize();
    const result = await msal.handleRedirectPromise();
    const account = result?.account ?? msal.getAllAccounts()[0] ?? null;
    if (account) {
      msal.setActiveAccount(account);
      this.userName.set(account.name ?? account.username);
    }
    this.ready.set(true);
  }

  get signedIn(): boolean {
    return this.userName() !== null;
  }

  async signIn(): Promise<void> {
    await this.msal.instance.loginRedirect({ scopes: [environment.msal.apiScope] });
  }

  async signOut(): Promise<void> {
    await this.msal.instance.logoutRedirect();
  }

  /** A fresh access token for our API. MSAL caches and silently refreshes it. */
  async getAccessToken(): Promise<string | null> {
    const msal = this.msal.instance;
    const account = msal.getActiveAccount();
    if (!account) {
      return null;
    }
    try {
      const result = await msal.acquireTokenSilent({ scopes: [environment.msal.apiScope], account });
      return result.accessToken;
    } catch (error) {
      if (error instanceof InteractionRequiredAuthError) {
        // Consent needed or session expired: send the user to sign in again.
        await msal.acquireTokenRedirect({ scopes: [environment.msal.apiScope] });
      }
      throw error;
    }
  }
}
