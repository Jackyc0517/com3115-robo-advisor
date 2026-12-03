"""Durable, browser-owner-scoped workbench conversations and on-demand AI replies."""
import hashlib
import json
import math
import re
import sqlite3
import time
from uuid import UUID, uuid4

import chat_memory as store
from ai_insights import InsightError, _image_blocks
from assistant_settings import ask_in_session

_FENCE = re.compile(r"^```(echarts)\s*\n(.*?)^```[ \t\r]*$", re.MULTILINE | re.DOTALL | re.IGNORECASE)
_OPEN_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})([^\n]*)", re.MULTILINE)
_RAW_SUGGESTIONS = re.compile(r'\{\s*"suggestions"\s*:', re.IGNORECASE)
_EXAMPLE = re.compile(r"(?:\bexample\b|\bschema\b|\bcode sample\b|示例|样例|示范)(?:\s*$|[^\n]{0,160}[:：]\s*$)", re.IGNORECASE)
_PENDING_SECONDS = 180


def _label(value, limit=120):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise ValueError("Invalid chart label.")
    if re.search(r"[<>]|(?:javascript:|https?://|data:)", value, re.I):
        raise ValueError("Unsupported chart label.")
    return value.strip()


def _keys(value, allowed):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ValueError("Unsupported chart configuration.")
    return value


def _number(value):
    if type(value) not in (int, float) or abs(value) > 1e18 or not math.isfinite(value):
        raise ValueError("Invalid chart value.")
    return value


def _chart(option):
    _keys(option, ["title", "xAxis", "yAxis", "series", "legend", "tooltip"])
    result = {}
    if "title" in option:
        title = _keys(option["title"], ["text"])
        result["title"] = {"text": _label(title.get("text"))}
    for prop in ("legend", "tooltip"):
        if prop in option:
            if type(option[prop]) is not bool and option[prop] != {}:
                raise ValueError("Unsupported chart control.")
            result[prop] = option[prop]
    series = option.get("series")
    if not isinstance(series, list) or not 1 <= len(series) <= 10:
        raise ValueError("Invalid chart series.")
    pie = isinstance(series[0], dict) and series[0].get("type") == "pie"
    categories = []
    if pie:
        if "xAxis" in option or "yAxis" in option or len(series) != 1:
            raise ValueError("Invalid pie chart.")
    else:
        x = _keys(option.get("xAxis"), ["type", "data"])
        y = _keys(option.get("yAxis"), ["type", "name"])
        categories = x.get("data")
        if x.get("type") != "category" or y.get("type") != "value" or not isinstance(categories, list) or not 1 <= len(categories) <= 300:
            raise ValueError("Invalid chart axes.")
        result["xAxis"] = {"type": "category", "data": [_label(v, 100) for v in categories]}
        result["yAxis"] = {"type": "value"}
        if "name" in y:
            result["yAxis"]["name"] = _label(y["name"])
    result["series"] = []
    for item in series:
        _keys(item, ["type", "name", "data"])
        kind, points = item.get("type"), item.get("data")
        if not isinstance(points, list) or not 1 <= len(points) <= 300:
            raise ValueError("Invalid chart data.")
        if pie:
            data = []
            for point in points:
                _keys(point, ["name", "value"])
                value = _number(point.get("value"))
                if value < 0:
                    raise ValueError("Invalid pie share.")
                data.append({"name": _label(point.get("name"), 100), "value": value})
        else:
            if kind not in ("line", "bar") or len(points) != len(categories):
                raise ValueError("Invalid chart series.")
            data = [None if value is None else _number(value) for value in points]
        item = {"type": kind, "data": data, **({"name": _label(item["name"])} if "name" in item else {})}
        result["series"].append(item)
    return result


def _markdown_fences(text):
    """Yield complete Markdown fences, keeping nested examples and unclosed code protected."""
    cursor = 0
    while opening := _OPEN_FENCE.search(text, cursor):
        marker, header = opening.groups()
        close_marker = re.escape(marker[0]) + "{" + str(len(marker)) + ",}"
        inline = re.search(r"[ \t]*" + close_marker + r"[ \t\r]*$", header)
        if inline:
            content = header[:inline.start()]
            end = opening.end()
        else:
            closing = re.compile(r"^ {0,3}" + close_marker + r"[ \t\r]*$", re.MULTILINE).search(text, opening.end())
            if not closing:
                yield opening.start(), len(text), "unclosed", ""
                return
            content, end = text[opening.start(2):closing.start()], closing.end()
        parts = re.match(r"[ \t]*([A-Za-z0-9_+-]+)?([\s\S]*)", content)
        yield opening.start(), end, (parts[1] or "").lower(), parts[2].strip()
        cursor = end


def _questions(value, labelled=False):
    if isinstance(value, dict) and len(value) == 1 and next(iter(value)).lower() == "suggestions":
        value = next(iter(value.values()))
    elif not labelled:
        return None
    if not isinstance(value, list) or not all(isinstance(s, str) and s.strip() for s in value):
        return None
    return [" ".join(s.split()) for s in value]


def _unique(items):
    seen, kept = set(), []
    for text in items:
        if not isinstance(text, str) or not text.strip() or len(text) > 180:
            continue
        identity = text.casefold()
        if identity not in seen:
            kept.append(text)
            seen.add(identity)
            if len(kept) == 4:
                break
    return kept


def _split_controls(markdown):
    """Only dedicated suggestion fences or exact trailing suggestion envelopes are protocol data."""
    if "suggestions" not in markdown.lower():
        return markdown, None
    parts = list(_markdown_fences(markdown))
    tail, controls = len(markdown.rstrip()), []
    while tail:
        # Consume a plain JSON trailer even when there are braces/quotes inside its strings.
        raw = next((m for m in reversed(list(_RAW_SUGGESTIONS.finditer(markdown, 0, tail)))
                    if not any(start <= m.start() < end for start, end, _, _ in parts)), None)
        if raw:
            prefix = markdown[:raw.start()]
            line = prefix.rsplit("\n", 1)[-1]
            standalone = not line.strip() and len(line.expandtabs()) <= 3
            follows_prose = line.rstrip().endswith((".", "!", "?", "。", "！", "？"))
            try:
                value = json.loads(markdown[raw.start():tail])
                questions = _questions(value)
            except (ValueError, RecursionError):
                questions = None
            if questions is not None and (standalone or follows_prose) and not _EXAMPLE.search(prefix.rstrip()):
                controls.append((raw.start(), tail, questions))
                tail = len(prefix.rstrip())
                continue
        block = next((part for part in reversed(parts)
                      if part[0] < tail <= part[1] and not markdown[tail:part[1]].strip()), None)
        if block is None:
            break
        start, end, lang, body = block
        if lang not in ("", "json", "plain", "plaintext", "text", "suggestions") or _EXAMPLE.search(markdown[:start].rstrip()):
            break
        try:
            questions = _questions(json.loads(body), labelled=lang == "suggestions")
        except (ValueError, RecursionError):
            questions = None
        if questions is None:
            break
        controls.append((start, end, questions))
        tail = len(markdown[:start].rstrip())

    # A specifically labelled fence can also occur between two prose paragraphs.
    for start, end, lang, body in parts:
        if (lang == "suggestions" and not _EXAMPLE.search(markdown[:start].rstrip())
                and (start, end) not in {(a, b) for a, b, _ in controls}):
            try:
                questions = _questions(json.loads(body), labelled=True)
            except (ValueError, RecursionError):
                questions = None
            if questions is not None:
                controls.append((start, end, questions))
    if not controls:
        return markdown, None
    cursor, fragments, collected = 0, [], []
    for start, end, questions in sorted(controls):
        fragments.append(markdown[cursor:start])
        collected.extend(questions)
        cursor = end
    return ("".join(fragments) + markdown[cursor:]).strip(), _unique(collected)


def _fallback(modules, chart, question, answer):
    chinese = bool(re.search(r"[\u3400-\u9fff]", question or answer))
    if chart:
        return (["换一种图表展示这些数据。", "解释图中最大的差异。"] if chinese else
                ["Show the same data as another chart.", "Explain the largest difference."])
    if modules:
        return (["哪些数字支持这个结论？", "这个模块有哪些局限？"] if chinese else
                ["Which figures support this answer?", "Explain the main limitation of this module."])
    return (["哪些数字支持这个结论？", "接下来可以对比什么？"] if chinese else
            ["Which figures support this answer?", "What should I compare next?"])


_FALLBACK_SETS = {tuple(_fallback(module, chart, language, ""))
                  for module, chart in [(False, False), (True, False), (False, True)]
                  for language in ("English", "中文")}


def parse_reply(reply, modules=(), question=""):
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("The model returned an empty response.")
    answer, suggestions = _split_controls(reply)
    cursor, chart, parts = 0, None, []
    for start, end, lang, payload in _markdown_fences(answer):
        if lang != "echarts":
            continue
        parts.append(answer[cursor:start])
        try:
            option = _chart(json.loads(payload))
            chart = chart or option
            parts.append("```echarts\n" + json.dumps(option, ensure_ascii=False, separators=(",", ":")) + "\n```")
        except (ValueError, TypeError, RecursionError):
            parts.append("*The chart configuration could not be displayed.*")
        cursor = end
    answer = ("".join(parts) + answer[cursor:]).strip()
    if not answer:
        raise ValueError("The model returned no readable answer.")
    return answer, chart, suggestions or _fallback(modules, chart, question, answer)


def _repair_reply_format(db, owner, cid):
    """Upgrade this owner's historical replies once, before presentation or model recall."""
    convo = store.conversation(db, owner, cid)
    db.execute("CREATE TABLE IF NOT EXISTS reply_suggestions_v1 (conversation TEXT PRIMARY KEY)")
    if not db.execute("INSERT OR IGNORE INTO reply_suggestions_v1 VALUES(?)", (cid,)).rowcount:
        return
    candidates = db.execute("SELECT seq,answer,suggestions,question,chart!='null' AS has_chart,modules!='[]' AS has_modules "
                            "FROM turns WHERE conversation=? AND answer LIKE '%suggestions%' ORDER BY seq", (cid,)).fetchall()
    rebuild = False
    for row in candidates:
        clean, recovered = _split_controls(row["answer"])
        if recovered is None:
            continue
        saved = json.loads(row["suggestions"])
        fallback = _fallback(row["has_modules"], row["has_chart"], row["question"], clean)
        if tuple(saved) in _FALLBACK_SETS and recovered:
            saved = []
        combined = _unique([*recovered, *saved]) or fallback
        db.execute("UPDATE turns SET answer=?,suggestions=? WHERE conversation=? AND seq=?",
                   (clean, json.dumps(combined, ensure_ascii=False), cid, row["seq"]))
        rebuild |= row["seq"] <= convo["summarized_seq"]
    if rebuild:
        summary = ""
        for turn in db.execute("SELECT question,answer FROM turns WHERE conversation=? AND seq<=? ORDER BY seq",
                               (cid, convo["summarized_seq"])):
            summary = store.rolling_summary(summary, turn["question"], turn["answer"])
        db.execute("UPDATE conversations SET summary=? WHERE owner=? AND id=?", (summary, owner, cid))


def _uuid4(value):
    try:
        parsed = UUID(str(value))
    except (TypeError, ValueError):
        raise ValueError("A browser conversation identifier is missing.") from None
    if parsed.version != 4 or str(parsed) != str(value).lower():
        raise ValueError("Invalid browser conversation identifier.")
    return str(parsed)


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _public_content(value, secret):
    """Keep credentials out of saved text and structured dashboard attachments."""
    if isinstance(value, str):
        return value.replace(secret, "[redacted]") if secret else value
    if isinstance(value, list):
        return [_public_content(x, secret) for x in value]
    if isinstance(value, dict):
        private = {"apikey", "authorization", "password", "secret", "accesstoken", "refreshtoken", "cookie", "headers"}
        return {key: _public_content(item, secret) for key, item in value.items()
                if str(key).lower().replace("_", "").replace("-", "") not in private}
    return value


def _module_attachments(event, facts):
    # Trusted, resolved server picks also include the automatic module of a preset.
    # Raw browser snapshots never supply figures for stored evidence.
    trusted = facts.get("attached_modules")
    modules = trusted if isinstance(trusted, list) else (event.get("modules") or [])
    if not isinstance(modules, list) or len(modules) > 20:
        raise ValueError("Attach up to twenty dashboard modules.")
    by_module = {(m.get("tab"), m.get("region")): m.get("facts") for m in (trusted or []) if isinstance(m, dict)}
    selected = facts.get("selected_sections") or {}
    result = []
    for m in modules:
        if not isinstance(m, dict):
            raise ValueError("Invalid dashboard module.")
        item = {key: _label(m[key], 140) for key in ("tab", "region", "label") if m.get(key)}
        if not item.get("region"):
            raise ValueError("The attached module has no dashboard region.")
        evidence = by_module.get((item.get("tab"), item["region"]))
        if evidence is None and isinstance(selected, dict):
            evidence = selected.get(item["region"])
        if evidence is not None:
            item["facts"] = evidence
        result.append(item)
    return result


def _recalled_images(prior, current):
    # Share the most recent images that fit the same per-request limits as new uploads.
    def byte_size(url):
        encoded = url.split(",", 1)[1]
        return len(encoded) // 4 * 3 - (2 if encoded.endswith("==") else int(encoded.endswith("=")))
    count = len(current)
    size = sum(byte_size(url) for url in current)
    result = []
    for turn in reversed(prior):
        kept = []
        for url in reversed(turn["images"]):
            length = byte_size(url)
            if count < 6 and size + length <= 8 * 1024 ** 2:
                kept.append(url)
                count += 1
                size += length
        pair = (turn["question"], turn["answer"])
        result.append((*pair, list(reversed(kept))) if kept else pair)
    return list(reversed(result))


def _claim(db, owner, rid, action, cid, signature):
    prior = db.execute("SELECT * FROM requests WHERE owner=? AND id=?", (owner, rid)).fetchone()
    if prior:
        if prior["signature"] != signature or prior["action"] != action:
            raise ValueError("This request ID was already used for a different action.")
        if prior["status"] == "done":
            return None, prior["conversation"]
        if prior["status"] == "pending" and time.time() - prior["started"] < _PENDING_SECONDS:
            raise ValueError("Your previous request is still running.")
    if action == "send":
        db.execute("UPDATE requests SET status='expired' WHERE conversation=? AND action='send' AND status='pending' "
                   "AND started<=?", (cid, time.time() - _PENDING_SECONDS))
        if db.execute("SELECT 1 FROM requests WHERE conversation=? AND action='send' AND status='pending' LIMIT 1",
                      (cid,)).fetchone():
            raise ValueError("A reply is already being prepared for this conversation.")
    token = str(uuid4())
    db.execute("INSERT OR REPLACE INTO requests VALUES(?,?,?,?,?,'pending',?,?)",
               (owner, rid, action, cid, signature, token, time.time()))
    return token, cid


def _finish(db, owner, rid, token, status, cid):
    return db.execute("UPDATE requests SET status=?,conversation=? WHERE owner=? AND id=? AND token=? AND status='pending'",
                      (status, cid, owner, rid, token)).rowcount == 1


def _chart_for_followup(db, cid, selected):
    rows = db.execute("SELECT chart,answer FROM turns WHERE conversation=? AND chart!='null' ORDER BY seq DESC", (cid,))
    if not selected:
        row = rows.fetchone()
        return json.loads(row["chart"]) if row else None
    wanted = _chart(selected)
    # The view may rebuild optional legend/tooltip styling. Match the actual charted data.
    def content(option):
        return {key: value for key, value in option.items() if key not in ("legend", "tooltip")}
    for row in rows:
        for match in _FENCE.finditer(row["answer"]):
            if match[1].lower() == "echarts" and content(json.loads(match[2])) == content(wanted):
                return wanted
    raise ValueError("Select a chart from this conversation before editing it.")


def _send(db, owner, rid, cid, event, facts, ask, secret):
    question = event.get("question") or ""
    if not isinstance(question, str) or len(question) > 12000:
        raise ValueError("Enter a question of up to 12,000 characters.")
    question = _public_content(question.strip(), secret)
    images = event.get("images") or []
    _image_blocks(images, "openai")
    modules = _public_content(_module_attachments(event, facts), secret)
    image_selections = _public_content(facts.get("image_selections", []), secret) if images else []
    if not question and not (images or modules or event.get("chart")):
        raise ValueError("Enter a question or attach a dashboard module or image.")
    question = question or ("Explain the selected chart." if event.get("chart") else "Explain the attached material.")
    identity = {k: event.get(k) for k in ("modules", "imageSelections", "chart", "preset", "regions", "studyTools",
                                          "xRanges", "tab", "contextKey")}
    if event.get("followupTurnId") is not None:
        identity["followupTurnId"] = event["followupTurnId"]
    if event.get("preset") == "asset_experiment":
        identity["experimentRequestId"] = event.get("experimentRequestId")
    signature = _digest([cid, question, images, identity])
    with store.write(db):
        _repair_reply_format(db, owner, cid)
        convo = store.conversation(db, owner, cid)
        token, _ = _claim(db, owner, rid, "send", cid, signature)
        if not token:
            return cid
        source_id = event.get("followupTurnId")
        if source_id is not None:
            if not isinstance(source_id, str) or not source_id or len(source_id) > 100:
                raise ValueError("Invalid follow-up turn.")
            prior = store.history_through(db, cid, source_id)
            source = prior[-1]
            previous = source["chart"]
            related_modules = [t["modules"] for t in reversed(prior) if t["modules"]]
        else:
            prior = store.history(db, cid, recent=True)
            previous = _chart_for_followup(db, cid, event.get("chart"))
            related_modules = store.module_evidence(db, cid, question)
        context = {"rolling_summary": convo["summary"], "saved_memories": [m["text"] for m in store.memories(db, owner, question)],
                   "recent_module_attachments": related_modules,
                   "recent_image_selections": [t["imageSelections"] for t in prior if t["imageSelections"]],
                   "previous_chart": previous}
        if source_id is not None:
            context["followup_source"] = {key: source[key] for key in ("id", "question", "answer", "chart", "modules", "imageSelections")}
            context["followup_source"]["image_count"] = len(source["images"])
    try:
        reply = ask({**facts, "workbench_chat": context}, question, _recalled_images(prior, images),
                    **({"images": images} if images else {}))
        answer, chart, suggestions = parse_reply(_public_content(reply, secret), modules, question)
        with store.write(db):
            if not _finish(db, owner, rid, token, "done", cid):
                raise ValueError("This request was superseded by a retry.")
            store.store_turn(db, cid, question, answer, images, image_selections, modules, chart, suggestions)
            if source_id is None and not event.get("preset"):
                store.remember_stated_preferences(db, owner, question)
    except Exception:
        with store.write(db):
            _finish(db, owner, rid, token, "failed", cid)
        raise
    return cid


def _manage(db, owner, rid, cid, action, event):
    with store.write(db):
        if action == "init":
            row = db.execute("SELECT id FROM conversations WHERE owner=? ORDER BY (id=?) DESC,touched DESC LIMIT 1",
                             (owner, cid)).fetchone()
            return row["id"] if row else store.new_conversation(db, owner)
        if action == "open":
            return store.conversation(db, owner, cid)["id"]
        if action not in ("new", "remember", "forget"):
            raise ValueError("Unknown conversation action.")
        if action != "new":
            store.conversation(db, owner, cid)
        signature = _digest([action, cid if action != "new" else "", event.get("text"), event.get("turnId"), event.get("memoryId")])
        token, previous = _claim(db, owner, rid, action, cid, signature)
        if not token:
            return previous
        if action == "new":
            cid = store.new_conversation(db, owner)
        elif action == "remember":
            text = event.get("text")
            if not text and event.get("turnId"):
                turn = db.execute("SELECT answer FROM turns WHERE conversation=? AND id=?", (cid, event["turnId"])).fetchone()
                text = store.rolling_summary("", "", turn["answer"]) if turn else ""
            if not isinstance(text, str) or not text.strip() or len(text.strip()) > 2000:
                raise ValueError("Enter a memory of up to 2,000 characters.")
            text = text.strip()
            store.remember(db, owner, text)
        else:
            db.execute("DELETE FROM memories WHERE owner=? AND id=?", (owner, event.get("memoryId")))
        _finish(db, owner, rid, token, "done", cid)
        return cid


def handle_chat_event(state, event, facts=None, ask=None):
    """Process one explicit browser action. A failed send may retry the same request ID."""
    if not isinstance(event, dict):
        return
    rid = event.get("requestId")
    state["workbench_response"] = rid if isinstance(rid, str) else ""
    state["workbench_error"] = ""
    try:
        owner = _uuid4(event.get("ownerId"))
        action = event.get("action")
        existing = state.get("workbench_owner")
        if (existing and existing != owner) or (action != "init" and (not existing or not state.get("workbench_conversation"))):
            raise ValueError("Initialize this browser's workspace first.")
        if not isinstance(rid, str) or not rid.strip() or len(rid) > 160:
            raise ValueError("A valid request ID is required.")
        cid = event.get("conversationId") or state.get("workbench_conversation") or ""
        if not isinstance(cid, str):
            raise ValueError("Invalid conversation.")
        if action == "init":
            # A new or restored tab needs an owner-scoped acknowledgment even when storage is offline.
            state["workbench_owner"] = owner
            state["workbench_conversation"] = ""
        provider = state.get("ai_provider")
        secret = getattr(provider, "api_key", "") if provider else ""
        with store.database() as db:
            if action == "send":
                cid = _send(db, owner, rid, cid, event, facts or {}, ask or ask_in_session, secret)
            elif action == "history_page":
                store.conversation(db, owner, cid)
                cursor = event.get("cursor")
                bounds = state.get("workbench_history_bounds", [0])
                if (cid != state.get("workbench_conversation") or type(cursor) is not int
                        or not 0 <= cursor <= 2**63 - 1):
                    raise ValueError("This history page is unavailable.")
                if cursor in bounds:
                    state["workbench_history_bounds"] = bounds[:bounds.index(cursor) + 1]
                elif (bounds[-1] == 0 or cursor < bounds[-1]) and db.execute(
                    "SELECT 1 FROM turns WHERE conversation=? AND seq=? AND EXISTS "
                    "(SELECT 1 FROM turns WHERE conversation=? AND seq<?)", (cid, cursor, cid, cursor)).fetchone():
                    state["workbench_history_bounds"] = [*bounds, cursor]
                else:
                    raise ValueError("This history page is unavailable.")
            else:
                if action == "remember":
                    event = {**event, "text": _public_content(event.get("text"), secret)}
                cid = _manage(db, owner, rid, cid, action, event)
        if action in ("send", "new", "init", "open"):
            state.pop("workbench_history_bounds", None)
        state["workbench_owner"] = owner
        state["workbench_conversation"] = cid
    except (ValueError, InsightError) as error:
        state["workbench_error"] = str(error)
    except Exception:
        # Provider and storage exception messages may contain local paths or configuration.
        state["workbench_error"] = "The workspace could not complete this request. Please try again."


def workbench_view(state):
    """Public UI state. Credentials and provider configuration are never stored in chat records."""
    owner, cid = state.get("workbench_owner", ""), state.get("workbench_conversation", "")
    result = {"ownerId": owner, "conversationId": cid, "conversations": [], "history": [],
              "historyPage": {"earlier": None, "newer": None},
              "responseId": state.get("workbench_response", ""), "error": state.get("workbench_error", "")}
    if not owner or not cid:
        return result
    try:
        with store.database() as db:
            if state.get("workbench_reply_format_v1") != cid:
                with store.write(db):
                    _repair_reply_format(db, owner, cid)
                state["workbench_reply_format_v1"] = cid
            db.execute("BEGIN")
            store.conversation(db, owner, cid)
            conversations = [dict(row) for row in db.execute(
                "SELECT c.id,c.title FROM conversations AS c WHERE c.owner=? "
                "AND EXISTS (SELECT 1 FROM turns WHERE conversation=c.id) ORDER BY c.touched DESC", (owner,))]
            bounds = state.get("workbench_history_bounds", [0])
            history, earlier = store.history_page(db, cid, before=bounds[-1])
            result.update(conversations=conversations, history=history,
                          historyPage={"earlier": earlier, "newer": bounds[-2] if len(bounds) > 1 else None})
    except (sqlite3.Error, OSError, ValueError):
        result.update(conversationId="", error="The workspace could not load this conversation. Please try again.")
    return result
