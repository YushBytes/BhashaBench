import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const router = { refresh: vi.fn(), replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const api = vi.hoisted(() => ({ forgotPassword: vi.fn(), resetPassword: vi.fn(), confirmEmail: vi.fn(), deleteAccount: vi.fn() }));
vi.mock("@/lib/api/client", async (original) => ({
  ...(await original<typeof import("@/lib/api/client")>()),
  api,
}));

import { ConfirmEmail } from "@/components/auth/confirm-email";
import { ForgotForm } from "@/components/auth/forgot-form";
import { ResetForm } from "@/components/auth/reset-form";
import { DeleteAccount } from "@/components/settings/delete-account";
import { ApiError } from "@/lib/api/client";

const refusal = (message: string) => new ApiError(message, { kind: "http", status: 422 });

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  window.location.hash = "";
});

describe("account forms", () => {
  it("never claims that an address has an account", async () => {
    const user = userEvent.setup();
    render(<ForgotForm />);
    await user.type(screen.getByLabelText("Email"), "me@example.test");
    await user.click(screen.getByRole("button", { name: "Send me a link" }));
    expect((await screen.findByRole("status")).textContent).toMatch(/^If me@example.test has an account/);
  });

  it("resets with the token from the link, and shows a refused link", async () => {
    const user = userEvent.setup();
    render(<ResetForm />);
    await user.type(screen.getByLabelText("New password"), "a long enough phrase");
    const save = screen.getByRole("button", { name: "Save new password" });
    await user.click(save);
    expect(api.resetPassword).not.toHaveBeenCalled(); // no token in the link

    window.location.hash = "#the-token";
    api.resetPassword.mockRejectedValueOnce(refusal("this link has expired"));
    await user.click(save);
    expect((await screen.findByRole("alert")).textContent).toBe("This link has expired.");
    await user.click(save);
    expect(api.resetPassword).toHaveBeenLastCalledWith("the-token", "a long enough phrase");
    expect(router.replace).toHaveBeenCalledWith("/login?password_changed=1");
  });

  it("confirms an address only when asked to", async () => {
    window.location.hash = "#the-token";
    render(<ConfirmEmail />);
    expect(api.confirmEmail).not.toHaveBeenCalled();
    await userEvent.setup().click(screen.getByRole("button", { name: "Confirm my email" }));
    expect(api.confirmEmail).toHaveBeenCalledWith("the-token");
    expect(await screen.findByText("Your email address is confirmed.")).toBeTruthy();
  });

  it("deletes nothing without the password", async () => {
    const user = userEvent.setup();
    render(<DeleteAccount />);
    await user.click(screen.getByRole("button", { name: "Delete my account" }));
    expect(api.deleteAccount).not.toHaveBeenCalled();
    api.deleteAccount.mockRejectedValue(refusal("the password is incorrect"));
    await user.type(screen.getByLabelText("Your password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Delete my account" }));
    expect((await screen.findByRole("alert")).textContent).toBe("The password is incorrect.");
  });
});
