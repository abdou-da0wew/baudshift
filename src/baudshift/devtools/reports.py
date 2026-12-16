from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any


def _markdown_table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        values = [str(value).replace("|", "\\|").replace("\n", " ") for value in row]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def render_markdown(data: dict[str, Any]) -> str:
    run = data.get("run", {})
    environment = data.get("environment", {})
    benchmarks = data.get("benchmarks", [])
    issues = data.get("issues", [])
    spans = data.get("spans", [])
    events = data.get("events", [])
    lines = [
        f"# {run.get('name', 'Baudshift run')}",
        "",
        f"**Status:** {run.get('status', 'unknown')}  ",
        f"**Run ID:** {run.get('id', '-')}  ",
        f"**Trace ID:** {run.get('trace_id', '-')}  ",
        f"**Started:** {run.get('started_at', '-')}  ",
        f"**Duration:** {run.get('duration_ms', 0):.2f} ms",
        "",
        "## Environment",
        "",
        f"- Python: {environment.get('python', '-')}",
        f"- Platform: {environment.get('platform', '-')}",
        f"- Machine: {environment.get('machine', '-')}",
        f"- Host: {environment.get('host', '-')}",
        "",
        "## Benchmarks",
        "",
    ]

    if benchmarks:
        rows = []
        for item in benchmarks:
            summary = item.get("summary", {})
            rows.append([
                item.get("name", "-"),
                summary.get("count", 0),
                f"{summary.get('mean', 0):.4f} {item.get('unit', '')}",
                f"{summary.get('p50', 0):.4f}",
                f"{summary.get('p95', 0):.4f}",
                f"{summary.get('min', 0):.4f}",
                f"{summary.get('max', 0):.4f}",
                ", ".join(item.get("related_issue_ids", [])) or "-",
            ])
        lines.append(_markdown_table(["Benchmark", "Samples", "Mean", "P50", "P95", "Min", "Max", "Related issues"], rows))
    else:
        lines.append("No benchmark measurements were recorded.")

    lines.extend(["", "## Issues", ""])
    if issues:
        rows = [
            [
                item.get("severity", "-").upper(),
                item.get("code", "-"),
                item.get("message", "-"),
                item.get("span_id") or "-",
            ]
            for item in issues
        ]
        lines.append(_markdown_table(["Severity", "Code", "Issue", "Span"], rows))
    else:
        lines.append("No issues were recorded.")

    lines.extend(["", "## Trace timeline", ""])
    if spans:
        rows = [
            [
                item.get("name", "-"),
                item.get("status", "-"),
                f"{item.get('duration_ms') or 0:.3f} ms",
                item.get("parent_id") or "root",
                item.get("id", "-"),
            ]
            for item in spans
        ]
        lines.append(_markdown_table(["Span", "Status", "Duration", "Parent", "Span ID"], rows))
    else:
        lines.append("No spans were recorded.")

    if events:
        lines.extend(["", "## Events", ""])
        rows = [
            [
                item.get("timestamp", "-"),
                item.get("level", "-").upper(),
                item.get("event", "-"),
                item.get("message", "-"),
                item.get("span_id") or "-",
            ]
            for item in events
        ]
        lines.append(_markdown_table(["Time", "Level", "Event", "Message", "Span"], rows))

    lines.extend([
        "",
        "## Files",
        "",
        "- [Interactive report](report.html)",
        "- [Raw run data](run.json)",
        "- [Correlated trace](trace.jsonl)",
        "",
    ])
    return "\n".join(lines)


def render_html(data: dict[str, Any]) -> str:
    payload = (
        json.dumps(data, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    title = html.escape(data.get("run", {}).get("name", "Baudshift report"))
    template = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>__TITLE__ · Baudshift</title>
    <style>
      :root {
        color-scheme: dark;
        --bg: #0b1020;
        --panel: #111a2e;
        --line: #26334d;
        --text: #e7eefb;
        --muted: #91a2bd;
        --accent: #65b7ff;
        --good: #55c99a;
        --bad: #ff7777
      }

      * {
        box-sizing: border-box
      }

      body {
        margin: 0;
        background: var(--bg);
        color: var(--text);
        font: 14px/1.55 system-ui, sans-serif
      }

      main {
        max-width: 1320px;
        margin: 0 auto;
        padding: 32px 22px 64px
      }

      h1,
      h2 {
        margin: 0 0 12px
      }

      h1 {
        font-size: 28px
      }

      h2 {
        font-size: 17px
      }

      .muted {
        color: var(--muted)
      }

      .top {
        display: flex;
        justify-content: space-between;
        gap: 16px;
        align-items: flex-start;
        margin-bottom: 22px
      }

      .pills {
        display: flex;
        flex-wrap: wrap;
        gap: 8px
      }

      .pill {
        border: 1px solid var(--line);
        border-radius: 999px;
        padding: 5px 10px;
        color: var(--muted);
        font-size: 12px
      }

      .grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 12px;
        margin: 18px 0
      }

      .card,
      .panel {
        background: var(--panel);
        border: 1px solid var(--line);
        border-radius: 14px;
        padding: 16px
      }

      .card strong {
        display: block;
        font-size: 22px;
        margin-top: 5px
      }

      .panel {
        margin-top: 16px
      }

      nav {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        margin-bottom: 12px
      }

      button,
      select,
      input {
        background: #0c1426;
        color: var(--text);
        border: 1px solid var(--line);
        border-radius: 8px;
        padding: 9px 11px
      }

      button {
        cursor: pointer
      }

      button.active {
        border-color: var(--accent);
        color: var(--accent)
      }

      .controls {
        display: flex;
        gap: 8px;
        flex-wrap: wrap;
        margin: 10px 0 14px
      }

      input {
        flex: 1;
        min-width: 200px
      }

      table {
        border-collapse: collapse;
        width: 100%;
        font-size: 13px
      }

      th,
      td {
        padding: 10px 9px;
        text-align: left;
        border-bottom: 1px solid var(--line);
        vertical-align: top
      }

      th {
        color: var(--muted);
        font-weight: 600;
        position: sticky;
        top: 0;
        background: var(--panel)
      }

      tr {
        cursor: pointer
      }

      tr:hover {
        background: #17243b
      }

      .table-wrap {
        overflow: auto;
        max-height: 480px
      }

      pre {
        white-space: pre-wrap;
        overflow-wrap: anywhere;
        background: #0a1120;
        padding: 14px;
        border-radius: 10px;
        color: #c8d7ed;
        max-height: 280px;
        overflow: auto
      }

      canvas {
        width: 100%;
        height: 270px;
        display: block
      }

      .detail {
        margin-top: 12px
      }

      .good {
        color: var(--good)
      }

      .bad {
        color: var(--bad)
      }

      footer {
        margin-top: 22px;
        color: var(--muted);
        font-size: 12px
      }

      @media(max-width:800px) {
        .grid {
          grid-template-columns: repeat(2, minmax(0, 1fr))
        }

        .top {
          display: block
        }
      }

      @media(max-width:480px) {
        main {
          padding: 20px 12px
        }

        .grid {
          grid-template-columns: 1fr 1fr
        }

        .card strong {
          font-size: 18px
        }
      }
    </style>
  </head>
  <body>
    <main>
      <div class="top">
        <div>
          <div class="muted">BAUDSHIFT DEVELOPER REPORT</div>
          <h1>__TITLE__</h1>
          <div id="run-meta" class="pills"></div>
        </div>
        <div class="pill" id="status"></div>
      </div>
      <div class="grid" id="summary"></div>
      <section class="panel">
        <h2>Benchmark overview</h2>
        <div class="muted">Bars compare the mean for each measurement. Select a benchmark row to inspect its sample distribution and related issues.</div><canvas id="chart" width="1100" height="270"></canvas>
      </section>
      <section class="panel">
        <h2>Run details</h2>
        <nav><button class="active" data-view="benchmarks">Benchmarks</button><button data-view="spans">Trace spans</button><button data-view="issues">Issues</button><button data-view="events">Events</button></nav>
        <div class="controls"><input id="search" placeholder="Search names, messages, IDs, tags..."><select id="level">
            <option value="">All levels</option>
            <option>error</option>
            <option>warning</option>
            <option>info</option>
            <option>debug</option>
          </select></div>
        <div class="table-wrap">
          <table>
            <thead id="head"></thead>
            <tbody id="rows"></tbody>
          </table>
        </div>
        <div class="detail">
          <h2>Selected detail</h2>
          <pre id="detail">Select a row to inspect its correlated fields.</pre>
        </div>
      </section>
      <footer>Run ID: __RUN_ID__ · Trace ID: __TRACE_ID__ · Generated locally by Baudshift</footer>
    </main>
    <script id="run-data" type="application/json">
      __DATA__
    </script>
    <script>
      const data = JSON.parse(document.getElementById("run-data").textContent);
      let view = "benchmarks";
      const $ = id => document.getElementById(id);
      const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
      } [char]));
      const metricRows = data.benchmarks || [],
        issueRows = data.issues || [],
        spanRows = data.spans || [],
        eventRows = data.events || [];
      const run = data.run || {};
      $("status").textContent = (run.status || "unknown").toUpperCase();
      $("status").classList.add(run.status === "completed" ? "good" : "bad");
      $("run-meta").innerHTML = [run.started_at, String(Number(run.duration_ms || 0).toFixed(1)) + " ms", "Python " + (data.environment?.python || "?")].map(x => '<span class="pill">' + esc(x) + "</span>").join("");
      $("summary").innerHTML = [
        ["Benchmarks", metricRows.length],
        ["Trace spans", spanRows.length],
        ["Issues", issueRows.length],
        ["Events", eventRows.length]
      ].map(item => '<div class="card"><span class="muted">' + item[0] + '</span><strong>' + item[1] + "</strong></div>").join("");

      function drawChart() {
        const canvas = $("chart"),
          ctx = canvas.getContext("2d"),
          width = canvas.clientWidth || 900,
          height = 270,
          dpr = window.devicePixelRatio || 1;
        canvas.width = width * dpr;
        canvas.height = height * dpr;
        ctx.scale(dpr, dpr);
        ctx.clearRect(0, 0, width, height);
        const rows = metricRows.slice(0, 14),
          left = 230,
          right = width - 24,
          top = 12,
          rowHeight = 18,
          gap = 7;
        rows.forEach((item, index) => {
          const y = top + index * (rowHeight + gap),
            value = Number(item.summary?.mean || 0),
            same = rows.filter(row => row.unit === item.unit).map(row => Number(row.summary?.mean || 0)),
            max = Math.max(...same, 0.000001);
          ctx.fillStyle = "#91a2bd";
          ctx.font = "12px system-ui";
          ctx.textAlign = "right";
          ctx.fillText(item.name.slice(0, 30), left - 12, y + 13);
          ctx.fillStyle = "#26334d";
          ctx.fillRect(left, y, right - left, rowHeight);
          ctx.fillStyle = "#65b7ff";
          ctx.fillRect(left, y, (right - left) * value / max, rowHeight);
          ctx.fillStyle = "#e7eefb";
          ctx.textAlign = "left";
          ctx.fillText(value.toFixed(3) + " " + item.unit, Math.min(right - 70, left + (right - left) * value / max + 8), y + 13);
        });
        if (!rows.length) {
          ctx.fillStyle = "#91a2bd";
          ctx.fillText("No benchmark measurements recorded", 16, 30)
        }
      }

      function rowsForView() {
        if (view === "benchmarks") return metricRows;
        if (view === "issues") return issueRows;
        if (view === "spans") return spanRows;
        return eventRows;
      }

      function columnsForView() {
        if (view === "benchmarks") return ["name", "unit", "summary", "related_issue_ids", "trace_id", "span_id"];
        if (view === "issues") return ["severity", "code", "message", "timestamp", "span_id"];
        if (view === "spans") return ["name", "status", "duration_ms", "parent_id", "id"];
        return ["timestamp", "level", "event", "message", "span_id"];
      }

      function display(value) {
        if (value && typeof value === "object") return JSON.stringify(value);
        return value ?? "";
      }

      function render() {
        const query = $("search").value.toLowerCase(),
          level = $("level").value;
        const rows = rowsForView().filter(row => {
          const matches = JSON.stringify(row).toLowerCase().includes(query),
            rowLevel = row.level || row.severity || "";
          return matches && (!level || rowLevel === level);
        });
        const columns = columnsForView();
        $("head").innerHTML = "<tr>" + columns.map(key => "<th>" + esc(key.replaceAll("_", " ")) + "</th>").join("") + "</tr>";
        $("rows").innerHTML = rows.map((row, index) => "<tr>" + columns.map(key => {
          let value = row[key];
          if (key === "summary" && value) value = "mean " + Number(value.mean || 0).toFixed(3) + " · p95 " + Number(value.p95 || 0).toFixed(3);
          if (key === "duration_ms" && value !== null) value = Number(value).toFixed(3) + " ms";
          return "<td>" + esc(display(value)) + "</td>";
        }).join("") + "</tr>").join("");
        $("rows").querySelectorAll("tr").forEach((element, index) => element.addEventListener("click", () => {
          $("detail").textContent = JSON.stringify(rows[index], null, 2)
        }));
        if (!rows.length) $("rows").innerHTML = '<tr><td colspan="' + columns.length + '" class="muted">No matching records.</td></tr>';
      }
      document.querySelectorAll("[data-view]").forEach(button => button.addEventListener("click", () => {
        document.querySelectorAll("[data-view]").forEach(item => item.classList.remove("active"));
        button.classList.add("active");
        view = button.dataset.view;
        render();
      }));
      $("search").addEventListener("input", render);
      $("level").addEventListener("change", render);
      window.addEventListener("resize", drawChart);
      drawChart();
      render();
    </script>
  </body>
</html>"""
    return (
        template.replace("__TITLE__", title)
        .replace("__RUN_ID__", html.escape(data.get("run", {}).get("id", "-")))
        .replace("__TRACE_ID__", html.escape(data.get("run", {}).get("trace_id", "-")))
        .replace("__DATA__", payload)
    )


def write_reports(data: dict[str, Any], directory: str | Path) -> tuple[Path, Path]:
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    markdown_path = target / "report.md"
    html_path = target / "report.html"
    markdown_path.write_text(render_markdown(data), encoding="utf-8")
    html_path.write_text(render_html(data), encoding="utf-8")
    return markdown_path, html_path
