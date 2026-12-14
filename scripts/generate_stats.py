import json
import os
import urllib.request
from datetime import datetime, timezone

TOKEN = os.environ["METRICS_TOKEN"].strip()

QUERY = """
query {
  viewer {
    login
    contributionsCollection {
      totalCommitContributions
      restrictedContributionsCount
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            date
          }
        }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      nodes {
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""


def fetch_github_data() -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "dwayne-dcosta-profile-metrics",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if "errors" in payload:
        raise RuntimeError(f"GraphQL error: {payload['errors']}")
    return payload["data"]["viewer"]


def compute_streaks(weeks: list[dict]) -> tuple[int, int]:
    days = [d for w in weeks for d in w["contributionDays"]]
    days.sort(key=lambda d: d["date"])

    longest = 0
    running = 0
    for d in days:
        if d["contributionCount"] > 0:
            running += 1
            longest = max(longest, running)
        else:
            running = 0

    # Current streak (allow today to still be 0 if UTC day just started)
    current = 0
    for idx in range(len(days) - 1, -1, -1):
        count = days[idx]["contributionCount"]
        if count > 0:
            current += 1
        elif idx == len(days) - 1:
            continue
        else:
            break

    return current, longest


def render_svg(viewer: dict) -> str:
    contrib = viewer["contributionsCollection"]
    cal = contrib["contributionCalendar"]
    total_contribs = cal["totalContributions"]
    total_commits = (
        contrib["totalCommitContributions"] + contrib["restrictedContributionsCount"]
    )
    total_prs = contrib["totalPullRequestContributions"]
    repo_count = viewer["repositories"]["totalCount"]
    current_streak, longest_streak = compute_streaks(cal["weeks"])

    # Aggregate language bytes across both public and private owned repositories
    lang_bytes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}
    for repo in viewer["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            lang_bytes[name] = lang_bytes.get(name, 0) + edge["size"]
            if edge["node"].get("color"):
                lang_colors[name] = edge["node"]["color"]

    sorted_langs = sorted(lang_bytes.items(), key=lambda x: x[1], reverse=True)[:6]
    total_bytes = sum(size for _, size in sorted_langs) or 1

    # Build stacked progress bar segments & legend items
    bar_x = 455
    bar_w = 395
    cursor_x = float(bar_x)
    bar_segments = []
    legend_items = []

    fallback_palette = ["#22d3ee", "#10b981", "#38bdf8", "#818cf8", "#f59e0b", "#94a3b8"]
    for idx, (name, size) in enumerate(sorted_langs):
        pct = (size / total_bytes) * 100
        seg_w = (size / total_bytes) * bar_w
        color = lang_colors.get(name) or fallback_palette[idx % len(fallback_palette)]
        bar_segments.append(
            f'<rect x="{cursor_x:.2f}" y="68" width="{max(seg_w, 1.5):.2f}" height="10" fill="{color}" />'
        )
        cursor_x += seg_w

        col = idx % 2
        row = idx // 2
        lx = 455 + col * 202
        ly = 104 + row * 26
        legend_items.append(
            f'<circle cx="{lx + 5}" cy="{ly - 4}" r="4.5" fill="{color}" />'
            f'<text x="{lx + 16}" y="{ly}" fill="#cbd5e1" font-size="12.5" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif">'
            f'{name} <tspan fill="#64748b">{pct:.1f}%</tspan></text>'
        )

    updated_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    metrics = [
        ("Total Contributions (12m)", f"{total_contribs:,}", "#22d3ee"),
        ("Commits (Public + Private)", f"{total_commits:,}", "#10b981"),
        ("Owned Repositories", f"{repo_count}", "#f8fafc"),
        ("Pull Requests", f"{total_prs}", "#f8fafc"),
        ("Active / Best Streak", f"{current_streak}d / {longest_streak}d", "#22d3ee"),
    ]

    metric_rows = []
    for idx, (label, val, val_color) in enumerate(metrics):
        y = 66 + idx * 25
        metric_rows.append(
            f'<text x="28" y="{y}" fill="#94a3b8" font-size="12.5" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif">{label}</text>'
            f'<text x="395" y="{y}" text-anchor="end" fill="{val_color}" font-size="13" font-weight="600" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">{val}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 205" width="100%" height="100%">
  <defs>
    <clipPath id="bar-clip">
      <rect x="455" y="68" width="395" height="10" rx="5" />
    </clipPath>
  </defs>

  <rect x="0.5" y="0.5" width="879" height="204" rx="12" fill="#090d16" stroke="#1e293b" />
  <line x1="425" y1="24" x2="425" y2="181" stroke="#1e293b" stroke-width="1" />

  <!-- Left Panel: Engineering Activity -->
  <text x="28" y="34" fill="#22d3ee" font-size="14" font-weight="700" letter-spacing="0.4" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif">
    ENGINEERING ACTIVITY (PUBLIC + PRIVATE)
  </text>
  {''.join(metric_rows)}

  <!-- Right Panel: Full-Codebase Language Mix -->
  <text x="455" y="34" fill="#22d3ee" font-size="14" font-weight="700" letter-spacing="0.4" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif">
    LANGUAGE DISTRIBUTION (ALL OWNED REPOS)
  </text>
  <rect x="455" y="68" width="395" height="10" rx="5" fill="#1e293b" />
  <g clip-path="url(#bar-clip)">
    {''.join(bar_segments)}
  </g>
  {''.join(legend_items)}

  <text x="850" y="186" text-anchor="end" fill="#475569" font-size="10.5" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">
    Synced via GitHub GraphQL · {updated_utc}
  </text>
</svg>
"""


if __name__ == "__main__":
    os.makedirs("assets", exist_ok=True)
    data = fetch_github_data()
    svg = render_svg(data)
    with open("assets/stats.svg", "w", encoding="utf-8") as f:
        f.write(svg)
    print("Generated assets/stats.svg successfully.")
