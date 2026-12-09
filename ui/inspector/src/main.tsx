import React from 'react';
import { createRoot } from 'react-dom/client';
import '@xyflow/react/dist/style.css';
import './styles.css';
import { App } from './App';
import { createBlueprintRuntime } from './runtime';
import type { InspectorPayload } from './types';

function bootstrap() {
  const dataEl = document.getElementById('statechart-ir-data');
  const appEl = document.getElementById('interactive-app');
  if (!dataEl || !appEl) return;

  let payload: InspectorPayload;
  try {
    payload = JSON.parse(dataEl.textContent || '');
  } catch (err) {
    console.error('Failed to parse embedded blueprint data:', err);
    return;
  }

  const runtime = createBlueprintRuntime(payload);

  const fallback = document.getElementById('static-fallback');
  if (fallback) fallback.hidden = true;
  appEl.hidden = false;

  createRoot(appEl).render(
    <React.StrictMode>
      <App payload={payload} runtime={runtime} />
    </React.StrictMode>,
  );
}

bootstrap();
