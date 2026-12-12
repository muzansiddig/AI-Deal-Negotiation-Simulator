import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { OrganizationSummary, UserSummary } from "./types";

interface AuthState {
  user: UserSummary | null;
  organizations: OrganizationSummary[];
  activeOrganizationId: string | null;
  accessToken: string | null;
  refreshToken: string | null;
  setSession: (payload: {
    user: UserSummary;
    organizations: OrganizationSummary[];
    activeOrganizationId: string | null;
    accessToken: string;
    refreshToken: string;
  }) => void;
  setOrganizations: (orgs: OrganizationSummary[]) => void;
  setActiveOrganizationId: (orgId: string) => void;
  clearSession: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      user: null,
      organizations: [],
      activeOrganizationId: null,
      accessToken: null,
      refreshToken: null,
      setSession: (payload) =>
        set({
          user: payload.user,
          organizations: payload.organizations,
          activeOrganizationId: payload.activeOrganizationId,
          accessToken: payload.accessToken,
          refreshToken: payload.refreshToken,
        }),
      setOrganizations: (organizations) => set({ organizations }),
      setActiveOrganizationId: (activeOrganizationId) => set({ activeOrganizationId }),
      clearSession: () =>
        set({
          user: null,
          organizations: [],
          activeOrganizationId: null,
          accessToken: null,
          refreshToken: null,
        }),
    }),
    {
      name: "nexanegotiation-auth-v1",
      // Never persist refreshToken in localStorage; the backend stores it in an httpOnly cookie.
      partialize: (state) => ({
        user: state.user,
        organizations: state.organizations,
        activeOrganizationId: state.activeOrganizationId,
        accessToken: state.accessToken,
      }),
    },
  ),
);
