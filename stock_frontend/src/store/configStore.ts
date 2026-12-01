/**
 * 配置状态管理（仅保存在浏览器 localStorage，按登录用户名隔离，绝不上传服务器数据库）
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { useAuthStore } from './authStore';

export function resolveDefaultApiBaseUrl(): string {
  const envUrl = import.meta.env.VITE_API_BASE_URL;
  if (envUrl) return envUrl;
  if (typeof window !== 'undefined' && window.location.port !== '5173') {
    return window.location.origin;
  }
  return 'http://127.0.0.1:5010';
}

interface UserAIConfig {
  defaultAiProvider: string;
  providerKeys: Record<string, string>;
  providerModels: Record<string, string>;
}

function emptyUserAIConfig(): UserAIConfig {
  return {
    defaultAiProvider: 'deepseek',
    providerKeys: {},
    providerModels: {},
  };
}

function getActiveUserKey(): string {
  return useAuthStore.getState().user?.username || '_guest';
}

interface ConfigState {
  apiBaseURL: string;
  userConfigs: Record<string, UserAIConfig>;
  setApiBaseURL: (url: string) => void;
  getDefaultAiProvider: () => string;
  setDefaultAiProvider: (provider: string) => void;
  setProviderApiKey: (provider: string, key: string) => void;
  getProviderApiKey: (provider: string) => string;
  setProviderModel: (provider: string, model: string) => void;
  getProviderModel: (provider: string) => string;
  clearLocalKeys: () => void;
}

export const useConfigStore = create<ConfigState>()(
  persist(
    (set, get) => ({
      apiBaseURL: resolveDefaultApiBaseUrl(),
      userConfigs: {},
      setApiBaseURL: (url) => set({ apiBaseURL: url }),
      getDefaultAiProvider: () => {
        const uk = getActiveUserKey();
        return get().userConfigs[uk]?.defaultAiProvider || 'deepseek';
      },
      setDefaultAiProvider: (provider) => {
        const uk = getActiveUserKey();
        set((state) => {
          const prev = state.userConfigs[uk] || emptyUserAIConfig();
          return {
            userConfigs: {
              ...state.userConfigs,
              [uk]: { ...prev, defaultAiProvider: provider },
            },
          };
        });
      },
      setProviderApiKey: (provider, key) => {
        const uk = getActiveUserKey();
        set((state) => {
          const prev = state.userConfigs[uk] || emptyUserAIConfig();
          return {
            userConfigs: {
              ...state.userConfigs,
              [uk]: {
                ...prev,
                providerKeys: { ...prev.providerKeys, [provider]: key },
              },
            },
          };
        });
      },
      getProviderApiKey: (provider) => {
        const uk = getActiveUserKey();
        return get().userConfigs[uk]?.providerKeys?.[provider] || '';
      },
      setProviderModel: (provider, model) => {
        const uk = getActiveUserKey();
        set((state) => {
          const prev = state.userConfigs[uk] || emptyUserAIConfig();
          return {
            userConfigs: {
              ...state.userConfigs,
              [uk]: {
                ...prev,
                providerModels: { ...prev.providerModels, [provider]: model },
              },
            },
          };
        });
      },
      getProviderModel: (provider) => {
        const uk = getActiveUserKey();
        return get().userConfigs[uk]?.providerModels?.[provider] || '';
      },
      clearLocalKeys: () => {
        const uk = getActiveUserKey();
        set((state) => {
          const prev = state.userConfigs[uk] || emptyUserAIConfig();
          return {
            userConfigs: {
              ...state.userConfigs,
              [uk]: { ...prev, providerKeys: {} },
            },
          };
        });
      },
    }),
    {
      name: 'stock-config-v2',
    }
  )
);
