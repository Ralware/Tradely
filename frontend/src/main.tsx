import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { App } from './App';
import { SelectedInstrumentProvider } from './contexts/SelectedInstrumentContext';
import { portfolioService } from './services/portfolioService';
import { readStoredTheme, setThemeMode } from './styles/theme';
import './styles/theme.css';
import './styles/index.css';
import './styles/workstation.css';
import './styles/overlays.css';
import './styles/symbol-selector.css';

// The inline <head> script already applied the stored theme before paint;
// re-applying here keeps <meta name="theme-color"> and other tabs in sync.
setThemeMode(readStoredTheme());
window.addEventListener('storage', (event) => {
  if (event.key === 'tradely.theme' && (event.newValue === 'dark' || event.newValue === 'light')) {
    setThemeMode(event.newValue);
  }
});

// Hydration runs outside route/component lifecycles and does not block app startup.
const unsubscribeWarmup = portfolioService.subscribeWatchlist(() => {
  if (!portfolioService.getCachedWatchlist()?.items.length) return;
  void import('./services/snapshotHydrator').then(({ snapshotHydrator }) => {
    unsubscribeWarmup();
    return snapshotHydrator.start();
  }).catch(error => console.warn('Could not warm watchlist analytics', error));
});
void portfolioService.getWatchlist().catch(error => console.warn('Watchlist unavailable', error));

const container = document.getElementById('root');
if (!container) {
  throw new Error('Root element #root was not found in index.html');
}

createRoot(container).render(
  <StrictMode>
    <BrowserRouter>
      <SelectedInstrumentProvider>
        <App />
      </SelectedInstrumentProvider>
    </BrowserRouter>
  </StrictMode>,
);
