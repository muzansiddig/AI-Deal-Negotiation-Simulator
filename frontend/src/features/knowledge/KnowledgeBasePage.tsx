import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type { KnowledgeDocumentItem, KnowledgeSearchHit } from "@/lib/types";
import { Alert, Badge, Button, Card, Input, Select } from "@/components/ui";

export function KnowledgeBasePage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const orgId = useAuthStore((s) => s.activeOrganizationId);
  const [title, setTitle] = useState("");
  const [sourceType, setSourceType] = useState("MANUAL");
  const [content, setContent] = useState("");
  const [searchTerm, setSearchTerm] = useState("");
  const [hits, setHits] = useState<KnowledgeSearchHit[]>([]);
  const [feedback, setFeedback] = useState<{ type: "error" | "success"; text: string } | null>(null);

  const docsQuery = useQuery({
    queryKey: ["kb-docs", orgId],
    queryFn: () => apiRequest<KnowledgeDocumentItem[]>("/knowledge/documents"),
    enabled: Boolean(orgId),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiRequest("/knowledge/documents", {
        method: "POST",
        body: JSON.stringify({ title, source_type: sourceType, content }),
      }),
    onSuccess: () => {
      setTitle("");
      setContent("");
      setFeedback({ type: "success", text: t("knowledge.savedSuccess") });
      queryClient.invalidateQueries({ queryKey: ["kb-docs"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => apiRequest(`/knowledge/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setFeedback({ type: "success", text: t("knowledge.deletedSuccess") });
      queryClient.invalidateQueries({ queryKey: ["kb-docs"] });
    },
    onError: (err) => setFeedback({ type: "error", text: (err as Error).message }),
  });

  const handleSearch = async () => {
    if (!searchTerm.trim()) return;
    try {
      const res = await apiRequest<KnowledgeSearchHit[]>(
        `/knowledge/search?q=${encodeURIComponent(searchTerm.trim())}`,
      );
      setHits(res);
    } catch (err) {
      setFeedback({ type: "error", text: (err as Error).message });
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">{t("knowledge.title")}</h1>
        <p className="text-sm text-slate-400">{t("knowledge.subtitle")}</p>
      </div>

      {feedback && <Alert variant={feedback.type} message={feedback.text} />}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="space-y-3">
          <h2 className="text-sm font-semibold text-white">{t("knowledge.addDoc")}</h2>
          <Input
            placeholder="Document Title (e.g. Enterprise Pricing & SLA Policy)"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <Select
            aria-label="Knowledge document source type"
            value={sourceType}
            onChange={(e) => setSourceType(e.target.value)}
          >
            <option value="MANUAL">Manual Entry</option>
            <option value="TXT">Text Document</option>
            <option value="CSV">Price Sheet (CSV)</option>
            <option value="STRUCTURED_RECORD">Approved Record</option>
          </Select>
          <textarea
            rows={5}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
            placeholder="Enter verified pricing tiers, warranty rules, delivery terms..."
            value={content}
            onChange={(e) => setContent(e.target.value)}
          />
          <Button
            disabled={!title.trim() || !content.trim() || createMutation.isPending}
            onClick={() => createMutation.mutate()}
          >
            {t("knowledge.indexButton")}
          </Button>
        </Card>

        <Card className="space-y-3">
          <h2 className="text-sm font-semibold text-white">{t("knowledge.searchTitle")}</h2>
          <div className="flex gap-2">
            <Input
              placeholder={t("knowledge.searchPlaceholder")}
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
            />
            <Button variant="secondary" onClick={handleSearch}>
              {t("common.search")}
            </Button>
          </div>
          <div className="space-y-2">
            {hits.map((h) => (
              <div
                key={h.id}
                className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 text-xs"
              >
                <div className="flex justify-between font-semibold text-indigo-300">
                  <span>{h.title}</span>
                  <span className="text-slate-400">v{h.version}</span>
                </div>
                <p className="mt-1 text-slate-300">{h.content}</p>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <Card className="space-y-3">
        <h2 className="text-sm font-semibold text-white">{t("knowledge.indexedDocs")}</h2>
        {!docsQuery.data?.length ? (
          <p className="text-sm text-slate-400">{t("knowledge.noDocs")}</p>
        ) : (
          <div className="divide-y divide-slate-800">
            {docsQuery.data.map((doc) => (
              <div key={doc.id} className="flex items-center justify-between gap-3 py-3">
                <div>
                  <div className="text-sm font-semibold text-white">{doc.title}</div>
                  <div className="text-xs text-slate-400">
                    v{doc.current_version} • {doc.chunk_count} section(s)
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant="info">v{doc.current_version}</Badge>
                  <Button
                    size="sm"
                    variant="danger"
                    onClick={() => deleteMutation.mutate(doc.id)}
                  >
                    {t("common.delete")}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
