import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import { SignInForm } from "./sign-in-form";

const replace = vi.fn();
const apiPost = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiPost: (...args: unknown[]) => apiPost(...args),
}));

async function submit(email: string, password: string) {
  await userEvent.type(screen.getByLabelText("Email"), email);
  await userEvent.type(screen.getByLabelText("Password"), password);
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("sign-in form", () => {
  beforeEach(() => {
    replace.mockReset();
    apiPost.mockReset();
  });

  it("sends the entered credentials and opens the call list on success", async () => {
    apiPost.mockResolvedValue({});
    render(<SignInForm />);

    await submit("priya.nair@novabank.example", "secret-pass");

    expect(apiPost).toHaveBeenCalledWith(
      "/auth/sign-in",
      { email: "priya.nair@novabank.example", password: "secret-pass" },
      { redirectOnUnauthorized: false },
    );
    expect(replace).toHaveBeenCalledWith("/calls");
  });

  it("shows one message that does not say whether the email or the password was wrong", async () => {
    apiPost.mockRejectedValue(new ApiError(401, "Incorrect email or password."));
    render(<SignInForm />);

    await submit("nobody@novabank.example", "whatever");

    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
    expect(replace).not.toHaveBeenCalled();
  });

  it("shows the same message whatever the server's wording for a rejection", async () => {
    apiPost.mockRejectedValue(new ApiError(401, "No such user"));
    render(<SignInForm />);

    await submit("nobody@novabank.example", "whatever");

    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
  });

  it("marks both fields invalid and links them to the error", async () => {
    apiPost.mockRejectedValue(new ApiError(401, "x"));
    render(<SignInForm />);

    await submit("a@b.c", "wrong");

    const alert = await screen.findByRole("alert");
    for (const field of [screen.getByLabelText("Email"), screen.getByLabelText("Password")]) {
      expect(field).toHaveAttribute("aria-invalid", "true");
      expect(field).toHaveAttribute("aria-describedby", alert.id);
    }
  });

  it("shows the same message for a blank form without calling the server", async () => {
    render(<SignInForm />);

    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
    expect(apiPost).not.toHaveBeenCalled();
  });

  it.each([
    ["email", "", "secret-pass"],
    ["password", "a@b.c", ""],
    ["email that is only spaces", "   ", "secret-pass"],
  ])("does not call the server when the %s is missing", async (_label, email, password) => {
    render(<SignInForm />);
    if (email) await userEvent.type(screen.getByLabelText("Email"), email);
    if (password) await userEvent.type(screen.getByLabelText("Password"), password);

    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
    expect(apiPost).not.toHaveBeenCalled();
  });

  it("trims spaces around the email before sending it", async () => {
    apiPost.mockResolvedValue({});
    render(<SignInForm />);

    await submit("  priya.nair@novabank.example  ", "secret-pass");

    expect(apiPost).toHaveBeenCalledWith(
      "/auth/sign-in",
      { email: "priya.nair@novabank.example", password: "secret-pass" },
      expect.anything(),
    );
  });

  it("sends the password exactly as typed, spaces included", async () => {
    apiPost.mockResolvedValue({});
    render(<SignInForm />);

    await submit("a@b.c", " pass word ");

    expect(apiPost).toHaveBeenCalledWith("/auth/sign-in", { email: "a@b.c", password: " pass word " }, expect.anything());
  });

  it.each([400, 401, 422])("shows the incorrect-credentials message for a %i response", async (status) => {
    apiPost.mockRejectedValue(new ApiError(status, "anything"));
    render(<SignInForm />);

    await submit("a@b.c", "wrong");

    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
  });

  it("tells the user to wait when sign-in is throttled, whatever the server's wording", async () => {
    apiPost.mockRejectedValue(new ApiError(429, "anything"));
    render(<SignInForm />);

    await submit("a@b.c", "secret-pass");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Too many sign-in attempts. Try again in 15 minutes.");
    expect(alert).not.toHaveTextContent("Incorrect email or password.");
    expect(replace).not.toHaveBeenCalled();
  });

  it("announces the throttle message in the same alert and links both fields to it", async () => {
    apiPost.mockRejectedValue(new ApiError(429, "anything"));
    render(<SignInForm />);

    await submit("a@b.c", "secret-pass");

    const alert = await screen.findByRole("alert");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    for (const field of [screen.getByLabelText("Email"), screen.getByLabelText("Password")]) {
      expect(field).toHaveAttribute("aria-invalid", "true");
      expect(field).toHaveAttribute("aria-describedby", alert.id);
    }
  });

  it("keeps the form usable after being throttled so the user can try again later", async () => {
    apiPost.mockRejectedValue(new ApiError(429, "anything"));
    render(<SignInForm />);
    await submit("a@b.c", "secret-pass");
    await screen.findByRole("alert");

    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
  });

  it("replaces the throttle message with the credentials message when the next attempt is rejected", async () => {
    apiPost.mockRejectedValueOnce(new ApiError(429, "x")).mockRejectedValueOnce(new ApiError(401, "x"));
    render(<SignInForm />);
    await submit("a@b.c", "secret-pass");
    await screen.findByText("Too many sign-in attempts. Try again in 15 minutes.");

    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
  });

  it.each([500, 502, 503])("says the server could not be reached for a %i response", async (status) => {
    apiPost.mockRejectedValue(new ApiError(status, "boom"));
    render(<SignInForm />);

    await submit("a@b.c", "secret-pass");

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't reach the server. Try again.");
  });

  it("clears the blank-form message once a real attempt is made", async () => {
    apiPost.mockResolvedValue({});
    render(<SignInForm />);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await screen.findByRole("alert");

    await submit("a@b.c", "secret-pass");

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("says the server could not be reached when the failure is not a rejection", async () => {
    apiPost.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<SignInForm />);

    await submit("priya.nair@novabank.example", "secret-pass");

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't reach the server. Try again.");
  });

  it("lets the user try again after a failure", async () => {
    apiPost.mockRejectedValue(new ApiError(401, "x"));
    render(<SignInForm />);
    await submit("a@b.c", "wrong");
    await screen.findByRole("alert");

    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
  });
});
