import { useQuery } from "@tanstack/react-query";
import { NavLink, useParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Card, CardBody } from "@/components/ui/card";
import { Empty, ErrorState, Loading } from "@/components/ui/states";
import { api, ApiError } from "@/lib/api";
import { bytes, cn } from "@/lib/utils";

export function Markdown({ text }: { text: string }) {
  return <div className="markdown text-sm"><ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown></div>;
}

export function DocPage({ name }: { name: string }) {
  const q = useQuery({ queryKey: ["doc", name], queryFn: () => api.get(`/api/library/docs/${encodeURIComponent(name)}`, true), retry: false });
  if (q.isLoading) return <Loading />;
  if (q.error) {
    return (q.error as ApiError).status === 404
      ? <Empty title={`${name} is not available`} body="The document is written as part of the platform documentation (docs/). It appears here as soon as it exists." />
      : <ErrorState error={q.error} />;
  }
  return <Card><CardBody className="pt-4"><Markdown text={q.data.content} /></CardBody></Card>;
}

export function DocsViewer() {
  const { name } = useParams();
  const list = useQuery({ queryKey: ["docs"], queryFn: () => api.get("/api/library/docs") });
  const current = name ?? list.data?.[0]?.name;
  return (
    <div className="grid grid-cols-10 gap-4">
      <div className="col-span-2 space-y-0.5">
        {list.isLoading ? <Loading /> : (list.data ?? []).map((d: any) => (
          <NavLink key={d.name} to={`/library/docs/${d.name}`} className={cn("block rounded-md px-2 py-1.5 text-xs", current === d.name ? "bg-accent/10 text-accent" : "text-muted hover:bg-panel-2 hover:text-fg")}>
            <span className="block truncate">{d.title}</span><span className="mono text-[10px] opacity-70">{d.name} · {bytes(d.bytes)}</span>
          </NavLink>
        ))}
      </div>
      <div className="col-span-8 min-w-0">{current ? <DocPage name={current} /> : <Empty title="No documentation yet" />}</div>
    </div>
  );
}
