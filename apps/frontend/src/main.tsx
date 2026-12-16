import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import { AppErrorBoundary, UnhandledOperationNotice } from '@/shared/components/AppErrorBoundary';
import plexSans from './assets/plex-sans.woff2?inline';
import plexMono from './assets/plex-mono.woff2?inline';
import './index.css';

// Load packaged font bytes in the renderer so Chromium does not need to fetch separate font URLs.
for (const [family, source, weight] of [['IBM Plex Sans', plexSans, '400 600'], ['IBM Plex Mono', plexMono, '400']]) {
  const bytes = Uint8Array.from(atob(source.slice(source.indexOf(',') + 1)), (character) => character.charCodeAt(0));
  const font = new FontFace(family, bytes, { weight });
  document.fonts.add(font);
  void font.loaded.catch(() => document.fonts.delete(font));
}

ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
  <React.StrictMode>
    <AppErrorBoundary><App /></AppErrorBoundary>
    <UnhandledOperationNotice />
  </React.StrictMode>
);
