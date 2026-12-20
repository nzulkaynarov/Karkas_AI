import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LoginPage } from "@/pages/LoginPage";

function renderLogin(onLoggedIn = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <LoginPage onLoggedIn={onLoggedIn} />
    </QueryClientProvider>,
  );
  return onLoggedIn;
}

describe("LoginPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("logs in with a valid token and reports the identity", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({ name: "Нурбек", role: "gip", role_label: "ГИП", auth_enabled: true }),
        { status: 200 },
      ),
    );
    const onLoggedIn = renderLogin();

    expect(screen.getByRole("button", { name: /Войти/ })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Токен доступа"), { target: { value: " secret-token " } });
    fireEvent.click(screen.getByRole("button", { name: /Войти/ }));

    await waitFor(() => expect(onLoggedIn).toHaveBeenCalled());
    expect(onLoggedIn.mock.calls[0][0]).toMatchObject({ name: "Нурбек", role: "gip" });
    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe("/api/auth/login");
    expect(init?.body).toBe(JSON.stringify({ token: "secret-token" }));
  });

  it("shows an accessible error for an invalid token", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Неверный токен доступа." }), { status: 401 }),
    );
    const onLoggedIn = renderLogin();

    fireEvent.change(screen.getByLabelText("Токен доступа"), { target: { value: "bad" } });
    fireEvent.click(screen.getByRole("button", { name: /Войти/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Неверный токен доступа.");
    expect(onLoggedIn).not.toHaveBeenCalled();
  });
});
