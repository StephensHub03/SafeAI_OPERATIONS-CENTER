/// <reference types="vite/client" />

export const PRODUCTION_API_ORIGIN = 'https://safeai-operations-api.onrender.com';

type ViteEnvironment = {
  VITE_API_URL?: string;
  PROD: boolean;
};

export function resolveApiBaseUrl(env: ViteEnvironment): string {
  const configured = env.VITE_API_URL?.trim().replace(/\/+$/, '');
  const origin = configured || (env.PROD ? PRODUCTION_API_ORIGIN : '');
  if (!origin) return '/api';
  return origin.endsWith('/api') ? origin : `${origin}/api`;
}

export const API_BASE_URL = resolveApiBaseUrl(import.meta.env);
