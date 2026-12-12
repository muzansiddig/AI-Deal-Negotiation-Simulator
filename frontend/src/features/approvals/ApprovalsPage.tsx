import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import { extractProposedReplyText, labelEnum } from "@/lib/labels";
import type { ApprovalRequestItem, OrganizationDetailResponse } from "@/lib/types";
import { Alert, Badge, Button, Card, Input, Select } from "@/components/ui";

export function ApprovalsPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const orgId = useAuthStore((s) => s.activeOrganizationId);
  const [statusFilter, setStatusFilter] = useState("PENDING");
  const [editedReplies, setEditedReplies] = useState<Record<string, string>>({});
  const [decisionNotes, setDecisionNotes] = useState<Record<string, string>>({});
  const [feedback, setFeedback] = useState<{ type: "error" | "success"; text: string } | null>(null);

  const orgQuery = useQuery({
    queryKey: ["org-current", orgId],
    queryFn: () => apiRequest<OrganizationDetailResponse>("/organizations/current"),
    enabled: Boolean(orgId),
  });
  const canDecide = orgQuery.data?.permissions.includes("approval:decide") ?? false;

  const listQuery = useQuery({
    queryKey: ["approvals", orgId, statusFilter],
    queryFn: () => {
      const qs = statusFilter ? `?status=${statusFilter}` : "";
      return apiRequest<ApprovalRequestItem[]>(`/approvals${qs}`);
    },
    enabled: Boolean(orgId),
  });

  const approveMutation = useMutation({
    mutationFn: (req: ApprovalRequestItem) => {
      const originalText = extractProposedReplyText(req.proposed_payload);
      const edited = editedReplies[req.id];
      const note = (decisionNotes[req.id] || "").trim();
      const body: Record<string, string> = { decision_note: note };
      if (edited !== undefined && edited.trim() && edited.trim() !== originalText.trim()) {
        body.edited_reply = edited.trim();
      }
      return apiRequest(`/approvals/${req.id}/approve`, {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    onSuccess: () => {
      setFeedback({ type: "success", text: t("approvals.approvedSuccess") });
      queryClient.invalidateQueries({ queryKey: ["approvals"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const rejectMutation = useMutation({
    mutationFn: (req: ApprovalRequestItem) =>
      apiRequest(`/approvals/${req.id}/reject`, {
        method: "POST",
        body: JSON.stringify({ decision_note: (decisionNotes[req.id] || "").trim() }),
      }),
    onSuccess: () => {
      setFeedback({ type: "success", text: t("approvals.rejectedSuccess") });
      queryClient.invalidateQueries({ queryKey: ["approvals"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">{t("approvals.title")}</h1>
          <p className="text-sm text-slate-400">{t("approvals.subtitle")}</p>
        </div>
        <div className="w-48">
          <Select
            aria-label={t("approvals.filterLabel")}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="PENDING">{labelEnum(t, "status", "PENDING")}</option>
            <option value="APPROVED">{labelEnum(t, "status", "APPROVED")}</option>
            <option value="REJECTED">{labelEnum(t, "status", "REJECTED")}</option>
            <option value="">{t("common.all")}</option>
          </Select>
        </div>
      </div>

      {feedback && <Alert variant={feedback.type} message={feedback.text} />}

      <div className="space-y-3">
        {(listQuery.data || []).map((req) => {
          const proposedReply = extractProposedReplyText(req.proposed_payload);
          const draftValue = editedReplies[req.id] ?? proposedReply;

          return (
            <Card key={req.id} className="space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={req.risk_level === "HIGH" ? "warning" : "info"}>
                      {t("approvals.riskLabel")}: {labelEnum(t, "risk", req.risk_level)}
                    </Badge>
                    <Badge variant={req.status === "APPROVED" ? "success" : "default"}>
                      {labelEnum(t, "status", req.status)}
                    </Badge>
                    <span className="text-sm font-bold text-white">
                      {req.action_type.replace(/_/g, " ").toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase())}
                    </span>
                  </div>
                  <p className="text-xs text-slate-300">{req.reason}</p>
                  <p className="text-[11px] text-slate-500">
                    {new Date(req.created_at).toLocaleString()}
                  </p>
                </div>

                {req.status === "PENDING" && canDecide && (
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={approveMutation.isPending}
                      onClick={() => approveMutation.mutate(req)}
                    >
                      {t("approvals.approveAndSend")}
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      disabled={rejectMutation.isPending}
                      onClick={() => rejectMutation.mutate(req)}
                    >
                      {t("approvals.reject")}
                    </Button>
                  </div>
                )}
              </div>

              {proposedReply ? (
                <div className="space-y-1.5">
                  <label
                    htmlFor={`reply-${req.id}`}
                    className="block text-xs font-medium text-slate-400"
                  >
                    {t("approvals.proposedReply")}
                  </label>
                  {req.status === "PENDING" && canDecide ? (
                    <textarea
                      id={`reply-${req.id}`}
                      rows={3}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
                      placeholder={t("approvals.editReplyPlaceholder")}
                      value={draftValue}
                      onChange={(e) =>
                        setEditedReplies((prev) => ({ ...prev, [req.id]: e.target.value }))
                      }
                    />
                  ) : (
                    <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-sm text-slate-200 whitespace-pre-wrap">
                      {proposedReply}
                    </div>
                  )}
                </div>
              ) : null}

              {req.status === "PENDING" && canDecide && (
                <div className="space-y-1">
                  <label
                    htmlFor={`note-${req.id}`}
                    className="block text-xs font-medium text-slate-400"
                  >
                    {t("approvals.decisionNoteLabel")}
                  </label>
                  <Input
                    id={`note-${req.id}`}
                    placeholder={t("approvals.decisionNotePlaceholder")}
                    value={decisionNotes[req.id] || ""}
                    onChange={(e) =>
                      setDecisionNotes((prev) => ({ ...prev, [req.id]: e.target.value }))
                    }
                  />
                </div>
              )}

              {req.decision_note && req.status !== "PENDING" && (
                <p className="text-xs text-slate-400">
                  {t("approvals.decisionNoteLabel")}: <span className="text-slate-200">{req.decision_note}</span>
                </p>
              )}
            </Card>
          );
        })}

        {!listQuery.isLoading && !listQuery.data?.length && (
          <p className="text-sm text-slate-400">{t("approvals.empty")}</p>
        )}
      </div>
    </div>
  );
}
