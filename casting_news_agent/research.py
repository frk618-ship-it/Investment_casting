"""Journal papers and preprints on investment casting technology.

Sources: OpenAlex (scholarly works index, free, no key required), the arXiv API,
and journal RSS feeds (e.g. ScienceDirect). "Casting" alone is a generic word (films are
cast, weather is nowcast), so a paper is kept only when its title/abstract is clearly about
investment casting, its moulds and cores, directional solidification, or the casting of
superalloys and titanium; it is then grouped by process topic.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Callable
from urllib.parse import quote, urlencode

import feedparser

from .config import ResearchSettings
from .processing import _contains, normalize_title
from .sources import Fetcher, _entry_datetime, http_fetch, strip_html

log = logging.getLogger(__name__)

GENERAL_TOPIC = "其他精鑄研究"
DRONE_TOPIC = "無人機應用"  # matched by about_drones(), not by the keywords in the config

# Title phrases that name the process, the mould, the core or the solidification route as the subject.
STRONG_TERMS = [
    "investment casting", "investment castings", "investment cast", "investment-cast", "investment-casting", "lost-wax", "lost wax",
    "ceramic shell mould", "ceramic shell mold", "ceramic shell", "shell mould", "shell mold", "shell moulds", "shell molds",
    "wax pattern", "wax patterns", "pattern wax",
    "熔模", "失蠟", "失蜡", "脫蠟", "脱蜡", "精密鑄造", "精密铸造", "精密鋳造", "ロストワックス", "정밀주조",
]
# The alloys an investment caster pours.
ALLOY = (r"(?<![a-z])(?:superalloys?|cmsx-?\d*|ren[eé] ?[n\d]\w*|inconel|in-?(?:718|713\w*|738\w*|792|939|100)|mar-?m\w*|(?:nickel|ni|cobalt|co)[- ]based(?: \w+){0,2} alloys?|"
         r"titanium alloys?|ti-?6al-?4v|ti64|tial\w*|ti ?2 ?alnb|titanium aluminides?|γ-tial|cobalt[- ]chrom\w*|co-?cr(?:-?mo)?|高溫合金|高温合金|超合金|鈦合金|钛合金)")
# Casting and solidification words that place such an alloy in the foundry.
CASTING = (r"(?:(?<!tape )(?<!slip )(?<!spin )\bcast(?:ing|ings|ability)?\b|as-cast|foundry|mould filling|mold filling|pouring|directional(?:ly)?[- ]solidif\w+|bridgman|"
           r"vacuum induction melt\w*|鑄造|铸造|定向凝固|鋳造)")
CORE_PATTERNS = [
    re.compile(r"\b(?:investment|lost[- ]wax)[- ]cast\w*"),
    re.compile(r"\bceramic cores?\b(?=.{0,400}?(?:blade|airfoil|casting|superalloy|leach))", re.S),
    re.compile(r"(?:陶瓷型芯|陶芯)"),
]
ALLOY_RE = re.compile(ALLOY)
CASTING_RE = re.compile(CASTING)
# Defects and grain control that only make sense in directionally solidified / single-crystal castings.
SOLIDIFICATION_RE = re.compile(r"\b(?:stray grains?|freckles?|grain selector|single[- ]crystal (?:nickel|superalloy|turbine|blade|casting)\w*|directional(?:ly)?[- ]solidif\w+)|定向凝固|單晶高溫|单晶高温")
# Other fields that share the words: dentistry's laboratory casts are kept only when the title says so,
# and wrought / welded / printed alloy studies that merely compare with an as-cast sample are "related" at most.
# Castings for drones (the site's drone topic). Small turbojets / turbofans count because they power
# larger drones; plain "turbojet" does not (French papers use it for any airliner engine).
DRONE_RE = re.compile(r"\b(?:drones?|uavs?|uass?|quad(?:copter|rotor)s?|multi[- ]?(?:rotor|copter)s?|evtols?|unmanned (?:aer\w+|air\w*))\b|[无無]人[机機]|ドローン")
SMALL_ENGINE_RE = re.compile(r"\b(?:micro|small|miniature)[- ]?(?:\w+ )?turbo[- ]?(?:jet|fan|shaft|prop)s?\b")
METAL = r"(?:alumini?um|magnesium|titanium|superalloys?|inconel|nickel|steel|metal(?:lic|s)?|alloys?|a[23]\d\d|a[zl]\d\d\w*|turbine|合金|[铝鋁镁鎂钛鈦])"
CAST = r"(?:(?<!tape )(?<!slip )(?<!pre-)\b(?:cast|castings?|foundry)\b|[铸鑄]造|鋳造|熔模|виливк)"
METAL_CASTING_RE = re.compile(rf"{METAL}.{{0,60}}?{CAST}|{CAST}.{{0,60}}?{METAL}", re.S)
METAL_AM_RE = re.compile(r"\b(?:metal additive|laser powder bed|selective laser melting|electron beam melting|lpbf|binder jet\w*)\b")
# Drones used as a tool (inspecting lines, working in a foundry) and munitions are not drone parts.
NOT_DRONE_PART = re.compile(r"transmission lines?|power lines?|inspection|remote sensing|warhead|munition|shell cases?|lethal|explosive|kamikaze|robots?\b")
OTHER_CONTEXT = [
    "tape casting", "slip casting", "spin casting", "solution casting", "casting solution", "drop casting", "nowcasting", "forecasting", "podcast",
    "broadcast", "concrete", "plaster cast", "quantum", "photovoltaic", "perovskite",
]
NOT_A_PAPER = re.compile(r"^(?:decision letter|review for|author response|reply to|response to|erratum|corrigendum|retraction)\b", re.I)
NON_PAPER_TYPES = {"peer-review", "paratext", "erratum", "retraction", "editorial"}


@dataclass
class Paper:
    title: str
    link: str
    published: datetime | None
    venue: str = ""
    authors: list[str] = field(default_factory=list)
    abstract: str = ""
    doi: str = ""
    source: str = ""          # OpenAlex / arXiv / feed name
    topics: list[str] = field(default_factory=list)
    id: str = ""
    summary: str = ""         # filled by the optional LLM digest
    importance: int = 0
    title_zh: str = ""        # Traditional Chinese display text (see translate.py)
    abstract_zh: str = ""
    tier: str = ""            # "core" or "related" (see relevance); "" in records made before tiers

    @property
    def text(self) -> str:
        return f"{self.title}\n{self.abstract}"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "link": self.link,
            "published": self.published.isoformat() if self.published else None,
            "venue": self.venue,
            "authors": self.authors,
            "abstract": self.abstract,
            "doi": self.doi,
            "source": self.source,
            "topics": self.topics,
            "summary": self.summary,
            "importance": self.importance,
            "title_zh": self.title_zh,
            "abstract_zh": self.abstract_zh,
            "tier": self.tier,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Paper":
        return cls(
            title=d["title"],
            link=d.get("link", ""),
            published=datetime.fromisoformat(d["published"]) if d.get("published") else None,
            venue=d.get("venue", ""),
            authors=list(d.get("authors", [])),
            abstract=d.get("abstract", ""),
            doi=d.get("doi", ""),
            source=d.get("source", ""),
            topics=list(d.get("topics", [])),
            id=d.get("id", ""),
            summary=d.get("summary", ""),
            importance=int(d.get("importance", 0)),
            title_zh=d.get("title_zh", ""),
            abstract_zh=d.get("abstract_zh", ""),
            tier=d.get("tier", ""),
        )


def paper_id(p: Paper) -> str:
    key = p.doi.lower() if p.doi else normalize_title(p.title)
    return "p-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


# Repository uploads that are advertising (market reports, sourcing guides), and jewellery or craft history
OFF_TOPIC = re.compile(r"\bmarket\b.*\b20\d\d\b|sourcing guide|jewel|zargarlik|\bancient\b", re.I)


def _match(low: str, term: str) -> bool:
    """Like processing._contains, but English words of 4+ letters also match with endings
    (powder -> powders, alloy -> alloyed, target -> targets); short acronyms stay exact (ITO, HIP, SPS)."""
    t = term.lower()
    if t.isascii() and len(t) >= 4 and re.fullmatch(r"[a-z0-9 .&-]+", t):
        return re.search(rf"(?<![a-z0-9]){re.escape(t)}", low) is not None
    return _contains(low, t)


def about_drones(text: str) -> bool:
    """True when the text is about drones or the small jet engines that power them."""
    low = text.lower()
    if "ultrasonic" in low and not re.search(r"drone|unmanned|无人|無人", low):
        return False  # "UAV" also abbreviates ultrasonic-assisted vibration, a melt treatment
    return bool(DRONE_RE.search(low) or SMALL_ENGINE_RE.search(low))


def _drone_relevance(p: Paper) -> str:
    """Papers on making metal parts for drones: "core" when casting is in the title, "related" when the
    title names a drone or engine whose part is cast, or the part is printed in metal (the route that competes with casting)."""
    title, text = p.title.lower(), p.text.lower()
    if not about_drones(text) or NOT_DRONE_PART.search(title):
        return ""
    if METAL_CASTING_RE.search(text):
        if re.search(CAST, title):
            return "core"
        return "related" if about_drones(title) or re.search(r"\bengines?\b", title) else ""
    return "related" if about_drones(title) and METAL_AM_RE.search(text) else ""


def relevance(p: Paper) -> str:
    """How closely the paper concerns investment casting: "core", "related" or "" (not relevant).

    core: the process itself, its wax, shell, core or solidification control, or the casting of
    superalloys / titanium alloys named in the title.
    related: a study of the alloys an investment caster pours, whose abstract involves casting them.
    Alloy studies with no casting step are neither. Metal parts for drones have their own, wider rule.
    """
    if NOT_A_PAPER.match(p.title.strip()) or OFF_TOPIC.search(p.title):
        return ""
    title = p.title.lower()
    if any(_match(title, t) for t in STRONG_TERMS):
        return "core"
    text = p.text.lower()
    if any(_match(title, w) for w in OTHER_CONTEXT):
        return ""
    if any(rx.search(text) for rx in CORE_PATTERNS):
        return "core"
    if ALLOY_RE.search(title) and (CASTING_RE.search(title) or SOLIDIFICATION_RE.search(title)):
        return "core"
    if ALLOY_RE.search(text) and SOLIDIFICATION_RE.search(text):
        return "core" if SOLIDIFICATION_RE.search(title) else "related"
    if ALLOY_RE.search(title) and CASTING_RE.search(text):
        return "related"
    return _drone_relevance(p)


def is_relevant(p: Paper) -> bool:
    return bool(relevance(p))


def classify_topics(p: Paper, topics: dict[str, list[str]]) -> list[str]:
    low = p.text.lower()
    found = [name for name, kws in topics.items()
             if (about_drones(low) if name == DRONE_TOPIC else any(_match(low, k) for k in kws))]
    return found or [GENERAL_TOPIC]


# ---------- OpenAlex ----------

def _abstract_from_index(index: dict | None) -> str:
    if not index:
        return ""
    words: list[tuple[int, str]] = [(pos, w) for w, positions in index.items() for pos in positions]
    return " ".join(w for _, w in sorted(words))


def openalex_url(query: str, since: date, per_page: int, mailto: str = "", api_key: str = "") -> str:
    # title_and_abstract.search skips full-text-only matches, which are mostly papers that merely cite a casting.
    q = query.replace(",", " ")
    params = {
        "filter": f"title_and_abstract.search:{q},from_publication_date:{since.isoformat()}",
        "sort": "publication_date:desc",
        "per-page": str(per_page),
    }
    if mailto:
        params["mailto"] = mailto
    if api_key:
        params["api_key"] = api_key
    return "https://api.openalex.org/works?" + urlencode(params)


def parse_openalex(data: bytes) -> list[Paper]:
    out = []
    for w in json.loads(data).get("results", []):
        title = strip_html(w.get("display_name") or w.get("title") or "")
        if not title or w.get("type") in NON_PAPER_TYPES:
            continue
        doi = (w.get("doi") or "").replace("https://doi.org/", "")
        loc = w.get("primary_location") or {}
        venue = ((loc.get("source") or {}).get("display_name")) or ""
        link = w.get("doi") or loc.get("landing_page_url") or w.get("id", "")
        published = None
        if w.get("publication_date"):
            published = datetime.fromisoformat(w["publication_date"]).replace(tzinfo=timezone.utc)
        authors = [a["author"]["display_name"] for a in w.get("authorships", []) if a.get("author", {}).get("display_name")]
        out.append(
            Paper(
                title=title,
                link=link,
                published=published,
                venue=venue,
                authors=authors,
                abstract=_abstract_from_index(w.get("abstract_inverted_index")),
                doi=doi,
                source="OpenAlex",
            )
        )
    return out


# ---------- arXiv ----------

def arxiv_url(queries: str | list[str], max_results: int) -> str:
    """One arXiv API call for all terms (OR-ed): arXiv rate-limits back-to-back requests."""
    terms = [queries] if isinstance(queries, str) else queries
    q = " OR ".join(f'abs:"{t}"' if " " in t else f"abs:{t}" for t in terms)
    return (
        "https://export.arxiv.org/api/query?search_query=" + quote(q)
        + f"&sortBy=submittedDate&sortOrder=descending&max_results={max_results}"
    )


def parse_feed_papers(data: bytes, source: str) -> list[Paper]:
    """arXiv Atom or a journal RSS feed."""
    feed = feedparser.parse(data)
    out = []
    for e in feed.entries:
        title = strip_html(e.get("title", ""))
        link = e.get("link", "")
        if not title or not link:
            continue
        authors = [a.get("name", "") for a in e.get("authors", []) if a.get("name")]
        doi = e.get("arxiv_doi", "") or e.get("prism_doi", "") or e.get("dc_identifier", "").replace("doi:", "")
        out.append(
            Paper(
                title=re.sub(r"\s+", " ", title),
                link=link,
                published=_entry_datetime(e),
                venue=e.get("prism_publicationname", "") or ("arXiv" if source == "arXiv" else source),
                authors=authors,
                abstract=strip_html(e.get("summary", "")),
                doi=doi if doi.startswith("10.") else "",
                source=source,
            )
        )
    return out


# ---------- collect ----------

DRONE_SOURCE = "OpenAlex 無人機"
ARXIV_DELAY = 5.0  # arXiv asks clients to wait a few seconds between API calls


def _slow_fetch(url: str) -> bytes:
    return http_fetch(url, timeout=60)


def collect_papers(
    rs: ResearchSettings,
    fetch: Fetcher = _slow_fetch,
    *,
    now: datetime | None = None,
    sleep: Callable[[float], None] = time.sleep,
    stats: list[dict] | None = None,
) -> list[Paper]:
    """Fetch every source and keep the relevant, recent papers. When `stats` is given, one
    {source, url, fetched, relevant, error} record per source is appended to it."""
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=rs.days)).date()
    drone_since = (now - timedelta(days=max(rs.drone_days, rs.days))).date()
    jobs: list[tuple[str, str]] = []
    if rs.openalex:
        mailto = rs.mailto or os.environ.get("OPENALEX_MAILTO", "")
        api_key = os.environ.get("OPENALEX_API_KEY", "")
        jobs += [(openalex_url(q, since, rs.per_query, mailto, api_key), "OpenAlex") for q in rs.queries]
        # Few papers exist on drone castings, so this topic looks back years; papers already reported are skipped later.
        jobs += [(openalex_url(q, drone_since, 100, mailto, api_key), DRONE_SOURCE) for q in rs.drone_queries]
    if rs.arxiv:
        jobs.append((arxiv_url(rs.arxiv_queries or rs.queries[:3], rs.per_query), "arXiv"))
    jobs += [(f["url"], f.get("name", "journal")) for f in rs.feeds]

    raw: list[Paper] = []
    for i, (url, source) in enumerate(jobs):
        if i:
            delay = max(rs.request_delay, ARXIV_DELAY) if source == "arXiv" else rs.request_delay
            if delay:
                sleep(delay)
        attempts = 2 if source == "arXiv" else 1  # arXiv often answers 429 / times out once
        got = None
        for attempt in range(attempts):
            try:
                data = fetch(url)
                got = parse_openalex(data) if source in ("OpenAlex", DRONE_SOURCE) else parse_feed_papers(data, source)
                break
            except Exception as exc:  # one failing source must not stop the run
                if attempt + 1 < attempts:
                    log.info("paper source retry (%s): %s", source, exc)
                    sleep(15)
                else:
                    log.warning("paper source failed (%s %s): %s", source, url[:80], exc)
                    if stats is not None:
                        stats.append({"source": source, "url": url, "fetched": None, "relevant": 0, "error": str(exc)[:120]})
        if got is None:
            continue
        if source == DRONE_SOURCE:  # the longer period applies to papers on drones only
            got = [p for p in got if about_drones(p.text)]
        start = drone_since if source == DRONE_SOURCE else since
        relevant = sum(1 for p in got if not (p.published and p.published.date() < start) and is_relevant(p))
        log.info("%-10s %3d papers, %2d relevant  %s", source, len(got), relevant, url[:90])
        if stats is not None:
            stats.append({"source": source, "url": url, "fetched": len(got), "relevant": relevant, "error": ""})
        raw.extend(got)
    return process_papers(raw, rs, since, drone_since)


def process_papers(papers: list[Paper], rs: ResearchSettings, since: date, drone_since: date | None = None) -> list[Paper]:
    kept: list[Paper] = []
    by_doi: dict[str, Paper] = {}
    by_title: dict[str, Paper] = {}
    for p in papers:
        start = drone_since if drone_since and about_drones(p.text) else since
        if p.published and p.published.date() < start:
            continue
        if not is_relevant(p):
            continue
        title_key = normalize_title(p.title)
        existing = (by_doi.get(p.doi.lower()) if p.doi else None) or by_title.get(title_key)
        if existing:
            # Same paper from two sources: keep the richer record.
            if len(p.abstract) > len(existing.abstract):
                existing.abstract = p.abstract
            existing.venue = existing.venue or p.venue
            existing.doi = existing.doi or p.doi
            continue
        p.id = paper_id(p)
        p.tier = relevance(p)
        p.topics = classify_topics(p, rs.topics)
        kept.append(p)
        by_title[title_key] = p
        if p.doi:
            by_doi[p.doi.lower()] = p
    return sorted(kept, key=lambda p: p.published or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
