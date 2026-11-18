import { useState } from "react";
import { Download, FileDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { JobProgress, useJob } from "@/components/common";
import { api } from "@/lib/api";
import { bytes } from "@/lib/utils";

export const EXPORT_LABEL: Record<string, string> = {
  csv: "CSV tables", json: "JSON summary", figures: "Figures (PDF, PNG)", latex: "LaTeX tables", bundle: "Experiment bundle (zip)",
  anonymised: "Anonymised artifact", timeline: "Timeline figure",
};

/** Buttons that run export jobs on the backend and list the produced files as downloads. */
export function ExportPanel({ experimentIds, includeExcluded = false, runId, protocolId, kinds }: {
  experimentIds: string[]; includeExcluded?: boolean; runId?: string; protocolId?: string | null; kinds: string[];
}) {
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId);
  const start = async (kind: string) => {
    const r = await api.post("/api/exports", { kind, experiment_ids: experimentIds, include_excluded: includeExcluded, run_id: runId ?? null, protocol_id: protocolId ?? null });
    setJobId(r.job);
  };
  const files: any[] = job?.status === "done" ? (Array.isArray(job.result) ? job.result : [job.result]).filter(Boolean) : [];
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {kinds.map((k) => (
          <Button key={k} size="sm" variant="secondary" onClick={() => start(k)} disabled={job?.status === "running" || (k !== "anonymised" && k !== "latex" && k !== "timeline" && !experimentIds.length)}>
            <FileDown />{EXPORT_LABEL[k] ?? k}
          </Button>
        ))}
      </div>
      {job ? <JobProgress job={job} /> : null}
      {files.length ? <ArtifactLinks items={files} /> : null}
    </div>
  );
}

export function ArtifactLinks({ items }: { items: any[] }) {
  return (
    <ul className="max-h-48 space-y-0.5 overflow-y-auto text-xs">
      {items.map((a) => (
        <li key={a.id} className="flex items-center justify-between gap-2 border-b border-border/40 py-0.5">
          <a className="flex items-center gap-1.5 text-accent hover:underline" href={`/api/exports/${a.id}/download`}><Download className="size-3" />{a.name}</a>
          <span className="mono text-[10px] text-muted">{bytes(a.size)} · sha256 {String(a.sha256 ?? "").slice(0, 10)}</span>
        </li>
      ))}
    </ul>
  );
}
