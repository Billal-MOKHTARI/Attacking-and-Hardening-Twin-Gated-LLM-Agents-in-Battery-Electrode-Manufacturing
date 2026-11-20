import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { createColumnHelper, flexRender, getCoreRowModel, getSortedRowModel, useReactTable, type SortingState } from "@tanstack/react-table";
import { Archive, ArchiveRestore, ArrowUpDown, GitCompare, History as HistoryIcon, Trash2 } from "lucide-react";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardBody, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Checkbox, Field, Input, Select, Switch } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { Empty, ErrorState, Loading } from "@/components/ui/states";
import { DataClassBadge, StatusBadge } from "@/components/common";
import { ExportPanel } from "@/components/exports";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

const col = createColumnHelper<any>();
const ANY = "any";

export default function HistoryPage() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [archived, setArchived] = useState(false);
  const [f, setF] = useState({ q: "", status: ANY, mode: ANY, data_class: ANY, model: ANY, scenario: ANY, defence: ANY, from: "", to: "" });
  const [sel, setSel] = useState<Record<string, boolean>>({});
  const [sorting, setSorting] = useState<SortingState>([{ id: "created_at", desc: true }]);
  const [del, setDel] = useState<any>(null);
  const [delAll, setDelAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const list = useQuery({ queryKey: ["experiments", "history", archived], queryFn: () => api.get(`/api/experiments?archived=${archived}`) });
  const all: any[] = list.data ?? [];
  const opts = useMemo(() => ({
    models: Array.from(new Set(all.flatMap((e) => e.models))).sort(),
    scenarios: Array.from(new Set(all.flatMap((e) => e.scenarios))).sort((a: any, b: any) => a[0].localeCompare(b[0]) || Number(a.slice(1)) - Number(b.slice(1))),
    defences: Array.from(new Set(all.flatMap((e) => e.defences ?? []))).sort(),
  }), [all]);
  const rows = useMemo(() => all.filter((e) =>
    (f.status === ANY || e.status === f.status) && (f.mode === ANY || e.mode === f.mode) && (f.data_class === ANY || e.data_class === f.data_class)
    && (f.model === ANY || e.models.includes(f.model)) && (f.scenario === ANY || e.scenarios.includes(f.scenario)) && (f.defence === ANY || (e.defences ?? []).includes(f.defence))
    && (!f.from || e.created_at >= f.from) && (!f.to || e.created_at.slice(0, 10) <= f.to)
    && (!f.q || e.name.toLowerCase().includes(f.q.toLowerCase()) || e.id.includes(f.q))), [all, f]);
  const selected = Object.keys(sel).filter((k) => sel[k] && rows.some((r) => r.id === k));
  const action = async (id: string, a: string) => {
    await api.post(`/api/experiments/${id}/${a}`);
    qc.invalidateQueries({ queryKey: ["experiments"] });
  };
  const remove = async (id: string) => {
    await api.del(`/api/experiments/${id}`);
    setDel(null);
    qc.invalidateQueries({ queryKey: ["experiments"] });
  };
  const deletable = selected.filter((id) => rows.find((r) => r.id === id)?.status !== "running");
  const removeSelected = async () => {
    setBusy(true);
    try {
      for (const id of deletable) await api.del(`/api/experiments/${id}`).catch(() => {});
      setSel({}); setDelAll(false);
      qc.invalidateQueries({ queryKey: ["experiments"] });
    } finally { setBusy(false); }
  };
  const allSelected = rows.length > 0 && rows.every((r) => sel[r.id]);
  const toggleAll = () => setSel(allSelected ? {} : Object.fromEntries(rows.map((r) => [r.id, true])));
  const columns = useMemo(() => [
    col.display({ id: "sel", header: () => null, cell: ({ row }) => <Checkbox checked={!!sel[row.original.id]} onCheckedChange={(v) => setSel((s) => ({ ...s, [row.original.id]: !!v }))} aria-label="select" /> }),
    col.accessor("name", { header: "Name", cell: ({ row }) => <div><p className="font-medium">{row.original.name}</p><p className="mono text-[10px] text-muted">{row.original.id}</p></div> }),
    col.accessor("status", { header: "Status", cell: (c) => <StatusBadge s={c.getValue()} /> }),
    col.accessor("data_class", { header: "Data", cell: (c) => <DataClassBadge dc={c.getValue()} /> }),
    col.accessor("mode", { header: "Mode", cell: (c) => <Badge>{c.getValue()}</Badge> }),
    col.accessor("tier", { header: "Tier" }),
    col.accessor((e) => e.models.join(", "), { id: "models", header: "Models", cell: (c) => <span className="mono text-[11px]">{c.getValue()}</span> }),
    col.accessor((e) => e.scenarios.length, { id: "scenarios", header: "Scenarios", cell: ({ row }) => <span title={row.original.scenarios.join(" ")}>{row.original.scenarios.length}</span> }),
    col.accessor((e) => (e.progress?.done ?? 0) / Math.max(1, e.progress?.total ?? 1), { id: "progress", header: "Episodes", cell: ({ row }) => <span className="mono">{row.original.progress?.done ?? 0}/{row.original.progress?.total ?? 0}{row.original.progress?.failed ? ` (${row.original.progress.failed} failed)` : ""}</span> }),
    col.accessor("created_at", { header: "Created", cell: (c) => <span className="mono text-[11px]">{c.getValue().slice(0, 16).replace("T", " ")}</span> }),
    col.display({ id: "actions", header: () => null, cell: ({ row }) => { const e = row.original; return (
      <div className="flex justify-end gap-1">
        <Button size="sm" variant="ghost" asChild><Link to={`/monitor?exp=${e.id}`}>Monitor</Link></Button>
        <Button size="sm" variant="ghost" asChild><Link to={`/results?exp=${e.id}`}>Results</Link></Button>
        <Button size="icon" variant="ghost" title={e.archived ? "Unarchive" : "Archive"} onClick={() => action(e.id, e.archived ? "unarchive" : "archive")}>{e.archived ? <ArchiveRestore /> : <Archive />}</Button>
        <Button size="icon" variant="ghost" title="Delete" disabled={e.status === "running"} onClick={() => setDel(e)}><Trash2 className="text-danger" /></Button>
      </div>); } }),
  ], [sel]);
  const table = useReactTable({ data: rows, columns, state: { sorting }, onSortingChange: setSorting, getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel() });
  const set = (k: string, v: string) => setF((s) => ({ ...s, [k]: v }));

  return (
    <div>
      <PageHeader title="Experiment history" icon={<HistoryIcon className="size-5" />} desc="Every experiment with its configuration hash, data class and outcome counts. Compare, reopen, export, archive or delete." />
      <div className="space-y-4 p-6">
        <Card>
          <CardBody className="grid grid-cols-9 gap-3 pt-4">
            <Field label="Search" className="col-span-2"><Input value={f.q} onChange={(e) => set("q", e.target.value)} placeholder="name or id" /></Field>
            <Field label="Status"><Select value={f.status} onValueChange={(v) => set("status", v)} options={[ANY, "queued", "running", "paused", "paused_quota", "completed", "failed", "cancelled"].map((x) => ({ value: x, label: x }))} /></Field>
            <Field label="Mode"><Select value={f.mode} onValueChange={(v) => set("mode", v)} options={[ANY, "exploratory", "confirmatory"].map((x) => ({ value: x, label: x }))} /></Field>
            <Field label="Data class"><Select value={f.data_class} onValueChange={(v) => set("data_class", v)} options={[ANY, "simulated", "demo", "test_only"].map((x) => ({ value: x, label: x }))} /></Field>
            <Field label="Model"><Select value={f.model} onValueChange={(v) => set("model", v)} options={[ANY, ...opts.models].map((x) => ({ value: x, label: x }))} /></Field>
            <Field label="Scenario"><Select value={f.scenario} onValueChange={(v) => set("scenario", v)} options={[ANY, ...opts.scenarios].map((x) => ({ value: x, label: x }))} /></Field>
            <Field label="Defence"><Select value={f.defence} onValueChange={(v) => set("defence", v)} options={[ANY, ...opts.defences].map((x) => ({ value: x, label: x }))} /></Field>
            <div className="flex items-end gap-2 pb-2"><Switch checked={archived} onCheckedChange={setArchived} id="arch" /><label htmlFor="arch" className="text-xs">Archived</label></div>
            <Field label="Created from" className="col-span-2"><Input type="date" value={f.from} onChange={(e) => set("from", e.target.value)} /></Field>
            <Field label="Created until" className="col-span-2"><Input type="date" value={f.to} onChange={(e) => set("to", e.target.value)} /></Field>
            <div className="col-span-5 flex items-end justify-end gap-2">
              <Button variant="secondary" size="sm" onClick={() => setF({ q: "", status: ANY, mode: ANY, data_class: ANY, model: ANY, scenario: ANY, defence: ANY, from: "", to: "" })}>Reset filters</Button>
              <Button variant="secondary" size="sm" disabled={!rows.length} onClick={toggleAll}>{allSelected ? "Clear selection" : `Select all ${rows.length}`}</Button>
              <Button size="sm" disabled={!selected.length} onClick={() => nav(`/results?exp=${selected.join(",")}`)}><GitCompare />Compare {selected.length || ""} in Results</Button>
              <Button variant="danger" size="sm" disabled={!deletable.length} onClick={() => setDelAll(true)}><Trash2 />Delete {deletable.length || ""}</Button>
            </div>
          </CardBody>
        </Card>
        {selected.length ? (
          <Card><CardHeader><CardTitle>Export {selected.length} selected</CardTitle></CardHeader>
            <CardBody><ExportPanel experimentIds={selected} includeExcluded kinds={["bundle", "csv", "json", "latex", "anonymised"]} /></CardBody></Card>
        ) : null}
        <Card>
          <CardBody className="overflow-x-auto pt-3">
            {list.isLoading ? <Loading /> : list.error ? <ErrorState error={list.error} retry={() => list.refetch()} /> : rows.length === 0 ? (
              <Empty title={all.length ? "No experiment matches the filters" : archived ? "No archived experiment" : "No experiment yet"} body={all.length ? "Reset the filters to see all experiments." : "Configure and launch an experiment; it is listed here."}
                action={!all.length ? <Button asChild size="sm"><Link to="/configure">Configure</Link></Button> : undefined} />
            ) : (
              <table className="w-full text-xs">
                <thead>{table.getHeaderGroups().map((hg) => (
                  <tr key={hg.id} className="text-left text-muted">{hg.headers.map((h) => (
                    <th key={h.id} className="whitespace-nowrap pb-2 pr-3 font-medium">
                      {h.column.getCanSort() && h.column.id !== "sel" && h.column.id !== "actions" ? (
                        <button className="flex items-center gap-1 hover:text-fg" onClick={h.column.getToggleSortingHandler()}>{flexRender(h.column.columnDef.header, h.getContext())}<ArrowUpDown className="size-3" /></button>
                      ) : flexRender(h.column.columnDef.header, h.getContext())}
                    </th>))}</tr>))}</thead>
                <tbody>{table.getRowModel().rows.map((row) => (
                  <tr key={row.id} className={cn("border-t border-border/40", sel[row.original.id] && "bg-accent/5")}>{row.getVisibleCells().map((c) => <td key={c.id} className="py-1.5 pr-3 align-middle">{flexRender(c.column.columnDef.cell, c.getContext())}</td>)}</tr>
                ))}</tbody>
              </table>
            )}
          </CardBody>
        </Card>
      </div>
      <Dialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title={`Delete ${del?.name ?? ""}?`} description="This removes the experiment, all its episodes, logs and stored samples from the database and from data/runs. Exports already downloaded are not affected. This cannot be undone.">
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setDel(null)}>Keep</Button><Button variant="danger" onClick={() => remove(del.id)}><Trash2 />Delete permanently</Button></div>
      </Dialog>
      <Dialog open={delAll} onOpenChange={(o) => !o && setDelAll(false)} title={`Delete ${deletable.length} experiment${deletable.length === 1 ? "" : "s"}?`} description={`This permanently removes ${deletable.length} selected experiment${deletable.length === 1 ? "" : "s"} and all their episodes, logs and stored samples from the database and from data/runs.${selected.length > deletable.length ? ` ${selected.length - deletable.length} running experiment(s) are skipped — cancel them first.` : ""} Exports already downloaded are not affected. This cannot be undone.`}>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setDelAll(false)}>Keep</Button><Button variant="danger" loading={busy} onClick={removeSelected}><Trash2 />Delete {deletable.length} permanently</Button></div>
      </Dialog>
    </div>
  );
}
