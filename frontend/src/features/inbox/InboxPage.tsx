import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type {
  ChannelProvider,
  ConversationDetail,
  ConversationPriority,
  ConversationStatus,
  PaginatedConversations,
  PaginatedCustomers,
} from "@/lib/types";
import { Alert, Badge, Button, Card, Input, Select } from "@/components/ui";

const ALLOWED_NEXT_STATUS: Record<ConversationStatus, ConversationStatus[]> = {
  OPEN: ["PENDING", "WAITING_FOR_CUSTOMER", "WAITING_FOR_HUMAN", "RESOLVED", "CLOSED"],
  PENDING: ["OPEN", "WAITING_FOR_CUSTOMER", "WAITING_FOR_HUMAN", "RESOLVED", "CLOSED"],
  WAITING_FOR_CUSTOMER: ["OPEN", "WAITING_FOR_HUMAN", "RESOLVED", "CLOSED"],
  WAITING_FOR_HUMAN: ["OPEN", "WAITING_FOR_CUSTOMER", "RESOLVED", "CLOSED"],
  RESOLVED: ["OPEN", "CLOSED"],
  CLOSED: ["OPEN"],
};

export function InboxPage() {
  const queryClient = useQueryClient();
  const orgId = useAuthStore((s) => s.activeOrganizationId);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [search, setSearch] = useState("");
  const [replyText, setReplyText] = useState("");
  const [replyMode, setReplyMode] = useState<"TEXT" | "INTERNAL_NOTE">("TEXT");
  const [showNew, setShowNew] = useState(false);
  const [newCustomerId, setNewCustomerId] = useState("");
  const [newSubject, setNewSubject] = useState("");
  const [newProvider, setNewProvider] = useState<ChannelProvider>("TELEGRAM");
  const [newPriority, setNewPriority] = useState<ConversationPriority>("NORMAL");
  const [newFirstMsg, setNewFirstMsg] = useState("");
  const [feedback, setFeedback] = useState<{ type: "error" | "success"; text: string } | null>(null);

  const listQuery = useQuery({
    queryKey: ["conversations", orgId, statusFilter, search],
    queryFn: () => {
      const qs = new URLSearchParams();
      if (statusFilter) qs.set("status", statusFilter);
      if (search.trim()) qs.set("search", search.trim());
      return apiRequest<PaginatedConversations>(`/conversations?${qs.toString()}`);
    },
    enabled: Boolean(orgId),
  });

  const customersQuery = useQuery({
    queryKey: ["customers-select", orgId],
    queryFn: () => apiRequest<PaginatedCustomers>("/customers?limit=100"),
    enabled: Boolean(orgId) && showNew,
  });

  const activeId = selectedId || listQuery.data?.items[0]?.id || null;

  const detailQuery = useQuery({
    queryKey: ["conversation-detail", orgId, activeId],
    queryFn: () => apiRequest<ConversationDetail>(`/conversations/${activeId}`),
    enabled: Boolean(orgId) && Boolean(activeId),
  });

  const createConvMutation = useMutation({
    mutationFn: () =>
      apiRequest("/conversations", {
        method: "POST",
        body: JSON.stringify({
          customer_id: newCustomerId,
          provider: newProvider,
          interaction_type: "PRIVATE_MESSAGE",
          subject: newSubject,
          priority: newPriority,
          initial_message: newFirstMsg || undefined,
          initial_sender_type: "CUSTOMER",
        }),
      }),
    onSuccess: (created: unknown) => {
      const c = created as { id: string };
      setSelectedId(c.id);
      setShowNew(false);
      setNewSubject("");
      setNewFirstMsg("");
      setFeedback({ type: "success", text: "Conversation created." });
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const sendMsgMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/conversations/${activeId}/messages`, {
        method: "POST",
        body: JSON.stringify({
          content: replyText,
          sender_type: "HUMAN_AGENT",
          message_type: replyMode,
        }),
      }),
    onSuccess: () => {
      setReplyText("");
      queryClient.invalidateQueries({ queryKey: ["conversation-detail", orgId, activeId] });
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const statusMutation = useMutation({
    mutationFn: (targetStatus: ConversationStatus) =>
      apiRequest(`/conversations/${activeId}/status`, {
        method: "POST",
        body: JSON.stringify({
          status: targetStatus,
          expected_version: detailQuery.data?.conversation.version || 1,
        }),
      }),
    onSuccess: () => {
      setFeedback({ type: "success", text: "Conversation status transitioned." });
      queryClient.invalidateQueries({ queryKey: ["conversation-detail", orgId, activeId] });
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const aiSuggestMutation = useMutation({
    mutationFn: () =>
      apiRequest<{
        execution_status: string;
        autonomy_decision: { reason: string };
        injection_detected: boolean;
      }>(`/conversations/${activeId}/ai-suggest`, {
        method: "POST",
        body: JSON.stringify({}),
      }),
    onSuccess: (res) => {
      setFeedback({
        type: res.injection_detected ? "error" : "success",
        text: `AI (${res.execution_status}): ${res.autonomy_decision.reason}`,
      });
      queryClient.invalidateQueries({ queryKey: ["conversation-detail", orgId, activeId] });
      queryClient.invalidateQueries({ queryKey: ["approvals"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const activeConv = detailQuery.data?.conversation;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Unified Inbox</h1>
          <p className="text-sm text-slate-400">
            Validated conversation state machine, optimistic concurrency, human replies &amp; internal notes.
          </p>
        </div>
        <Button onClick={() => setShowNew((v) => !v)}>
          {showNew ? "Cancel" : "+ New Conversation"}
        </Button>
      </div>

      {feedback && <Alert variant={feedback.type} message={feedback.text} />}

      {showNew && (
        <Card className="space-y-3">
          <h2 className="text-sm font-semibold text-white">Start New Conversation</h2>
          <div className="grid gap-3 sm:grid-cols-3">
            <Select
              aria-label="Conversation customer"
              value={newCustomerId}
              onChange={(e) => setNewCustomerId(e.target.value)}
            >
              <option value="">Select Customer...</option>
              {(customersQuery.data?.items || []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.display_name} {c.email ? `(${c.email})` : ""}
                </option>
              ))}
            </Select>
            <Select
              aria-label="Channel provider"
              value={newProvider}
              onChange={(e) => setNewProvider(e.target.value as ChannelProvider)}
            >
              <option value="TELEGRAM">TELEGRAM</option>
              <option value="WHATSAPP">WHATSAPP</option>
              <option value="INSTAGRAM">INSTAGRAM</option>
              <option value="WEB">WEB</option>
              <option value="EMAIL">EMAIL</option>
            </Select>
            <Select
              aria-label="Conversation priority"
              value={newPriority}
              onChange={(e) => setNewPriority(e.target.value as ConversationPriority)}
            >
              <option value="LOW">LOW</option>
              <option value="NORMAL">NORMAL</option>
              <option value="HIGH">HIGH</option>
              <option value="URGENT">URGENT</option>
            </Select>
          </div>
          <Input
            placeholder="Conversation subject..."
            value={newSubject}
            onChange={(e) => setNewSubject(e.target.value)}
          />
          <Input
            placeholder="Initial customer message (optional)..."
            value={newFirstMsg}
            onChange={(e) => setNewFirstMsg(e.target.value)}
          />
          <Button
            disabled={!newCustomerId || createConvMutation.isPending}
            onClick={() => createConvMutation.mutate()}
          >
            Create Conversation
          </Button>
        </Card>
      )}

      <div className="grid gap-5 lg:grid-cols-[340px_1fr]">
        <Card className="space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <Input
              placeholder="Search..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Select
              aria-label="Filter conversations by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">All Statuses</option>
              <option value="OPEN">OPEN</option>
              <option value="PENDING">PENDING</option>
              <option value="WAITING_FOR_CUSTOMER">WAITING_FOR_CUSTOMER</option>
              <option value="WAITING_FOR_HUMAN">WAITING_FOR_HUMAN</option>
              <option value="RESOLVED">RESOLVED</option>
              <option value="CLOSED">CLOSED</option>
            </Select>
          </div>

          <div className="max-h-[540px] space-y-2 overflow-y-auto">
            {listQuery.isLoading ? (
              <p className="text-sm text-slate-400">Loading conversations...</p>
            ) : !listQuery.data?.items.length ? (
              <p className="text-sm text-slate-400">
                No conversations yet. Create a customer first, then start a conversation.
              </p>
            ) : (
              listQuery.data.items.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setSelectedId(c.id)}
                  className={`w-full rounded-lg border p-3 text-start transition ${
                    c.id === activeId
                      ? "border-indigo-500 bg-indigo-600/15"
                      : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-semibold text-white">
                      {c.customer_name}
                    </span>
                    <Badge variant="info">{c.provider}</Badge>
                  </div>
                  <div className="mt-1 truncate text-xs text-slate-300">
                    {c.subject || "(No subject)"}
                  </div>
                  <div className="mt-2 flex items-center justify-between text-xs">
                    <Badge variant={c.status === "WAITING_FOR_HUMAN" ? "warning" : "default"}>
                      {c.status}
                    </Badge>
                    {c.unread_count > 0 && (
                      <Badge variant="success">{c.unread_count} unread</Badge>
                    )}
                  </div>
                </button>
              ))
            )}
          </div>
        </Card>

        <Card className="flex min-h-[540px] flex-col">
          {!activeConv ? (
            <div className="flex flex-1 items-center justify-center text-sm text-slate-400">
              Select a conversation to view messages and transition status.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-base font-bold text-white">{activeConv.customer_name}</h2>
                    <Badge variant="info">{activeConv.provider}</Badge>
                    <Badge>{activeConv.interaction_type}</Badge>
                    <Badge variant="warning">v{activeConv.version}</Badge>
                  </div>
                  <p className="text-xs text-slate-400">{activeConv.subject || "Direct Thread"}</p>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {ALLOWED_NEXT_STATUS[activeConv.status].map((nextStatus) => (
                    <Button
                      key={nextStatus}
                      size="sm"
                      variant={nextStatus === "WAITING_FOR_HUMAN" ? "danger" : "ghost"}
                      disabled={statusMutation.isPending}
                      onClick={() => statusMutation.mutate(nextStatus)}
                    >
                      → {nextStatus}
                    </Button>
                  ))}
                </div>
              </div>

              <div className="my-4 flex-1 space-y-2.5 overflow-y-auto rounded-lg bg-slate-950/70 p-3">
                {(detailQuery.data?.messages || []).map((m) => (
                  <div
                    key={m.id}
                    className={`max-w-[85%] rounded-lg border p-3 text-sm ${
                      m.message_type === "INTERNAL_NOTE"
                        ? "mx-auto border-amber-500/40 bg-amber-500/10 text-amber-100"
                        : m.sender_type === "CUSTOMER"
                          ? "me-auto border-slate-700 bg-slate-900 text-slate-100"
                          : "ms-auto border-indigo-500/40 bg-indigo-600/20 text-indigo-50"
                    }`}
                  >
                    <div className="mb-1 flex items-center justify-between gap-3 text-[11px] text-slate-400">
                      <span>
                        {m.message_type === "INTERNAL_NOTE" ? "🔒 Internal Note" : m.sender_type}
                      </span>
                      <span>{new Date(m.created_at).toLocaleTimeString()}</span>
                    </div>
                    <div className="whitespace-pre-wrap">{m.content}</div>
                  </div>
                ))}
              </div>

              <form
                className="space-y-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (replyText.trim()) sendMsgMutation.mutate();
                }}
              >
                <div className="flex gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant={replyMode === "TEXT" ? "primary" : "ghost"}
                    onClick={() => setReplyMode("TEXT")}
                  >
                    Human Reply
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant={replyMode === "INTERNAL_NOTE" ? "secondary" : "ghost"}
                    onClick={() => setReplyMode("INTERNAL_NOTE")}
                  >
                    Internal Note
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={aiSuggestMutation.isPending}
                    onClick={() => aiSuggestMutation.mutate()}
                  >
                    {aiSuggestMutation.isPending ? "Running AI..." : "Generate AI Reply"}
                  </Button>
                </div>
                <div className="flex gap-2">
                  <Input
                    placeholder={
                      replyMode === "INTERNAL_NOTE"
                        ? "Write a private team note..."
                        : "Write a customer reply..."
                    }
                    value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                  />
                  <Button type="submit" disabled={!replyText.trim() || sendMsgMutation.isPending}>
                    Send
                  </Button>
                </div>
              </form>
            </>
          )}
        </Card>
      </div>
    </div>
  );
}
