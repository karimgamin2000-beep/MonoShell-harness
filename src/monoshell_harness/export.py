"""Self-contained HTML exporter for MonoShell-harness sessions."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from ._fsutil import ensure_inside_workspace, safe_write_text
from .security.models import PolicyViolationError
from .security.policy import CapabilityPolicy
from .session import SessionData, sanitize_session_id

_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{page_title}</title>
<style>
  :root {{
    color-scheme: light dark;
    --bg: #f8fafc;
    --surface: #ffffff;
    --surface-alt: #f1f5f9;
    --text: #0f172a;
    --muted: #475569;
    --border: #e2e8f0;
    --accent: #0284c7;
    --user-bg: #eff6ff;
    --user-border: #bfdbfe;
    --assistant-bg: #ffffff;
    --tool-bg: #f8fafc;
    --code-bg: #0f172a;
    --code-text: #e2e8f0;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #0b1120;
      --surface: #111827;
      --surface-alt: #1e293b;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --border: #1f2937;
      --accent: #38bdf8;
      --user-bg: #172554;
      --user-border: #1d4ed8;
      --assistant-bg: #111827;
      --tool-bg: #0f172a;
      --code-bg: #020617;
      --code-text: #e2e8f0;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.55;
    padding: 2rem 1rem;
  }}
  .container {{ max-width: 920px; margin: 0 auto; }}
  header {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.25rem 1.5rem;
    margin-bottom: 1.25rem;
  }}
  header h1 {{ margin: 0 0 0.4rem; font-size: 1.35rem; }}
  .meta {{ color: var(--muted); font-size: 0.875rem; display: flex; flex-wrap: wrap; gap: 0.75rem 1.5rem; }}
  .meter-bar {{
    background: var(--surface-alt);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 0.75rem 1rem;
    margin-bottom: 1.5rem;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 0.82rem;
    color: var(--muted);
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem 1.25rem;
  }}
  .msg {{
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 1rem 1.2rem;
    margin-bottom: 0.9rem;
    background: var(--assistant-bg);
  }}
  .msg.user {{ background: var(--user-bg); border-color: var(--user-border); }}
  .msg.tool {{ background: var(--tool-bg); }}
  .role {{
    font-size: 0.75rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--accent);
    margin-bottom: 0.45rem;
  }}
  .content {{ white-space: pre-wrap; word-break: break-word; font-size: 0.95rem; }}
  details {{
    margin-top: 0.6rem;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--surface-alt);
    padding: 0.5rem 0.75rem;
  }}
  summary {{
    cursor: pointer;
    font-weight: 600;
    font-size: 0.85rem;
    color: var(--muted);
  }}
  pre {{
    margin: 0.6rem 0 0;
    padding: 0.75rem;
    border-radius: 6px;
    background: var(--code-bg);
    color: var(--code-text);
    overflow-x: auto;
    font-size: 0.82rem;
    line-height: 1.45;
  }}
  footer {{
    margin-top: 2rem;
    text-align: center;
    color: var(--muted);
    font-size: 0.8rem;
  }}
</style>
</head>
<body>
  <div class="container">
    <header>
      <h1>{heading}</h1>
      <div class="meta">
        <span><strong>Session:</strong> {session_id}</span>
        <span><strong>Provider:</strong> {provider}</span>
        <span><strong>Model:</strong> {model}</span>
        <span><strong>Created:</strong> {created_at}</span>
        <span><strong>Updated:</strong> {updated_at}</span>
      </div>
    </header>
    <section class="meter-bar">
      {meter_html}
    </section>
    <main>
      {messages_html}
    </main>
    <footer>Exported by MonoShell-harness</footer>
  </div>
</body>
</html>
"""


def _format_meter_html(meter: dict[str, Any]) -> str:
    if not meter:
        return "<span>No meter telemetry recorded.</span>"
    items = [
        ("Turns", meter.get("turns", 0)),
        ("Input tok", meter.get("total_input_tokens", 0)),
        ("Cached tok", meter.get("total_cached_tokens", 0)),
        ("Output tok", meter.get("total_output_tokens", 0)),
        ("Est. cost", f"${float(meter.get('estimated_cost_usd', 0.0)):.4f}"),
        ("Elapsed", f"{float(meter.get('elapsed_seconds', 0.0)):.1f}s"),
    ]
    return "".join(
        f"<span><strong>{html.escape(label)}:</strong> {html.escape(str(val))}</span>"
        for label, val in items
    )


def render_session_html(session: SessionData, *, title: str | None = None) -> str:
    """Render a SessionData object into a self-contained, dark/light HTML document."""
    heading = title or session.name or f"MonoShell Session {session.session_id}"
    blocks: list[str] = []

    for msg in session.messages:
        role_cls = html.escape(msg.role)
        role_label = html.escape(msg.role)
        parts: list[str] = [f'<div class="msg {role_cls}">', f'<div class="role">{role_label}</div>']

        if msg.role == "tool":
            tool_title = html.escape(msg.name or "monoshell")
            body = html.escape(msg.content)
            parts.append(
                f"<details><summary>Tool output: {tool_title}</summary><pre>{body}</pre></details>"
            )
        else:
            if msg.content:
                parts.append(f'<div class="content">{html.escape(msg.content)}</div>')
            for tc in msg.tool_calls:
                args_json = html.escape(json.dumps(tc.arguments, indent=2, ensure_ascii=False))
                parts.append(
                    f"<details><summary>Tool call: {html.escape(tc.name)} ({html.escape(tc.id)})</summary>"
                    f"<pre>{args_json}</pre></details>"
                )

        parts.append("</div>")
        blocks.append("\n".join(parts))

    return _HTML_TEMPLATE.format(
        page_title=html.escape(heading),
        heading=html.escape(heading),
        session_id=html.escape(session.session_id),
        provider=html.escape(session.provider or "unknown"),
        model=html.escape(session.model or "unknown"),
        created_at=html.escape(session.created_at or "-"),
        updated_at=html.escape(session.updated_at or "-"),
        meter_html=_format_meter_html(session.meter),
        messages_html="\n".join(blocks) if blocks else '<div class="msg"><div class="content">Empty session.</div></div>',
    )


def _resolve_confined_export_path(
    workspace_root: Path,
    output_path: Path | None,
    session_id: str,
) -> Path:
    """Resolve an export path strictly inside `workspace_root`, rejecting symlinks and denied paths."""
    root = workspace_root.resolve()
    policy = CapabilityPolicy(root)
    if output_path is None:
        safe_id = sanitize_session_id(session_id)
        candidate = Path(f"monoshell-{safe_id}.html")
    else:
        candidate = Path(output_path)

    if candidate.is_absolute():
        ensure_inside_workspace(root, candidate.parent)
        ensure_inside_workspace(root, candidate)
        resolved = candidate.resolve()
        try:
            rel_str = resolved.relative_to(root).as_posix()
        except ValueError as exc:
            raise PolicyViolationError(
                f"Export path escapes workspace root: {output_path}",
                vector="absolute_path_escape",
            ) from exc
        return policy.validate_path(rel_str, must_exist=False)

    raw_target = root / candidate
    if raw_target.is_symlink() or raw_target.parent.is_symlink():
        raise PolicyViolationError(
            f"Refusing to export through symlink: {raw_target}",
            vector="symlink_escape",
        )
    return policy.validate_path(str(candidate), must_exist=False)


def export_session_html(
    session: SessionData,
    output_path: Path | None = None,
    *,
    title: str | None = None,
    workspace_root: Path | None = None,
) -> Path:
    """Write a self-contained HTML export of `session` to `output_path` and return its Path."""
    rendered = render_session_html(session, title=title)
    if workspace_root is not None:
        target = _resolve_confined_export_path(workspace_root, output_path, session.session_id)
        safe_write_text(workspace_root, target, rendered)
        return target.resolve()

    if output_path is None:
        safe_id = sanitize_session_id(session.session_id)
        target = Path(f"monoshell-{safe_id}.html")
    else:
        target = Path(output_path)
    if target.is_symlink():
        raise PolicyViolationError(f"Refusing to export through symlink: {target}", vector="symlink_escape")
    target = target.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(rendered, encoding="utf-8")
    return target
