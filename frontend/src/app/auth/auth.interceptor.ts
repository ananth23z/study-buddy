/**
 * auth.interceptor.ts - Adds "Authorization: Bearer <token>" to every request
 * that goes to OUR API (never to other websites). Does nothing in dummy mode.
 *
 * An interceptor runs on EVERY HttpClient request before it is sent.
 * Note: the chat stream uses fetch() instead of HttpClient, so ApiService adds
 * the token there itself.
 */

// ---- Imports
import { HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { from, switchMap } from 'rxjs';

import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';

export const authInterceptor: HttpInterceptorFn = (request, next) => {
  // Dummy mode, or a request to some other website: send it unchanged.
  if (environment.useDummyServices || !request.url.startsWith(environment.apiBaseUrl)) {
    return next(request);
  }

  const auth = inject(AuthService);

  // getAccessToken() is a Promise; `from` turns it into an Observable (what interceptors use).
  return from(auth.getAccessToken()).pipe(
    // When the token arrives, send a COPY of the request with the header added.
    switchMap((token) =>
      next(token ? request.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : request),
    ),
  );
};
