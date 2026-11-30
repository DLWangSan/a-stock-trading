/**
 * 配置状态管理（仅保存在浏览器 localStorage，不向服务器持久化 API Key）
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export function resolveDefaultApiBaseUrl(): string {
  const envUrl = import.meta.env.VITE_API_BASE_URL;
  if (envUrl) return envUrl;
  if (typeof window !== 'undefined' && window.location.port !== '5173') {
    return window.location.origin;
  }
  return 'http://127.0.0.1:5010';
}

interface ConfigState {
  apiBaseURL: string;
  openaiApiKey: string;
  deepseekApiKey: string;
  qwenApiKey: string;
  geminiApiKey: string;
  siliconflowApiKey: string;
  grokApiKey: string;
  defaultAiProvider: string;
  providerModels: Record<string, string>;
  setApiBaseURL: (url: string) => void;
  setProviderApiKey: (provider: string, key: string) => void;
  getProviderApiKey: (provider: string) => string;
  setProviderModel: (provider: string, model: string) => void;
  getProviderModel: (provider: string) => string;
  setOpenaiApiKey: (key: string) => void;
  setDeepseekApiKey: (key: string) => void;
  setQwenApiKey: (key: string) => void;
  setGeminiApiKey: (key: string) => void;
  setSiliconflowApiKey: (key: string) => void;
  setGrokApiKey: (key: string) => void;
  setDefaultAiProvider: (provider: string) => void;
  clearLocalKeys: () => void;
}

const KEY_FIELD_MAP: Record<string, keyof Pick<ConfigState, 'openaiApiKey' | 'deepseekApiKey' | 'qwenApiKey' | 'geminiApiKey' | 'siliconflowApiKey' | 'grokApiKey'>> = {
  openai: 'openaiApiKey',
  deepseek: 'deepseekApiKey',
  qwen: 'qwenApiKey',
  gemini: 'geminiApiKey',
  siliconflow: 'siliconflowApiKey',
  grok: 'grokApiKey',
};

export const useConfigStore = create<ConfigState>()(
  persist(
    (set, get) => ({
      apiBaseURL: resolveDefaultApiBaseUrl(),
      openaiApiKey: '',
      deepseekApiKey: '',
      qwenApiKey: '',
      geminiApiKey: '',
      siliconflowApiKey: '',
      grokApiKey: '',
      defaultAiProvider: 'deepseek',
      providerModels: {},
      setApiBaseURL: (url) => set({ apiBaseURL: url }),
      setProviderApiKey: (provider, key) => {
        const field = KEY_FIELD_MAP[provider];
        if (field) {
          set({ [field]: key } as Partial<ConfigState>);
        }
      },
      getProviderApiKey: (provider) => {
        const field = KEY_FIELD_MAP[provider];
        return field ? (get()[field] || '') : '';
      },
      setProviderModel: (provider, model) =>
        set((state) => ({
          providerModels: { ...state.providerModels, [provider]: model },
        })),
      getProviderModel: (provider) => get().providerModels?.[provider] || '',
      setOpenaiApiKey: (key) => set({ openaiApiKey: key }),
      setDeepseekApiKey: (key) => set({ deepseekApiKey: key }),
      setQwenApiKey: (key) => set({ qwenApiKey: key }),
      setGeminiApiKey: (key) => set({ geminiApiKey: key }),
      setSiliconflowApiKey: (key) => set({ siliconflowApiKey: key }),
      setGrokApiKey: (key) => set({ grokApiKey: key }),
      setDefaultAiProvider: (provider) => set({ defaultAiProvider: provider }),
      clearLocalKeys: () =>
        set({
          openaiApiKey: '',
          deepseekApiKey: '',
          qwenApiKey: '',
          geminiApiKey: '',
          siliconflowApiKey: '',
          grokApiKey: '',
        }),
    }),
    {
      name: 'stock-config',
    }
  )
);

