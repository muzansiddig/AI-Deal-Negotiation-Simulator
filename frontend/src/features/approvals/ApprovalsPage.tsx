import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type { ApprovalRequestItem, OrganizationDetailResponse } from "@/lib/types";
import { Alert, Badge, Button, Card, Select } from "@/components/ui";

export function ApprovalsPage() {
  const queryClient = useQueryClient();
  const orgId = useAuthStore((s) => s.activeOrganizationId);
  const [statusFilter, setStatusFilter] = useState("PENDING");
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
    mutationFn: (id: string) =>
      apiRequest(`/approvals/${id}/approve`, {
        method: "POST",
        body: JSON.stringify({ decision_note: "Approved via Approval Center" }),
      }),
    onSuccess: () => {
      setFeedback({ type: "success", text: "Approved and executed action." });
      queryClient.invalidateQueries({ queryKey: ["approvals"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const rejectMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/approvals/${id}/reject`, {
        method: "POST",
        body: JSON.stringify({ decision_note: "Rejected via Approval Center" }),
      }),
    onSuccess: () => {
      setFeedback({ type: "success", text: "Approval request rejected." });
      queryClient.invalidateQueries({ queryKey: ["approvals"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Human Approval &amp; Escalation Center</h1>
          <p className="text-sm text-slate-400">
            Backend-enforced human gate for COPILOT replies, discount exceptions, and prompt-injection escalations.
          </p>
        </div>
        <div className="w-48">
          <Select
            aria-label="Filter approvals by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="PENDING">PENDING</option>
            <option value="APPROVED">APPROVED</option>
            <option value="REJECTED">REJECTED</option>
            <option value="">ALL</option>
          </Select>
        </div>
      </div>

      {feedback && <Alert variant={feedback.type} message={feedback.text} />}

      <div className="space-y-3">
        {(listQuery.data || []).map((req) => (
          <Card key={req.id} className="space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={req.risk_level === "HIGH" ? "warning" : "info"}>
                    RISK: {req.risk_level}
                  </Badge>
                  <Badge variant={req.status === "APPROVED" ? "success" : "default"}>
                    {req.status}
                  </Badge>
                  <span className="text-sm font-bold text-white">{req.action_type}</span>
                </div>
                <p className="text-xs text-slate-300">{req.reason}</p>
                <p className="text-[11px] text-slate-500">
                  Created: {new Date(req.created_at).toLocaleString()}
                </p>
              </div>

              {req.status === "PENDING" && canDecide && (
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={approveMutation.isPending}
                    onClick={() => approveMutation.mutate(req.id)}
                  >
                    Approve &amp; Execute
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    disabled={rejectMutation.isPending}
                    onClick={() => rejectMutation.mutate(req.id)}
                  >
                    Reject
                  </Button>
                </div>
              )}
            </div>

            <pre className="max-h-40 overflow-auto rounded-lg bg-slate-950 p-3 text-xs text-slate-300">
              {JSON.stringify(req.proposed_payload, null, 2)}
            </pre>
          </Card>
        ))}

        {!listQuery.isLoading && !listQuery.data?.length && (
          <p className="text-sm text-slate-400">No approval requests in this status.</p>
        )}
      </div>
    </div>
  );
}
