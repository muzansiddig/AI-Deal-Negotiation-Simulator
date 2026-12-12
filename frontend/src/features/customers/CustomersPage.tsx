import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import { labelEnum } from "@/lib/labels";
import type { DataProvenance, PaginatedCustomers } from "@/lib/types";
import { Alert, Badge, Button, Card, Input, Select } from "@/components/ui";

export function CustomersPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const orgId = useAuthStore((s) => s.activeOrganizationId);
  const [search, setSearch] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [attrKey, setAttrKey] = useState("annual_budget");
  const [attrValue, setAttrValue] = useState("");
  const [attrProv, setAttrProv] = useState<DataProvenance>("VERIFIED");
  const [feedback, setFeedback] = useState<{ type: "error" | "success"; text: string } | null>(null);

  const query = useQuery({
    queryKey: ["customers", orgId, search],
    queryFn: () => {
      const qs = new URLSearchParams();
      if (search.trim()) qs.set("search", search.trim());
      return apiRequest<PaginatedCustomers>(`/customers?${qs.toString()}`);
    },
    enabled: Boolean(orgId),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiRequest("/customers", {
        method: "POST",
        body: JSON.stringify({
          display_name: displayName,
          email: email || undefined,
          phone: phone || undefined,
          attributes: attrValue.trim()
            ? {
                [attrKey.trim() || "note"]: {
                  value: attrValue.trim(),
                  provenance: attrProv,
                },
              }
            : {},
        }),
      }),
    onSuccess: () => {
      setDisplayName("");
      setEmail("");
      setPhone("");
      setAttrValue("");
      setFeedback({ type: "success", text: "Customer profile created with provenance metadata." });
      queryClient.invalidateQueries({ queryKey: ["customers"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Customer Intelligence &amp; CRM</h1>
          <p className="text-sm text-slate-400">
            Every structured customer fact tracks provenance (VERIFIED vs CUSTOMER_PROVIDED vs AI_INFERRED).
          </p>
        </div>
        <div className="w-64">
          <Input
            placeholder="Search customers..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
      </div>

      {feedback && <Alert variant={feedback.type} message={feedback.text} />}

      <Card>
        <h2 className="mb-3 text-sm font-semibold text-white">Add Customer Profile</h2>
        <form
          className="grid gap-3 sm:grid-cols-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (displayName.trim()) createMutation.mutate();
          }}
        >
          <Input
            placeholder="Full Name / Company Contact *"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            required
          />
          <Input
            type="email"
            placeholder="Email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Input placeholder="Phone" value={phone} onChange={(e) => setPhone(e.target.value)} />
          <Input
            placeholder="Attribute key (e.g. annual_budget)"
            value={attrKey}
            onChange={(e) => setAttrKey(e.target.value)}
          />
          <Input
            placeholder="Attribute value (optional)"
            value={attrValue}
            onChange={(e) => setAttrValue(e.target.value)}
          />
          <div className="flex gap-2">
            <Select
              aria-label="Attribute provenance"
              value={attrProv}
              onChange={(e) => setAttrProv(e.target.value as DataProvenance)}
            >
              <option value="VERIFIED">VERIFIED</option>
              <option value="CUSTOMER_PROVIDED">CUSTOMER_PROVIDED</option>
              <option value="SYSTEM_DERIVED">SYSTEM_DERIVED</option>
              <option value="AI_INFERRED">AI_INFERRED</option>
              <option value="UNKNOWN">UNKNOWN</option>
            </Select>
            <Button type="submit" disabled={createMutation.isPending}>
              Add
            </Button>
          </div>
        </form>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        {(query.data?.items || []).map((c) => (
          <Card key={c.id} className="space-y-3">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="text-base font-bold text-white">{c.display_name}</h3>
                <p className="text-xs text-slate-400">
                  {c.email || "No email"} • {c.phone || "No phone"}
                </p>
              </div>
              <Badge variant="info">{c.identities.length} identities</Badge>
            </div>

            {Object.keys(c.attributes || {}).length > 0 && (
              <div className="space-y-1.5 rounded-lg bg-slate-950/70 p-2.5">
                {Object.entries(c.attributes).map(([k, entry]) => (
                  <div key={k} className="flex items-center justify-between gap-2 text-xs">
                    <span className="text-slate-300">
                      <strong className="text-white">{k}:</strong> {String(entry.value)}
                    </span>
                    <Badge
                      variant={
                        entry.provenance === "VERIFIED"
                          ? "success"
                          : entry.provenance === "AI_INFERRED"
                            ? "warning"
                            : "default"
                      }
                    >
                      {labelEnum(t, "provenance", entry.provenance)}
                      {typeof entry.confidence === "number" && Number.isFinite(entry.confidence)
                        ? ` (${Math.round(entry.confidence * 100)}%)`
                        : ""}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        ))}
        {!query.isLoading && !query.data?.items.length && (
          <p className="text-sm text-slate-400">No customers in this organization yet.</p>
        )}
      </div>
    </div>
  );
}
