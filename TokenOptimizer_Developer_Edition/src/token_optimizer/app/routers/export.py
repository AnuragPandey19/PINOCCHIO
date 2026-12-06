"""Report export router supporting Markdown, JSON, HTML, and CSV."""

from __future__ import annotations

import csv
import io
import json
import platform
import time
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Query, Response

from token_optimizer import __version__
from token_optimizer.app.storage import get_experiment_by_id

router = APIRouter(prefix="/api/export", tags=["Export"])


@router.get("/{experiment_id}")
def export_experiment(
    experiment_id: str,
    format: str = Query("markdown", pattern="^(markdown|json|html|csv)$"),
) -> Response:
    """Exports a completed experiment in the requested format."""
    rec = get_experiment_by_id(experiment_id)
    if not rec:
        raise HTTPException(status_code=404, detail=f"Experiment {experiment_id} not found.")

    fmt = format.lower()
    ts = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())

    if fmt == "markdown":
        md = f"# Token Optimizer Experiment Report: `{experiment_id}`\n\n"
        md += f"- **Generated:** {ts}\n"
        md += f"- **Package Version:** {__version__}\n"
        md += f"- **Platform:** {platform.platform()}\n"
        md += f"- **Status:** `{rec.get('status')}`\n"
        md += f"- **Budget Compliance:** {'COMPLIANT' if rec.get('is_compliant') else 'OVERFLOW / NON-COMPLIANT'}\n"
        md += f"- **Requested Budget:** {rec.get('requested_budget')} tokens\n"
        md += f"- **Effective Budget:** {rec.get('effective_budget')} tokens\n"
        md += f"- **Retained Tokens:** {rec.get('retained_tokens')} tokens\n"
        md += f"- **Original Tokens:** {rec.get('original_tokens')} tokens\n"
        md += f"- **Token Savings:** {rec.get('token_savings')} tokens ({rec.get('compression_pct')} %)\n"
        md += f"- **Overflow:** {rec.get('overflow_tokens')} tokens\n"
        md += f"- **Runtime:** {rec.get('runtime_ms')} ms\n\n"
        md += "## Selected Evidence Chunks\n\n"
        for c in rec.get("selected_chunks", []):
            md += f"### Chunk `{c.get('chunk_id')}` ({c.get('tokens')} tokens, {c.get('category')})\n"
            md += f"```{c.get('file_path', 'code')}\n{c.get('content')}\n```\n\n"
        return Response(content=md, media_type="text/markdown", headers={"Content-Disposition": f"attachment; filename=report_{experiment_id}.md"})

    elif fmt == "html":
        html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Token Optimizer Report - {experiment_id}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 40px; background: #0f172a; color: #f8fafc; line-height: 1.6; }}
        .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 24px; margin-bottom: 24px; }}
        h1, h2, h3 {{ color: #38bdf8; }}
        .badge {{ display: inline-block; padding: 4px 10px; border-radius: 9999px; font-size: 12px; font-weight: bold; background: #0284c7; color: #fff; }}
        pre {{ background: #090d16; border: 1px solid #1e293b; padding: 14px; border-radius: 8px; overflow-x: auto; color: #a5f3fc; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 10px; }}
        th, td {{ text-align: left; padding: 10px; border-bottom: 1px solid #334155; }}
        th {{ color: #94a3b8; font-weight: 600; }}
    </style>
</head>
<body>
    <div class="card">
        <h1>Token Optimizer Experiment Report</h1>
        <p><strong>Experiment ID:</strong> <code>{experiment_id}</code> | <span class="badge">{rec.get('status')}</span></p>
        <table>
            <tr><th>Package Version</th><td>{__version__}</td><th>Platform</th><td>{platform.platform()}</td></tr>
            <tr><th>Requested Budget</th><td>{rec.get('requested_budget')} tokens</td><th>Effective Budget</th><td>{rec.get('effective_budget')} tokens</td></tr>
            <tr><th>Retained Tokens</th><td>{rec.get('retained_tokens')} tokens</td><th>Original Tokens</th><td>{rec.get('original_tokens')} tokens</td></tr>
            <tr><th>Token Savings</th><td>{rec.get('token_savings')} tokens ({rec.get('compression_pct')}%)</td><th>Overflow</th><td>{rec.get('overflow_tokens')} tokens</td></tr>
            <tr><th>Compliance</th><td>{'COMPLIANT' if rec.get('is_compliant') else 'OVERFLOW'}</td><th>Runtime</th><td>{rec.get('runtime_ms')} ms</td></tr>
        </table>
    </div>
    <div class="card">
        <h2>Serialized Optimized Markdown</h2>
        <pre>{rec.get('serialized_markdown', '')}</pre>
    </div>
</body>
</html>"""
        return Response(content=html, media_type="text/html", headers={"Content-Disposition": f"attachment; filename=report_{experiment_id}.html"})

    elif fmt == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Metric", "Value"])
        writer.writerow(["experiment_id", experiment_id])
        writer.writerow(["package_version", __version__])
        writer.writerow(["status", rec.get("status")])
        writer.writerow(["is_compliant", rec.get("is_compliant")])
        writer.writerow(["requested_budget", rec.get("requested_budget")])
        writer.writerow(["effective_budget", rec.get("effective_budget")])
        writer.writerow(["retained_tokens", rec.get("retained_tokens")])
        writer.writerow(["original_tokens", rec.get("original_tokens")])
        writer.writerow(["token_savings", rec.get("token_savings")])
        writer.writerow(["overflow_tokens", rec.get("overflow_tokens")])
        writer.writerow(["runtime_ms", rec.get("runtime_ms")])
        return Response(content=output.getvalue(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=report_{experiment_id}.csv"})

    else:
        return Response(content=json.dumps(rec, indent=2), media_type="application/json", headers={"Content-Disposition": f"attachment; filename=report_{experiment_id}.json"})
