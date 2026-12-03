/**
 * api.service.ts - All calls from the browser to the FastAPI backend.
 */

// ---- Imports
import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../environments/environment';
import { AuthService } from './auth/auth.service';

// ---- Shapes of the data the backend sends back (must match the Python side).

/** One uploaded document (matches DocumentRecord in the backend). */
export interface DocumentInfo {
  id: string;
  filename: string;
  status: 'queued' | 'processing' | 'ready' | 'failed';
  chunk_count: number;
  error: string | null;
}

/** One source used in an answer. */
export interface Source {
  n: number;          // Citation number: [1], [2]...
  filename: string;
  text: string;       // Short preview of the note
  score: number;
}

/** One Server-Sent Event from POST /api/chat. The `type` says which kind it is. */
export type ChatEvent =
  | { type: 'sources'; sources: Source[] }
  | { type: 'token'; token: string }
  | { type: 'blocked'; reason: string }
  | { type: 'done'; conversation_id: string }
  | { type: 'error'; error: string };

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  // Backend address, e.g. http://localhost:8000
  private readonly base = environment.apiBaseUrl;

  /** GET /api/documents - your documents. firstValueFrom turns the Observable into a Promise. */
  listDocuments(): Promise<DocumentInfo[]> {
    return firstValueFrom(this.http.get<DocumentInfo[]>(`${this.base}/api/documents`));
  }

  /** POST /api/documents - upload one file as a form (field name "file"). */
  uploadDocument(file: File): Promise<DocumentInfo> {
    const form = new FormData();
    form.append('file', file);
    return firstValueFrom(this.http.post<DocumentInfo>(`${this.base}/api/documents`, form));
  }

  /** POST /api/feedback - thumbs up/down. */
  sendFeedback(body: {
    conversation_id: string;
    question: string;
    answer: string;
    rating: 'up' | 'down';
  }): Promise<unknown> {
    return firstValueFrom(this.http.post(`${this.base}/api/feedback`, body));
  }

  /**
   * POST /api/chat - streams the answer.
   * We use fetch() because the browser's EventSource can only do GET requests
   * and can't send an Authorization header.
   * `onEvent` is called for every event as it arrives.
   */
  async chat(message: string, conversationId: string, onEvent: (event: ChatEvent) => void): Promise<void> {
    // ---- 1. Headers (plus the sign-in token in Azure mode).
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    const token = await this.auth.getAccessToken();
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    // ---- 2. Send the question.
    const response = await fetch(`${this.base}/api/chat`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ message, conversation_id: conversationId }),
    });

    // Error status (e.g. 401, 429) or no body: report it and stop.
    if (!response.ok || !response.body) {
      onEvent({ type: 'error', error: `Request failed (${response.status})` });
      return;
    }

    // ---- 3. Read the stream piece by piece, turning bytes into text.
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = '';   // Text received but not yet handled
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;   // The server closed the stream
      }
      buffer += value;

      // Events are separated by a blank line ("\n\n").
      const events = buffer.split('\n\n');
      // The last part may be an incomplete event; keep it for the next round.
      buffer = events.pop() ?? '';

      // ---- 4. Handle each complete event: find the "data: " line and parse its JSON.
      for (const raw of events) {
        const dataLine = raw.split('\n').find((line) => line.startsWith('data: '));
        if (dataLine) {
          onEvent(JSON.parse(dataLine.slice('data: '.length)) as ChatEvent);
        }
      }
    }
  }
}
