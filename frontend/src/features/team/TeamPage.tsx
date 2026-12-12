import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import { labelEnum } from "@/lib/labels";
import type {
  InvitationItem,
  MemberItem,
  OrganizationDetailResponse,
  OrganizationSummary,
  Role,
} from "@/lib/types";
import { Alert, Badge, Button, Card, Input, Select } from "@/components/ui";

const ROLES: Role[] = ["OWNER", "ADMIN", "MANAGER", "SALES_AGENT", "SUPPORT_AGENT", "VIEWER"];

const inviteSchema = z.object({
  email: z.string().email("Valid email is required"),
  role: z.enum(["OWNER", "ADMIN", "MANAGER", "SALES_AGENT", "SUPPORT_AGENT", "VIEWER"]),
});

const acceptSchema = z.object({
  token: z.string().min(16, "Paste the full invitation token"),
});

export function TeamPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const { activeOrganizationId, organizations, setOrganizations, setActiveOrganizationId } =
    useAuthStore();
  const [statusMsg, setStatusMsg] = useState<{ type: "error" | "success"; text: string } | null>(
    null,
  );
  const [issuedToken, setIssuedToken] = useState<string | null>(null);

  const orgDetail = useQuery({
    queryKey: ["org-current", activeOrganizationId],
    queryFn: () => apiRequest<OrganizationDetailResponse>("/organizations/current"),
  });
  const membersQuery = useQuery({
    queryKey: ["members", activeOrganizationId],
    queryFn: () => apiRequest<MemberItem[]>("/members"),
  });
  const invitationsQuery = useQuery({
    queryKey: ["invitations", activeOrganizationId],
    queryFn: () => apiRequest<InvitationItem[]>("/members/invitations"),
  });

  const permissions = new Set(orgDetail.data?.permissions || []);
  const canInvite = permissions.has("member:invite");
  const canManage = permissions.has("member:manage");

  const inviteForm = useForm<z.infer<typeof inviteSchema>>({
    resolver: zodResolver(inviteSchema),
    defaultValues: { email: "", role: "SALES_AGENT" },
  });
  const acceptForm = useForm<z.infer<typeof acceptSchema>>({
    resolver: zodResolver(acceptSchema),
  });

  const inviteMutation = useMutation({
    mutationFn: (payload: z.infer<typeof inviteSchema>) =>
      apiRequest<InvitationItem>("/members/invitations", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (inv) => {
      setIssuedToken(inv.invitation_token || null);
      setStatusMsg({ type: "success", text: `Invitation created for ${inv.email} (${inv.role}).` });
      inviteForm.reset();
      queryClient.invalidateQueries({ queryKey: ["invitations"] });
    },
    onError: (err) => setStatusMsg({ type: "error", text: (err as Error).message }),
  });

  const roleMutation = useMutation({
    mutationFn: ({ membershipId, role }: { membershipId: string; role: Role }) =>
      apiRequest<MemberItem>(`/members/${membershipId}/role`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      }),
    onSuccess: () => {
      setStatusMsg({ type: "success", text: "Member role updated." });
      queryClient.invalidateQueries({ queryKey: ["members"] });
    },
    onError: (err) => setStatusMsg({ type: "error", text: (err as Error).message }),
  });

  const acceptMutation = useMutation({
    mutationFn: (payload: z.infer<typeof acceptSchema>) =>
      apiRequest<OrganizationSummary>("/members/invitations/accept", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (newOrg) => {
      const next = organizations.some((o) => o.id === newOrg.id)
        ? organizations
        : [...organizations, newOrg];
      setOrganizations(next);
      setActiveOrganizationId(newOrg.id);
      setStatusMsg({ type: "success", text: `Joined ${newOrg.name} as ${newOrg.role}.` });
      acceptForm.reset();
      queryClient.invalidateQueries();
    },
    onError: (err) => setStatusMsg({ type: "error", text: (err as Error).message }),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">{t("team.title")}</h1>
        <p className="text-sm text-slate-400">{t("team.subtitle")}</p>
      </div>

      {statusMsg && <Alert variant={statusMsg.type} message={statusMsg.text} />}
      {issuedToken && (
        <Card className="border-indigo-500/40 bg-indigo-950/30">
          <div className="text-xs font-semibold text-indigo-300">
            One-Time Invitation Token (deliver securely to invitee):
          </div>
          <code className="mt-1 block break-all rounded bg-slate-950 p-2 text-xs text-slate-200">
            {issuedToken}
          </code>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="space-y-4">
          <h2 className="text-base font-semibold text-white">{t("team.membersTitle")}</h2>
          {membersQuery.isLoading ? (
            <p className="text-sm text-slate-400">Loading members...</p>
          ) : (
            <div className="divide-y divide-slate-800">
              {(membersQuery.data || []).map((m) => (
                <div key={m.membership_id} className="flex items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-white">{m.full_name}</div>
                    <div className="truncate text-xs text-slate-400">{m.email}</div>
                  </div>
                  {canManage ? (
                    <Select
                      aria-label={`Role for ${m.full_name}`}
                      className="w-40"
                      value={m.role}
                      onChange={(e) =>
                        roleMutation.mutate({
                          membershipId: m.membership_id,
                          role: e.target.value as Role,
                        })
                      }
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {labelEnum(t, "role", r)}
                        </option>
                      ))}
                    </Select>
                  ) : (
                    <Badge variant="info">{labelEnum(t, "role", m.role)}</Badge>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>

        <div className="space-y-6">
          {canInvite && (
            <Card>
              <h2 className="mb-3 text-base font-semibold text-white">Invite Team Member</h2>
              <form
                onSubmit={inviteForm.handleSubmit((vals) => inviteMutation.mutate(vals))}
                className="space-y-3"
              >
                <div>
                  <label className="mb-1 block text-xs text-slate-300">Invitee Email</label>
                  <Input type="email" placeholder="colleague@company.com" {...inviteForm.register("email")} />
                </div>
                <div>
                  <label className="mb-1 block text-xs text-slate-300">Role</label>
                  <Select aria-label="Invitation role" {...inviteForm.register("role")}>
                    {ROLES.map((r) => (
                      <option key={r} value={r}>
                        {labelEnum(t, "role", r)}
                      </option>
                    ))}
                  </Select>
                </div>
                <Button type="submit" disabled={inviteMutation.isPending}>
                  {inviteMutation.isPending ? "Creating..." : "Create Invitation"}
                </Button>
              </form>
            </Card>
          )}

          <Card>
            <h2 className="mb-3 text-base font-semibold text-white">Accept Invitation Token</h2>
            <form
              onSubmit={acceptForm.handleSubmit((vals) => acceptMutation.mutate(vals))}
              className="space-y-3"
            >
              <Input placeholder="Paste invitation token..." {...acceptForm.register("token")} />
              <Button type="submit" variant="secondary" disabled={acceptMutation.isPending}>
                Join Organization
              </Button>
            </form>
          </Card>

          <Card>
            <h2 className="mb-3 text-base font-semibold text-white">Pending &amp; Past Invitations</h2>
            {!invitationsQuery.data?.length ? (
              <p className="text-sm text-slate-400">No invitations created yet.</p>
            ) : (
              <div className="divide-y divide-slate-800">
                {invitationsQuery.data.map((inv) => (
                  <div key={inv.id} className="flex items-center justify-between py-2 text-sm">
                    <div>
                      <div className="text-slate-200">{inv.email}</div>
                      <div className="text-xs text-slate-400">Role: {inv.role}</div>
                    </div>
                    <Badge variant={inv.status === "ACCEPTED" ? "success" : "warning"}>
                      {inv.status}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
