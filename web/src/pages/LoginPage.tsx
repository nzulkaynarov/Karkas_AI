import { useMutation } from "@tanstack/react-query";
import { KeyRound, Layers } from "lucide-react";
import { useState } from "react";

import { Button, Card, Input } from "@/components/ui";
import { api } from "@/lib/api";
import type { AuthMe } from "@/types/api";

export function LoginPage({ onLoggedIn }: { onLoggedIn: (me: AuthMe) => void }) {
  const [token, setToken] = useState("");
  const loginM = useMutation({
    mutationFn: (value: string) => api.login(value),
    onSuccess: onLoggedIn,
  });

  return (
    <div className="flex min-h-screen items-center justify-center bg-stone-50 p-4">
      <Card className="w-full max-w-sm space-y-4 p-6">
        <div className="flex items-center gap-3">
          <div className="flex size-10 items-center justify-center rounded-xl bg-slate-900 text-white">
            <Layers className="size-5" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-stone-900">Karkas Desk</h1>
            <p className="text-xs text-stone-500">Вход по персональному токену доступа</p>
          </div>
        </div>
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (token.trim()) loginM.mutate(token.trim());
          }}
        >
          <label htmlFor="karkas-token" className="block text-xs font-semibold text-stone-700">
            Токен доступа
          </label>
          <Input
            id="karkas-token"
            type="password"
            autoComplete="current-password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            aria-invalid={loginM.isError}
            aria-describedby={loginM.isError ? "karkas-token-error" : undefined}
          />
          {loginM.isError && (
            <p id="karkas-token-error" role="alert" className="text-xs text-red-700">
              {loginM.error.message}
            </p>
          )}
          <Button type="submit" className="w-full" loading={loginM.isPending} disabled={!token.trim()}>
            <KeyRound className="size-4" />
            Войти
          </Button>
        </form>
        <p className="text-[11px] text-stone-500">
          Токен выдаёт ГИП. Страница проверки QR-кода на распечатках открывается без входа.
        </p>
      </Card>
    </div>
  );
}
