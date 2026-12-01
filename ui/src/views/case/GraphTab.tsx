// Graph tab: the local cone of the design graph around what the agent queried or probed, laid out
// left to right in driver order (ELK layered). Module instances are labeled group boxes that can
// collapse. The agent's investigation path is numbered in the accent color and ends at the
// root-cause signal (error color). Signals the agent never looked at stay muted.
import React, { useEffect, useState } from "react";
import ELK from "elkjs/lib/elk.bundled.js";
import { Background, Handle, Panel, Position, ReactFlow, useReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { Maximize2, Minus, Plus } from "lucide-react";
import "@xyflow/react/dist/style.css";
import { Button, Skeleton, Unavailable } from "../../ui/kit";

type GNode = { id: string; label: string; short: string; width: number; kind: string; module: string; instance: string;
  src: string; distance: number; path_index: number | null; root: boolean };
type Cone = { available: boolean; reason?: string; nodes: GNode[]; edges: { source: string; target: string; src: string }[];
  path: string[]; root: string | null; groups: Record<string, string>; truncated?: boolean; path_edges?: [string, string][] };

const elk = new ELK();

// Custom nodes: signals connect left (drivers) to right (loads); groups show their instance label.
function SignalNode({ data }: NodeProps) {
  return (
    <>
      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
      {(data as { label: React.ReactNode }).label}
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </>
  );
}
function GroupNode({ data }: NodeProps) {
  return <>{(data as { label: React.ReactNode }).label}
    <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
    <Handle type="source" position={Position.Right} style={{ opacity: 0 }} /></>;
}
const nodeTypes = { sig: SignalNode, grp: GroupNode };
const NODE_W = 184, NODE_H = 34;

export function GraphTab({ runId, onCite, onWave }: { runId: string; onCite: (file: string, line?: number) => void; onWave: (signal: string) => void }) {
  const [cone, setCone] = useState<Cone | null>(null);
  const [error, setError] = useState("");
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<GNode | null>(null);
  const [layout, setLayout] = useState<{ nodes: Node[]; edges: Edge[] } | null>(null);

  useEffect(() => {
    setCone(null); setError(""); setSelected(null);
    fetch(`/api/runs/${encodeURIComponent(runId)}/graph`).then(async (r) => {
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || d.error || r.statusText);
      setCone(d);
    }).catch((e) => setError(String(e.message || e)));
  }, [runId]);

  useEffect(() => {
    if (!cone?.available || !cone.nodes.length) return;
    const groups = Object.keys(cone.groups);
    const visible = cone.nodes.filter((n) => !collapsed.has(n.instance));
    const rep = (id: string) => { const n = cone.nodes.find((x) => x.id === id)!; return collapsed.has(n.instance) ? `group:${n.instance}` : id; };
    const edgeList = Array.from(new Map(cone.edges.map((e) => [`${rep(e.source)}>${rep(e.target)}`, { ...e, source: rep(e.source), target: rep(e.target) }])).values())
      .filter((e) => e.source !== e.target);
    // Each group is laid out on its own (its internal edges only, unconnected signals packed in rows);
    // the root then places the groups left to right by the links between them. React Flow draws the edges.
    const groupOf = (id: string) => (id.startsWith("group:") ? id : `group:${cone.nodes.find((x) => x.id === id)!.instance}`);
    const crossEdges = Array.from(new Set(edgeList.map((e) => `${groupOf(e.source)}>${groupOf(e.target)}`)))
      .map((k) => k.split(">")).filter(([a, b]) => a !== b);
    const graph = {
      id: "root",
      layoutOptions: { "elk.algorithm": "layered", "elk.direction": "RIGHT", "elk.hierarchyHandling": "SEPARATE_CHILDREN",
                       "elk.layered.spacing.nodeNodeBetweenLayers": "48", "elk.spacing.nodeNode": "16", "elk.padding": "[top=16,left=12,bottom=12,right=12]" },
      children: groups.map((g) => collapsed.has(g)
        ? { id: `group:${g}`, width: NODE_W, height: NODE_H }
        : { id: `group:${g}`, layoutOptions: { "elk.algorithm": "layered", "elk.direction": "RIGHT",
            "elk.padding": "[top=30,left=12,bottom=12,right=12]", "elk.spacing.nodeNode": "10",
            "elk.layered.spacing.nodeNodeBetweenLayers": "36",
            "elk.separateConnectedComponents": "true", "elk.aspectRatio": "1.6", "elk.spacing.componentComponent": "10" },
            children: visible.filter((n) => n.instance === g).map((n) => ({ id: n.id, width: NODE_W, height: NODE_H })),
            edges: edgeList.filter((e) => groupOf(e.source) === `group:${g}` && groupOf(e.target) === `group:${g}`)
              .map((e, i) => ({ id: `g${g}-${i}`, sources: [e.source], targets: [e.target] })) }),
      edges: crossEdges.map(([a, b], i) => ({ id: `x${i}`, sources: [a], targets: [b] })),
    };
    elk.layout(graph as never).then((res: { children?: { id: string; x?: number; y?: number; width?: number; height?: number; children?: { id: string; x?: number; y?: number }[] }[] }) => {
      const nodes: Node[] = [];
      for (const g of res.children || []) {
        const inst = g.id.slice(6);
        const isCollapsed = collapsed.has(inst);
        nodes.push({
          id: g.id, position: { x: g.x || 0, y: g.y || 0 }, draggable: false, selectable: false,
          data: { label: <GroupLabel name={inst || cone.groups[inst]} module={cone.groups[inst]} collapsed={isCollapsed}
                                      count={cone.nodes.filter((n) => n.instance === inst).length}
                                      onToggle={() => setCollapsed((c) => { const n = new Set(c); if (n.has(inst)) n.delete(inst); else n.add(inst); return n; })} /> },
          style: { width: g.width, height: g.height, background: "transparent", border: "1px solid var(--fm-sep)", borderRadius: 10,
                   padding: 0, fontSize: 11, color: "var(--fm-t2)" },
          type: "grp",
        });
        for (const c of g.children || []) {
          const n = cone.nodes.find((x) => x.id === c.id)!;
          const onPath = n.path_index != null;
          nodes.push({
            id: n.id, parentId: g.id, extent: "parent", position: { x: c.x || 0, y: c.y || 0 }, draggable: false, type: "sig",
            data: { label: <NodeLabel n={n} /> },
            style: { width: NODE_W, height: NODE_H, padding: 0, borderRadius: 8, fontSize: 12,
                     background: n.root ? "var(--fm-badBg)" : "var(--fm-win)", color: "var(--fm-t1)",
                     border: `${onPath || n.root ? 1.5 : 1}px solid ${n.root ? "var(--fm-bad)" : onPath ? "var(--fm-acc)" : "var(--fm-sep)"}`,
                     opacity: onPath || n.root || n.distance === 0 ? 1 : 0.55 },
          });
        }
      }
      const pathPairs = new Set<string>();
      // the chain from the agent's nearest looked-at signal to the root cause, computed on the server
      for (const [a, b] of cone.path_edges || []) pathPairs.add(`${rep(a)}>${rep(b)}`).add(`${rep(b)}>${rep(a)}`);
      const edges: Edge[] = edgeList.map((e, i) => {
        const hot = pathPairs.has(`${e.source}>${e.target}`);
        return { id: `e${i}`, source: e.source, target: e.target, type: "smoothstep",
                 style: { stroke: hot ? "var(--fm-acc)" : "var(--fm-sep)", strokeWidth: hot ? 2 : 1 } };
      });
      setLayout({ nodes, edges });
    });
  }, [cone, collapsed]);

  if (error) return <div className="p-6"><Unavailable title="Driver graph unavailable." body={<>{error} Evidence, source and logs work offline.</>} /></div>;
  if (!cone) return <div className="p-6"><Skeleton className="h-80" /></div>;
  if (!cone.available) return (
    <div className="p-6">
      <p className="t-headline">Graph unavailable for this case</p>
      <p className="mt-1 max-w-xl text-t2">{cone.reason || "The design does not parse, so no netlist could be built."} The agent used grep and file reads instead.</p>
    </div>
  );
  if (!cone.nodes.length) return <div className="p-6 text-t2">{cone.reason}</div>;

  return (
    <div className="relative flex h-full min-h-0">
      <div className="flex min-h-0 flex-1 flex-col">
        <p className="text-[11px] shrink-0 border-b border-sep px-4 py-2 text-t2">
          {cone.nodes.length} signals around the agent's investigation{cone.truncated ? " (nearest shown)" : ""} · numbered = the agent's path · red = cited root cause
        </p>
        <div className="relative min-h-0 flex-1" data-testid="graph-canvas" aria-label="Design graph around the agent's investigation">
          {layout ? (
            <ReactFlow nodes={layout.nodes} edges={layout.edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.08, minZoom: 0.7, maxZoom: 1.1 }} minZoom={0.5} proOptions={{ hideAttribution: true }}
                       nodesConnectable={false} onNodeClick={(_, n) => { const g = cone.nodes.find((x) => x.id === n.id); if (g) setSelected(g); }}>
              <Background gap={24} size={1} color="var(--fm-sep)" />
              <ZoomButtons />
            </ReactFlow>
          ) : <div className="p-6"><Skeleton className="h-80" /></div>}
        </div>
      </div>
      <aside className={`absolute bottom-3 right-3 z-10 w-64 flex-col gap-3 rounded-[12px] border border-sep bg-win p-4 ${selected ? "flex" : "hidden"}`}
             style={{ boxShadow: "var(--fm-pop)" }} aria-label="Selected signal">
        {selected ? (
          <>
            <span className="t-eyebrow">Signal</span>
            <p className="mono break-all text-[12px] font-semibold">{selected.label}</p>
            <dl className="text-[11px] grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
              <dt className="text-t2">Width</dt><dd className="num">{selected.width} bit{selected.width === 1 ? "" : "s"}</dd>
              <dt className="text-t2">Kind</dt><dd>{selected.kind}</dd>
              <dt className="text-t2">Module</dt><dd className="mono">{selected.module}</dd>
              <dt className="text-t2">Source</dt><dd className="mono break-all">{selected.src || "unknown"}</dd>
            </dl>
            <div className="flex flex-col gap-2">
              <Button disabled={!selected.src} onClick={() => { const [f, l] = selected.src.split(":"); onCite(f, Number(l)); }}>Open source at this line</Button>
              <Button onClick={() => onWave(selected.label)}>Show in waveform</Button>
            </div>
          </>
        ) : null}
        {selected && <button type="button" className="text-[11px] self-end text-t2 hover:text-t1" onClick={() => setSelected(null)}>Close</button>}
      </aside>
    </div>
  );
}

function NodeLabel({ n }: { n: GNode }) {
  return (
    <div className="flex h-full items-center gap-2 px-2.5 text-left">
      {n.path_index != null && (
        <span className="text-[11px] num inline-flex size-[18px] shrink-0 items-center justify-center rounded-full bg-acc-strong font-semibold text-white"
              aria-label={`step ${n.path_index} of the agent's path`}>{n.path_index}</span>
      )}
      <span className="mono min-w-0 truncate text-[12px]" title={n.label}>{n.short.length > 20 ? `…${n.short.slice(-19)}` : n.short}</span>
      <span className="text-[11px] ml-auto shrink-0 text-t2">{n.width > 1 ? `[${n.width - 1}:0]` : ""}</span>
    </div>
  );
}

function GroupLabel({ name, module, collapsed, count, onToggle }: { name: string; module: string; collapsed: boolean; count: number; onToggle: () => void }) {
  return (
    <button type="button" onClick={(e) => { e.stopPropagation(); onToggle(); }} aria-expanded={!collapsed}
            className="text-[11px] absolute left-2 top-1.5 flex max-w-[90%] items-center gap-1.5 truncate text-t2 hover:text-t1">
      <span aria-hidden="true">{collapsed ? "▸" : "▾"}</span>
      <span className="mono truncate" title={`${name} (${module})`}>{name.split(".").pop() || name}</span>
      <span className="num text-t3">{count}</span>
    </button>
  );
}

function ZoomButtons() {
  const rf = useReactFlow();
  const cls = "inline-flex size-7 items-center justify-center rounded-[6px] text-t2 hover:bg-win-2 hover:text-t1";
  return (
    <Panel position="bottom-left" className="!m-3 flex gap-1 rounded-[8px] border border-sep bg-win p-0.5">
      <button type="button" className={cls} aria-label="Zoom out" onClick={() => rf.zoomOut()}><Minus size={16} aria-hidden="true" /></button>
      <button type="button" className={cls} aria-label="Zoom in" onClick={() => rf.zoomIn()}><Plus size={16} aria-hidden="true" /></button>
      <button type="button" className={cls} aria-label="Fit to view" onClick={() => rf.fitView({ padding: 0.12 })}><Maximize2 size={16} aria-hidden="true" /></button>
    </Panel>
  );
}
