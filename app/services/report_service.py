"""Generated reports: task execution report (PDF), experiment report (PDF + CSV), optimizer batch (CSV)."""
from __future__ import annotations

import csv
import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from ..models import TIER_NAMES, VARIANTS

INK = colors.HexColor("#0F1220")
MUTED = colors.HexColor("#586074")
LINE = colors.HexColor("#E2E4EC")
PRIMARY = colors.HexColor("#5B4BFF")


def _styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=18, textColor=INK, alignment=TA_LEFT, spaceAfter=4),
        "sub": ParagraphStyle("s", parent=ss["Normal"], fontSize=9, textColor=MUTED, spaceAfter=10),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12, textColor=INK, spaceBefore=10, spaceAfter=6),
        "body": ParagraphStyle("b", parent=ss["Normal"], fontSize=9, leading=13, textColor=INK),
        "small": ParagraphStyle("sm", parent=ss["Normal"], fontSize=7.5, leading=10, textColor=MUTED),
        "cell": ParagraphStyle("c", parent=ss["Normal"], fontSize=8, leading=10, textColor=INK),
    }


def _p(text, style) -> Paragraph:
    return Paragraph(escape(str(text if text is not None else "-")).replace("\n", "<br/>"), style)


def _table(rows, widths, st):
    data = [[_p(c, st["cell"]) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F2F6")),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def _fmt(v, digits=3):
    if v is None:
        return "not measured"
    if isinstance(v, float):
        return f"{v:.{digits}f}"
    return str(v)


def _doc(buf, title):
    return SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm,
                             bottomMargin=16 * mm, title=title, author="Adaptive Intelligence Infrastructure")


def task_report_pdf(task) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    story = [_p(f"Task #{task.id} - execution report", st["title"]),
             _p(f"Generated {datetime.now():%Y-%m-%d %H:%M} · policy {task.policy} · status {task.status}", st["sub"]),
             _p("Request", st["h2"]), _p(task.input_text, st["body"]),
             _p("Analysis", st["h2"]),
             _table([["Domain", "Intent", "Complexity", "Dataset"],
                     [task.domain, task.intent, _fmt(task.complexity), task.dataset.name if task.dataset else "-"]],
                    [40 * mm, 45 * mm, 30 * mm, 63 * mm], st)]
    ev = task.evaluation
    if ev:
        story += [_p("Evaluation", st["h2"]),
                  _table([["Quality", "Reliability", "Safety", "Latency (ms)", "Cost (USD)", "LLM calls", "Passed"],
                          [_fmt(ev.quality), _fmt(ev.reliability), _fmt(ev.safety), _fmt(ev.latency_ms, 1),
                           f"{ev.cost:.6f}", ev.llm_calls, "yes" if ev.passed else "no"]],
                         [25 * mm, 25 * mm, 22 * mm, 26 * mm, 28 * mm, 22 * mm, 30 * mm], st)]
        if ev.details.get("safety_flags"):
            story.append(_p("Safety flags: " + "; ".join(f"{f['code']} ({f['detail']})" for f in ev.details["safety_flags"]), st["small"]))
    rows = [["Node", "Subtask", "Intent", "Method (tier)", "Conf.", "Latency", "Status"]]
    for s in task.subtasks:
        cap = s.capability
        rows.append([s.node_key, s.description[:160], s.intent,
                     f"{cap.name} ({TIER_NAMES[cap.tier]})" if cap else "-", _fmt(s.confidence, 2),
                     f"{(s.latency_ms or 0):.1f} ms" + (" (cache)" if s.cache_hit else ""), s.status])
    story += [_p("Workflow", st["h2"]), _table(rows, [12 * mm, 52 * mm, 24 * mm, 38 * mm, 13 * mm, 20 * mm, 19 * mm], st)]
    story.append(_p("Routing decision log", st["h2"]))
    for s in task.subtasks:
        for d in s.decisions:
            story.append(_p(f"[{s.node_key}] {d.kind} -> {d.capability_key}: {d.reason}", st["small"]))
    story += [_p("Final output", st["h2"]), _p(task.final_output or "-", st["body"]), Spacer(1, 8),
              _p("All metrics are measured from this run. 'not measured' means the check was disabled or not applicable.", st["small"])]
    _doc(buf, f"Task {task.id}").build(story)
    return buf.getvalue()


EXPERIMENT_COLUMNS = [("runs", "Runs"), ("pass_rate", "Pass rate"), ("mean_quality", "Quality"),
                      ("mean_correctness", "Correctness"), ("mean_latency_ms", "Mean latency (ms)"),
                      ("p95_latency_ms", "p95 latency (ms)"), ("total_cost", "Total cost (USD)"),
                      ("llm_calls", "LLM calls"), ("llm_calls_per_subtask", "LLM calls / subtask"),
                      ("cache_hit_rate", "Cache hit rate"), ("escalations", "Escalations")]


def experiment_report_pdf(exp) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    story = [_p(f"Experiment: {exp.name}", st["title"]),
             _p(f"Generated {datetime.now():%Y-%m-%d %H:%M} · {len(exp.benchmark_tasks)} benchmark task(s) · "
                f"{exp.repeats} repeat(s) · status {exp.status}", st["sub"])]
    if exp.description:
        story.append(_p(exp.description, st["body"]))
    summary = exp.summary or {}
    if summary:
        header = ["Variant"] + [label for _, label in EXPERIMENT_COLUMNS]
        rows = [header] + [[VARIANTS.get(v, v)] + [_fmt(summary[v].get(k)) for k, _ in EXPERIMENT_COLUMNS]
                           for v in exp.variants if v in summary]
        story += [_p("Results by variant", st["h2"]), _table(rows, [30 * mm] + [13.5 * mm] * len(EXPERIMENT_COLUMNS), st)]
        unavailable = [v for v in summary if summary[v].get("llm_unavailable_runs")]
        if unavailable:
            story.append(_p("Note: no LLM was configured for some Baseline A runs; the strongest available method was used, "
                            "so those runs do not represent a true always-LLM baseline.", st["small"]))
    story.append(_p("Benchmark tasks", st["h2"]))
    for i, bt in enumerate(exp.benchmark_tasks, 1):
        story.append(_p(f"{i}. {bt.input_text}" + (f"  [expected: {bt.expected_output}]" if bt.expected_output else ""), st["body"]))
    story += [Spacer(1, 8), _p("Measured on this installation; results depend on hardware, configured LLM and settings.", st["small"])]
    _doc(buf, exp.name).build(story)
    return buf.getvalue()


def experiment_runs_csv(exp) -> str:
    out = io.StringIO()
    fields = ["run_id", "variant", "repeat", "benchmark_task_id", "task_id", "status", "passed", "quality", "correctness",
              "reliability", "safety", "latency_ms", "cost", "llm_calls", "cache_hits", "escalations", "subtasks",
              "tier0", "tier1", "tier2", "tier3"]
    w = csv.writer(out)
    w.writerow(fields)
    for r in exp.runs:
        m = r.metrics or {}
        tc = m.get("tier_counts", [0, 0, 0, 0])
        w.writerow([r.id, r.variant, r.repeat_index, r.benchmark_task_id, m.get("task_id"), m.get("status"), m.get("passed"),
                    m.get("quality"), m.get("correctness"), m.get("reliability"), m.get("safety"), m.get("latency_ms"),
                    m.get("cost"), m.get("llm_calls"), m.get("cache_hits"), m.get("escalations"), m.get("subtasks"), *tc])
    return out.getvalue()


def batch_csv(batch) -> str:
    out = io.StringIO()
    keys = ["verbose", "optimized", "reference", "domain", "original_tokens", "optimized_tokens", "trr", "similarity",
            "similarity_metric", "rouge_l", "bleu", "rouge_l_ref", "bleu_ref"]
    w = csv.DictWriter(out, fieldnames=keys, extrasaction="ignore")
    w.writeheader()
    for row in batch.rows:
        w.writerow(row)
    return out.getvalue()


def tasks_csv(tasks) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["id", "title", "policy", "status", "domain", "intent", "complexity", "subtasks", "quality", "passed",
                "latency_ms", "cost", "created_at"])
    for t in tasks:
        ev = t.evaluation
        w.writerow([t.id, t.title, t.policy, t.status, t.domain, t.intent, t.complexity, len(t.subtasks),
                    ev.quality if ev else "", ev.passed if ev else "", t.total_latency_ms, t.total_cost, t.created_at.isoformat()])
    return out.getvalue()
