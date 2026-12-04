/**
 * main.ts - Starts the Angular app.
 * `appConfig` (app.config.ts) lists the services the app needs.
 */
import { bootstrapApplication } from '@angular/platform-browser';

import { AppComponent } from './app/app.component';
import { appConfig } from './app/app.config';

bootstrapApplication(AppComponent, appConfig).catch((err) => console.error(err));
