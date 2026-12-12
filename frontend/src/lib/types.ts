export type Role =
  | "OWNER"
  | "ADMIN"
  | "MANAGER"
  | "SALES_AGENT"
  | "SUPPORT_AGENT"
  | "VIEWER";

export type AutonomyMode =
  | "COPILOT"
  | "SUPERVISED_AUTONOMY"
  | "CONTROLLED_AUTONOMY";

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  plan_tier: string;
  role: Role;
  usage_limits: Record<string, number>;
  created_at: string;
}

export interface AuthResponse {
  user: UserSummary;
  organizations: OrganizationSummary[];
  active_organization_id: string | null;
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface OrganizationPolicy {
  organization_id: string;
  autonomy_mode: AutonomyMode;
  max_discount_pct: string;
  min_margin_pct: string;
  require_human_approval_above_discount_pct: string;
  approved_tone: string;
  restricted_commitments: string[];
  escalation_rules: Record<string, unknown>;
  updated_at: string;
}

export interface OrganizationDetailResponse {
  organization: OrganizationSummary;
  policy: OrganizationPolicy;
  permissions: string[];
}

export interface MemberItem {
  membership_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  joined_at: string;
}

export interface InvitationItem {
  id: string;
  organization_id: string;
  email: string;
  role: Role;
  status: string;
  expires_at: string;
  accepted_at: string | null;
  created_at: string;
  invitation_token?: string | null;
}

export interface AuditLogItem {
  id: string;
  organization_id: string;
  actor_user_id: string | null;
  actor_type: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  request_id: string | null;
  ip_address: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface PaginatedAuditLogs {
  total: number;
  limit: number;
  offset: number;
  items: AuditLogItem[];
}


// ---------- MILESTONE 2 TYPES ----------
export type ChannelProvider = "TELEGRAM" | "WHATSAPP" | "INSTAGRAM" | "WEB" | "EMAIL";
export type InteractionType = "PRIVATE_MESSAGE" | "PUBLIC_COMMENT";
export type ConversationStatus =
  | "OPEN"
  | "PENDING"
  | "WAITING_FOR_CUSTOMER"
  | "WAITING_FOR_HUMAN"
  | "RESOLVED"
  | "CLOSED";
export type ConversationPriority = "LOW" | "NORMAL" | "HIGH" | "URGENT";
export type DataProvenance =
  | "VERIFIED"
  | "CUSTOMER_PROVIDED"
  | "SYSTEM_DERIVED"
  | "AI_INFERRED"
  | "UNKNOWN";
export type LeadStatus =
  | "NEW"
  | "CONTACTED"
  | "QUALIFIED"
  | "UNQUALIFIED"
  | "PROPOSAL"
  | "NEGOTIATION"
  | "WON"
  | "LOST";

export interface ProvenanceAttribute {
  value: unknown;
  provenance: DataProvenance;
  confidence: number;
  updated_at: string;
  unverified_suggestion?: ProvenanceAttribute;
}

export interface CustomerIdentityItem {
  id: string;
  provider: ChannelProvider;
  external_sender_id: string;
  display_handle: string | null;
  created_at: string;
}

export interface CustomerItem {
  id: string;
  organization_id: string;
  display_name: string;
  email: string | null;
  phone: string | null;
  attributes: Record<string, ProvenanceAttribute>;
  preferences: Record<string, unknown>;
  interests: string[];
  objections: string[];
  tags: string[];
  notes: string;
  identities: CustomerIdentityItem[];
  created_at: string;
  updated_at: string;
}

export interface PaginatedCustomers {
  total: number;
  limit: number;
  offset: number;
  items: CustomerItem[];
}

export interface ConversationSummary {
  id: string;
  organization_id: string;
  customer_id: string;
  customer_name: string;
  provider: ChannelProvider;
  interaction_type: InteractionType;
  subject: string;
  status: ConversationStatus;
  priority: ConversationPriority;
  assigned_user_id: string | null;
  tags: string[];
  unread_count: number;
  summary: string | null;
  version: number;
  last_message_at: string;
  created_at: string;
}

export interface MessageItem {
  id: string;
  conversation_id: string;
  external_message_id: string | null;
  sender_type: string;
  sender_id: string | null;
  message_type: string;
  content: string;
  delivery_status: string;
  created_at: string;
}

export interface ConversationEventItem {
  id: string;
  event_type: string;
  actor_user_id: string | null;
  from_status: string | null;
  to_status: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface ConversationDetail {
  conversation: ConversationSummary;
  messages: MessageItem[];
  events: ConversationEventItem[];
}

export interface PaginatedConversations {
  total: number;
  limit: number;
  offset: number;
  items: ConversationSummary[];
}

export interface LeadScoreCriterion {
  criterion: string;
  points: number;
  max_points: number;
  reason: string;
}

export interface LeadItem {
  id: string;
  organization_id: string;
  customer_id: string;
  customer_name: string;
  conversation_id: string | null;
  source: string;
  status: LeadStatus;
  qualification_score: number;
  score_breakdown: LeadScoreCriterion[];
  criteria: Record<string, unknown>;
  assigned_user_id: string | null;
  estimated_value: string;
  currency: string;
  expected_close_date: string | null;
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface PaginatedLeads {
  total: number;
  limit: number;
  offset: number;
  items: LeadItem[];
}


// ---------- MILESTONE 3 TYPES ----------
export type DealRole = "SELLER" | "BUYER";
export type NegotiationMode = "LIVE" | "SIMULATION";
export type NegotiationState =
  | "CREATED"
  | "INITIALIZED"
  | "NEGOTIATING"
  | "ACCEPTED"
  | "REJECTED"
  | "DEADLOCK"
  | "EXPIRED"
  | "CANCELLED";

export interface DealIssueItem {
  id: string;
  issue_key: string;
  label: string;
  issue_type: "NUMERIC" | "CATEGORICAL";
  direction: "HIGHER_IS_BETTER" | "LOWER_IS_BETTER";
  weight: string;
  utility_curve: "LINEAR" | "PIECEWISE_LINEAR" | "THRESHOLD" | "NONLINEAR" | "CATEGORICAL";
  target_value: unknown;
  reservation_value: unknown;
  hard_min: string | null;
  hard_max: string | null;
  curve_params: Record<string, unknown>;
}

export interface DealItem {
  id: string;
  organization_id: string;
  customer_id: string;
  customer_name: string;
  lead_id: string | null;
  title: string;
  deal_type: string;
  our_role: DealRole;
  currency: string;
  status: string;
  issues: DealIssueItem[];
  created_at: string;
  updated_at: string;
}

export interface PaginatedDeals {
  total: number;
  limit: number;
  offset: number;
  items: DealItem[];
}

export interface NegotiationSessionSummary {
  id: string;
  organization_id: string;
  deal_id: string;
  mode: NegotiationMode;
  state: NegotiationState;
  batna_utility: string;
  batna_description: string;
  max_rounds: number;
  deadline_at: string | null;
  final_agreement: Record<string, unknown> | null;
  version: number;
  created_at: string;
  closed_at: string | null;
}

export interface NegotiationRoundItem {
  id: string;
  session_id: string;
  round_number: number;
  actor: string;
  action_type: string;
  terms: Record<string, unknown>;
  utility_score: string | null;
  utility_breakdown: Array<{
    issue_key: string;
    label: string;
    offered_value: unknown;
    weight: number;
    raw_utility: number;
    weighted_utility: number;
    explanation: string;
  }>;
  constraint_violations: Array<{
    code: string;
    issue_key: string | null;
    severity: string;
    message: string;
  }>;
  is_feasible: boolean;
  message_text: string;
  created_at: string;
}

export interface ZopaInfo {
  status: "CALCULATED" | "NO_ZOPA" | "INSUFFICIENT_DATA";
  mode: string;
  zopa_exists: boolean | null;
  source_basis: string;
  single_issue_range: { min: number; max: number; width: number; midpoint: number } | null;
  explanation: string;
}

export interface StrategyCandidateItem {
  strategy_type: string;
  label: string;
  proposed_terms: Record<string, unknown>;
  our_utility: number;
  concession_cost: number;
  constraint_safe: boolean;
  requires_human_approval: boolean;
  rationale: string;
  uncertainty_note: string;
}

export interface NegotiationWorkspaceData {
  session: NegotiationSessionSummary;
  deal: DealItem;
  rounds: NegotiationRoundItem[];
  zopa: ZopaInfo;
  strategies: StrategyCandidateItem[];
  evaluation: {
    id: string;
    session_id: string;
    deterministic_metrics: Record<string, unknown>;
    ai_semantic_eval: Record<string, unknown> | null;
    created_at: string;
  } | null;
}


// ---------- MILESTONE 4 TYPES ----------
export interface KnowledgeDocumentItem {
  id: string;
  organization_id: string;
  title: string;
  source_type: string;
  current_version: number;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeSearchHit {
  id: string;
  document_id: string;
  title: string;
  version: number;
  chunk_index: number;
  content: string;
  score: number;
}

export interface ApprovalRequestItem {
  id: string;
  organization_id: string;
  conversation_id: string | null;
  deal_id: string | null;
  session_id: string | null;
  action_type: string;
  reason: string;
  risk_level: "LOW" | "MEDIUM" | "HIGH";
  proposed_payload: Record<string, unknown>;
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED" | "CANCELLED";
  requested_by_type: string;
  reviewed_by_user_id: string | null;
  decision_note: string;
  decided_at: string | null;
  created_at: string;
}

// ---------- MILESTONE 5 TYPES ----------
export interface ChannelCapabilityItem {
  provider: string;
  implementation_status: "PRODUCTION_READY" | "ADAPTER_INTERFACE_ONLY";
  supports_inbound_webhooks: boolean;
  supports_outbound_messaging: boolean;
  required_credentials: string[];
  external_blocker_notes: string;
}

export interface ConnectedAccountItem {
  id: string;
  organization_id: string;
  provider: string;
  display_name: string;
  external_account_id: string;
  status: "CONNECTED" | "DISCONNECTED" | "ERROR";
  webhook_url: string | null;
  webhook_endpoint_path: string;
  last_health_check_at: string | null;
  last_error: string;
  created_at: string;
  updated_at: string;
}

export interface ConnectChannelResult {
  account: ConnectedAccountItem;
  webhook_secret_once: string;
}

export interface ChannelHealthResult {
  account: ConnectedAccountItem;
  healthy: boolean;
  mode: string;
  detail: string;
}

export interface AnalyticsOverview {
  window_days: number;
  provider_filter: string | null;
  generated_at: string;
  communication: {
    total_conversations: number;
    conversations_by_status: Record<string, number>;
    conversations_by_provider: Record<string, number>;
    total_messages: number;
    messages_by_sender: Record<string, number>;
    webhook_events_by_status: Record<string, number>;
  };
  crm_and_leads: {
    total_customers: number;
    total_leads: number;
    leads_by_status: Record<string, number>;
    avg_lead_score: number | null;
    total_pipeline_value: number;
  };
  negotiation: {
    total_deals: number;
    live_sessions_total: number;
    live_sessions_by_state: Record<string, number>;
    simulation_sessions_total: number;
    simulation_sessions_by_state: Record<string, number>;
    total_rounds: number;
    evaluations_count: number;
    avg_final_utility: number | null;
    avg_constraint_compliance_rate: number | null;
    avg_savings_pct_vs_opening: number | null;
    avg_cycle_time_minutes: number | null;
  };
  ai_and_governance: {
    total_ai_calls: number;
    total_input_tokens: number;
    total_output_tokens: number;
    total_estimated_cost_usd: number;
    avg_latency_ms: number | null;
    prompt_injections_detected: number;
    validation_failures: number;
    approvals_by_status: Record<string, number>;
    approval_rate: number | null;
    ai_suggestion_acceptance_rate: number | null;
    human_review_rate: number | null;
  };
  channels: Array<{ provider: string; status: string; count: number }>;
}
