import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type {
  DealItem,
  DealRole,
  NegotiationMode,
  NegotiationSessionSummary,
  PaginatedCustomers,
  PaginatedDeals,
} from "@/lib/types";
import { Alert, Badge, Button, Card, Input, Select } from "@/components/ui";

export function DealsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const orgId = useAuthStore((s) => s.activeOrganizationId);

  const [customerId, setCustomerId] = useState("");
  const [title, setTitle] = useState("");
  const [ourRole, setOurRole] = useState<DealRole>("SELLER");
  const [priceTarget, setPriceTarget] = useState("100000");
  const [priceReservation, setPriceReservation] = useState("84000");
  const [deliveryTarget, setDeliveryTarget] = useState("14");
  const [deliveryReservation, setDeliveryReservation] = useState("45");
  const [feedback, setFeedback] = useState<{ type: "error" | "success"; text: string } | null>(null);

  const dealsQuery = useQuery({
    queryKey: ["deals", orgId],
    queryFn: () => apiRequest<PaginatedDeals>("/deals"),
    enabled: Boolean(orgId),
  });

  const customersQuery = useQuery({
    queryKey: ["customers-for-deals", orgId],
    queryFn: () => apiRequest<PaginatedCustomers>("/customers?limit=100"),
    enabled: Boolean(orgId),
  });

  const createDealMutation = useMutation({
    mutationFn: () => {
      const pTarget = Number(priceTarget) || 100000;
      const pRes = Number(priceReservation) || 84000;
      const dTarget = Number(deliveryTarget) || 14;
      const dRes = Number(deliveryReservation) || 45;
      const isSeller = ourRole === "SELLER";

      return apiRequest<DealItem>("/deals", {
        method: "POST",
        body: JSON.stringify({
          customer_id: customerId,
          title: title.trim(),
          deal_type: "COMMERCIAL_CONTRACT",
          our_role: ourRole,
          currency: "USD",
          issues: [
            {
              issue_key: "price",
              label: "Contract Price (USD)",
              issue_type: "NUMERIC",
              direction: isSeller ? "HIGHER_IS_BETTER" : "LOWER_IS_BETTER",
              weight: 0.6,
              utility_curve: "LINEAR",
              target_value: pTarget,
              reservation_value: pRes,
              hard_min: isSeller ? pRes : 0,
              hard_max: isSeller ? null : pRes,
            },
            {
              issue_key: "payment_terms",
              label: "Payment Terms",
              issue_type: "CATEGORICAL",
              direction: "HIGHER_IS_BETTER",
              weight: 0.25,
              utility_curve: "CATEGORICAL",
              target_value: "ANNUAL_UPFRONT",
              reservation_value: "NET_60",
              curve_params: {
                scores: { ANNUAL_UPFRONT: 1.0, NET_30: 0.7, NET_60: 0.3, NET_90: 0.0 },
              },
            },
            {
              issue_key: "delivery_days",
              label: "Delivery Lead Time (Days)",
              issue_type: "NUMERIC",
              direction: "LOWER_IS_BETTER",
              weight: 0.15,
              utility_curve: "THRESHOLD",
              target_value: dTarget,
              reservation_value: dRes,
              hard_min: 1,
              hard_max: dRes,
              curve_params: { threshold: dRes, below_utility: 0.0 },
            },
          ],
        }),
      });
    },
    onSuccess: () => {
      setTitle("");
      setFeedback({ type: "success", text: "Multi-issue deal created (weights validated = 1.00)." });
      queryClient.invalidateQueries({ queryKey: ["deals"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const startSessionMutation = useMutation({
    mutationFn: ({ dealId, mode }: { dealId: string; mode: NegotiationMode }) =>
      apiRequest<NegotiationSessionSummary>(`/deals/${dealId}/negotiations`, {
        method: "POST",
        body: JSON.stringify({
          mode,
          batna_utility: 0.35,
          batna_description: "Alternative commercial option yielding 0.35 normalized utility.",
          max_rounds: 10,
          opponent_sim_config:
            mode === "SIMULATION"
              ? { style: "COMPETITIVE", difficulty: "MEDIUM", patience_rounds: 6, acceptance_utility_threshold: 0.65 }
              : undefined,
        }),
      }),
    onSuccess: (session) => {
      navigate(`/negotiations/${session.id}`);
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Deals Pipeline</h1>
        <p className="text-sm text-slate-400">
          Multi-issue commercial deals with weighted utility curves, hard bounds, and LIVE vs SIMULATION sessions.
        </p>
      </div>

      {feedback && <Alert variant={feedback.type} message={feedback.text} />}

      <Card className="space-y-3">
        <h2 className="text-sm font-semibold text-white">
          Create Multi-Issue Deal (Price 60% + Payment Terms 25% + Delivery Threshold 15%)
        </h2>
        <div className="grid gap-3 sm:grid-cols-3">
          <Select
            aria-label="Deal customer"
            value={customerId}
            onChange={(e) => setCustomerId(e.target.value)}
          >
            <option value="">Select Customer *</option>
            {(customersQuery.data?.items || []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.display_name}
              </option>
            ))}
          </Select>
          <Input
            placeholder="Deal Title (e.g. Enterprise 2027 Renewal) *"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <Select
            aria-label="Negotiation role"
            value={ourRole}
            onChange={(e) => setOurRole(e.target.value as DealRole)}
          >
            <option value="SELLER">Role: SELLER</option>
            <option value="BUYER">Role: BUYER</option>
          </Select>
        </div>

        <div className="grid gap-3 sm:grid-cols-4">
          <div>
            <label htmlFor="deal-price-target" className="mb-1 block text-xs text-slate-400">
              Target Price
            </label>
            <Input
              id="deal-price-target"
              type="number"
              value={priceTarget}
              onChange={(e) => setPriceTarget(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="deal-price-res" className="mb-1 block text-xs text-slate-400">
              Reservation / Hard Bound
            </label>
            <Input
              id="deal-price-res"
              type="number"
              value={priceReservation}
              onChange={(e) => setPriceReservation(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="deal-deliv-target" className="mb-1 block text-xs text-slate-400">
              Target Delivery (Days)
            </label>
            <Input
              id="deal-deliv-target"
              type="number"
              value={deliveryTarget}
              onChange={(e) => setDeliveryTarget(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="deal-deliv-res" className="mb-1 block text-xs text-slate-400">
              Max Delivery Threshold
            </label>
            <Input
              id="deal-deliv-res"
              type="number"
              value={deliveryReservation}
              onChange={(e) => setDeliveryReservation(e.target.value)}
            />
          </div>
        </div>

        <Button
          disabled={!customerId || !title.trim() || createDealMutation.isPending}
          onClick={() => createDealMutation.mutate()}
        >
          Create Multi-Issue Deal
        </Button>
      </Card>

      <div className="space-y-3">
        {(dealsQuery.data?.items || []).map((deal) => (
          <Card key={deal.id} className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-base font-bold text-white">{deal.title}</h3>
                  <Badge variant="info">{deal.our_role}</Badge>
                  <Badge variant={deal.status === "WON" ? "success" : "default"}>{deal.status}</Badge>
                </div>
                <p className="text-xs text-slate-400">
                  Customer: {deal.customer_name} • Currency: {deal.currency} • {deal.issues.length} weighted issues
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  onClick={() => startSessionMutation.mutate({ dealId: deal.id, mode: "LIVE" })}
                >
                  Start LIVE Negotiation
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() =>
                    startSessionMutation.mutate({ dealId: deal.id, mode: "SIMULATION" })
                  }
                >
                  Run Opponent SIMULATION
                </Button>
              </div>
            </div>

            <div className="grid gap-2 sm:grid-cols-3">
              {deal.issues.map((iss) => (
                <div
                  key={iss.id}
                  className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 text-xs"
                >
                  <div className="flex justify-between font-semibold text-slate-200">
                    <span>{iss.label}</span>
                    <span className="text-indigo-300">w={Number(iss.weight).toFixed(2)}</span>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-400">
                    Curve: {iss.utility_curve} | Target: {String(iss.target_value)} | Res:{" "}
                    {String(iss.reservation_value)}
                  </div>
                </div>
              ))}
            </div>
          </Card>
        ))}
        {!dealsQuery.isLoading && !dealsQuery.data?.items.length && (
          <p className="text-sm text-slate-400">
            No deals yet. Create a customer first, then define a multi-issue deal above.
          </p>
        )}
      </div>
    </div>
  );
}
