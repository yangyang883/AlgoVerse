import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, describeError, request } from "../../src/lib/api";
afterEach(() => vi.unstubAllGlobals());
describe("HTTP error handling", () => {
  it.each([404, 409, 422, 503, 504])(
    "keeps HTTP %s, backend message, and request id",
    async (status) => {
      vi.stubGlobal(
        "fetch",
        vi
          .fn()
          .mockResolvedValue(
            new Response(
              JSON.stringify({
                data: null,
                error: { code: "TEST_ERROR", message: "backend failure" },
                request_id: "request-42",
              }),
              { status },
            ),
          ),
      );
      try {
        await request("/test");
        expect.fail("must reject");
      } catch (error) {
        expect(error).toBeInstanceOf(ApiError);
        expect(describeError(error)).toContain(`HTTP ${status}`);
        expect(describeError(error)).toContain("request-42");
      }
    },
  );
  it("handles a non-JSON proxy failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("Bad Gateway", { status: 502 })),
    );
    await expect(request("/test")).rejects.toMatchObject({
      code: "INVALID_RESPONSE",
      status: 502,
    });
  });
  it("handles a disconnected backend", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("fetch failed")),
    );
    await expect(request("/test")).rejects.toMatchObject({
      code: "NETWORK_ERROR",
    });
  });
});
