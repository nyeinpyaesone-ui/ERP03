import assert from "node:assert/strict";
import test from "node:test";

import {
  clearAuthToken,
  readAuthToken,
  writeAuthToken,
} from "../src/services/token-storage.js";

function createStorage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  };
}

test("stores and reads the access token under the application key", () => {
  const storage = createStorage();

  writeAuthToken("signed-access-token", storage);

  assert.equal(readAuthToken(storage), "signed-access-token");
});

test("clears the stored access token", () => {
  const storage = createStorage();
  writeAuthToken("signed-access-token", storage);

  clearAuthToken(storage);

  assert.equal(readAuthToken(storage), null);
});

test("rejects empty access tokens", () => {
  const storage = createStorage();

  assert.throws(() => writeAuthToken("", storage), {
    name: "TypeError",
    message: "A non-empty access token is required",
  });
});

test("returns null when browser storage is unavailable", () => {
  assert.equal(readAuthToken(null), null);
});
