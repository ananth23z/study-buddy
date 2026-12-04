/**
 * api.service.ts - All calls from the browser to the API service.
 */
import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { environment } from '../environments/environment';
import { AuthService } from './auth/auth.service';

/** True for URLs of our API (the interceptor only adds tokens to these). */
export function isApiUrl(url: string): boolean {
  return url.startsWith(`${environment.apiBaseUrl}/api/`);
}

export interface DocumentInfo {
  id: string;
  filename: string;
  status: 'queued' | 'processing' | 'ready' | 'failed';
  chunk_count: number;
  error: string | null;
}

export interface Source {
  n: number;
  filename: string;
  text: string;
  score: number;
}

/** One Server-Sent Event from POST /api/chat. */
export type ChatEvent =
  | { type: 'sources'; sources: Source[] }
  | { type: 'token'; token: string }
  | { type: 'blocked'; reason: string }
  | { type: 'done'; answer_id: string; conversation_id: string }
  | { type: 'error'; error: string };

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  private readonly base = environment.apiBaseUrl;

  listDocuments(): Promise<DocumentInfo[]> {
    return firstValueFrom(this.http.get<DocumentInfo[]>(`${this.base}/api/documents`));
  }

  uploadDocument(file: File): Promise<DocumentInfo> {
    const form = new FormData();
    form.append('file', file);
    return firstValueFrom(this.http.post<DocumentInfo>(`${this.base}/api/documents`, form));
  }

  deleteDocument(id: string): Promise<unknown> {
    return firstValueFrom(this.http.delete(`${this.base}/api/documents/${encodeURIComponent(id)}`));
  }

  sendFeedback(body: {
    conversation_id: string;
    answer_id: string | null;
    question: string;
    answer: string;
    rating: 'up' | 'down';
  }): Promise<unknown> {
    return firstValueFrom(this.http.post(`${this.base}/api/feedback`, body));
  }

  /**
   * POST /api/chat and read the SSE stream. fetch() is used because the
   * browser's EventSource can't POST or send an Authorization header.
   */
  async chat(message: string, conversationId: string, onEvent: (event: ChatEvent) => void): Promise<void> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    const token = await this.auth.getAccessToken();
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    const response = await fetch(`${this.base}/api/chat`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ message, conversation_id: conversationId }),
    });
    if (!response.ok || !response.body) {
      const reason = response.status === 429 ? 'Too many questions - wait a minute' : `Request failed (${response.status})`;
      onEvent({ type: 'error', error: reason });
      return;
    }

    // Events are separated by a blank line; the last piece may be incomplete, so keep it.
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = '';
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      buffer += value;
      const events = buffer.split('\n\n');
      buffer = events.pop() ?? '';
      for (const raw of events) {
        const dataLine = raw.split('\n').find((line) => line.startsWith('data: '));
        if (dataLine) {
          onEvent(JSON.parse(dataLine.slice('data: '.length)) as ChatEvent);
        }
      }
    }
  }
}
