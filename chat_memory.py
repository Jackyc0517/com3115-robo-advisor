"""Local SQLite chat storage. The default database lives under git-ignored outputs/."""
from collections import Counter
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import time
from uuid import uuid4

RECENT_TURNS = 3
DISPLAY_TURNS = 12
DISPLAY_BYTES = 16 * 1024 * 1024
_STOP = frozenset("a an and are as at be by can for from how i in is it my of on or our that the this to was what with would you your".split())


def words(text):
    return [w for w in re.findall(r"[a-z0-9]+(?:[.%][0-9]+)?|[\u3400-\u9fff]", text.casefold()) if w not in _STOP]


def _chinese_terms(text):
    # SQLite's unicode61 groups a continuous CJK passage as one token.
    return {run[i:i + 2] for run in re.findall(r"[\u3400-\u9fff]+", text)
            for i in range(max(1, len(run) - 1))}


def rolling_summary(previous, question, answer):
    """Extract complete, distinct sentences using frequency, numeric evidence and recency."""
    answer = re.sub(r"```[\s\S]*?```", "", answer)
    sentences = [s.strip(" \t#*-") for s in re.split(r"(?<=[.!?。！？])\s+|(?<=[。！？])|\n+", previous + "\n" + question + "\n" + answer)]
    candidates = list(dict.fromkeys(s for s in sentences if s and len(s) <= 1200 and words(s)))
    if not candidates:
        return previous
    tokens = [set(words(s)) for s in candidates]
    counts = Counter(word for items in tokens for word in items)
    scores = [sum(math.log1p(counts[w]) for w in bag) / math.sqrt(len(bag))
              + 1.2 * any(ch.isdigit() for ch in s) + 1.2 * (i + 1) / len(tokens)
              for i, (s, bag) in enumerate(zip(candidates, tokens))]
    chosen = []
    remaining = list(range(len(candidates)))
    size = 0
    while remaining and len(chosen) < 7:
        def score(i):
            overlap = max((len(tokens[i] & tokens[j]) / len(tokens[i] | tokens[j]) for j in chosen), default=0)
            return scores[i] * (1 - .85 * overlap)
        best = max(remaining, key=score)
        remaining.remove(best)
        if size + len(candidates[best]) <= 1600:
            chosen.append(best)
            size += len(candidates[best]) + 1
    return "\n".join(candidates[i] for i in sorted(chosen))


@contextmanager
def database():
    path = Path(os.environ.get("COM3115_CHAT_DB") or Path(__file__).parent / "outputs" / "workbench-memory.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=12, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, touched REAL NOT NULL,
                summary TEXT NOT NULL DEFAULT '', summarized_seq INTEGER NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS conversation_owner ON conversations(owner, touched DESC);
            CREATE TABLE IF NOT EXISTS turns (
                seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, conversation TEXT NOT NULL,
                question TEXT NOT NULL, answer TEXT NOT NULL, images TEXT NOT NULL, modules TEXT NOT NULL,
                chart TEXT NOT NULL, suggestions TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS turn_conversation ON turns(conversation, seq);
            CREATE TABLE IF NOT EXISTS requests (
                owner TEXT NOT NULL, id TEXT NOT NULL, action TEXT NOT NULL, conversation TEXT NOT NULL,
                signature TEXT NOT NULL, status TEXT NOT NULL, token TEXT NOT NULL, started REAL NOT NULL,
                PRIMARY KEY(owner,id));
            CREATE INDEX IF NOT EXISTS request_pending ON requests(conversation,status,started);
            CREATE VIRTUAL TABLE IF NOT EXISTS memories USING fts5(id UNINDEXED, owner UNINDEXED, text);
        """)
        yield db
    finally:
        db.close()


@contextmanager
def write(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def conversation(db, owner, identifier):
    row = db.execute("SELECT * FROM conversations WHERE id=? AND owner=?", (identifier, owner)).fetchone()
    if row is None:
        raise ValueError("This conversation is unavailable.")
    return row


def new_conversation(db, owner):
    identifier = str(uuid4())
    db.execute("INSERT INTO conversations(id,owner,title,touched) VALUES(?,?,?,?)",
               (identifier, owner, "New conversation", time.time()))
    return identifier


_PREFERENCE = re.compile(
    r"^(?:i (?:generally |usually )?prefer\b|(?:please )?remember that\b|"
    r"我(?:个人|通常|更)?(?:偏好|喜欢)|(?:请)?记住[：:，,\s]*(?:我|以后|今后))", re.IGNORECASE
)


def remember(db, owner, text):
    if not db.execute("SELECT 1 FROM memories WHERE owner=? AND text=?", (owner, text)).fetchone():
        db.execute("INSERT INTO memories(id,owner,text) VALUES(?,?,?)", (str(uuid4()), owner, text))


def remember_stated_preferences(db, owner, question):
    """Retain preferences the user states in chat, using their own words."""
    for part in re.split(r"(?<=[.!?])\s+|(?<=[。！？])|\n+", question):
        text = part.strip()
        if len(text) <= 500 and _PREFERENCE.match(text) and not text.endswith(("?", "？")):
            remember(db, owner, text)


def memories(db, owner, query=None):
    if query is None:
        rows = db.execute("SELECT id,text FROM memories WHERE owner=? ORDER BY rowid DESC", (owner,))
    else:
        terms = list(dict.fromkeys(words(query)))[:20]
        matches = []
        if terms:
            expression = " OR ".join('"' + term + '"' for term in terms)
            matches = db.execute("SELECT id,text FROM memories WHERE memories MATCH ? AND owner=? "
                                 "ORDER BY bm25(memories) LIMIT 6", (expression, owner)).fetchall()
        chinese = _chinese_terms(query)
        if chinese:
            local = db.execute("SELECT id,text FROM memories WHERE owner=? ORDER BY rowid DESC", (owner,)).fetchall()
            scored = [(len(chinese & _chinese_terms(row["text"])), row) for row in local]
            matches = [row for score, row in sorted(scored, key=lambda item: -item[0]) if score][:6] + matches
        # Short general questions can still use the most recently saved preferences.
        recent = db.execute("SELECT id,text FROM memories WHERE owner=? ORDER BY rowid DESC LIMIT 4", (owner,))
        rows = list({row["id"]: row for row in [*matches, *recent]}.values())[:6]
    return [dict(row) for row in rows]


def _turn(row):
    attachments = json.loads(row["images"])
    if isinstance(attachments, list):
        attachments = {"images": attachments, "imageSelections": []}
    return {"id": row["id"], "question": row["question"], "answer": row["answer"], **attachments,
            **{k: json.loads(row[k]) for k in ("modules", "chart", "suggestions")}}


def history(db, cid, recent=False):
    sql = "SELECT * FROM turns WHERE conversation=? ORDER BY seq "
    rows = db.execute(sql + ("DESC LIMIT ?" if recent else "ASC"), (cid, RECENT_TURNS) if recent else (cid,)).fetchall()
    return [_turn(row) for row in (reversed(rows) if recent else rows)]


def history_through(db, cid, turn_id):
    """Reconstruct the chronological exchange leading up to a suggestion's source turn."""
    source = db.execute("SELECT seq FROM turns WHERE conversation=? AND id=?", (cid, turn_id)).fetchone()
    if not source:
        raise ValueError("This follow-up is unavailable in the selected conversation.")
    rows = db.execute("SELECT * FROM turns WHERE conversation=? AND seq<=? ORDER BY seq DESC LIMIT ?",
                      (cid, source["seq"], RECENT_TURNS)).fetchall()
    return [_turn(row) for row in reversed(rows)]


def history_page(db, cid, before=0):
    """Read one chronological display page. A cursor of zero means the latest page."""
    clause = " AND seq < ?" if before else ""
    params = (cid, before, DISPLAY_TURNS) if before else (cid, DISPLAY_TURNS)
    rows = db.execute("SELECT * FROM turns WHERE conversation=?" + clause + " ORDER BY seq DESC LIMIT ?", params)
    turns, used, first_seq = [], 2, None
    for row in rows:
        if turns and used + len(row["images"]) - 2 > DISPLAY_BYTES:
            break
        turn = _turn(row)
        # JSON's ASCII escaping is a conservative byte measure for Unicode and data URLs alike.
        size = len(json.dumps(turn)) + (2 if turns else 0)
        if turns and used + size > DISPLAY_BYTES:
            break
        turns.append(turn)
        used += size
        first_seq = row["seq"]
    earlier = first_seq if first_seq and db.execute(
        "SELECT 1 FROM turns WHERE conversation=? AND seq<? LIMIT 1", (cid, first_seq)).fetchone() else None
    return list(reversed(turns)), earlier


def module_evidence(db, cid, query):
    """Find relevant earlier module snapshots even after several text-only follow-ups."""
    wanted = set(words(query))
    rows = db.execute("SELECT question,modules FROM turns WHERE conversation=? AND modules!='[]' ORDER BY seq DESC",
                      (cid,))
    ranked = []
    seen = set()
    for age, row in enumerate(rows):
        modules = json.loads(row["modules"])
        identity = row["modules"]
        if identity in seen:
            continue
        seen.add(identity)
        names = " ".join(" ".join(str(m.get(k, "")) for k in ("tab", "region", "label")) for m in modules)
        overlap = len(wanted & set(words(names.replace("_", " "))))
        score = 3 * overlap + len(wanted & set(words(row["question"])))
        ranked.append((score, -age, modules))
    ranked.sort(key=lambda item: item[:2], reverse=True)
    return [modules for _, _, modules in ranked[:3]]


def store_turn(db, cid, question, answer, images, image_selections, modules, chart, suggestions):
    attachments = {"images": images, "imageSelections": image_selections}
    db.execute("INSERT INTO turns(id,conversation,question,answer,images,modules,chart,suggestions) VALUES(?,?,?,?,?,?,?,?)",
               (str(uuid4()), cid, question, answer, *(json.dumps(x, ensure_ascii=False, allow_nan=False)
                                                      for x in (attachments, modules, chart, suggestions))))
    row = db.execute("SELECT title,summary,summarized_seq FROM conversations WHERE id=?", (cid,)).fetchone()
    summary, through = row["summary"], row["summarized_seq"]
    outside = db.execute("SELECT seq,question,answer FROM turns WHERE conversation=? AND seq>? AND seq NOT IN "
                         "(SELECT seq FROM turns WHERE conversation=? ORDER BY seq DESC LIMIT ?) ORDER BY seq",
                         (cid, through, cid, RECENT_TURNS))
    for turn in outside:
        summary = rolling_summary(summary, turn["question"], turn["answer"])
        through = turn["seq"]
    title = " ".join(question.split())[:72] if row["title"] == "New conversation" else row["title"]
    db.execute("UPDATE conversations SET title=?,summary=?,summarized_seq=?,touched=? WHERE id=?",
               (title, summary, through, time.time(), cid))
