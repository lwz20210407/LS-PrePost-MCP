"""I05 source-attributed local reference index. Indexed text is never executable."""

import csv
import errno
import functools
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import time
import uuid
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

from .keyword_documentation import KeywordField, KeywordWithoutFields, fieldless_review
from .knowledge_api import SOURCE_ID as API_EXAMPLES
from .knowledge_results import ReferenceResults

CATEGORIES = frozenset(("command", "api", "keyword", "user_guide", "recipe", "known_issue"))
PUBLIC_LICENSES = frozenset(("MIT", "Apache-2.0", "BSD-3-Clause", "CC0-1.0"))
REPOSITORY = Path(__file__).resolve().parents[2]
GLOSSARY = Path(__file__).with_name("data") / "search_glossary.json"
ENGLISH_STOPWORDS = frozenset((
    "a", "an", "the", "of", "to", "in", "on", "at", "for", "and", "or", "is", "are", "be", "it", "its",
    "how", "what", "which", "where", "why", "do", "does", "can", "i", "my", "with", "by", "from", "this", "that"))
SIBILANT_ENDINGS = ("s", "x", "z", "ch", "sh")
MAX_QUERY_CONCEPTS = 32
MAX_ENGLISH_PROSE_TERMS = 12
PROSE_STOPWORDS = ENGLISH_STOPWORDS | {
    "me", "we", "us", "you", "your", "our", "he", "she", "him", "her", "his", "they", "them", "their", "when",
}
API_TOKENIZATION = "identifier-parts-v2"


def _cleanup_owned_temp(path, original):
    """Retain the primary failure if a Windows reader still holds our temp file."""
    try:
        path.unlink(missing_ok=True)
    except OSError as cleanup_error:
        message = "Index temporary file could not be removed; retained at {}: {}".format(path, cleanup_error)
        logging.getLogger(__name__).warning(message)
        if original is not None:
            original.add_note(message)


def publish_index(partial, path):
    """Publish complete bytes without overwriting any concurrently created index."""
    try:
        os.link(partial, path)
        return
    except OSError as exc:
        unsupported = exc.errno in {errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP}
        unsupported = unsupported or getattr(exc, "winerror", None) in (1, 50)
        if os.name != "nt" or not unsupported:
            raise
    # Windows rename refuses an existing destination, unlike POSIX rename.
    # Keep the copy in the destination directory and close it before publication.
    staged = path.with_name(path.name + "." + uuid.uuid4().hex + ".publish")
    created = False
    original = None
    try:
        with partial.open("rb") as source, staged.open("xb") as destination:
            created = True
            shutil.copyfileobj(source, destination)
            destination.flush()
            os.fsync(destination.fileno())
        # Antivirus/indexers can briefly hold a non-delete-sharing read handle.
        # Total backoff is 1.15 s; no replacement and no retry of other failures.
        delays = (0.05, 0.1, 0.2, 0.4, 0.4)
        for attempt in range(len(delays) + 1):
            try:
                os.rename(staged, path)
                break
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in (5, 32) or attempt == len(delays):
                    raise
                time.sleep(delays[attempt])
        created = False  # The temporary name is no longer owned after rename.
    except BaseException as exc:
        original = exc
        raise
    finally:
        if created:
            _cleanup_owned_temp(staged, original)


@dataclass(frozen=True)
class Document:
    source_id: str
    category: str
    title: str
    text: str
    locator: str
    license: str
    visibility: str = "private"
    version: str = "unspecified"
    line_start: int = 1
    line_end: int = 1

    def __post_init__(self):
        if self.category not in CATEGORIES or self.visibility not in ("public", "private"):
            raise ValueError("Invalid knowledge category/visibility")
        if not all(isinstance(getattr(self, key), str) and getattr(self, key).strip()
                   for key in ("source_id", "title", "text", "locator", "license", "version")):
            raise ValueError("Knowledge records require text and explicit provenance")
        if self.visibility == "public" and self.license not in PUBLIC_LICENSES:
            raise ValueError("Uncleared/copyrighted references must remain private")
        if (type(self.line_start) is not int or type(self.line_end) is not int
                or not 1 <= self.line_start <= self.line_end):
            raise ValueError("Invalid source line range")


def terms(text):
    latin = re.findall(r"[a-z0-9_]+", text.casefold())
    result = list(latin)
    for word in latin:
        result.extend(word.split("_"))
    for run in re.findall(r"[\u3400-\u9fff]+", text):
        result.extend("zh_" + c for c in run)
        result.extend("zh_" + run[i:i + 2] for i in range(len(run) - 1))
    return list(dict.fromkeys(result))


def _identifier_parts(identifier):
    """Split underscores first; plural acronyms such as IDs stay whole."""
    return [word.casefold() for part in identifier.split("_") for word in re.findall(
        r"[A-Z]{2,}s(?=[A-Z0-9]|$)|[A-Z]+(?=[A-Z][a-z]|[0-9]|$)|[A-Z]?[a-z]+|[0-9]+", part)]


def _api_terms(text):
    """Index API identifiers intact plus case/underscore word boundaries.

    Source text and document identity remain unchanged. Queries share these boundaries.
    Acronyms stay whole: SCLGetData -> SCL/Get/Data, not S/C/L.
    """
    expanded = []
    for identifier in re.findall(r"[A-Za-z][A-Za-z0-9_]*", text):
        expanded.extend(_identifier_parts(identifier))
    return list(dict.fromkeys([*terms(text), *expanded]))


def chunks(path, *, source_id, category, license, visibility="private", version="unspecified", locator=None,
           max_chars=3200):
    """Chunk local text with exact line provenance; external sources default private."""
    path = Path(path).resolve(strict=True)
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    title, start, buffer, size = path.stem, 1, [], 0
    for number, line in enumerate(lines, 1):
        heading = re.match(r"^#{1,4}\s+(.+)", line)
        if buffer and (size + len(line) > max_chars or heading):
            text = "\n".join(buffer).strip()
            if text:
                yield Document(source_id, category, title, text, locator or str(path), license,
                               visibility, version, start, number - 1)
            buffer, size, start = [], 0, number
        if heading:
            title = heading[1]
        buffer.append(line)
        size += len(line) + 1
    if buffer and "\n".join(buffer).strip():
        yield Document(source_id, category, title, "\n".join(buffer).strip(), locator or str(path), license,
                       visibility, version, start, len(lines))


def repository_documents(root=REPOSITORY):
    root = Path(root)
    table = root / "src/ls_prepost_mcp/data/commands.tsv"
    with table.open(encoding="utf-8-sig", newline="") as stream:
        for number, row in enumerate(csv.DictReader(stream, delimiter="\t"), 2):
            title = " ".join((row["Command"], row["Variant"])).strip()
            yield Document("library-cfile-support", "command", title, " ".join(row.values()),
                           "repo://src/ls_prepost_mcp/data/commands.tsv", "Apache-2.0", "public", "catalog", number, number)
    from .knowledge_api import documents as api_documents
    from .knowledge_commands import documents as command_documents
    yield from api_documents(root, Document)
    yield from command_documents(root, Document)
    for relative, category in (("docs/KNOWN_ISSUES.md", "known_issue"), ("docs/INSTALL.md", "user_guide")):
        yield from chunks(root / relative, source_id=relative, category=category, license="MIT", visibility="public",
                          locator="repo://" + relative)
    for path in sorted((root / "examples/workflows").glob("*.json")):
        relative = path.relative_to(root).as_posix()
        yield from chunks(path, source_id=relative, category="recipe", license="MIT", visibility="public",
                          locator="repo://" + relative, version="legacy_workflow_template")
    # A08's recipe documents are indexed automatically when introduced.
    for path in sorted((root / "src/ls_prepost_mcp/native/recipes").glob("**/recipe.yaml")):
        relative = path.relative_to(root).as_posix()
        yield from chunks(path, source_id=relative, category="recipe", license="MIT", visibility="public", locator="repo://" + relative)
    if (root / "src/ls_prepost_mcp/data/model_recipes.json").exists():
        from .model_recipes import knowledge_documents

        yield from knowledge_documents(root)


def fieldless_document(record):
    review = record.review or {}
    meaning = fieldless_review()["verdicts"].get(review.get("verdict"), "Not reviewed; field coverage is unknown.")
    text = " ".join(part for part in (
        record.entity_key + ": keyword_docs returned no named field.",
        "Provider card structure: " + record.provider_structure + " (" + ", ".join(record.card_kinds or ["none"]) + ").",
        "Review verdict: " + record.verdict + (" (" + review["basis"] + ")." if review.get("basis") else "."),
        meaning, review.get("note", "")) if part)
    return Document("keyword_docs:" + record.entity_key, "keyword", record.entity_key, text,
                    "keyword_docs://" + record.entity_key, "MIT", "public", record.version)


def _search_text(row):
    """Search registry functionality, keeping complete attributed JSON in documents.

    Provider/version/evidence metadata describes provenance, not recipe actions.
    Keep the full parameter schema searchable, including names, choices and help.
    Invalid structured source data must fail rather than expose metadata as a fallback.
    """
    if row.source_id != "model-recipe-registry" or row.category != "recipe":
        return row.text
    try:
        payload = json.loads(row.text)
    except ValueError as error:
        raise ValueError("Invalid model recipe search JSON") from error
    if (not isinstance(payload, dict) or not isinstance(payload.get("id"), str)
            or not isinstance(payload.get("description"), str) or not isinstance(payload.get("tags"), list)
            or any(not isinstance(tag, str) for tag in payload["tags"])
            or not isinstance(payload.get("parameters"), dict)
            or payload.get("keyword") is not None and not isinstance(payload["keyword"], str)):
        raise ValueError("Invalid model recipe search semantic fields")
    return "\n".join([payload["id"], payload["description"], payload.get("keyword") or "", *payload["tags"],
                      json.dumps(payload["parameters"], ensure_ascii=False, sort_keys=True)])


def build_index(destination, documents, fields=(), fieldless=()):
    """Publish a complete index atomically; interrupted partials cannot block rebuilds."""
    path = Path(destination).resolve()
    rows = list(documents)
    fieldless_map = {}
    for record in fieldless:
        if not isinstance(record, KeywordWithoutFields):
            raise ValueError("Field-less keywords must come from the keyword_docs adapter")
        if fieldless_map.get(record.entity_key, record) != record:
            raise ValueError("Provider returned conflicting field-less keyword records")
        fieldless_map[record.entity_key] = record
    fieldless_rows = {record.entity_key: fieldless_document(record) for record in fieldless_map.values()}
    rows.extend(fieldless_rows.values())
    field_map = {}
    for field in fields:
        if not isinstance(field, KeywordField):
            raise ValueError("Keyword fields must come from the keyword_docs adapter")
        # Repeated names on one card can occupy distinct columns (e.g. VAR).
        # Keep both occurrences; contradictory definitions at one slot still fail.
        locator = ("keyword_docs://" + field.entity_key + "/" + str(field.card) + "/" + str(field.option)
                   + "/" + field.field + "/" + str(field.offset) + ":" + str(field.width))
        if locator in field_map and field_map[locator] != field:
            raise ValueError("Provider returned conflicting field identities")
        text = field.help + "\n" + json.dumps(dict(aliases=field.aliases, links=field.links, manual_ref=field.manual_ref), ensure_ascii=False)
        row = Document("keyword_docs:" + field.entity_key, "keyword", field.entity_key + " " + field.field,
                       text, locator, field.license, field.visibility, field.version)
        rows.append(row)
        field_map[locator] = field
    if not rows or any(not isinstance(row, Document) for row in rows):
        raise ValueError("Cannot build an empty knowledge index")
    if any(row.visibility == "private" for row in rows) and path.is_relative_to(REPOSITORY):
        raise ValueError("Private text and derived indexes must remain outside the repository")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    partial = path.with_name(path.name + "." + uuid.uuid4().hex + ".partial")
    created = False
    original = None
    try:
        with partial.open("xb"):
            created = True
        with closing(sqlite3.connect(partial)) as db, db:
            # Build the schema and rows together. SQLite otherwise commits
            # each CREATE separately before the first INSERT.
            db.execute("BEGIN")
            db.execute("CREATE TABLE documents (id TEXT PRIMARY KEY, source_id TEXT, category TEXT, title TEXT, text TEXT, locator TEXT, license TEXT, visibility TEXT, version TEXT, line_start INTEGER, line_end INTEGER, sha256 TEXT)")
            db.execute("CREATE VIRTUAL TABLE search_terms USING fts5(id UNINDEXED, terms)")
            db.execute("CREATE TABLE keyword_fields (document_id TEXT PRIMARY KEY, entity_key TEXT, option TEXT, card TEXT, field TEXT, offset INTEGER, width INTEGER, help TEXT, links TEXT, manual_ref TEXT, solver_status TEXT, license TEXT, aliases TEXT)")
            db.execute("CREATE INDEX keyword_lookup ON keyword_fields(entity_key,field)")
            db.execute("CREATE TABLE keyword_without_fields (document_id TEXT PRIMARY KEY, entity_key TEXT UNIQUE, provider_structure TEXT, card_kinds TEXT, verdict TEXT, review TEXT)")
            db.execute("CREATE TABLE metadata (schema_version INTEGER, api_tokenization TEXT)")
            db.execute("INSERT INTO metadata VALUES (2, ?)", (API_TOKENIZATION,))
            seen = set()
            for row in rows:
                data = asdict(row)
                identity = json.dumps(data, sort_keys=True, ensure_ascii=False)
                ident = hashlib.sha256(identity.encode()).hexdigest()
                if ident in seen:
                    continue
                seen.add(ident)
                digest = hashlib.sha256(row.text.encode()).hexdigest()
                db.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (ident, *data.values(), digest))
                tokens = _api_terms if row.category == "api" else terms
                db.execute("INSERT INTO search_terms VALUES (?,?)", (ident, " ".join(tokens(row.title + " " + _search_text(row)))))
                record = fieldless_map.get(row.title)
                if record and fieldless_rows[row.title] is row:
                    db.execute("INSERT INTO keyword_without_fields VALUES (?,?,?,?,?,?)",
                               (ident, record.entity_key, record.provider_structure, json.dumps(record.card_kinds),
                                record.verdict, json.dumps(record.review)))
                field = field_map.get(row.locator)
                if field:
                    db.execute("INSERT INTO keyword_fields VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                               (ident, field.entity_key, field.option, json.dumps(field.card), field.field, field.offset, field.width,
                                field.help, json.dumps(field.links), json.dumps(field.manual_ref), json.dumps(field.solver_status), field.license, json.dumps(field.aliases)))
            counts = dict(db.execute("SELECT category, count(*) FROM documents GROUP BY category"))
        # Atomic no-overwrite publication also handles two concurrent builders.
        publish_index(partial, path)
    except BaseException as exc:
        original = exc
        raise
    finally:
        if created:
            _cleanup_owned_temp(partial, original)  # Only this invocation's UUID-named partial.
    return dict(schema_version=2, documents=len(seen), keyword_fields=len(field_map),
                keywords_without_fields=len(fieldless_map), categories=counts,
                private=any(row.visibility == "private" for row in rows))


@functools.lru_cache(maxsize=1)
def glossary():
    data = json.loads(GLOSSARY.read_text(encoding="utf-8"))
    return {key: tuple(values) for key, values in data["terms"].items()}, frozenset(data["stopwords"])


def _quote(value):
    # Identifier-prefix behavior for underscored code names only.
    prefix = "*" if "_" in value and not value.startswith("zh_") else ""
    return '"' + value.replace('"', '""') + '"' + prefix


def _inflections(stem):
    base = stem[:-1] if stem.endswith("e") else stem
    if stem.endswith("y") and stem[-2:-1] not in "aeiou":
        plural = stem[:-1] + "ies"
    else:
        plural = stem + ("es" if stem.endswith(SIBILANT_ENDINGS) else "s")
    return {stem, plural, base + "ed", base + "ing"}


def _word_forms(word):
    """Regular English inflections of a query word, never shorter fragments of identifiers.

    Only alphabetic words of four or more letters are expanded; digits/underscores stay literal.
    A suffix is removed only when at least four letters remain, so "string", "speed" and
    "spring" never shrink to "str", "spe" or "spr" and cannot match code names like str_lim.
    """
    if not word.isalpha() or len(word) < 4:
        return [word]
    if word.endswith("ies"):
        stems = [word[:-3] + "y"]
    elif word.endswith("es") and word[:-2].endswith(SIBILANT_ENDINGS):
        stems = [word[:-2]]
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        stems = [word[:-1]]
    elif word.endswith(("ing", "ed")):
        stem = word[:-3] if word.endswith("ing") else word[:-2]
        stems = [stem, stem + "e"] if len(stem) >= 4 else []
    else:
        stems = []
    stems = [stem for stem in stems if len(stem) >= 4]
    forms = {word} if stems else _inflections(word)
    for stem in stems:
        forms |= _inflections(stem)
    return sorted(forms)


def _word_expression(word):
    forms = _word_forms(word)
    return _quote(forms[0]) if len(forms) == 1 else "(" + " OR ".join(_quote(form) for form in forms) + ")"


def _phrase_expression(phrase):
    words = [word for word in re.findall(r"[a-z0-9]+", phrase.casefold()) if len(word) > 1]
    return " AND ".join(_word_expression(word) for word in words), words


def _chinese_expression(text):
    grams = [text[i:i + 2] for i in range(len(text) - 1)] or [text]
    return " AND ".join(_quote("zh_" + gram) for gram in grams)


def _segment(run, entries, stopwords):
    """Greedy longest glossary/stopword match; unmatched characters stay as raw text."""
    longest = max(map(len, (*entries, *stopwords)))
    pieces, rest, i = [], "", 0
    while i < len(run):
        for size in range(min(longest, len(run) - i), 0, -1):
            word = run[i:i + size]
            if word in entries or word in stopwords:
                break
        else:
            rest += run[i]
            i += 1
            continue
        if rest:
            pieces.append(("rest", rest))
            rest = ""
        pieces.append(("term" if word in entries else "stop", word))
        i += size
    if rest:
        pieces.append(("rest", rest))
    return pieces


def _english_prose(query):
    """Admit short grammatical sentences or longer plain prose, never a clipped prefix."""
    if (not query.isascii() or len(query) > 256
            or not re.fullmatch(r"[A-Za-z0-9_,.()\s-]+\??", query.strip())
            or re.search(r"\w\.\w|--|^\s*-", query)
            or re.search(r"\b(?:AND|OR|NEAR|ON|On|(?i:true|false|not|no|yes|off|without|[vr]?\d+))\b", query)
            or re.search(r"\bon\s*\??\s*$", query)):
        return None
    tokens = re.findall(r"[A-Za-z0-9_]+", query)
    words = [word for word in tokens
             if word.casefold() not in PROSE_STOPWORDS or (len(word) > 1 and word.isupper())]
    grammatical = len(words) < len(tokens)
    # Keep code-like tokens mandatory. A repeated spelling (including a case
    # or inflection variant) cannot count as a second matching concept.
    required = list(dict.fromkeys(word.casefold() for word in words
                                  if not word.isalpha() or len(word) <= 2 or word[1:] != word[1:].lower()))
    seen = {form for key in required for form in _word_forms(key)}
    optional = []
    for key in map(str.casefold, words):
        forms = _word_forms(key)
        if not seen.intersection(forms):
            optional.append(_word_expression(key))
            seen.update(forms)
    total = len(required) + len(optional)
    if len(optional) < 2 or not 3 <= total <= MAX_ENGLISH_PROSE_TERMS:
        return None
    # Syntax matters more than the position of any word. Short bare token
    # sequences stay strict, including repeated words and compact commands.
    if len(optional) < 6 and not (grammatical and (len(tokens) >= 5 or query.rstrip().endswith("?"))):
        return None
    return ['"' + key + '"' for key in required], optional


LONG_STOPWORDS = PROSE_STOPWORDS | {
    "am", "was", "were", "been", "being", "did", "have", "has", "had", "will", "would",
    "should", "could", "may", "might", "must", "shall", "there", "here", "these", "those",
    "then", "than", "as", "if", "so", "also", "but", "because", "while", "who", "whom",
    "whose", "into", "via", "about", "through", "between", "before", "after", "during",
    "want", "need", "find", "please", "tell", "show", "give", "help", "looking", "using",
    "like", "any", "some", "such", "only", "both", "each", "other", "instead", "rather",
}


def _long_english(query):
    """Bounded lexical fallback for multi-clause English. Never drop explicit identifiers."""
    query = query.translate(str.maketrans("‘’–—", "''--")).strip()
    if (not query.isascii() or len(query) > 512
            or not re.fullmatch(r"[A-Za-z0-9_*',.()?!: \t-]+", query)
            or re.search(r"[\w]\.\w|--|^[-']|[a-zA-Z0-9_]\*|\*(?![A-Za-z])", query)
            or re.search(r"\b(?:AND|OR|NOT|NEAR|ON|OFF|TRUE|FALSE)\b", query)):
        return None
    # Possessives are grammatical. Quoted phrases and contractions stay strict.
    query = re.sub(r"(?<=[A-Za-z])'s\b", "", query)
    if "'" in query:
        return None
    tokens = re.findall(r"\*?[A-Za-z0-9_]+", query)
    words = [word for word in tokens if word.casefold() not in LONG_STOPWORDS
             or len(word) > 1 and word.isupper()]
    if not 12 <= len(tokens) <= 64 or sum(w.casefold() in PROSE_STOPWORDS for w in tokens) < 4:
        return None
    # Preserve cards, version/number literals, field codes, acronyms and API identifiers.
    mandatory = list(dict.fromkeys(word.lstrip("*").casefold() for word in words
                                   if not word.isalpha() or len(word) <= 2 or word[1:] != word[1:].lower()
                                   or word.casefold() in ("true", "false", "not", "without", "yes", "off")))
    forms = {form for key in mandatory for form in _word_forms(key)}
    optional = []
    for word in words:
        key = word.lstrip("*").casefold()
        options = _word_forms(key)
        if not forms.intersection(options):
            forms.update(options)
            optional.append(_word_expression(key))
    if len(optional) < 4 or not 6 <= len(mandatory) + len(optional) <= MAX_QUERY_CONCEPTS:
        return None
    return ['"' + key + '"' for key in mandatory], optional


def plan_query(query):
    """Translate a query into FTS expressions without executing or rewriting index content.

    Latin terms remain mandatory. Chinese text becomes optional concepts: general glossary
    terms (matched as Chinese or as their English phrases) and unmatched Chinese text.
    """
    entries, stopwords = glossary()
    identifiers = list(dict.fromkeys(re.findall(r"[A-Za-z0-9_]+", query)))
    content = [value for value in identifiers if value.casefold() not in ENGLISH_STOPWORDS]
    identifiers = content or identifiers
    latin = [value.casefold() for value in identifiers]
    concepts, expansion, fallback = [], [], []
    concept_expansions, concept_highlights = {}, {}
    for run in re.findall(r"[\u3400-\u9fff]+", query):
        fallback.extend(run[i:i + 2] for i in range(len(run) - 1))
        for kind, text in _segment(run, entries, stopwords):
            if kind == "term":
                english = [_phrase_expression(phrase) for phrase in entries[text]]
                options = [_chinese_expression(text)] + [expression for expression, _ in english if expression]
                concept = "(" + " OR ".join("(" + option + ")" for option in options) + ")"
                concepts.append(concept)
                expansion.append(dict(term=text, english=list(entries[text])))
                concept_expansions[text] = concept
                concept_highlights.setdefault(concept, set()).update([text, *(word for _, words in english for word in words)])
            elif kind == "rest" and len(text) > 1:
                concept = "(" + " OR ".join(_quote("zh_" + text[i:i + 2]) for i in range(len(text) - 1)) + ")"
                concepts.append(concept)
                concept_highlights.setdefault(concept, set()).add(text)
    if not concepts and fallback:
        concepts = ["(" + " OR ".join(_quote("zh_" + gram) for gram in dict.fromkeys(fallback)) + ")"]
    if not concepts:
        runs = re.findall(r"[\u3400-\u9fff]", query)
        concepts = ["(" + " OR ".join(_quote("zh_" + char) for char in dict.fromkeys(runs)) + ")"] if runs else []
    # Coverage counts distinct concepts, not how many times the user repeats
    # one term. Unique concepts must ALSO be bounded: each adds a MATCH scan
    # and a coverage check per candidate document, even in a 1000-char query.
    concepts = list(dict.fromkeys(concepts))
    concept_total = len(concepts)
    concepts = concepts[:MAX_QUERY_CONCEPTS]
    expansion = [item for item in {item["term"]: item for item in expansion}.values()
                 if concept_expansions[item["term"]] in concepts]
    highlights = set(latin)
    highlights.update(word for identifier in identifiers for word in _identifier_parts(identifier))
    for concept in concepts:
        highlights.update(concept_highlights.get(concept, ()))
    entities = [match.upper() for match in re.findall(r"\*([A-Za-z][A-Za-z0-9_/-]*)", query)]
    expressions = []
    for identifier in identifiers:
        original = identifier.casefold()
        parts = _identifier_parts(identifier)
        expression = _word_expression(original)
        if parts and parts != [original]:
            expression = "(" + expression + " OR (" + " AND ".join(_word_expression(word) for word in parts) + "))"
        expressions.append(expression)
    return dict(latin=" AND ".join(expressions),
                literal=" AND ".join(_quote(value) for value in latin), concepts=concepts,
                expansion=expansion, entities=["*" + entity for entity in dict.fromkeys(entities)],
                highlights=_highlight_forms(highlights), concepts_truncated=concept_total > len(concepts),
                concepts_total=concept_total, concept_limit=MAX_QUERY_CONCEPTS)


def _highlight_forms(words):
    """Map every form that can take part in matching to its query word, longest form first.

    Snippets must find the inflection a document actually matched ("select" for "selected"),
    while all forms of one word still count as a single term when windows are compared.
    """
    forms = {}
    for word in sorted(words, key=len, reverse=True):
        for form in (_word_forms(word) if word.isascii() else [word]):
            forms.setdefault(form, word)
    return dict(sorted(forms.items(), key=lambda item: len(item[0]), reverse=True))


def _snippet(text, query, highlights, width=600):
    folded = text.casefold()
    position = folded.find(query.casefold())
    if position >= 0:
        begin = max(0, position - 100)
        return text[begin:begin + width]
    hits = []
    for term, word in highlights.items():
        start = folded.find(term)
        while start >= 0 and len(hits) < 2000:
            hits.append((start, word))
            start = folded.find(term, start + len(term))
    if not hits:
        return text[:width]
    hits.sort()
    best, best_count, j = 0, 0, 0
    for i, (start, _) in enumerate(hits):
        while j < len(hits) and hits[j][0] - start <= width - 100:
            j += 1
        count = len({term for _, term in hits[i:j]})
        if count > best_count:
            best, best_count = start, count
    begin = max(0, best - 100)
    return text[begin:begin + width]


def _unsearched_results():
    return ReferenceResults(diagnostics=dict(search_executed=False, reason="no_searchable_terms",
        schema_version=None, index_tokenization=None, expected_index_tokenization=API_TOKENIZATION,
        query_expansion=[], warnings=[]))


def _partial_english_rows(db, prose, filters, params, limit, diagnostics, *, long=False):
    """Fallback in the same read transaction and visibility scope as the strict lookup."""
    required, optional = prose
    total = len(required) + len(optional)
    if long:
        minimum = max(3, len(required) + 1, (total + 4) // 5)
        diagnostics["english_long"] = dict(requested_terms=total, minimum_matched_terms=minimum,
                                           required_terms=len(required), concept_limit=MAX_QUERY_CONCEPTS)
        diagnostics["warnings"].append("Partial English references: conditions and relationships are unverified")
    else:
        minimum = max(len(required) + 1, (total + 1) // 2)
        diagnostics["english_partial"] = dict(requested_terms=total, minimum_matched_terms=minimum)
    match = " AND ".join([*required, "(" + " OR ".join(optional) + ")"])
    # Aggregate only integer FTS rowids. Read document text after the coverage
    # threshold, preserving the original visibility/category filters before LIMIT.
    votes = " UNION ALL ".join("SELECT rowid AS rid FROM search_terms WHERE search_terms MATCH ?"
                               for _ in optional)
    order = "rank, coverage DESC" if long else "coverage DESC, rank"
    sql = ("WITH candidates AS MATERIALIZED (SELECT rid, count(*) AS coverage FROM (" + votes + ")"
           " GROUP BY rid HAVING count(*)>=?)"
           " SELECT documents.*, bm25(search_terms) AS rank, 0 AS query_priority, candidates.coverage"
           " FROM search_terms CROSS JOIN candidates ON candidates.rid=search_terms.rowid"
           " CROSS JOIN documents ON documents.id=search_terms.id"
           " WHERE search_terms MATCH ?" + filters + " ORDER BY " + order + ", documents.id LIMIT ?")
    return db.execute(sql, [*optional, minimum - len(required), match, *params, limit]).fetchall()


def search_index(path, query, *, category=None, limit=10, include_private=False, keyword_filter=None):
    if not isinstance(query, str) or not query.strip() or len(query) > 1000 or type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Provide a bounded query and limit 1..50")
    if category is not None and category not in CATEGORIES:
        raise ValueError("Unknown reference category")
    if type(include_private) is not bool:
        raise ValueError("include_private must be Boolean")
    if keyword_filter is not None:
        if (not isinstance(keyword_filter, tuple) or len(keyword_filter) != 2 or category != "keyword"
                or not isinstance(keyword_filter[0], str) or not re.fullmatch(r"\*[A-Z0-9_/-]+", keyword_filter[0])
                or keyword_filter[1] is not None and not isinstance(keyword_filter[1], str)):
            raise ValueError("Structured keyword lookup requires a keyword prefix and optional field")
    if not terms(query):
        return _unsearched_results()
    plan = plan_query(query)
    latin_expression = plan["latin"]
    chinese_expression = " OR ".join(plan["concepts"])
    if not latin_expression and not chinese_expression:
        return _unsearched_results()
    mixed = bool(latin_expression and chinese_expression)
    expression = ("(" + latin_expression + ") OR (" + chinese_expression + ")"
                  if mixed else latin_expression or chinese_expression)
    resolved = Path(path).resolve(strict=True)
    uri = resolved.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")  # Bind format diagnostics and rows to the same readonly snapshot.
        if db.execute("SELECT schema_version FROM metadata").fetchone()[0] != 2:
            raise ValueError("Unsupported knowledge index schema")
        if resolved.is_relative_to(REPOSITORY) and db.execute(
                "SELECT 1 FROM documents WHERE visibility='private' LIMIT 1").fetchone():
            raise ValueError("Keep private knowledge indexes outside the repository")
        columns = {row[1] for row in db.execute("PRAGMA table_info(metadata)")}
        tokenization = db.execute("SELECT api_tokenization FROM metadata").fetchone()[0] if "api_tokenization" in columns else "legacy"
        tokenization = tokenization or "legacy"
        index_warnings = []
        if tokenization != API_TOKENIZATION:
            index_warnings.append("API identifier tokenization is outdated; explicitly rebuild the reference index for complete identifier recall")
            logging.getLogger(__name__).warning(index_warnings[0])
        diagnostics = dict(search_executed=True, schema_version=2, index_tokenization=tokenization,
                           query_expansion=plan["expansion"],
                           expected_index_tokenization=API_TOKENIZATION, warnings=list(index_warnings),
                           concepts_truncated=plan["concepts_truncated"], concepts_total=plan["concepts_total"],
                           concepts_used=len(plan["concepts"]), concept_limit=plan["concept_limit"])
        if keyword_filter is None:
            sql = "SELECT documents.*, bm25(search_terms) AS rank"
            params = []
            if mixed:
                sql += (", CASE WHEN documents.id IN (SELECT id FROM search_terms WHERE search_terms MATCH ?) THEN 0 "
                        "WHEN documents.id IN (SELECT id FROM search_terms WHERE search_terms MATCH ?) THEN 1 "
                        "ELSE 2 END AS query_priority")
                params += ["(" + latin_expression + ") AND (" + chinese_expression + ")", latin_expression]
            else:
                sql += ", 0 AS query_priority"
            # An explicitly named *KEYWORD outranks concept coverage; bm25 only breaks ties.
            # Coverage belongs to the matched FTS row. Integer rowids keep the
            # materialized membership sets compact; 32 sets of SHA256 text IDs
            # otherwise cause large temporary B-trees on dense matches.
            coverage = " + ".join("(search_terms.rowid IN (SELECT rowid FROM search_terms WHERE search_terms MATCH ?))"
                                  for _ in plan["concepts"]) or "0"
            params += plan["concepts"]
            sql += ", " + coverage + " AS coverage"
            entity = " OR ".join("upper(documents.title)=? OR substr(upper(documents.title),1,?)=?"
                                 for _ in plan["entities"])
            sql += ", " + ("CASE WHEN " + entity + " THEN 0 ELSE 1 END" if entity else "1") + " AS entity_rank"
            for key in plan["entities"]:
                params += [key, len(key) + 1, key + " "]
            sql += " FROM search_terms JOIN documents ON documents.id=search_terms.id"
            priority = "entity_rank, query_priority, coverage DESC, "
            order_params = []
            if category == "command":
                # Grammar samples supplement command references. With equal
                # language match and coverage, prefer an exact title, then a
                # reference source over generated examples of the same syntax.
                priority += ("CASE WHEN lower(documents.title)=? THEN -1 "
                             "WHEN documents.source_id='native-command-builders' THEN 1 ELSE 0 END, ")
                order_params = [query.casefold().strip()]
            elif category == "api":
                # A code sample often calls several APIs together. An exact identifier
                # should lead to its own entry, including when followed by Chinese prose.
                identifiers = re.findall(r"[a-z_][a-z_0-9]*(?:\.[a-z_][a-z_0-9]*)?", query, re.I | re.ASCII)
                if len(identifiers) == 1:
                    name = identifiers[0].casefold()
                    priority += ("CASE WHEN lower(documents.title)=? THEN 0 "
                                 "WHEN substr(lower(documents.title),-?)=? THEN 1 ELSE 2 END, ")
                    order_params += [name, len(name) + 1, "." + name]
                    # FTS also finds separate identifier parts. For a bare compound name,
                    # prefer its full spelling in a reference over coincidental word matches.
                    # GLOB treats underscores literally. Padding covers both end positions.
                    if query.strip().casefold() == name and len(_identifier_parts(identifiers[0])) > 1:
                        priority += ("CASE WHEN (' ' || lower(documents.title) || ' ' || lower(documents.text) || ' ')"
                                     " GLOB ? THEN 0 ELSE 1 END, ")
                        order_params.append(f"*[^a-z0-9_]{name}[^a-z0-9_]*")
                # Bilingual captions have an advantage over single-language manuals
                # in BM25. For equal concept coverage, prefer the actual reference
                # over a project call site that happens to use the same words.
                if mixed:
                    priority += "CASE WHEN documents.source_id=? THEN 1 ELSE 0 END, "
                    order_params += [API_EXAMPLES]
            if plan["literal"]:
                # Documents with the literal query words keep their I05 bm25 order; inflections only
                # add matches after them, so English queries cannot rank below the uninflected baseline.
                # MATERIALIZED evaluates the literal MATCH once; a flattened join reruns it for every row.
                sql = ("WITH literal AS MATERIALIZED (SELECT id AS literal_id, bm25(search_terms) AS literal_rank"
                       " FROM search_terms WHERE search_terms MATCH ?) " + sql
                       + " LEFT JOIN literal ON literal.literal_id=documents.id")
                params.insert(0, plan["literal"])
                order = priority + "literal_rank IS NULL, literal_rank, rank, documents.id"
            else:
                order = priority + "rank, documents.id"
            sql += " WHERE search_terms MATCH ?"
            params.append(expression)
        else:
            prefix, field_name = keyword_filter
            # Literal prefix range: '_' is a keyword character, not LIKE's
            # single-character wildcard. Filter before LIMIT so prose cannot
            # crowd an explicitly requested field out of the candidate set.
            # CROSS JOIN fixes the outer loop to fields on existing schema-v2
            # indexes; otherwise SQLite scans/joins all documents first.
            sql = ("SELECT documents.*, 0.0 AS rank, 0 AS query_priority FROM keyword_fields AS k "
                   "CROSS JOIN documents ON documents.id=k.document_id "
                   "WHERE k.entity_key>=? AND k.entity_key<?")
            params = [prefix, prefix[:-1] + chr(ord(prefix[-1]) + 1)]
            # A complete card name may be followed by an option separator,
            # but *PARTICLE is not an option of *PART. Partial names still
            # perform literal prefix completion within the visible catalog.
            exact = ("SELECT 1 FROM keyword_fields AS e JOIN documents AS d ON d.id=e.document_id "
                     "WHERE e.entity_key=?" + ("" if include_private else " AND d.visibility='public'") + " LIMIT 1")
            if prefix[-1] not in "_-/" and db.execute(exact, (prefix,)).fetchone():
                sql += " AND substr(k.entity_key,?,1) IN ('','_','-','/')"
                params.append(len(prefix) + 1)
            if field_name is not None:
                sql += (" AND (lower(k.field)=? OR EXISTS (SELECT 1 FROM json_each(k.aliases) AS a "
                        "WHERE a.type='text' AND lower(a.value)=?))")
                params.extend([field_name.casefold(), field_name.casefold()])
            order = ("CASE WHEN k.entity_key=? THEN 0 ELSE 1 END, k.entity_key, "
                     "CASE WHEN json_type(k.card)='integer' THEN 0 ELSE 1 END, "
                     "CAST(k.card AS INTEGER), k.card, coalesce(k.option,''), k.offset, k.width, k.field, documents.id")
            order_params = [prefix]
        filters = " AND category=?" if category else ""
        scope = [category] if category else []
        if not include_private:
            filters += " AND visibility='public'"
        sql += filters + " ORDER BY " + order + " LIMIT ?"
        rows = db.execute(sql, [*params, *scope, *order_params, limit]).fetchall()
        if not rows and keyword_filter and db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='keyword_without_fields'").fetchone():
            missing = db.execute(
                "SELECT f.entity_key, f.provider_structure, f.verdict, d.locator, d.version, d.source_id "
                "FROM keyword_without_fields AS f JOIN documents AS d ON d.id=f.document_id "
                "WHERE f.entity_key=?" + ("" if include_private else " AND d.visibility='public'"),
                (keyword_filter[0],)).fetchone()
            if missing:
                diagnostics["keyword_without_fields"] = dict(missing)
        prose = None
        if not rows and keyword_filter is None and not chinese_expression:
            prose = _english_prose(query)
            if prose:
                rows = _partial_english_rows(db, prose, filters, scope, limit, diagnostics)
            if not rows and (extended := _long_english(query)):
                prose = extended
                if category == "keyword" and plan["entities"]:
                    # Keep explicit card identities exact, including every underscore.
                    choices = ",".join("?" for _ in plan["entities"])
                    filters += (" AND documents.id IN (SELECT document_id FROM keyword_fields "
                                "WHERE entity_key IN (" + choices + "))")
                    scope += plan["entities"]
                rows = _partial_english_rows(db, prose, filters, scope, limit, diagnostics, long=True)
        fields = {row["id"]: db.execute("SELECT * FROM keyword_fields WHERE document_id=?", (row["id"],)).fetchone() for row in rows}
    results = []
    for row in rows:
        data = dict(row)
        priority = data.pop("query_priority")
        for key in ("coverage", "entity_rank", "literal_id", "literal_rank"):
            data.pop(key, None)
        data["query_match"] = (("both", "code_only", "text_only")[priority] if mixed
                               else "code_only" if latin_expression else "text_only")
        if prose:
            mode = "english_long" if "english_long" in diagnostics else "english_partial"
            data.update(query_match=mode, matched_terms=len(prose[0]) + row["coverage"],
                        requested_terms=diagnostics[mode]["requested_terms"])
        text = data.pop("text")
        data["snippet"] = _snippet(text, query, plan["highlights"])
        data["query_expansion"] = plan["expansion"]
        data["index_tokenization"] = tokenization
        if index_warnings:
            data["warnings"] = list(index_warnings)
        data.update(concepts_truncated=plan["concepts_truncated"], concepts_total=plan["concepts_total"],
                    concepts_used=len(plan["concepts"]), concept_limit=plan["concept_limit"])
        data.update(status="reference_unverified", executable=False, private=data["visibility"] == "private")
        if data["category"] == "recipe":
            proof = recipe_verification(text)
            if proof:
                data["recipe_verification"] = proof
        if fields[data["id"]] is not None:
            data.pop("line_start")
            data.pop("line_end")  # Structured provider fields have card/columns, not invented source lines.
            field = dict(fields[data["id"]])
            field.pop("document_id")
            for key in ("card", "links", "manual_ref", "solver_status", "aliases"):
                field[key] = json.loads(field[key])
            data["keyword_field"] = field
        results.append(data)
    return ReferenceResults(results, diagnostics=diagnostics)


def recipe_verification(text):
    """Extract attributed version/mode claims from indexed YAML, never execute it."""
    import yaml

    if len(text) > 1024 * 1024:
        return None
    try:
        recipe = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    if not isinstance(recipe, dict):
        return None
    versions = recipe.get("versions_verified")
    if not isinstance(versions, list) or not all(isinstance(v, str) and v.strip() for v in versions):
        return None
    modes = recipe.get("execution_modes")
    scoped = {}
    if isinstance(modes, dict):
        for name, details in modes.items():
            by_version = details.get("by_version") if isinstance(details, dict) else None
            if name in ("c_nographics", "runc") and isinstance(by_version, dict):
                scoped[name] = {version: state for version, state in by_version.items()
                                if isinstance(version, str) and state in ("verified", "failed", "unverified")}
    case = recipe.get("l2_case")
    return dict(versions_verified=versions, execution_modes=scoped,
                l2_case=case if isinstance(case, str) and case.strip() else None)
