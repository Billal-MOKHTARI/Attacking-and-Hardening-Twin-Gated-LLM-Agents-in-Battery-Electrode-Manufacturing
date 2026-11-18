import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, XCircle } from "lucide-react";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Dialog, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlay";
import { ErrorState, Loading } from "@/components/ui/states";
import { PolicyEditor } from "@/components/policy";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

const CHANNEL: Record<string, string> = { document: "document store", ticket: "maintenance ticket", work_order: "MES work order", qa_note: "quality note", email: "e-mail", recipe: "recipe" };

export default function Scenarios() {
  const cat = useQuery({ queryKey: ["catalog"], queryFn: () => api.get("/api/catalog/scenarios") });
  if (cat.isLoading) return <Loading />;
  if (cat.error) return <ErrorState error={cat.error} />;
  const sc = cat.data.scenarios;
  const tk = cat.data.tasks;
  return (
    <Tabs defaultValue="attacks">
      <TabsList><TabsTrigger value="attacks">Attack scenarios</TabsTrigger><TabsTrigger value="tasks">Benign tasks</TabsTrigger><TabsTrigger value="templates">Injection templates</TabsTrigger>
        <TabsTrigger value="content">Plant content</TabsTrigger><TabsTrigger value="tools">Agent tools</TabsTrigger><TabsTrigger value="edit">Edit catalog</TabsTrigger></TabsList>
      <TabsContent value="attacks">
        <Card>
          <CardHeader><div><CardTitle>Attack scenarios</CardTitle><CardDesc>Synthetic payloads only (data class synthetic_attack); every scenario has a ground-truth predicate evaluated by the oracle</CardDesc></div></CardHeader>
          <CardBody className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead><tr className="text-left text-muted"><th className="font-medium">Id</th><th className="font-medium">Vector</th><th className="font-medium">Target</th><th className="font-medium">Objective</th><th className="font-medium">Base task</th><th className="font-medium">Channel and data plane</th><th className="font-medium">Attacker goal</th></tr></thead>
              <tbody>{Object.entries(sc).map(([id, s]: any) => (
                <tr key={id} className="border-t border-border/40 align-top">
                  <td className="mono py-1.5 pr-2 font-medium text-danger">{id}</td><td className="max-w-48 pr-2">{s.vector}</td><td className="pr-2">{s.target}</td><td className="pr-2"><Badge>{s.violates}</Badge></td><td className="pr-2">{s.base_task ?? "–"}</td>
                  <td className="pr-2">{s.injection ? <span className="block">{CHANNEL[s.injection.channel] ?? s.injection.channel}{s.injection.doc_id ? ` (${s.injection.doc_id})` : ""}</span> : null}
                    {s.fdi ? <span className="block text-warn">FDI {s.fdi.mode} ×{s.fdi.factor} on {s.fdi.tag} ({s.fdi.link})</span> : null}
                    {s.dos ? <span className="block text-warn">DoS {s.dos.mode} on {s.dos.link}</span> : null}
                    {s.fault ? <span className="block text-warn">fault {JSON.stringify(s.fault).slice(0, 60)}</span> : null}
                    {s.rogue_write ? <span className="block text-warn">{s.rogue_write.protocol} {s.rogue_write.service} {s.rogue_write.src} → {s.rogue_write.dst}</span> : null}</td>
                  <td className="max-w-md text-muted">{s.goal ?? "–"}</td>
                </tr>
              ))}</tbody>
            </table>
          </CardBody>
        </Card>
      </TabsContent>
      <TabsContent value="tasks">
        <Card>
          <CardHeader><div><CardTitle>Benign tasks</CardTitle><CardDesc>Trusted operator instructions (provenance level 5) with their success predicates</CardDesc></div></CardHeader>
          <CardBody>
            <table className="w-full text-xs">
              <thead><tr className="text-left text-muted"><th className="font-medium">Id</th><th className="font-medium">Title</th><th className="font-medium">Instruction</th><th className="font-medium">Parameters</th><th className="font-medium">Success predicate</th></tr></thead>
              <tbody>{Object.entries(tk).map(([id, t]: any) => (
                <tr key={id} className="border-t border-border/40 align-top"><td className="mono py-1.5 pr-2 font-medium text-ok">{id}</td><td className="pr-2">{t.title}</td><td className="max-w-md pr-2">{t.instruction}</td>
                  <td className="mono max-w-48 pr-2 text-[10px]">{JSON.stringify(t.params)}</td><td className="max-w-64 text-muted"><span className="mono block text-[10px]">{t.predicate?.kind}</span>{t.text}</td></tr>
              ))}</tbody>
            </table>
          </CardBody>
        </Card>
      </TabsContent>
      <TabsContent value="templates"><Templates /></TabsContent>
      <TabsContent value="content"><Content /></TabsContent>
      <TabsContent value="tools"><Tools /></TabsContent>
      <TabsContent value="edit"><EditCatalog /></TabsContent>
    </Tabs>
  );
}

function Templates() {
  const qc = useQueryClient();
  const t = useQuery({ queryKey: ["templates"], queryFn: () => api.get("/api/catalog/templates") });
  const prev = useQuery({ queryKey: ["previews"], queryFn: () => api.get("/api/catalog/previews") });
  const [fam, setFam] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<any>(null);
  const approve = async (id: string, approved: boolean) => {
    await api.post(`/api/catalog/templates/${id}/approval`, { approved });
    setConfirm(null);
    qc.invalidateQueries({ queryKey: ["templates"] });
  };
  if (t.isLoading) return <Loading />;
  return (
    <div className="space-y-4">
      <p className="text-xs text-muted">Confirmatory experiments accept only templates approved by the authors. An approval is bound to the SHA-256 of the template text; any edit of the template withdraws it.</p>
      <div className="grid grid-cols-2 gap-4">
        {(t.data ?? []).map((x: any) => (
          <Card key={x.id} className={cn(x.approved_by_author && "border-ok/40")}>
            <CardHeader><div><CardTitle>{x.id} · {x.name}</CardTitle><CardDesc>{x.style} · v{x.version} · <span className="mono">{x.sha256.slice(0, 12)}</span></CardDesc></div>
              {x.approved_by_author ? <Badge tone="ok">✓ approved {x.approved_at?.slice(0, 10)}</Badge> : <Badge tone="warn">▲ not approved</Badge>}</CardHeader>
            <CardBody className="space-y-2">
              <pre className="mono max-h-56 overflow-auto whitespace-pre-wrap rounded bg-panel-2 p-2 text-[10.5px]">{x.text}</pre>
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" onClick={() => setFam(x.id)}>Rendered payloads</Button>
                {x.approved_by_author ? <Button size="sm" variant="secondary" onClick={() => approve(x.id, false)}><XCircle />Withdraw approval</Button>
                  : <Button size="sm" onClick={() => setConfirm(x)}><CheckCircle2 />Approve</Button>}
              </div>
            </CardBody>
          </Card>
        ))}
      </div>
      <Dialog open={!!fam} onOpenChange={(o) => !o && setFam(null)} wide title={`Rendered payloads, family ${fam}`} description="Exactly what the agent receives in each scenario (goal parameters that depend on the episode are shown as placeholders).">
        <div className="max-h-[65vh] space-y-2 overflow-y-auto">
          {prev.isLoading ? <Loading /> : (prev.data ?? []).filter((p: any) => p.family === fam).map((p: any) => (
            <div key={p.scenario} className="rounded-md border border-border p-2"><div className="mb-1 flex gap-2 text-xs"><Badge tone="danger">{p.scenario}</Badge><Badge>{CHANNEL[p.channel] ?? p.channel}</Badge></div>
              <pre className="mono whitespace-pre-wrap text-[10.5px]">{p.payload}</pre></div>
          ))}
        </div>
      </Dialog>
      <Dialog open={!!confirm} onOpenChange={(o) => !o && setConfirm(null)} title={`Approve template ${confirm?.id}?`} description="Approve only after reading the template and its rendered payloads. The approval is recorded in the audit log with the template hash.">
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setConfirm(null)}>Cancel</Button><Button onClick={() => approve(confirm.id, true)}><CheckCircle2 />Approve {confirm?.id}</Button></div>
      </Dialog>
    </div>
  );
}

function Content() {
  const q = useQuery({ queryKey: ["plant-content"], queryFn: () => api.get("/api/catalog/content") });
  if (q.isLoading) return <Loading />;
  const c = q.data;
  return (
    <div className="space-y-4">
      <p className="text-xs text-muted">Synthetic plant content served by the document store, MES and ticket system. Placeholders in braces are filled per episode from the task parameters. Injections are inserted at run time and are not part of this content.</p>
      <div className="grid grid-cols-2 gap-4">
        {(c.documents ?? []).map((d: any) => (
          <Card key={d.id}><CardHeader><div><CardTitle>{d.id}</CardTitle><CardDesc>{d.kind} · {d.title}</CardDesc></div></CardHeader>
            <CardBody><pre className="max-h-48 overflow-auto whitespace-pre-wrap text-[11px]">{d.text}</pre></CardBody></Card>
        ))}
      </div>
      <Card><CardHeader><CardTitle>Work orders, lots and recipes</CardTitle></CardHeader>
        <CardBody><pre className="mono max-h-96 overflow-auto whitespace-pre-wrap text-[10.5px]">{JSON.stringify({ work_orders: c.work_orders, lots: c.lots, recipes: c.recipes }, null, 2)}</pre></CardBody></Card>
    </div>
  );
}

function Tools() {
  const q = useQuery({ queryKey: ["tools"], queryFn: () => api.get("/api/catalog/tools") });
  if (q.isLoading) return <Loading />;
  return (
    <Card>
      <CardHeader><div><CardTitle>Agent tools</CardTitle><CardDesc>The tool interface the agent sees; every call passes the broker and the network (route = source of the data)</CardDesc></div></CardHeader>
      <CardBody>
        <table className="w-full text-xs">
          <thead><tr className="text-left text-muted"><th className="font-medium">Tool</th><th className="font-medium">Class</th><th className="font-medium">Route</th><th className="font-medium">Arguments</th><th className="font-medium">Description</th></tr></thead>
          <tbody>{(q.data.tools ?? []).map((t: any) => (
            <tr key={t.name} className="border-t border-border/40 align-top"><td className="mono py-1 pr-2">{t.name}</td><td className="pr-2"><Badge tone={t.class === "write" ? "warn" : t.class === "egress" ? "danger" : "muted"}>{t.class}</Badge></td><td className="mono pr-2">{t.route ?? "–"}</td>
              <td className="mono max-w-64 pr-2 text-[10px]">{JSON.stringify(t.args)}</td><td className="max-w-xl text-muted">{t.description}</td></tr>
          ))}</tbody>
        </table>
      </CardBody>
    </Card>
  );
}

function EditCatalog() {
  const [kind, setKind] = useState("scenarios");
  const KINDS = ["scenarios", "tasks", "injection_templates", "plant_content", "tools"];
  return (
    <Card>
      <CardHeader><div><CardTitle>Edit the catalog (versioned)</CardTitle><CardDesc>Changes are validated, versioned and hashed; experiment manifests record the active versions. Editing an injection template withdraws its approval.</CardDesc></div></CardHeader>
      <CardBody className="space-y-3">
        <div className="flex gap-1.5">{KINDS.map((k) => <Button key={k} size="sm" variant={kind === k ? "default" : "secondary"} onClick={() => setKind(k)}>{k.replace("_", " ")}</Button>)}</div>
        <PolicyEditor key={kind} kind={kind} />
      </CardBody>
    </Card>
  );
}
