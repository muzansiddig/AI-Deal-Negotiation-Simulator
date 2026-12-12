import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import { labelEnum } from "@/lib/labels";
import type { OrganizationDetailResponse, OrganizationPolicy } from "@/lib/types";
import { Alert, Button, Card, Input, Select } from "@/components/ui";

const policySchema = z
  .object({
    autonomy_mode: z.enum(["COPILOT", "SUPERVISED_AUTONOMY", "CONTROLLED_AUTONOMY"]),
    max_discount_pct: z.coerce.number().min(0).max(100),
    min_margin_pct: z.coerce.number().min(0).max(100),
    require_human_approval_above_discount_pct: z.coerce.number().min(0).max(100),
    approved_tone: z.string().min(2).max(64),
    restricted_commitments_csv: z.string(),
  })
  .refine(
    (d) => d.require_human_approval_above_discount_pct <= d.max_discount_pct,
    {
      message: "Approval threshold cannot exceed max discount limit",
      path: ["require_human_approval_above_discount_pct"],
    },
  );

type PolicyFormInput = z.input<typeof policySchema>;
type PolicyFormValues = z.output<typeof policySchema>;

export function PolicySettingsPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const orgId = useAuthStore((s) => s.activeOrganizationId);
  const [feedback, setFeedback] = useState<{ type: "error" | "success"; text: string } | null>(
    null,
  );

  const orgQuery = useQuery({
    queryKey: ["org-current", orgId],
    queryFn: () => apiRequest<OrganizationDetailResponse>("/organizations/current"),
    enabled: Boolean(orgId),
  });

  const canUpdate = orgQuery.data?.permissions.includes("policy:update") ?? false;

  const form = useForm<PolicyFormInput, unknown, PolicyFormValues>({
    resolver: zodResolver(policySchema),
    defaultValues: {
      autonomy_mode: "COPILOT",
      max_discount_pct: 10,
      min_margin_pct: 25,
      require_human_approval_above_discount_pct: 5,
      approved_tone: "PROFESSIONAL",
      restricted_commitments_csv: "",
    },
  });

  useEffect(() => {
    if (orgQuery.data?.policy) {
      const p = orgQuery.data.policy;
      form.reset({
        autonomy_mode: p.autonomy_mode,
        max_discount_pct: Number(p.max_discount_pct),
        min_margin_pct: Number(p.min_margin_pct),
        require_human_approval_above_discount_pct: Number(
          p.require_human_approval_above_discount_pct,
        ),
        approved_tone: p.approved_tone,
        restricted_commitments_csv: (p.restricted_commitments || []).join(", "),
      });
    }
  }, [orgQuery.data, form]);

  const mutation = useMutation({
    mutationFn: (vals: PolicyFormValues) =>
      apiRequest<OrganizationPolicy>("/organizations/current/policy", {
        method: "PUT",
        body: JSON.stringify({
          autonomy_mode: vals.autonomy_mode,
          max_discount_pct: vals.max_discount_pct,
          min_margin_pct: vals.min_margin_pct,
          require_human_approval_above_discount_pct:
            vals.require_human_approval_above_discount_pct,
          approved_tone: vals.approved_tone,
          restricted_commitments: vals.restricted_commitments_csv
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean),
          escalation_rules: orgQuery.data?.policy.escalation_rules || {},
        }),
      }),
    onSuccess: () => {
      setFeedback({ type: "success", text: t("settings.savedSuccess") });
      queryClient.invalidateQueries({ queryKey: ["org-current", orgId] });
      queryClient.invalidateQueries({ queryKey: ["audit-recent", orgId] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">{t("settings.title")}</h1>
        <p className="text-sm text-slate-400">{t("settings.subtitle")}</p>
      </div>

      {feedback && <Alert variant={feedback.type} message={feedback.text} />}
      {!canUpdate && (
        <Alert
          variant="error"
          message="Read-only mode: only Admins and Owners can update company policies."
        />
      )}

      <Card>
        <form onSubmit={form.handleSubmit((v) => mutation.mutate(v))} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              {t("dashboard.autonomyMode")}
            </label>
            <Select
              aria-label="Autonomy mode"
              disabled={!canUpdate}
              {...form.register("autonomy_mode")}
            >
              <option value="COPILOT">{labelEnum(t, "autonomy", "COPILOT")} — AI suggests, team sends</option>
              <option value="SUPERVISED_AUTONOMY">
                {labelEnum(t, "autonomy", "SUPERVISED_AUTONOMY")} — Routine replies auto, deals require approval
              </option>
              <option value="CONTROLLED_AUTONOMY">
                {labelEnum(t, "autonomy", "CONTROLLED_AUTONOMY")} — Auto within strict company limits
              </option>
            </Select>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Max Discount (%)
              </label>
              <Input type="number" step="0.5" disabled={!canUpdate} {...form.register("max_discount_pct")} />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Min Margin (%)
              </label>
              <Input type="number" step="0.5" disabled={!canUpdate} {...form.register("min_margin_pct")} />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Approval Above (%)
              </label>
              <Input
                type="number"
                step="0.5"
                disabled={!canUpdate}
                {...form.register("require_human_approval_above_discount_pct")}
              />
              {form.formState.errors.require_human_approval_above_discount_pct && (
                <p className="mt-1 text-xs text-rose-400">
                  {form.formState.errors.require_human_approval_above_discount_pct.message}
                </p>
              )}
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Approved Tone</label>
            <Input disabled={!canUpdate} {...form.register("approved_tone")} />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              Restricted Commitments (comma-separated)
            </label>
            <Input
              disabled={!canUpdate}
              placeholder="no_unverified_inventory, no_custom_sla, no_refund_exceptions"
              {...form.register("restricted_commitments_csv")}
            />
          </div>

          <Button type="submit" disabled={!canUpdate || mutation.isPending}>
            {mutation.isPending ? "Saving..." : "Save Organization Policy"}
          </Button>
        </form>
      </Card>
    </div>
  );
}
