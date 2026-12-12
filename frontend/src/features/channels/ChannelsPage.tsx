import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, AlertTriangle, CheckCircle2, Plug, Unplug } from "lucide-react";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type {
  ChannelCapabilityItem,
  ChannelHealthResult,
  ConnectChannelResult,
  ConnectedAccountItem,
} from "@/lib/types";
import { Badge, Button, Card, Input } from "@/components/ui";

export function ChannelsPage() {
  const queryClient = useQueryClient();
  const orgId = useAuthStore((s) => s.activeOrganizationId);

  const [displayName, setDisplayName] = useState("");
  const [botToken, setBotToken] = useState("");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [createdSecret, setCreatedSecret] = useState<{
    secret: string;
    endpointPath: string;
    displayName: string;
  } | null>(null);
  const [healthBanner, setHealthBanner] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: capabilities } = useQuery({
    queryKey: ["channel-capabilities", orgId],
    queryFn: () => apiRequest<ChannelCapabilityItem[]>("/channels/capabilities"),
  });

  const { data: accounts, isLoading } = useQuery({
    queryKey: ["channel-accounts", orgId],
    queryFn: () => apiRequest<ConnectedAccountItem[]>("/channels/accounts"),
  });

  const connectMutation = useMutation({
    mutationFn: () =>
      apiRequest<ConnectChannelResult>("/channels/accounts", {
        method: "POST",
        body: JSON.stringify({
          provider: "TELEGRAM",
          display_name: displayName,
          bot_token: botToken,
          webhook_url: webhookUrl.trim() || null,
        }),
      }),
    onSuccess: (data) => {
      setErrorMsg(null);
      setCreatedSecret({
        secret: data.webhook_secret_once,
        endpointPath: data.account.webhook_endpoint_path,
        displayName: data.account.display_name,
      });
      setDisplayName("");
      setBotToken("");
      setWebhookUrl("");
      queryClient.invalidateQueries({ queryKey: ["channel-accounts"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const healthMutation = useMutation({
    mutationFn: (accountId: string) =>
      apiRequest<ChannelHealthResult>(`/channels/accounts/${accountId}/health`, {
        method: "POST",
      }),
    onSuccess: (res) => {
      setHealthBanner(`${res.account.display_name}: [${res.mode}] ${res.detail}`);
      queryClient.invalidateQueries({ queryKey: ["channel-accounts"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const disconnectMutation = useMutation({
    mutationFn: (accountId: string) =>
      apiRequest<ConnectedAccountItem>(`/channels/accounts/${accountId}/disconnect`, {
        method: "POST",
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["channel-accounts"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    connectMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Social Channel Integrations</h1>
        <p className="mt-1 text-sm text-slate-400">
          Connect organization messaging channels with Fernet-encrypted credentials and secret-verified webhooks.
        </p>
      </div>

      {errorMsg && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
          {errorMsg}
        </div>
      )}

      {healthBanner && (
        <div className="rounded-lg border border-teal-500/40 bg-teal-950/30 px-4 py-3 text-sm text-teal-200">
          {healthBanner}
        </div>
      )}

      {createdSecret && (
        <Card className="border-amber-500/40 bg-amber-950/20 p-5">
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-5 w-5 text-amber-400" />
            <div className="space-y-2 text-sm">
              <div className="font-semibold text-amber-200">
                Save Webhook Secret Once — {createdSecret.displayName}
              </div>
              <p className="text-slate-300">
                Configure Telegram <code className="text-amber-300">setWebhook</code> to send header{" "}
                <code className="text-amber-300">X-Telegram-Bot-Api-Secret-Token</code> with this secret. It is
                hashed in PostgreSQL and cannot be displayed again.
              </p>
              <div className="rounded bg-slate-950 p-3 font-mono text-xs text-slate-200 space-y-1">
                <div>Endpoint: {createdSecret.endpointPath}</div>
                <div>Secret: {createdSecret.secret}</div>
              </div>
              <Button size="sm" variant="ghost" onClick={() => setCreatedSecret(null)}>
                I have saved this secret
              </Button>
            </div>
          </div>
        </Card>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        {(capabilities || []).map((cap) => (
          <Card key={cap.provider} className="p-4 space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-100">{cap.provider}</span>
              <Badge variant={cap.implementation_status === "PRODUCTION_READY" ? "success" : "warning"}>
                {cap.implementation_status === "PRODUCTION_READY" ? "Ready" : "Interface Only"}
              </Badge>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">{cap.external_blocker_notes}</p>
            <div className="text-xs text-slate-500">
              Required: {cap.required_credentials.join(", ")}
            </div>
          </Card>
        ))}
      </div>

      <Card className="p-5">
        <h2 className="mb-4 text-base font-semibold flex items-center gap-2">
          <Plug className="h-4 w-4 text-indigo-400" />
          Connect Telegram Bot
        </h2>
        <form onSubmit={handleSubmit} className="grid gap-4 md:grid-cols-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-400">Bot Display Name</label>
            <Input
              required
              placeholder="Acme Sales Bot"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-400">
              Telegram Bot Token (@BotFather)
            </label>
            <Input
              required
              type="password"
              placeholder="123456789:ABCdef..."
              value={botToken}
              onChange={(e) => setBotToken(e.target.value)}
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-400">
              Public Webhook URL (Optional)
            </label>
            <Input
              placeholder="https://api.example.com/api/v1/webhooks/telegram/..."
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
            />
          </div>
          <div className="md:col-span-3">
            <Button type="submit" disabled={connectMutation.isPending}>
              {connectMutation.isPending ? "Encrypting & Connecting..." : "Connect Telegram Channel"}
            </Button>
          </div>
        </form>
      </Card>

      <Card className="p-5">
        <h2 className="mb-4 text-base font-semibold">Connected Accounts</h2>
        {isLoading ? (
          <div className="text-sm text-slate-400">Loading connected accounts...</div>
        ) : !accounts || accounts.length === 0 ? (
          <div className="text-sm text-slate-400">No social channels connected for this organization yet.</div>
        ) : (
          <div className="space-y-3">
            {accounts.map((acc) => (
              <div
                key={acc.id}
                className="flex flex-col justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/50 p-4 md:flex-row md:items-center"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-slate-100">{acc.display_name}</span>
                    <Badge variant="info">{acc.provider}</Badge>
                    <Badge
                      variant={
                        acc.status === "CONNECTED"
                          ? "success"
                          : acc.status === "ERROR"
                            ? "warning"
                            : "default"
                      }
                    >
                      {acc.status}
                    </Badge>
                  </div>
                  <div className="text-xs text-slate-400 font-mono">
                    Webhook: {acc.webhook_endpoint_path} · Bot ID: {acc.external_account_id}
                  </div>
                  {acc.last_error && (
                    <div className="text-xs text-rose-400">Last error: {acc.last_error}</div>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => healthMutation.mutate(acc.id)}
                    disabled={healthMutation.isPending}
                  >
                    <Activity className="h-3.5 w-3.5" />
                    Health Check
                  </Button>
                  {acc.status === "CONNECTED" && (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => disconnectMutation.mutate(acc.id)}
                      disabled={disconnectMutation.isPending}
                    >
                      <Unplug className="h-3.5 w-3.5" />
                      Disconnect
                    </Button>
                  )}
                  {acc.status === "DISCONNECTED" && (
                    <span className="inline-flex items-center gap-1 text-xs text-slate-500">
                      <CheckCircle2 className="h-3.5 w-3.5" /> Disabled
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
