import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiPost } from "./api";

const sentRequest = () => vi.mocked(fetch).mock.calls[0][1] as RequestInit;

function respondWith(status: number, body: unknown, statusText = "Status text") {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: status >= 200 && status < 300,
      status,
      statusText,
      json: async () => {
        if (body === undefined) throw new SyntaxError("no body");
        return body;
      },
    }),
  );
}

async function failureOf(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (failure) {
    return failure as ApiError;
  }
  throw new Error("expected the request to fail");
}

describe("api errors", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("keeps the 409 refusal body so callers can read the code and who took the call", async () => {
    const refusal = { code: "already_taken_over", message: "Already taken over by Meera Iyer", takenOverBy: "Meera Iyer" };
    respondWith(409, refusal);

    const error = await failureOf(apiPost("/escalations/e1/accept"));

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(409);
    expect(error.body).toEqual(refusal);
  });

  it("uses the server's detail as the message when it has one", async () => {
    respondWith(404, { detail: "Escalation not found." });

    const error = await failureOf(apiPost("/escalations/nope/accept"));

    expect(error.message).toBe("Escalation not found.");
  });

  it("falls back to the status text when the body has no detail", async () => {
    respondWith(409, { code: "caller_left" }, "Conflict");

    const error = await failureOf(apiPost("/escalations/e1/accept"));

    expect(error.message).toBe("Conflict");
  });

  it("has no body when the response is not JSON", async () => {
    respondWith(502, undefined, "Bad Gateway");

    const error = await failureOf(apiPost("/escalations/e1/accept"));

    expect(error.body).toBeNull();
    expect(error.message).toBe("Bad Gateway");
  });

  it("returns the parsed body on success", async () => {
    respondWith(200, { audioTicket: "t" });

    await expect(apiPost("/escalations/e1/accept")).resolves.toEqual({ audioTicket: "t" });
  });

  describe("request bodies", () => {
    it("sends a FormData body untouched, with no content-type so the browser adds the multipart boundary", async () => {
      respondWith(201, { id: "c1" });
      const form = new FormData();
      form.append("name", "December reminders");

      await apiPost("/campaigns", form);

      expect(sentRequest().body).toBe(form);
      expect(sentRequest().headers).toBeUndefined();
    });

    it("sends other bodies as JSON with a JSON content-type", async () => {
      respondWith(200, {});

      await apiPost("/softphone/decline", { ticket: "t1" });

      expect(sentRequest().headers).toEqual({ "Content-Type": "application/json" });
      expect(sentRequest().body).toBe(JSON.stringify({ ticket: "t1" }));
    });

    it("sends no body and no headers when there is none", async () => {
      respondWith(204, undefined);

      await apiPost("/campaigns/c1/run");

      expect(sentRequest().body).toBeUndefined();
      expect(sentRequest().headers).toBeUndefined();
    });
  });
});
