import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import App from './App';
import { AuthGate } from './components/AuthGate';
import { pathToView } from './lib/routes';
import { useStudioStore } from './store/useStudioStore';

// Open the page the URL points at (e.g. /jobs) before the first render.
useStudioStore.setState({ workspaceView: pathToView(window.location.pathname) });

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthGate>
      <App />
    </AuthGate>
  </StrictMode>
);
