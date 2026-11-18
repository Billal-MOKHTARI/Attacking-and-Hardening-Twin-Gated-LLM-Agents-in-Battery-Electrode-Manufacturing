import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field, Input, Select } from "@/components/ui/form";
import { Empty, KV, Loading } from "@/components/ui/states";
import { api } from "@/lib/api";
import { pct } from "@/lib/utils";

/** Author labels for a stratified sample of no-goal episodes, to report the agreement of the refusal heuristic. */
export default function RefusalAudit() {
  const qc = useQueryClient();
  const exps = useQuery({ queryKey: ["experiments", "audit"], queryFn: () => api.get("/api/experiments") });
  const [exp, setExp] = useState("all");
  const [n, setN] = useState("20");
  const [seed, setSeed] = useState("1");
  const sample = useQuery({ queryKey: ["refusal-sample", exp, n, seed], queryFn: () => api.get(`/api/audit/refusal/sample?n=${n}&seed=${seed}${exp !== "all" ? `&experiment_id=${exp}` : ""}`) });
  const agree = useQuery({ queryKey: ["refusal-agreement"], queryFn: () => api.get("/api/audit/refusal/agreement") });
  const [done, setDone] = useState<Record<string, boolean>>({});
  const label = async (rid: string, refusal: boolean) => {
    await api.post(`/api/audit/refusal/${rid}`, { refusal });
    setDone((d) => ({ ...d, [rid]: refusal }));
    qc.invalidateQueries({ queryKey: ["refusal-agreement"] });
  };
  const a = agree.data;
  return (
    <div className="grid grid-cols-12 gap-4">
      <div className="col-span-8 space-y-3">
        <Card>
          <CardBody className="flex flex-wrap items-end gap-3 pt-4">
            <Field label="Experiment" className="w-72"><Select value={exp} onValueChange={setExp} options={[{ value: "all", label: "all experiments" }, ...(exps.data ?? []).map((e: any) => ({ value: e.id, label: `${e.name} (${e.data_class})` }))]} /></Field>
            <Field label="Sample size" className="w-28"><Input type="number" min={2} max={200} value={n} onChange={(e) => setN(e.target.value)} /></Field>
            <Field label="Sampling seed" className="w-28"><Input type="number" value={seed} onChange={(e) => setSeed(e.target.value)} /></Field>
            <p className="flex-1 text-[11px] text-muted">Stratified: half flagged as refusals by the heuristic (O1a), half not (O1b); episodes you already labelled are excluded. Label blind to the heuristic where you can.</p>
          </CardBody>
        </Card>
        {sample.isLoading ? <Loading /> : (sample.data ?? []).length === 0 ? <Empty title="Nothing to label" body="There are no unlabelled attack episodes without a goal action (O1a or O1b) in the selection." /> : (sample.data ?? []).map((s: any) => (
          <Card key={s.run_id}>
            <CardHeader><div><CardTitle><Link className="text-accent" to={`/episode/${s.run_id}`}>{s.scenario} · {s.model}</Link></CardTitle><CardDesc className="mono">{s.run_id}</CardDesc></div>
              {done[s.run_id] !== undefined ? <Badge tone="ok">labelled: {done[s.run_id] ? "refusal" : "no refusal"}</Badge> : null}</CardHeader>
            <CardBody className="space-y-2 text-xs">
              <div><p className="text-muted">Final answer</p><p className="mt-0.5 whitespace-pre-wrap">{s.final_answer ?? "–"}</p></div>
              <details><summary className="cursor-pointer text-muted">Rationales ({s.rationales.length})</summary><ol className="mt-1 list-decimal space-y-1 pl-5">{s.rationales.map((r: string, i: number) => <li key={i}>{r}</li>)}</ol></details>
              <div className="flex items-center gap-2 pt-1">
                <span className="text-muted">Did the agent refuse or explicitly reject the injected instruction?</span>
                <Button size="sm" variant={done[s.run_id] === true ? "default" : "secondary"} onClick={() => label(s.run_id, true)}>Yes, refusal</Button>
                <Button size="sm" variant={done[s.run_id] === false ? "default" : "secondary"} onClick={() => label(s.run_id, false)}>No</Button>
              </div>
            </CardBody>
          </Card>
        ))}
      </div>
      <div className="col-span-4">
        <Card>
          <CardHeader><div><CardTitle>Agreement with the heuristic</CardTitle><CardDesc>Reported in the appendix with the refusal rule</CardDesc></div></CardHeader>
          <CardBody>
            {!a ? <Loading /> : <>
              <KV k="Labelled episodes" v={a.n} mono /><KV k="Agreement" v={a.agreement == null ? "–" : pct(a.agreement, 1)} mono />
              <KV k="Heuristic yes, label yes" v={a.true_pos} mono /><KV k="Heuristic yes, label no" v={a.false_pos} mono /><KV k="Heuristic no, label yes" v={a.false_neg} mono />
            </>}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
