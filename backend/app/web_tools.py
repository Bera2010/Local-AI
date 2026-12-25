from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
MAX_PAGE_BYTES = 1_500_000
MAX_EXCERPT_CHARS = 3_200


@dataclass
class WebSource:
    title: str
    url: str
    snippet: str
    excerpt: str = ""


def is_safe_public_url(url: str) -> tuple[bool, str | None]:
    try:
        parsed = urlparse(url)
    except Exception:
        return False, "Invalid URL."
    if parsed.scheme not in ("http", "https"):
        return False, "Only http and https URLs are allowed."
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        return False, "Loopback/local hostnames are blocked."
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False, f"Could not resolve host: {host}"
    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return False, f"Blocked non-public IP address for host {host}."
    return True, None


def _clean_html_text(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header", "aside"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    lines = [line.strip() for line in text.splitlines() if len(line.strip()) > 2]
    compact = "\n".join(lines)
    if len(compact) > MAX_EXCERPT_CHARS:
        compact = compact[:MAX_EXCERPT_CHARS] + "\n...[truncated]..."
    return title, compact


def fetch_page(url: str, timeout: float = 10.0) -> WebSource | None:
    ok, _reason = is_safe_public_url(url)
    if not ok:
        return None
    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "vi,en;q=0.9"},
        ) as client:
            resp = client.get(url)
            resp.raise_for_status()
            final_url = str(resp.url)
            ok2, _ = is_safe_public_url(final_url)
            if not ok2:
                return None
            ctype = (resp.headers.get("content-type") or "").lower()
            raw = resp.content[:MAX_PAGE_BYTES]
            if "text/html" in ctype or "application/xhtml" in ctype:
                title, text = _clean_html_text(raw.decode("utf-8", errors="replace"))
            elif "text/" in ctype or "application/json" in ctype:
                title = final_url
                text = raw.decode("utf-8", errors="replace")[:MAX_EXCERPT_CHARS]
            else:
                return None
            return WebSource(title=title or final_url, url=final_url, snippet="", excerpt=text)
    except Exception:
        return None


def _unwrap_ddg_href(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if "duckduckgo.com" in (parsed.hostname or "") and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return unquote(qs["uddg"][0])
    return href


def search_duckduckgo(query: str, max_results: int = 5, timeout: float = 10.0) -> list[WebSource]:
    q = (query or "").strip()
    if not q:
        return []
    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "vi,en;q=0.9"},
        ) as client:
            resp = client.post("https://html.duckduckgo.com/html/", data={"q": q})
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
    except Exception:
        return []

    results: list[WebSource] = []
    for block in soup.select(".result"):
        a = block.select_one("a.result__a")
        if not a or not a.get("href"):
            continue
        url = _unwrap_ddg_href(str(a["href"]))
        ok, _ = is_safe_public_url(url)
        if not ok:
            continue
        title = a.get_text(" ", strip=True)
        snip_el = block.select_one(".result__snippet")
        snippet = snip_el.get_text(" ", strip=True) if snip_el else ""
        results.append(WebSource(title=title or url, url=url, snippet=snippet))
        if len(results) >= max_results:
            break
    return results


_JS_BLOCK_MARKERS = (
    "enable javascript",
    "javascript is required",
    "please turn on javascript",
    "javascript must be enabled",
    "just a moment...",
    "checking your browser",
    "access denied",
    "please enable cookies",
)

_TRIVIAL_GREETING_RE = re.compile(
    r"^(hi|hello|hey|yo|ok|okay|thanks|thank you|chào|xin chào|alo|test|ping)[\s!?.]*$",
    re.IGNORECASE,
)


def should_auto_web(user_message: str) -> bool:
    text = (user_message or "").strip()
    if not text or len(text) < 4:
        return False
    if text.lower().startswith("/remember "):
        return False
    if _TRIVIAL_GREETING_RE.match(text):
        return False
    return True


def _looks_incomplete(excerpt: str) -> bool:
    low = (excerpt or "").lower()
    if len(low.strip()) < 180:
        return True
    return any(m in low for m in _JS_BLOCK_MARKERS)


def parse_planned_queries(raw_output: str) -> list[str]:
    text = (raw_output or "").strip()
    if not text:
        return []
    first = text.splitlines()[0].strip().strip("`\"'").upper()
    if first == "NONE" or first.startswith("NONE "):
        return []
    queries: list[str] = []
    for line in text.splitlines():
        q = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip().strip("\"'`")
        if not q or q.upper() == "NONE":
            continue
        if len(q) >= 3:
            queries.append(q[:140])
        if len(queries) >= 2:
            break
    return queries


def plan_web_queries(
    user_message: str,
    chat_backend_url: str,
    attachment_name: str | None = None,
    attachment_text: str | None = None,
    recent_messages: list[dict[str, str]] | None = None,
) -> list[str]:
    """Use local Qwen4 (fast low-effort call) to decide whether web search is needed and generate targeted queries."""
    clean_msg = (user_message or "").strip()
    if clean_msg.lower().startswith("/web "):
        return [clean_msg[5:].strip()]
    if URL_RE.search(clean_msg):
        return [clean_msg]

    context_parts = [f"User message: {clean_msg}"]
    if attachment_text:
        fname = attachment_name or "attached file"
        context_parts.append(f"Attached file ({fname}, excerpt):\n{attachment_text[:1200]}")
    if recent_messages:
        tail = [
            f"{m['role']}: {m['content'][:220]}"
            for m in recent_messages[-3:]
            if m.get("role") in ("user", "assistant")
        ]
        if tail:
            context_parts.append("Recent conversation:\n" + "\n".join(tail))

    planner_prompt = (
        "You are a search query planner. Decide if live web search is useful to answer the user accurately "
        "(always search if the user asks to look up online, review/verify current tech/prices/news/benchmarks, "
        "or fact-check an attached plan). If NO web search is needed (greetings, pure coding, translation, math, "
        "creative writing), output ONLY: NONE\n"
        "Otherwise output 1 or 2 short, specific search queries (one per line, no numbering, no quotes, no explanation) "
        "using the concrete technologies, names, or topics from the user message and attached file.\n\n"
        + "\n\n".join(context_parts)
    )
    try:
        with httpx.Client(base_url=chat_backend_url.rstrip("/"), timeout=60.0) as client:
            resp = client.post(
                "/v1/chat/completions",
                json={
                    "model": "qwen4-35b-a3b-ud-iq4_xs",
                    "messages": [{"role": "user", "content": planner_prompt}],
                    "temperature": 0.0,
                    "reasoning_effort": "low",
                    "max_tokens": 300,
                    "stream": False,
                },
            )
            resp.raise_for_status()
            raw = resp.json()["choices"][0]["message"]["content"]
        return parse_planned_queries(raw)
    except Exception:
        return [clean_msg]


def browse_for_query(
    user_message: str,
    max_results: int = 5,
    fetch_top: int = 2,
    planned_queries: list[str] | None = None,
) -> tuple[str, list[dict[str, str]], bool]:
    """Search the web or fetch pasted URLs.

    Returns (context_block, citations, suggest_browser_use).
    """
    urls = URL_RE.findall(user_message or "")
    sources: list[WebSource] = []
    suggest_browser = False

    if urls:
        for u in urls[:2]:
            page = fetch_page(u)
            if page:
                sources.append(page)
                if _looks_incomplete(page.excerpt):
                    suggest_browser = True
            else:
                suggest_browser = True

    if not sources and not urls:
        queries = planned_queries if planned_queries is not None else [user_message.strip()]
        seen_urls: set[str] = set()
        for q in queries[:2]:
            clean_q = q[5:].strip() if q.lower().startswith("/web ") else q.strip()
            if not clean_q:
                continue
            per_q = max_results if len(queries) == 1 else max(3, (max_results + 1) // 2)
            for item in search_duckduckgo(clean_q, max_results=per_q):
                if item.url not in seen_urls:
                    seen_urls.add(item.url)
                    sources.append(item)
                if len(sources) >= max_results:
                    break
            if len(sources) >= max_results:
                break

        if not sources:
            suggest_browser = True
        else:
            readable = 0
            for src in sources[:fetch_top]:
                page = fetch_page(src.url, timeout=7.0)
                if page and page.excerpt:
                    src.excerpt = page.excerpt
                    if not _looks_incomplete(page.excerpt):
                        readable += 1
            if readable == 0:
                suggest_browser = True

    if not sources:
        return "", [], True

    lines = [
        "[Live Web Research Results — cite sources using [1], [2], etc. and prefer these up-to-date facts over stale training data:]"
    ]
    if suggest_browser:
        lines.append(
            "[Note: Fast HTML fetch could not extract full content from one or more pages (possible JavaScript/dynamic rendering). "
            "If details are missing, briefly note that the user can enable 'Browser-Use' mode to read the full page in Chrome.]"
        )
    citations: list[dict[str, str]] = []
    for idx, s in enumerate(sources, 1):
        citations.append({"index": str(idx), "title": s.title, "url": s.url})
        lines.append(f"[{idx}] {s.title} ({s.url})")
        if s.snippet:
            lines.append(f"Snippet: {s.snippet}")
        if s.excerpt:
            lines.append(f"Page excerpt:\n{s.excerpt[:1800]}")
        lines.append("")
    return "\n".join(lines), citations, suggest_browser


def _find_local_browser_exe() -> str | None:
    for candidate in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    ):
        if Path(candidate).exists():
            return candidate
    return None


async def _run_browser_use_async(
    task: str,
    chat_backend_url: str,
    max_steps: int = 8,
) -> tuple[str, list[dict[str, str]]]:
    import os
    from app.config import get_settings

    cfg = get_settings()
    e_temp = cfg.data_dir / "temp" / "browser_use"
    e_temp.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("ANONYMIZED_TELEMETRY", "false")
    os.environ["TEMP"] = str(e_temp)
    os.environ["TMP"] = str(e_temp)
    from browser_use import Agent, Browser, ChatOpenAI

    exe = _find_local_browser_exe()
    browser = Browser(
        kind="chromium",
        executable_path=exe,
        headless=True,
        keep_alive=False,
        user_data_dir=e_temp / "profile",
        block_ip_addresses=True,
        prohibited_domains=["localhost", "127.0.0.1", "192.168.1.192"],
    )
    llm = ChatOpenAI(
        model="qwen4-35b-a3b-ud-iq4_xs",
        api_key="local",
        base_url=f"{chat_backend_url.rstrip('/')}/v1",
        temperature=0.3,
        reasoning_effort="low",
    )
    agent = Agent(
        task=task,
        llm=llm,
        browser=browser,
        workspace=e_temp,
        judge=False,
        use_vision=False,
    )
    try:
        history = await agent.run(max_steps=max_steps)
    finally:
        for close_fn in ("stop", "close"):
            fn = getattr(browser, close_fn, None)
            if callable(fn):
                try:
                    res = fn()
                    if asyncio.iscoroutine(res):
                        await res
                except Exception:
                    pass
                break

    final_text = ""
    if hasattr(history, "final_result") and callable(history.final_result):
        final_text = str(history.final_result() or "").strip()
    if not final_text and hasattr(history, "extracted_content") and callable(history.extracted_content):
        parts = history.extracted_content() or []
        final_text = "\n".join(str(p) for p in parts if p).strip()

    citations: list[dict[str, str]] = []
    seen: set[str] = set()
    urls: list[str] = []
    if hasattr(history, "urls") and callable(history.urls):
        urls = [str(u) for u in (history.urls() or []) if u]
    for u in urls:
        if u.startswith(("http://", "https://")) and u not in seen:
            seen.add(u)
            citations.append({"index": str(len(citations) + 1), "title": u[:60], "url": u})
            if len(citations) >= 6:
                break

    return final_text, citations


def run_browser_use_agent(
    task: str,
    chat_backend_url: str,
    max_steps: int = 8,
) -> tuple[str, list[dict[str, str]]]:
    """Run autonomous headless Chrome via browser-use driven by local Strata Qwen4."""
    clean_task = task.strip()
    if clean_task.lower().startswith("/browse "):
        clean_task = clean_task[8:].strip()
    if not clean_task:
        return "", []
    return asyncio.run(_run_browser_use_async(clean_task, chat_backend_url, max_steps=max_steps))
