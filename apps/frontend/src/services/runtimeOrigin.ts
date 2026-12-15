export function apiOrigin(win: { location: Pick<Location, 'origin'> } = window, override?: string): string {
  const configured = override?.trim();
  if (configured) return configured.replace(/\/+$/, '');
  return win.location.origin + '/api';
}

export const API_BASE_URL = apiOrigin(window, import.meta.env.VITE_API_BASE_URL);
export const WS_BASE_URL = API_BASE_URL.replace(/^http/, 'ws');
