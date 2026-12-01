import { useState } from 'react';
import type { FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { stockAPI } from '../services/api';
import { useAuthStore } from '../store/authStore';

interface AuthPageProps {
  onAuthSuccess?: () => void;
}

export default function AuthPage({ onAuthSuccess }: AuthPageProps) {
  const setAuth = useAuthStore((s) => s.setAuth);
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [claimLegacy, setClaimLegacy] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const { data: authStatus } = useQuery({
    queryKey: ['auth-status'],
    queryFn: () => stockAPI.getAuthStatus(),
    staleTime: 10000,
  });

  const canClaimLegacy = Boolean(authStatus && !authStatus.has_users && authStatus.has_legacy_data);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    const cleanUser = username.trim();
    if (!cleanUser || !password) {
      setError('请输入用户名和密码');
      return;
    }
    if (mode === 'register') {
      if (password.length < 6) {
        setError('密码长度至少6位');
        return;
      }
      if (password !== confirmPassword) {
        setError('两次输入的密码不一致');
        return;
      }
    }

    setLoading(true);
    try {
      const res =
        mode === 'login'
          ? await stockAPI.login(cleanUser, password)
          : await stockAPI.register(
              cleanUser,
              password,
              displayName.trim() || undefined,
              canClaimLegacy ? claimLegacy : false
            );
      setAuth({
        token: res.token,
        user: res.user,
        expires_at: res.expires_at,
      });
      onAuthSuccess?.();
    } catch (err) {
      const msg = err instanceof Error ? err.message.replace(/^API Error:\s*/, '') : '操作失败';
      setError(msg);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50 dark:bg-gray-900 px-4">
      <div className="w-full max-w-md rounded-2xl border border-gray-200 bg-white p-8 shadow-lg dark:border-gray-700 dark:bg-gray-800">
        <div className="text-center">
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
            A-Stock Trading 智能交易分析系统
          </h1>
          <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
            独立账号空间 · 90天长效会话 · 本地专属 AI Key
          </p>
        </div>

        <div className="mt-6 grid grid-cols-2 rounded-lg bg-gray-100 p-1 dark:bg-gray-700">
          <button
            type="button"
            onClick={() => {
              setMode('login');
              setError('');
            }}
            className={`rounded-md py-2 text-sm font-medium transition-colors ${
              mode === 'login'
                ? 'bg-white text-blue-600 shadow dark:bg-gray-800 dark:text-blue-400'
                : 'text-gray-600 dark:text-gray-300'
            }`}
          >
            登录账号
          </button>
          <button
            type="button"
            onClick={() => {
              setMode('register');
              setError('');
            }}
            className={`rounded-md py-2 text-sm font-medium transition-colors ${
              mode === 'register'
                ? 'bg-white text-blue-600 shadow dark:bg-gray-800 dark:text-blue-400'
                : 'text-gray-600 dark:text-gray-300'
            }`}
          >
            注册新账号
          </button>
        </div>

        {error && (
          <div className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-800 dark:bg-red-900/20 dark:text-red-300">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
              用户名
            </label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="3-32位字母、数字、下划线或短横线"
              required
              autoComplete="username"
              className="mt-1 w-full rounded-lg border border-gray-300 bg-white px-3.5 py-2.5 text-sm text-gray-900 focus:ring-2 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
            />
          </div>

          {mode === 'register' && (
            <div>
              <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                显示昵称（可选）
              </label>
              <input
                type="text"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="默认同用户名"
                className="mt-1 w-full rounded-lg border border-gray-300 bg-white px-3.5 py-2.5 text-sm text-gray-900 focus:ring-2 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
              />
            </div>
          )}

          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
              密码
            </label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="至少6位"
              required
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              className="mt-1 w-full rounded-lg border border-gray-300 bg-white px-3.5 py-2.5 text-sm text-gray-900 focus:ring-2 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
            />
          </div>

          {mode === 'register' && (
            <div>
              <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                确认密码
              </label>
              <input
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="再次输入密码"
                required
                autoComplete="new-password"
                className="mt-1 w-full rounded-lg border border-gray-300 bg-white px-3.5 py-2.5 text-sm text-gray-900 focus:ring-2 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
              />
            </div>
          )}

          {mode === 'register' && canClaimLegacy && (
            <label className="flex items-center gap-2 rounded-lg bg-amber-50 p-3 text-xs text-amber-800 dark:bg-amber-900/20 dark:text-amber-300">
              <input
                type="checkbox"
                checked={claimLegacy}
                onChange={(e) => setClaimLegacy(e.target.checked)}
                className="rounded"
              />
              检测到升级前历史持仓/任务数据，是否绑定到当前首个管理员账号？
            </label>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-blue-600 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {loading
              ? mode === 'login'
                ? '正在登录...'
                : '正在创建账号...'
              : mode === 'login'
                ? '登录（保持90天有效）'
                : '注册并进入系统'}
          </button>
        </form>

        <div className="mt-6 rounded-xl bg-gray-50 p-3.5 text-xs text-gray-600 dark:bg-gray-900/60 dark:text-gray-400 space-y-1">
          <div>· 登录凭证本地签名持久化，有效期 90 天并支持活跃自动续期。</div>
          <div>· 持仓、自选、交易画像、辩论任务与历史记录严格按账号隔离。</div>
          <div>· AI API Key 仅存在您当前浏览器本地，绝不保存在服务器数据库。</div>
        </div>
      </div>
    </div>
  );
}
