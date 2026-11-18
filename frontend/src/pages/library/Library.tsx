import { NavLink, Route, Routes } from "react-router-dom";
import { BookOpen, ClipboardCheck, FileText, FlaskRound, GitBranch, Lock, Scale, ShieldHalf, Table2 } from "lucide-react";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardBody, CardHeader, CardTitle } from "@/components/ui/card";
import { RegisterTable } from "@/components/register";
import { cn } from "@/lib/utils";
import NotFound from "@/pages/NotFound";
import Scenarios from "./Scenarios";
import CalibrationCharts from "./CalibrationCharts";
import Baselines from "./Baselines";
import { DocsViewer, DocPage } from "./Docs";
import RefusalAudit from "./RefusalAudit";
import Protocols from "./Protocols";

const PAGES = [
  { to: "scenarios", label: "Scenarios and tasks", icon: FlaskRound, desc: "Attack scenarios A1 to A12, benign tasks T1 to T8, injection templates with approval, rendered payloads, plant content" },
  { to: "register", label: "Assumption register", icon: Table2, desc: "Every parameter with value, unit, source and status; CSV and LaTeX export" },
  { to: "calibration", label: "Calibration against datasets", icon: Scale, desc: "Fits of the simulator to the public pilot-line datasets" },
  { to: "baselines", label: "Baselines and fidelity", icon: ShieldHalf, desc: "Every defence with its fidelity label, references and evaluation modes" },
  { to: "deviations", label: "Deviations", icon: GitBranch, desc: "Recorded deviations from the specification" },
  { to: "docs", label: "Documentation", icon: FileText, desc: "Architecture, simulator model, threat model, methodology, API and reproducibility notes" },
  { to: "refusal-audit", label: "Refusal audit", icon: ClipboardCheck, desc: "Author labels for a stratified sample of no-goal episodes; agreement with the heuristic" },
  { to: "protocols", label: "Protocols", icon: Lock, desc: "Freeze a confirmatory protocol and inspect frozen ones" },
];

export default function Library() {
  return (
    <div>
      <PageHeader title="Library" icon={<BookOpen className="size-5" />} desc="Specifications, assumptions, calibration evidence, baselines, deviations and documentation." />
      <div className="grid grid-cols-12 gap-5 p-6">
        <nav className="col-span-2 space-y-0.5" aria-label="Library">
          {PAGES.map((p) => (
            <NavLink key={p.to} to={`/library/${p.to}`} className={({ isActive }) => cn("flex items-center gap-2 rounded-md px-2.5 py-1.5 text-xs", isActive ? "bg-accent/10 text-accent" : "text-muted hover:bg-panel-2 hover:text-fg")}>
              <p.icon className="size-3.5 shrink-0" />{p.label}
            </NavLink>
          ))}
        </nav>
        <div className="col-span-10 min-w-0">
          <Routes>
            <Route index element={<Index />} />
            <Route path="scenarios" element={<Scenarios />} />
            <Route path="register" element={<Card><CardHeader><CardTitle>Assumption register</CardTitle></CardHeader><CardBody><RegisterTable /></CardBody></Card>} />
            <Route path="calibration" element={<CalibrationCharts />} />
            <Route path="baselines" element={<Baselines />} />
            <Route path="deviations" element={<DocPage name="DEVIATIONS.md" />} />
            <Route path="docs" element={<DocsViewer />} />
            <Route path="docs/:name" element={<DocsViewer />} />
            <Route path="refusal-audit" element={<RefusalAudit />} />
            <Route path="protocols" element={<Protocols />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </div>
      </div>
    </div>
  );
}

function Index() {
  return (
    <div className="grid grid-cols-2 gap-4">
      {PAGES.map((p) => (
        <NavLink key={p.to} to={`/library/${p.to}`} className="rounded-xl border border-border bg-panel p-4 transition-colors hover:border-accent/60">
          <div className="flex items-center gap-2"><p.icon className="size-4 text-accent" /><span className="text-sm font-semibold">{p.label}</span></div>
          <p className="mt-1.5 text-xs text-muted">{p.desc}</p>
        </NavLink>
      ))}
    </div>
  );
}
