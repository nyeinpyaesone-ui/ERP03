const TOKEN_KEY = "erp03_token";

export function readAuthToken(storage = globalThis.localStorage) {
  return storage?.getItem(TOKEN_KEY) ?? null;
}

export function writeAuthToken(token, storage = globalThis.localStorage) {
  if (typeof token !== "string" || token.length === 0) {
    throw new TypeError("A non-empty access token is required");
  }
  if (!storage) {
    throw new Error("Browser storage is unavailable");
  }
  storage.setItem(TOKEN_KEY, token);
}

export function clearAuthToken(storage = globalThis.localStorage) {
  storage?.removeItem(TOKEN_KEY);
}
