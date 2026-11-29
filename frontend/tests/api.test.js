import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

import { api, ApiError } from "../src/services/api.js";

const originalFetch = globalThis.fetch;
const originalStorage = globalThis.localStorage;

afterEach(() => {
  globalThis.fetch = originalFetch;
  if (originalStorage === undefined) {
    delete globalThis.localStorage;
  } else {
    globalThis.localStorage = originalStorage;
  }
});

test("authenticated requests attach the bearer token", async () => {
  globalThis.localStorage = { getItem: (key) => key === "erp03_token" ? "test-jwt" : null };
  globalThis.fetch = async (url, options) => {
    assert.equal(url, "/api/auth/me");
    assert.equal(options.headers.Authorization, "Bearer test-jwt");
    return Response.json({ business_id: "tenant-a" });
  };

  assert.deepEqual(await api.me(), { business_id: "tenant-a" });
});

test("sale creation sends the request body as JSON", async () => {
  globalThis.localStorage = { getItem: () => null };
  const payload = { branch_id: "branch-a", lines: [{ product_id: "product-a", quantity: 1 }] };
  globalThis.fetch = async (url, options) => {
    assert.equal(url, "/api/sales");
    assert.equal(options.method, "POST");
    assert.equal(options.headers["Content-Type"], "application/json");
    assert.deepEqual(JSON.parse(options.body), payload);
    return Response.json({ invoice_id: "invoice-a" }, { status: 201 });
  };

  assert.deepEqual(await api.createSale(payload), { invoice_id: "invoice-a" });
});

test("non-success JSON responses retain their HTTP status and payload", async () => {
  globalThis.localStorage = { getItem: () => null };
  globalThis.fetch = async () => Response.json(
    { detail: "Permission denied" },
    { status: 403 },
  );

  await assert.rejects(
    api.health(),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 403);
      assert.deepEqual(error.data, { detail: "Permission denied" });
      return true;
    },
  );
});
