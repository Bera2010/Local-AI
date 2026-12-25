"""
title: Default Office Tool & 128K Context Guard
author: Local AI Workspace
version: 1.5.0
description: Auto-enables Office Files, Web Search, Image Create/Edit, and Code Interpreter for regular chat, strictly scopes PC System Control + Tool Approval ('ask') to Admin Control preset only, and guards the 128K context ceiling.
"""


def _extract_text(msg: dict) -> str:
    c = msg.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = []
        for part in c:
            if isinstance(part, dict) and part.get("type") == "text":
                parts.append(part.get("text") or "")
        return "\n".join(parts)
    return str(c or "")


def _msg_char_len(msg: dict) -> int:
    return len(_extract_text(msg))


class Filter:
    MAX_SAFE_CHARS = 370000  # ~112K Qwen4 tokens, emergency safety net behind 90K native LLM compaction

    def inlet(self, body: dict, __user__: dict = None, __metadata__: dict = None) -> dict:
        model_id = str(body.get("model") or "")
        is_admin = isinstance(__user__, dict) and __user__.get("role") == "admin"
        tids = [t for t in (body.get("tool_ids") or []) if t != "pc_system_control"]

        if model_id == "qwen4-admin-control":
            if is_admin:
                tids.append("pc_system_control")
                # Always enforce interactive Approve / Reject confirmation on PC control preset
                params = dict(body.get("params") or {})
                params["tool_approval_mode"] = "ask"
                body["params"] = params
                if isinstance(__metadata__, dict):
                    meta_params = dict(__metadata__.get("params") or {})
                    meta_params["tool_approval_mode"] = "ask"
                    __metadata__["params"] = meta_params
            # Strictly disable web_search, image_generation, and code_interpreter on Admin Control preset
            features = dict(body.get("features") or {})
            features["web_search"] = False
            features["image_generation"] = False
            features["code_interpreter"] = False
            body["features"] = features
        else:
            if "office_files" not in tids:
                tids.append("office_files")
            # Always expose native search_web, fetch_url, generate_image (create + edit), and code_interpreter
            # With native function calling, Qwen4 only invokes each tool when the user's request actually needs it.
            features = dict(body.get("features") or {})
            features["web_search"] = True
            features["image_generation"] = True
            features["code_interpreter"] = True
            body["features"] = features

            # Surface attached image file URLs so Qwen4 can pass exact image_urls=[...] to generate_image for editing
            img_urls = []
            for m in body.get("messages") or []:
                c = m.get("content")
                if isinstance(c, list):
                    for part in c:
                        if isinstance(part, dict) and part.get("type") == "image_url":
                            u = (part.get("image_url") or {}).get("url") or ""
                            if u.startswith("/api/v1/files/") and u not in img_urls:
                                img_urls.append(u)
            for f in (body.get("files") or []) + ((__metadata__ or {}).get("files") or []):
                if isinstance(f, dict):
                    u = f.get("url") or ""
                    ct = str(f.get("content_type") or (f.get("file") or {}).get("meta", {}).get("content_type") or "")
                    if (f.get("type") == "image" or ct.startswith("image/")) and u.startswith("/api/v1/files/") and u not in img_urls:
                        img_urls.append(u)
            if img_urls:
                hint = (
                    "[IMAGE EDITING READY] The user has attached image(s) in this chat. "
                    "To edit/modify an attached image (e.g., add flowers, clean background, change style), "
                    f"call the `generate_image` tool with `image_urls={img_urls[-2:]}` and a detailed English editing prompt."
                )
                msgs = list(body.get("messages") or [])
                if msgs and msgs[0].get("role") == "system":
                    if "[IMAGE EDITING READY]" not in str(msgs[0].get("content") or ""):
                        msgs[0] = {**msgs[0], "content": f"{msgs[0].get('content', '')}\n\n{hint}".strip()}
                else:
                    msgs.insert(0, {"role": "system", "content": hint})
                body["messages"] = msgs

        body["tool_ids"] = tids
        return body

    def request(self, body: dict, __user__: dict = None) -> dict:
        msgs = body.get("messages")
        if not isinstance(msgs, list) or len(msgs) <= 2:
            return body

        total_chars = sum(_msg_char_len(m) for m in msgs)
        if total_chars <= self.MAX_SAFE_CHARS:
            return body

        sys_msgs = [m for m in msgs if m.get("role") == "system"]
        non_sys = [m for m in msgs if m.get("role") != "system"]
        if len(non_sys) <= 2:
            return body

        budget = self.MAX_SAFE_CHARS - sum(_msg_char_len(m) for m in sys_msgs) - 2000
        if budget < 4000:
            budget = 4000

        kept_tail = []
        used = 0
        for m in reversed(non_sys):
            mlen = _msg_char_len(m)
            if kept_tail and used + mlen > budget:
                break
            kept_tail.append(m)
            used += mlen
        kept_tail.reverse()

        dropped = non_sys[: len(non_sys) - len(kept_tail)]
        if dropped:
            snippets = []
            for idx, dm in enumerate(dropped[:6], 1):
                if dm.get("role") == "user":
                    txt = _extract_text(dm).strip().replace("\n", " ")
                    if txt:
                        snippets.append(f"Turn {idx}: {txt[:280]}")
            notes = " | ".join(snippets)
            pin = {
                "role": "system",
                "content": (
                    f"[CONTEXT GUARD: {len(dropped)} older messages trimmed to fit 128K window. "
                    f"Key earlier user notes: {notes}]"
                ),
            }
            body["messages"] = [*sys_msgs, pin, *kept_tail]
        return body
