import { useEffect, useRef } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider, useQueryClient } from '@tanstack/react-query';
import Home from './pages/Home';
import Watchlist from './pages/Watchlist';
import StockDetail from './pages/StockDetail';
import Tasks from './pages/Tasks';
import Strategy from './pages/Strategy';
import Settings from './pages/Settings';
import AIDebate from './pages/AIDebate';
import Portfolio from './pages/Portfolio';
import AuthPage from './pages/AuthPage';
import Layout from './components/Layout';
import { stockAPI } from './services/api';
import { useAuthStore } from './store/authStore';
import './index.css';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
      staleTime: 30000, // 30秒
    },
  },
});

function AuthGate() {
  const qc = useQueryClient();
  const { token, user, updateSession } = useAuthStore();
  const lastUserIdRef = useRef<number | null>(user?.id ?? null);

  useEffect(() => {
    const currentId = user?.id ?? null;
    if (lastUserIdRef.current !== currentId) {
      lastUserIdRef.current = currentId;
      qc.clear();
    }
  }, [user?.id, qc]);

  useEffect(() => {
    if (!token || !user) return;
    let cancelled = false;
    stockAPI
      .getMe()
      .then((res) => {
        if (cancelled) return;
        updateSession({
          user: res.user,
          token: res.token,
          expires_at: res.expires_at,
        });
      })
      .catch(() => {
        // 401 已由 request() 自动清理会话
      });
    return () => {
      cancelled = true;
    };
  }, [token, user?.id, updateSession]);

  if (!token || !user) {
    return <AuthPage onAuthSuccess={() => qc.clear()} />;
  }

  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/watchlist" element={<Watchlist />} />
        <Route path="/stock/:code" element={<StockDetail />} />
        <Route path="/tasks" element={<Tasks />} />
        <Route path="/strategy" element={<Strategy />} />
        <Route path="/portfolio" element={<Portfolio />} />
        <Route path="/ai-debate" element={<AIDebate />} />
        <Route path="/settings" element={<Settings />} />
      </Routes>
    </Layout>
  );
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter basename={import.meta.env.BASE_URL}>
        <AuthGate />
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
