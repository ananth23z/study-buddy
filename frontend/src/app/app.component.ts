/**
 * app.component.ts - The single page of the app:
 *   left:  upload notes + list of your documents
 *   right: chat with streamed, cited answers and thumbs up/down
 *
 * State is kept in Angular SIGNALS. When a signal changes, the page updates.
 * The HTML is in app.component.html, the styles in app.component.css.
 */

// ---- Imports
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';   // For [(ngModel)] on the question box

import { ApiService, DocumentInfo, Source } from './api.service';
import { AuthService } from './auth/auth.service';

/** One chat bubble. */
interface Message {
  role: 'user' | 'assistant';
  text: string;
  question?: string;       // For assistant messages: the question it answers (sent with feedback)
  answerId?: string;       // Set when the answer is done; sent with feedback
  sources?: Source[];      // Notes the answer used
  blocked?: string;        // Set if a safety check blocked it
  error?: string;          // Set if something went wrong
  rated?: 'up' | 'down';   // Set after the user gives feedback
}

/** A new random ID for each conversation. */
function newConversationId(): string {
  return crypto.randomUUID();
}

@Component({
  selector: 'app-root',                   // Matches <app-root> in index.html
  imports: [FormsModule],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css',
})
export class AppComponent implements OnInit {
  // ---- Services
  readonly auth = inject(AuthService);    // Public: the HTML uses it
  private readonly api = inject(ApiService);

  // ---- Page state (signals)
  readonly documents = signal<DocumentInfo[]>([]);   // Left panel list
  readonly messages = signal<Message[]>([]);         // Chat bubbles
  readonly uploading = signal(false);                // Upload in progress?
  readonly thinking = signal(false);                 // Answer in progress?
  readonly notice = signal<string | null>(null);     // Warning text under the documents

  // ---- Plain fields
  question = '';                                     // Bound to the question box
  private conversationId = newConversationId();      // Current conversation
  private pollTimer: ReturnType<typeof setTimeout> | null = null;  // Document status polling

  /** Runs once when the page loads. */
  async ngOnInit(): Promise<void> {
    // Find out who is signed in (finishes a sign-in redirect if we just came back).
    await this.auth.init();
    // Load the document list if we can use the API.
    if (this.auth.signedIn) {
      await this.refreshDocuments();
    }
  }

  /**
   * Reloads the document list from the API.
   * An Azure Function processes uploads in the background, so a
   * new document starts as "queued". While any document is still queued or
   * processing, we check again every 3 seconds until it's ready or failed.
   */
  async refreshDocuments(): Promise<void> {
    try {
      const docs = await this.api.listDocuments();
      this.documents.set(docs);

      // Still waiting on any document? Schedule another check (only one at a time).
      const waiting = docs.some((d) => d.status === 'queued' || d.status === 'processing');
      if (waiting && this.pollTimer === null) {
        this.pollTimer = setTimeout(() => {
          this.pollTimer = null;
          void this.refreshDocuments();
        }, 3000);
      }
    } catch {
      this.notice.set('Could not reach the API. Is the backend running on port 8000?');
    }
  }

  /** Runs when the user picks a file. */
  async onFileSelected(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) {
      return;   // The user cancelled
    }
    this.uploading.set(true);
    this.notice.set(null);
    try {
      await this.api.uploadDocument(file);
      await this.refreshDocuments();
    } catch (error: unknown) {
      // Show the backend's error message (e.g. "Only .txt and .md files are supported").
      const detail = (error as { error?: { detail?: string } })?.error?.detail;
      this.notice.set(detail ?? 'Upload failed');
    } finally {
      this.uploading.set(false);
      input.value = '';   // Allow choosing the same file again
    }
  }

  /** Runs when the user clicks Ask (or presses Enter). */
  async ask(): Promise<void> {
    const question = this.question.trim();
    // Ignore empty questions, and don't ask twice at the same time.
    if (!question || this.thinking()) {
      return;
    }
    this.question = '';
    this.thinking.set(true);

    // ---- 1. Add the user's bubble and an empty assistant bubble to fill as tokens arrive.
    const answer: Message = { role: 'assistant', text: '', question };
    this.messages.update((list) => [...list, { role: 'user', text: question }, answer]);

    // ---- 2. Helper to change the assistant bubble.
    // Signals only notice NEW objects, so we replace the last message with a copy each time.
    const updateAnswer = (change: Partial<Message>) => {
      Object.assign(answer, change);
      this.messages.update((list) => [...list.slice(0, -1), { ...answer }]);
    };

    // ---- 3. Stream the answer and react to each event.
    try {
      await this.api.chat(question, this.conversationId, (event) => {
        switch (event.type) {
          case 'sources':
            updateAnswer({ sources: event.sources });           // Show which notes were used
            break;
          case 'token':
            updateAnswer({ text: answer.text + event.token });  // Add the next piece of text
            break;
          case 'blocked':
            updateAnswer({ text: '', blocked: event.reason });  // Hide text, show the reason
            break;
          case 'error':
            updateAnswer({ error: event.error });
            break;
          case 'done':
            updateAnswer({ answerId: event.answer_id });         // Remember it for feedback
            break;
        }
      });
    } catch {
      updateAnswer({ error: 'Could not reach the API.' });
    } finally {
      this.thinking.set(false);
    }
  }

  /** Runs when the user clicks 👍 or 👎 on answer number `index`. */
  async rate(index: number, rating: 'up' | 'down'): Promise<void> {
    const message = this.messages()[index];
    // Only rate assistant answers, and only once.
    if (message.role !== 'assistant' || message.rated) {
      return;
    }
    await this.api.sendFeedback({
      conversation_id: this.conversationId,
      answer_id: message.answerId ?? null,
      question: message.question ?? '',
      answer: message.text,
      rating,
    });
    // Mark it as rated so the buttons show the choice and are disabled.
    this.messages.update((list) => list.map((m, i) => (i === index ? { ...m, rated: rating } : m)));
  }

  /** Runs when the user clicks the delete button next to a document. */
  async deleteDocument(doc: DocumentInfo): Promise<void> {
    if (!confirm(`Delete ${doc.filename}?`)) {
      return;
    }
    try {
      await this.api.deleteDocument(doc.id);
      // Gone from the list straight away; the Functions service removes the
      // file and its search chunks in the background.
      this.documents.update((list) => list.filter((d) => d.id !== doc.id));
    } catch {
      this.notice.set('Delete failed');
    }
  }

  /** Starts a fresh conversation (the backend forgets the old history for this ID). */
  newConversation(): void {
    this.conversationId = newConversationId();
    this.messages.set([]);
  }
}
