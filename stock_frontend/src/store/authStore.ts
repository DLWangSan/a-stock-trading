/**
 * 登录认证状态管理（90天长效签名会话，持久化保存在本地 localStorage）
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export interface AuthUser {
  id: number;
  username: string;
  display_name: string;
  is_admin: boolean;
  created_at?: string | null;
  last_login_at?: string | null;
}

interface AuthState {
  token: string | null;
  user: AuthUser | null;
  expiresAt: string | null;
  setAuth: (payload: { token: string; user: AuthUser; expires_at?: string | null }) => void;
  updateSession: (payload: { user?: AuthUser; token?: string; expires_at?: string | null }) => void;
  clearAuth: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      expiresAt: null,
      setAuth: ({ token, user, expires_at }) =>
        set({
          token,
          user,
          expiresAt: expires_at ?? null,
        }),
      updateSession: ({ user, token, expires_at }) =>
        set((state) => ({
          user: user ?? state.user,
          token: token ?? state.token,
          expiresAt: expires_at ?? state.expiresAt,
        })),
      clearAuth: () =>
        set({
          token: null,
          user: null,
          expiresAt: null,
        }),
    }),
    {
      name: 'stock-auth',
    }
  )
);
