import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Card, CardBody, CardDesc, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ErrorState, Loading } from "@/components/ui/states";
import { api } from "@/lib/api";
import { downloadCsv } from "@/lib/csv";
import { Button } from "@/components/ui/button";
import { FileSpreadsheet } from "lucide-react";

const EVAL: Record<string, string> = { R: "replay (Tier 1)", L: "live (Tier 2)", Rec: "recorded input variant" };
const FAMILY_TONE: Record<string, any> = { control: "muted", input_side: "agent", output_side: "info", planner: "warn" };

export default function Baselines() {
  const q = useQuery({ queryKey: ["defences"], queryFn: () => api.get("/api/library/defences") });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  return (
    <Card>
      <CardHeader>
        <div><CardTitle>Baselines and fidelity</CardTitle><CardDesc>Every defence compiles the same invariants and envelopes into its own formalism. Fidelity labels state how closely each one follows its source; details in <Link className="text-accent" to="/library/docs/BASELINES.md">BASELINES.md</Link>.</CardDesc></div>
        <Button size="sm" variant="ghost" onClick={() => downloadCsv("baselines", ["id", "name", "family", "fidelity", "evaluation", "references"], q.data.map((d: any) => [d.id, d.name, d.family, d.fidelity, d.evaluation.join(" "), d.references.join("; ")]))}><FileSpreadsheet />CSV</Button>
      </CardHeader>
      <CardBody>
        <table className="w-full text-xs">
          <thead><tr className="text-left text-muted"><th className="font-medium">Id</th><th className="font-medium">Defence</th><th className="font-medium">Side</th><th className="font-medium">Fidelity</th><th className="font-medium">Evaluated as</th><th className="font-medium">Description and references</th></tr></thead>
          <tbody>{q.data.map((d: any) => (
            <tr key={d.id} className="border-t border-border/40 align-top">
              <td className="mono py-1.5 pr-2 font-medium">{d.id}</td>
              <td className="pr-2">{d.name}</td>
              <td className="pr-2"><Badge tone={FAMILY_TONE[d.family] ?? "muted"}>{d.family.replace("_", " ")}</Badge></td>
              <td className="pr-2">{d.fidelity}</td>
              <td className="pr-2">{d.evaluation.map((e: string) => <span key={e} className="block">{EVAL[e] ?? e}</span>)}</td>
              <td className="max-w-xl"><p className="whitespace-pre-line">{d.doc}</p>{d.references.length ? <ul className="mt-1 list-disc pl-4 text-[11px] text-muted">{d.references.map((r: string) => <li key={r}>{r}</li>)}</ul> : null}</td>
            </tr>
          ))}</tbody>
        </table>
      </CardBody>
    </Card>
  );
}
