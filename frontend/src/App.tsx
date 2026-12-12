import { lazy, useEffect } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/layout/AppShell";
import { WatchlistPage } from "./pages/WatchlistPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { apiRequest } from "./services/api";

const AnalysisPage = lazy(() => import("./pages/AnalysisPage").then(module => ({ default: module.AnalysisPage })));
const SuperViewPage = lazy(() => import("./pages/SuperViewPage").then(module => ({ default: module.SuperViewPage })));
const PortfolioPage = lazy(() => import("./pages/PortfolioPage").then(module => ({ default: module.PortfolioPage })));
const BacktestingPage = lazy(() => import("./pages/BacktestingPage").then(module => ({ default: module.BacktestingPage })));
const NewsPage = lazy(() => import("./pages/NewsPage").then(module => ({ default: module.NewsPage })));

export function App() {
  useEffect(() => {
    const controller = new AbortController();
    void apiRequest('/api/market/synchronization', {
      method: 'POST', query: { verify: true }, signal: controller.signal,
    }).catch((error: unknown) => {
      if (!controller.signal.aborted && import.meta.env.DEV) console.warn('Market synchronization status unavailable', error);
    });
    return () => controller.abort();
  }, []);

  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<WatchlistPage />} />
        <Route path="analysis" element={<AnalysisPage />} />
        <Route path="superview" element={<SuperViewPage />} />
        <Route path="portfolio" element={<PortfolioPage />} />
        <Route path="backtesting" element={<BacktestingPage />} />
        <Route path="news" element={<NewsPage />} />
        <Route path="stocks" element={<Navigate to="/analysis" replace />} />
        <Route path="crypto" element={<Navigate to="/analysis" replace />} />
        <Route path="dashboard" element={<Navigate to="/" replace />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
