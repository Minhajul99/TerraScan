/** Where the API is. Set VITE_API_URL when the app is built or started to change it. */
export const API_URL: string =
  import.meta.env.VITE_API_URL ??
  (import.meta.env.DEV ? "http://127.0.0.1:8000/api/v1" : "/api/v1");
