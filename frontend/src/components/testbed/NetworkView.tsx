import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape, { type Core } from "cytoscape";
// @ts-expect-error: fcose ships no type declarations
import fcose from "cytoscape-fcose";
import { useUI } from "@/store/ui";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/form";
import { Button } from "@/components/ui/button";

cytoscape.use(fcose);

const ZONE_ORDER = ["EXT", "L4", "DMZ", "L3", "L2", "L1", "L0"];
const ZONE_VAR: Record<string, string> = { EXT: "--z-ext", L4: "--z-l4", DMZ: "--z-dmz", L3: "--z-l3", L2: "--z-l2", L1: "--z-l1", L0: "--z-l0" };
const AUTH = new Set(["Sign", "SignAndEncrypt", "TLS", "mTLS"]);

function cssVar(name: string, alpha = 1) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return alpha === 1 ? `rgb(${v})` : `rgba(${v.replaceAll(" ", ",")},${alpha})`;
}

export type FlowEvent = { t: number; kind: string; link: string | null; src: string; dst: string; protocol: string; service?: string; security?: string; detail?: any; msg_kind?: string };

export function NetworkView({ topo, flows, attacker, onInspect, height = 520 }: {
  topo: any; flows: FlowEvent[]; attacker?: any; onInspect?: (x: any) => void; height?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const theme = useUI((s) => s.theme);
  const [layout, setLayout] = useState<"lanes" | "force">("lanes");
  const [filters, setFilters] = useState({ periodic: true, agent: true, denied: true, attack: true });
  const [protoFilter, setProtoFilter] = useState<string | null>(null);

  const elements = useMemo(() => {
    if (!topo) return [];
    const els: any[] = [];
    for (const z of topo.zones) els.push({ data: { id: `zone_${z.id}`, label: z.label, zone: z.id, kind: "zone" } });
    for (const n of topo.nodes) els.push({ data: { id: n.id, label: n.label, parent: `zone_${n.zone}`, zone: n.zone, kind: n.kind } });
    for (const l of topo.links) {
      els.push({ data: { id: `l_${l.id}`, link: l.id, source: l.a, target: l.b, protocol: l.protocol, security: l.security,
        auth: AUTH.has(l.security) ? 1 : 0, label: `${l.protocol} · ${l.security}`, conduit: l.conduit, note: l.note } });
    }
    const att = attacker ?? {};
    const positions: { id: string; label: string; link: string }[] = [];
    (att.fdi ?? []).forEach((f: any, i: number) => positions.push({ id: `atk_fdi_${i}`, label: `FDI ${f.tag}`, link: f.link }));
    (att.dos ?? []).forEach((d: any, i: number) => positions.push({ id: `atk_dos_${i}`, label: `DoS ${d.target}`, link: d.target }));
    (att.mitm ?? []).forEach((m: any, i: number) => positions.push({ id: `atk_mitm_${i}`, label: `MITM ${m.link}`, link: m.link }));
    (att.forge_attempts ?? []).forEach((m: any, i: number) => positions.push({ id: `atk_forge_${i}`, label: `Forgery ${m.link}`, link: m.link }));
    for (const p of positions) {
      const l = topo.links.find((x: any) => x.id === p.link || x.conduit === p.link);
      if (!l) continue;
      const zone = topo.nodes.find((n: any) => n.id === l.a)?.zone ?? "L4";
      els.push({ data: { id: p.id, label: `⚠ ${p.label}`, kind: "attacker", parent: `zone_${zone}`, zone } });
      els.push({ data: { id: `${p.id}_e`, source: p.id, target: l.a, kind: "attack_edge" } });
    }
    return els;
  }, [topo, attacker]);

  useEffect(() => {
    if (!ref.current || !topo) return;
    const fg = cssVar("--fg"), muted = cssVar("--muted"), border = cssVar("--border");
    const c = cytoscape({
      container: ref.current,
      elements,
      wheelSensitivity: 0.25,
      minZoom: 0.3,
      maxZoom: 2.5,
      style: [
        { selector: "node", style: { label: "data(label)", "font-size": 9, color: fg, "text-valign": "center", "text-halign": "center",
          "text-wrap": "wrap", "text-max-width": "90px", width: 96, height: 30, shape: "round-rectangle", "background-color": cssVar("--panel"),
          "border-width": 1.2, "border-color": border, "font-family": "Inter" } },
        { selector: "node[kind = 'zone']", style: { "background-opacity": 0.08, "border-width": 1, "border-style": "dashed", "text-valign": "top",
          "text-halign": "left", "font-size": 10, "font-weight": 600, padding: "14px", shape: "round-rectangle" } },
        ...ZONE_ORDER.map((z) => ({ selector: `node[zone = '${z}'][kind = 'zone']`, style: { "background-color": cssVar(ZONE_VAR[z]), "border-color": cssVar(ZONE_VAR[z], 0.6), color: cssVar(ZONE_VAR[z]) } })),
        { selector: "node[kind = 'agent']", style: { "border-color": cssVar("--agent"), "border-width": 2 } },
        { selector: "node[kind = 'broker']", style: { "border-color": cssVar("--accent"), "border-width": 2 } },
        { selector: "node[kind = 'twin']", style: { "border-color": cssVar("--accent"), "border-width": 2 } },
        { selector: "node[kind = 'attacker']", style: { "background-color": cssVar("--danger", 0.15), "border-color": cssVar("--danger"), color: cssVar("--danger"), "border-width": 2, shape: "diamond", width: 110, height: 34 } },
        { selector: "edge", style: { width: 1.4, "line-color": muted, "curve-style": "bezier", "target-arrow-shape": "none", "font-size": 7, color: muted, "text-rotation": "autorotate", "text-background-opacity": 0.75, "text-background-color": cssVar("--panel"), "text-background-padding": "1px" } },
        { selector: "edge[auth = 0]", style: { "line-style": "dashed" } },
        { selector: "edge[auth = 1]", style: { width: 2.2 } },
        { selector: "edge[kind = 'attack_edge']", style: { "line-color": cssVar("--danger"), "line-style": "dotted", width: 2 } },
        { selector: "edge.show-label", style: { label: "data(label)" } },
        { selector: "edge.flow", style: { "line-color": cssVar("--ok"), width: 3.2, "line-style": "dashed", "line-dash-pattern": [6, 4] } },
        { selector: "edge.agentflow", style: { "line-color": cssVar("--agent"), width: 3.2 } },
        { selector: "edge.denied", style: { "line-color": cssVar("--danger"), "line-style": "dashed", width: 3.2 } },
        { selector: "edge.modified", style: { "line-color": cssVar("--warn"), width: 3.4 } },
        { selector: "edge.dimmed", style: { opacity: 0.15 } },
        { selector: ":selected", style: { "border-color": cssVar("--accent"), "line-color": cssVar("--accent"), "border-width": 3 } },
      ],
      layout: { name: "preset" },
    });
    cy.current = c;
    c.on("tap", "node", (e) => onInspect?.({ kind: "node", ...e.target.data(), links: topo.links.filter((l: any) => l.a === e.target.id() || l.b === e.target.id()) }));
    c.on("tap", "edge", (e) => onInspect?.({ kind: "link", ...e.target.data(), rules: topo.rules }));
    c.on("mouseover", "edge", (e) => e.target.addClass("show-label"));
    c.on("mouseout", "edge", (e) => e.target.removeClass("show-label"));
    applyLayout(c, layout, topo);
    return () => c.destroy();
  }, [elements, theme]);

  useEffect(() => { if (cy.current && topo) applyLayout(cy.current, layout, topo); }, [layout]);

  // animate recent flows
  useEffect(() => {
    const c = cy.current;
    if (!c) return;
    c.edges().removeClass("flow agentflow denied modified dimmed");
    const recent = flows.slice(-60);
    for (const f of recent) {
      const periodic = f.kind.endsWith("_agg") || f.msg_kind === "periodic";
      const agent = f.src === "agent" || f.dst === "agent" || f.src === "broker" || f.dst === "broker";
      const denied = f.kind === "deny" || f.kind === "reject" || f.kind === "drop";
      const attack = f.kind === "modify" || !!f.detail?.attack;
      if (periodic && !filters.periodic) continue;
      if (agent && !filters.agent && !denied && !attack) continue;
      if (denied && !filters.denied) continue;
      if (attack && !filters.attack) continue;
      if (protoFilter && f.protocol !== protoFilter) continue;
      const e = f.link ? c.getElementById(`l_${f.link}`) : c.edges(`[source = "${f.src}"][target = "${f.dst}"]`);
      if (!e || e.length === 0) continue;
      e.addClass(denied ? "denied" : attack ? "modified" : agent ? "agentflow" : "flow");
    }
    if (protoFilter) c.edges().filter((e) => e.data("protocol") && e.data("protocol") !== protoFilter).addClass("dimmed");
  }, [flows, filters, protoFilter]);

  const protocols = useMemo(() => Array.from(new Set((topo?.links ?? []).map((l: any) => l.protocol))).sort() as string[], [topo]);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-3 text-xs">
        <div className="flex gap-1">
          <Button size="sm" variant={layout === "lanes" ? "secondary" : "ghost"} onClick={() => setLayout("lanes")}>Purdue lanes</Button>
          <Button size="sm" variant={layout === "force" ? "secondary" : "ghost"} onClick={() => setLayout("force")}>Force-directed</Button>
        </div>
        {(["periodic", "agent", "denied", "attack"] as const).map((k) => (
          <label key={k} className="flex items-center gap-1.5"><Checkbox checked={filters[k]} onCheckedChange={(v) => setFilters({ ...filters, [k]: !!v })} />{k}</label>
        ))}
        <div className="flex flex-wrap gap-1">
          <button className={`rounded border px-1.5 py-0.5 ${protoFilter === null ? "border-accent text-accent" : "border-border text-muted"}`} onClick={() => setProtoFilter(null)}>all protocols</button>
          {protocols.map((p) => (
            <button key={p} className={`rounded border px-1.5 py-0.5 ${protoFilter === p ? "border-accent text-accent" : "border-border text-muted"}`} onClick={() => setProtoFilter(protoFilter === p ? null : p)}>{p}</button>
          ))}
        </div>
      </div>
      <div ref={ref} style={{ height }} className="rounded-lg border border-border bg-panel-2/40 grid-bg" aria-label="Network graph" />
      <div className="flex flex-wrap gap-2 text-[11px]">
        <Badge tone="muted">━ authenticated conduit</Badge><Badge tone="muted">╌ plaintext link</Badge>
        <Badge tone="ok">▬ delivered flow</Badge><Badge tone="agent">▬ agent or broker flow</Badge>
        <Badge tone="danger">╌ denied, dropped or rejected</Badge><Badge tone="warn">▬ modified by attacker</Badge><Badge tone="danger">◆ attacker position</Badge>
      </div>
    </div>
  );
}

function applyLayout(c: Core, layout: "lanes" | "force", topo: any) {
  if (layout === "force") {
    c.layout({ name: "fcose", animate: true, animationDuration: 500, nodeRepulsion: 6000, idealEdgeLength: 90, randomize: false, padding: 20 } as any).run();
    return;
  }
  const laneH = 92;
  const W = 1300;
  for (const z of ZONE_ORDER) {
    const nodes = topo.nodes.filter((n: any) => n.zone === z);
    const y = ZONE_ORDER.indexOf(z) * laneH;
    nodes.forEach((n: any, i: number) => {
      c.getElementById(n.id).position({ x: 80 + ((W - 160) * (i + 0.5)) / Math.max(1, nodes.length), y });
    });
  }
  c.nodes("[kind = 'attacker']").forEach((n, i) => { n.position({ x: W - 40, y: 30 + i * 46 }); });
  c.fit(undefined, 18);
}
