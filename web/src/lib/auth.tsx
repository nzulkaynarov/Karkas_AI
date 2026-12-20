import { createContext, useContext } from "react";

import type { AuthMe, UserRole } from "@/types/api";

const ROLE_RANK: Record<UserRole, number> = { guest: 0, foreman: 1, gip: 2 };

export interface AuthState {
  user: AuthMe | null;
  logout: () => void;
}

// Default: no provider (isolated page tests) behaves as before auth was introduced.
export const AuthContext = createContext<AuthState>({ user: null, logout: () => undefined });

export function useAuth(): AuthState {
  return useContext(AuthContext);
}

/** True when the current user has at least `role`, or when no auth context is mounted. */
export function hasRole(user: AuthMe | null, role: UserRole): boolean {
  if (user === null) return true;
  return ROLE_RANK[user.role] >= ROLE_RANK[role];
}
