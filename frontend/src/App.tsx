import { lazy } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AppShell } from "./components/layout/AppShell";
import { WatchlistPage } from "./pages/WatchlistPage";
import { NotFoundPage } from "./pages/NotFoundPage";

function LegacyRedirect() {
  const { search, hash } = useLocation();
  return <Navigate to={{ pathname: "/", search, hash }} replace />;
}
const SuperViewPage = lazy(() => import("./pages/SuperViewPage").then(module => ({ default: module.SuperViewPage })));
const ScreenerPage = lazy(() => import("./pages/ScreenerPage"));
const PortfolioPage = lazy(() => import("./pages/PortfolioPage").then(module => ({ default: module.PortfolioPage })));
const BacktestingPage = lazy(() => import("./pages/BacktestingPage").then(module => ({ default: module.BacktestingPage })));
const NewsPage = lazy(() => import("./pages/NewsPage").then(module => ({ default: module.NewsPage })));

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<WatchlistPage />} />
        <Route path="analysis" element={<LegacyRedirect />} />
        <Route path="superview" element={<SuperViewPage />} />
        <Route path="screener" element={<ScreenerPage />} />
        <Route path="portfolio" element={<PortfolioPage />} />
        <Route path="backtesting" element={<BacktestingPage />} />
        <Route path="news" element={<NewsPage />} />
        <Route path="stocks" element={<LegacyRedirect />} />
        <Route path="crypto" element={<LegacyRedirect />} />
        <Route path="dashboard" element={<LegacyRedirect />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
