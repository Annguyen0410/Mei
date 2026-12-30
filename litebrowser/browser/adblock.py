# Mei - Tracking/Ad blocker + HTTPS-only
import hashlib
import os
import re
import tempfile
import threading

from PyQt5.QtCore import QUrl
from PyQt5.QtWebEngineCore import QWebEngineUrlRequestInterceptor

from litebrowser.core import app_version
from litebrowser.core.log import get_logger
from litebrowser.services import focus_service, safe_http

_log = get_logger("adblock")

# Distraction Shield defaults: the loud corners of the internet. Custom hosts
# join these via prefs (shield_custom_hosts).
_DISTRACTION_HOSTS = (
    "facebook.com", "instagram.com", "tiktok.com", "x.com", "twitter.com",
    "reddit.com", "9gag.com", "netflix.com", "web.whatsapp.com", "messenger.com",
)

_CACHED_CHROME_VERSION: str | None = None
_CACHED_CHROME_FULL_VERSION: str | None = None
# A version the engine cannot report is left unknown, and the caller then sends
# no `sec-ch-ua*` at all. The old fallback ("122.0.6261.171") spent its time
# putting a build the engine is not into the header the fragile Google
# compatibility path lives on.
_FULL_CHROME_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")
_DOMAIN_RE = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", re.IGNORECASE)


def _engine_chrome_versions():
    """``(major, full)`` straight from the binding, or ``("", "")``.

    No QApplication needed, so this is the first thing the probe tries.
    """
    try:
        from PyQt5.QtWebEngineCore import qWebEngineChromiumVersion

        full = (qWebEngineChromiumVersion() or "").strip()
    except Exception:
        return "", ""
    if _FULL_CHROME_VERSION_RE.match(full):
        return full.split(".")[0], full
    return "", ""


def _detect_chrome_versions():
    """Return ``(major, full)`` Chrome version reported by the Qt WebEngine build.

    Both values are cached after the first successful call because this runs on
    every HTTP request via ``interceptRequest``.

    The binding is the only source, and asking it is the whole point: it needs no
    application object and no profile, and it answers through the project shim on
    either binding. The previous fallback read
    ``QWebEngineProfile.defaultProfile().httpUserAgent()`` from this same path,
    and on Qt 5.15 that took the interpreter down with a native access violation
    — ``try/except`` cannot catch that. A version nobody can read is now returned
    as unknown, and the caller sends no client hints instead of a guess.
    """
    global _CACHED_CHROME_VERSION, _CACHED_CHROME_FULL_VERSION
    if _CACHED_CHROME_VERSION is not None and _CACHED_CHROME_FULL_VERSION is not None:
        return _CACHED_CHROME_VERSION, _CACHED_CHROME_FULL_VERSION
    major, full = _engine_chrome_versions()
    if full:
        _CACHED_CHROME_VERSION = major
        _CACHED_CHROME_FULL_VERSION = full
    return major, full


def _detect_chrome_version():
    """Backwards-compatible helper: return only the major Chrome version."""
    return _detect_chrome_versions()[0]


def _modern_google_ua():
    """A Chrome-shaped UA for the engine that is actually running.

    With no readable version the ``Chrome/`` token is dropped rather than
    filled in, the same rule ``engine_identity.build_user_agent`` follows.
    """
    ver = _detect_chrome_version()
    return (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        + (f"Chrome/{ver}.0.0.0 " if ver else "")
        + "Safari/537.36"
    )


def _trusted_challenge_domains():
    """Hosts that actually serve a challenge widget, not whole registrable domains.

    ``cloudflare.com`` used to be listed, which exempted the blog, the docs, the
    dashboard and every customer-named host under it from the blocklist, the
    distraction shield and the HTTPS upgrade. Only the challenge endpoint needs
    that exemption; the rest of the domain does not.
    """
    return (
        "challenges.cloudflare.com",
        "hcaptcha.com",
        "newassets.hcaptcha.com",
        "js.hcaptcha.com",
        "api.hcaptcha.com",
        "client-api.arkoselabs.com",
        "funcaptcha.com",
    )


def _default_blocked_domains():
    return [
        # Analytics / tag managers / trackers
        "google-analytics.com", "googletagmanager.com", "googletagservices.com",
        "googleadservices.com", "googleads.com", "googlesyndication.com",
        "doubleclick.net", "adsense.com", "2mdn.net", "adservice.google.com",
        "facebook.net", "connect.facebook.net", "pixel.facebook.com",
        "analytics.tiktok.com", "analytics.twitter.com",
        "hotjar.com", "clarity.ms", "scorecardresearch.com", "quantserve.com",
        "criteo.com", "criteo.net", "outbrain.com", "taboola.com", "adsystem.com",
        "adroll.com", "adnxs.com", "rubiconproject.com", "amazon-adsystem.com",
        "aaxads.com", "aax.amazon-adsystem.com", "advertising.amazon.com",
        "adskeeper.com", "mgid.com", "popads.net", "popcash.net", "exo-click.com",
        "propellerads.com", "bidvertiser.com", "media.net",
        "smartadserver.com", "adform.net", "adsrvr.org", "demdex.net", "everesttech.net",
        "bluekai.com", "krxd.net", "segment.io", "segment.com", "mixpanel.com",
        "amplitude.com", "fullstory.com", "mouseflow.com", "luckyorange.com",
        "crazyegg.com", "inspectlet.com",
        # Ad exchanges / SSP / networks
        "pubmatic.com", "openx.net", "indexww.com", "casalemedia.com",
        "yieldmo.com", "sonobi.com", "sharethrough.com", "districtm.io",
        "districtm.ca", "triplelift.com", "gumgum.com", "33across.com",
        "teads.tv", "sovrn.com", "zedo.com", "revcontent.com", "content.ad",
        "infolinks.com", "mediavine.com", "adthrive.com", "ezoic.net", "ezoic.com",
        "moatads.com", "serving-sys.com", "advertising.com", "adzerk.net",
        "skimresources.com", "skimlinks.com", "viglink.com", "awin1.com",
        "linksynergy.com", "shopstyle.com", "rakutenadvertising.com",
        # Mobile attribution / tracking SDKs
        "branch.io", "appsflyer.com", "adjust.com", "kochava.com",
    ]


# Client Hints are kept only for the sign-in origins in
# ``engine_identity.SIGN_IN_COMPAT_HOSTS``. There is deliberately no second
# registrable-domain allowlist here: the old one (google.com, microsoft.com,
# openai.com, bing.com, ...) meant every ordinary page on those domains kept the
# CPU/GPU hints that the "hide device info" setting promises to strip, and the
# bundled blocklist was skipped for them too. Sign-in hosts are matched exactly
# (or as a subdomain of the exact host), never by registrable domain.


_TWO_LEVEL_PUBLIC_SUFFIXES = frozenset({
    "co.uk", "org.uk", "ac.uk", "gov.uk", "co.jp", "ne.jp", "or.jp", "com.au",
    "net.au", "org.au", "com.br", "com.cn", "com.vn", "net.vn", "org.vn",
    "com.sg", "com.my", "co.id", "co.kr", "com.mx", "com.ar", "co.in",
    "co.nz", "co.za", "com.tr", "com.tw", "com.hk",
})


def _registrable_domain(host: str) -> str:
    """Best-effort eTLD+1 for a host (last two labels, or three for known
    two-level public suffixes). Used only by ``$third-party``/``$domain``
    options, never for security decisions."""
    host = (host or "").lower().rstrip(".")
    labels = [label for label in host.split(".") if label]
    if len(labels) <= 2:
        return host
    last_two = ".".join(labels[-2:])
    if last_two in _TWO_LEVEL_PUBLIC_SUFFIXES and len(labels) >= 3:
        return ".".join(labels[-3:])
    return last_two


def _parse_options(raw: str) -> tuple[dict, bool]:
    """Parse an EasyList ``$option,option`` tail.

    Returns ``(options, supported)``. Unsupported or negated-unsupported
    options return ``supported=False`` so the rule is skipped rather than
    guessed at. Supported keys: ``third-party``/``3p``, ``first-party``/``1p``,
    ``domain=a|b``, ``script``, ``image``, ``stylesheet``, ``xmlhttprequest``,
    ``subdocument``, ``media``, ``font``, ``document``, ``other``,
    ``match-case``, ``important``.
    """
    options: dict = {}
    if not raw:
        return options, True
    resource_types = set()
    for part in raw.split(","):
        token = part.strip().lower()
        if not token:
            continue
        negated = token.startswith("~")
        if negated:
            token = token[1:].strip()
        if token in ("third-party", "3p"):
            if negated:
                return {}, False
            options["party"] = "third"
        elif token in ("first-party", "1p"):
            if negated:
                return {}, False
            options["party"] = "first"
        elif token.startswith("domain="):
            if negated:
                return {}, False
            value = token[len("domain="):]
            include = []
            exclude = []
            for item in value.split("|"):
                item = item.strip()
                if not item:
                    continue
                if item.startswith("~"):
                    cleaned = item[1:].strip().lstrip(".").rstrip(".")
                    if not _DOMAIN_RE.fullmatch(cleaned):
                        return {}, False
                    exclude.append(cleaned)
                else:
                    cleaned = item.lstrip(".").rstrip(".")
                    if not _DOMAIN_RE.fullmatch(cleaned):
                        return {}, False
                    include.append(cleaned)
            if include:
                options["domains"] = include
            if exclude:
                options["exclude_domains"] = exclude
        elif token in (
            "script", "image", "stylesheet", "xmlhttprequest", "subdocument",
            "media", "font", "document", "other", "object", "ping", "websocket",
        ):
            if negated:
                return {}, False
            resource_types.add(token)
        elif token in ("match-case", "important", "badfilter"):
            if negated:
                return {}, False
            options[token.replace("-", "_")] = True
        elif token.startswith("removeparam="):
            if negated:
                return {}, False
            value = token[len("removeparam="):].strip()
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", value):
                return {}, False
            options["removeparam"] = value
        else:
            return {}, False
    if resource_types:
        options["types"] = resource_types
    return options, True


_RESOURCE_TYPE_ALIASES = {
    "mainframe": "document",
    "subframe": "subdocument",
    "stylesheet": "stylesheet",
    "script": "script",
    "image": "image",
    "font": "font",
    "object": "object",
    "media": "media",
    "worker": "script",
    "sharedworker": "script",
    "serviceworker": "script",
    "favicon": "image",
    "xhr": "xmlhttprequest",
    "ping": "ping",
    "prefetch": "other",
    "unknown": "other",
}


def _resource_type_from_info(info) -> str:
    """Map a Qt ``QWebEngineUrlRequestInfo.resourceType()`` to EasyList's name."""
    try:
        raw = info.resourceType()
    except Exception:
        return ""
    if raw is None:
        return ""
    name = getattr(raw, "name", None)
    if not name:
        text = str(raw)
        name = text.rsplit(".", 1)[-1] if "." in text else text
    key = str(name).strip().lower()
    return _RESOURCE_TYPE_ALIASES.get(key, key)


MAX_RULE_PATTERN_CHARS = 512
MAX_RULE_WILDCARDS = 8
_SEPARATOR_RE = r"(?:[^A-Za-z0-9_.%\-]|$)"
MAX_REGEX_PATTERN_CHARS = 200
MAX_REGEX_QUANTIFIERS = 6


def _compile_safe_regex(pattern: str, flags: int = 0):
    """Compile a regex filter only when it stays in a bounded, linear-ish subset.

    Rejected constructs are backreferences, lookarounds/groups, alternation,
    inline flags and unbounded nested quantifiers.  Character classes stay
    simple (no nested classes/escapes) and quantifiers are capped; this keeps a
    hostile subscription from turning into a ReDoS gadget while still accepting
    common EasyList filters such as ``/ads[0-9]+/``.
    """
    if not isinstance(pattern, str) or not pattern or len(pattern) > MAX_REGEX_PATTERN_CHARS:
        return None
    index = 0
    quantifiers = 0
    after_quantifier = False
    while index < len(pattern):
        char = pattern[index]
        if char == "\\":
            if index + 1 >= len(pattern):
                return None
            nxt = pattern[index + 1]
            if nxt.isdigit() or nxt in "AbBzZGKkPpQRES":
                return None
            index += 2
            after_quantifier = False
            continue
        if char in "()|":
            return None
        if char in "*+?":
            if after_quantifier or index == 0:
                return None
            quantifiers += 1
            if quantifiers > MAX_REGEX_QUANTIFIERS:
                return None
            after_quantifier = True
            index += 1
            continue
        if char == "{":
            match = re.match(r"\{(\d{1,3})(?:,(\d{1,3})?)?\}", pattern[index:])
            if not match or index == 0 or after_quantifier:
                return None
            if "," in match.group(0) and match.group(2) is None:
                return None  # unbounded {n,} can amplify backtracking
            low = int(match.group(1))
            high = int(match.group(2)) if match.group(2) else low
            if max(low, high) > 100:
                return None
            quantifiers += 1
            if quantifiers > MAX_REGEX_QUANTIFIERS:
                return None
            after_quantifier = True
            index += match.end()
            continue
        if char in "}]":
            return None
        if char == "[":
            cursor = index + 1
            if cursor < len(pattern) and pattern[cursor] == "^":
                cursor += 1
            if cursor < len(pattern) and pattern[cursor] == "]":
                cursor += 1
            while cursor < len(pattern) and pattern[cursor] != "]":
                if pattern[cursor] in "[\\":
                    return None
                cursor += 1
            if cursor >= len(pattern) or cursor == index + 1:
                return None
            if cursor == index + 2 and pattern[index + 1] == "^":
                return None
            index = cursor + 1
            after_quantifier = False
            continue
        if char == "^":
            if index != 0:
                return None
            index += 1
            after_quantifier = False
            continue
        if char == "$":
            if index != len(pattern) - 1:
                return None
            index += 1
            after_quantifier = False
            continue
        if _character_is_unsafe_literal(char):
            return None
        index += 1
        after_quantifier = False
    try:
        return re.compile(pattern, flags)
    except re.error:
        return None


def _character_is_unsafe_literal(char: str) -> bool:
    """Whitespace/control characters are never valid inside a URL filter regex."""
    return ord(char) < 32 or char.isspace()


def _translate_url_pattern(pattern: str) -> str:
    """Turn an EasyList wildcard pattern (``*``/``^``) into a regex fragment."""
    out = []
    for char in pattern:
        if char == "*":
            out.append(".*")
        elif char == "^":
            out.append(_SEPARATOR_RE)
        else:
            out.append(re.escape(char))
    return "".join(out)


def _literal_token(pattern: str) -> str:
    """Longest literal chunk of a pattern, used as a cheap prefilter."""
    chunks = re.split(r"[*^|]", pattern or "")
    best = max(chunks, key=len) if chunks else ""
    if len(best) < 3:
        return ""
    return best if re.search(r"[A-Za-z0-9]", best) else ""


def _parse_filter_rule(line: str) -> dict | None:
    """Parse one EasyList network rule into a dict, or ``None`` when unsupported.

    Supported: ``||domain^`` / bare domains (optionally with supported ``$``
    options), ``@@`` exceptions, path and wildcard URL patterns (``*``/``^``,
    leading ``|`` start anchor, trailing ``|`` end anchor), ``$third-party``/
    ``$first-party``, ``$domain=a|~b``, resource-type options, ``$match-case``
    and ``$important``. Cosmetic filters, regex rules (``/…/``), patterns over
    the bounded length/wildcard limits and any unsupported option are skipped
    rather than guessed at.
    """
    text = str(line or "").strip()
    if not text or text.startswith(("!", "[")):
        return None
    if any(marker in text for marker in ("##", "#@#", "#?#", "#$#", "#%#")):
        return None
    kind = "block"
    if text.startswith("@@"):
        kind = "allow"
        text = text[2:].strip()
    options_text = ""
    if "$" in text:
        text, options_text = text.split("$", 1)
        text = text.strip()
    options, supported = _parse_options(options_text)
    if not supported or not text:
        return None
    badfilter = bool(options.pop("badfilter", False))
    if options.get("removeparam") and kind == "allow":
        return None
    if text.startswith("/") and text.endswith("/") and len(text) > 2:
        flags = 0 if options.get("match_case") else re.IGNORECASE
        regex = _compile_safe_regex(text[1:-1], flags)
        if regex is None:
            return None
        return {
            "kind": kind,
            "domain": "",
            "options": options,
            "regex": regex,
            "token": "",
            "plain": False,
            "badfilter": badfilter,
        }

    anchor = ""
    trailing = False
    body = text
    if body.startswith("||"):
        anchor = "domain"
        body = body[2:]
    elif body.startswith("|"):
        anchor = "start"
        body = body[1:]
    if body.endswith("|"):
        trailing = True
        body = body[:-1]
    if (
        not body
        or len(body) > MAX_RULE_PATTERN_CHARS
        or body.count("*") > MAX_RULE_WILDCARDS
        or any(char.isspace() for char in body)
        or any(marker in body for marker in ("<", ">", '"', "'", "`"))
    ):
        return None

    domain = ""
    rest = ""
    if anchor == "domain":
        match = re.match(r"^([A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)(.*)$", body)
        if not match:
            return None
        candidate = match.group(1).strip().lower().rstrip(".")
        if not _DOMAIN_RE.fullmatch(candidate):
            return None
        domain = candidate
        rest = match.group(2)
    elif anchor == "" and not trailing:
        bare = body[:-1] if body.endswith("^") else body
        if _DOMAIN_RE.fullmatch(bare.strip().lower()):
            domain = bare.strip().lower()
            rest = "^" if body.endswith("^") else ""

    if domain:
        if rest not in ("", "^"):
            pattern = (
                r"^[A-Za-z][A-Za-z0-9+.-]*://(?:[^/?#]*\.)?"
                + re.escape(domain)
                + _translate_url_pattern(rest)
            )
            if trailing:
                pattern += "$"
            regex = re.compile(
                pattern, 0 if options.get("match_case") else re.IGNORECASE
            )
        else:
            regex = None
        token = ""
        plain = rest in ("", "^") and not options and not trailing
        if rest in ("", "^") and trailing:
            # ``domain|`` is a URL-end anchor, not a domain-suffix rule.
            pattern = (
                r"^[A-Za-z][A-Za-z0-9+.-]*://(?:[^/?#]*\.)?"
                + re.escape(domain)
                + _SEPARATOR_RE
            )
            regex = re.compile(
                pattern, 0 if options.get("match_case") else re.IGNORECASE
            )
    else:
        if anchor == "" and body in ("*", "^") or not re.search(r"[A-Za-z0-9]", body):
            return None
        if anchor == "start":
            pattern = "^" + _translate_url_pattern(body)
        else:
            pattern = _translate_url_pattern(body)
        if trailing:
            pattern += "$"
        try:
            regex = re.compile(
                pattern, 0 if options.get("match_case") else re.IGNORECASE
            )
        except re.error:
            return None
        plain = False
        token = _literal_token(body)
    return {
        "kind": kind,
        "domain": domain,
        "options": options,
        "regex": regex,
        "token": token,
        "plain": plain,
        "badfilter": badfilter,
    }


def _filter_rule(line: str) -> tuple[str, str]:
    """``(kind, domain)`` for a plain domain filter line, or ``("", "")``.

    Plain rule shapes are ``||domain^`` and a bare ``domain`` without options or
    path patterns; these go into the fast domain-suffix sets. Option/path rules
    are parsed and evaluated separately (see :func:`_parse_filter_rule`).
    """
    parsed = _parse_filter_rule(line)
    if not parsed or not parsed.get("plain"):
        return "", ""
    return parsed["kind"], parsed["domain"]


def _domain_from_filter_line(line: str) -> str:
    """Extract a blockable domain from one filter line ('||d^', '||d', 'd^').

    Returns '' for comments, blanks, exception rules and lines without a valid
    domain."""
    kind, domain = _filter_rule(line)
    return domain if kind == "block" else ""


def _matches_domain(host: str, domains) -> bool:
    """True when ``host`` is one of ``domains`` or a subdomain of one."""
    if not host or not domains:
        return False
    host = str(host).lower()
    if host in domains:
        return True
    labels = host.split(".")
    for index in range(1, len(labels)):
        if ".".join(labels[index:]) in domains:
            return True
    return False


MAX_FILTER_FILE_BYTES = 8 * 1024 * 1024
MAX_FILTER_LINES = 200_000
MAX_FILTER_LINE_CHARS = 8192
MAX_MERGED_RULES = 200_000
MAX_SUBSCRIPTIONS = 32

#: One subscription refresh at a time. A second caller gets ``busy`` instead of
#: running duplicate DNS lookups and racing two writers over the same cache.
_SUBSCRIPTION_LOCK = threading.Lock()


def _domain_rule_allows_domain(rule_domains, rule_excludes, page_host: str) -> bool:
    if rule_excludes and _matches_domain(page_host, rule_excludes):
        return False
    if rule_domains and not _matches_domain(page_host, rule_domains):
        return False
    return True


def _rule_key(parsed: dict):
    """Canonical identity of a parsed rule, used to apply ``$badfilter``."""
    options = []
    for key, value in sorted((parsed.get("options") or {}).items()):
        if isinstance(value, (set, list, tuple)):
            value = tuple(sorted(value))
        options.append((key, value))
    regex = parsed.get("regex")
    return (
        parsed.get("kind"),
        parsed.get("domain") or "",
        parsed.get("token") or "",
        regex.pattern if regex is not None else "",
        tuple(options),
        bool(parsed.get("plain")),
    )


def _load_filter_compiled(path) -> tuple[set[str], set[str], list[dict]]:
    """Parse a bounded filter file into domain sets plus option-bearing rules."""
    blocked: set[str] = set()
    allowed: set[str] = set()
    conditional: list[dict] = []
    if not path or not os.path.isfile(path):
        return blocked, allowed, conditional
    try:
        if os.path.getsize(path) > MAX_FILTER_FILE_BYTES:
            _log.warning("filter file is larger than the parser accepts; ignoring it")
            return blocked, allowed, conditional
        bad_keys = set()
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            for index, line in enumerate(handle):
                if index >= MAX_FILTER_LINES:
                    break
                if len(line) > MAX_FILTER_LINE_CHARS:
                    continue
                parsed = _parse_filter_rule(line)
                if parsed and parsed.get("badfilter"):
                    bad_keys.add(_rule_key(parsed))
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            for index, line in enumerate(handle):
                if index >= MAX_FILTER_LINES:
                    _log.warning("filter file exceeds the line limit; truncated")
                    break
                if len(line) > MAX_FILTER_LINE_CHARS:
                    continue
                parsed = _parse_filter_rule(line)
                if not parsed or parsed.get("badfilter"):
                    continue
                if _rule_key(parsed) in bad_keys:
                    continue
                if parsed.get("plain"):
                    (allowed if parsed["kind"] == "allow" else blocked).add(
                        parsed["domain"]
                    )
                else:
                    if len(conditional) >= MAX_MERGED_RULES:
                        _log.warning("filter file exceeds the rule limit; truncated")
                        break
                    conditional.append(parsed)
    except OSError as exc:
        _log.warning("could not read the filter file (%s)", type(exc).__name__)
    return blocked, allowed, conditional


def load_filter_file(path) -> tuple[set[str], set[str]]:
    """Parse a bounded filter file into ``(blocked, allowed)`` domain sets.

    Bounds are explicit because the file can come from a subscription: an
    unbounded read is a memory-exhaustion path. Option-bearing rules are kept
    separately by :func:`_load_filter_compiled`; unsupported syntax is skipped
    (see docs/audit/MEI_BROWSER_COMPATIBILITY_MATRIX.md) rather than guessed.
    """
    blocked, allowed, _conditional = _load_filter_compiled(path)
    return blocked, allowed


MAX_COSMETIC_RULES = 20_000
MAX_COSMETIC_SELECTOR_CHARS = 300
MAX_COSMETIC_CSS_CHARS = 400_000
_COSMETIC_SELECTOR_RE = re.compile(r"^[A-Za-z0-9 _.#:\[\]=\"'()~^$*+>,-]+$")


def _parse_cosmetic_rule(line: str) -> dict | None:
    """Parse ``domain##selector`` / ``domain#@#selector`` element-hiding rules.

    Only plain CSS selectors made of identifier/attribute/combinator characters
    are accepted: no ``{``/``}``/``;``/comments/newlines (so a rule can never
    smuggle CSS declarations or break out of the injected ``<style>``), no
    scriptlet syntax (``+js(...)``) and no extended syntax (``#?#``/``#$#``).
    """
    text = str(line or "").strip()
    if not text or text.startswith(("!", "[")) or len(text) > 4096:
        return None
    if "#@#" in text:
        marker = "#@#"
        kind = "allow"
    elif "##" in text and "#?#" not in text and "#$#" not in text and "#%#" not in text:
        marker = "##"
        kind = "hide"
    else:
        return None
    domains_part, selector = text.split(marker, 1)
    selector = selector.strip()
    if (
        not selector
        or len(selector) > MAX_COSMETIC_SELECTOR_CHARS
        or not _COSMETIC_SELECTOR_RE.fullmatch(selector)
        or selector.startswith("@")
        or "/*" in selector
        or "+js(" in selector.lower()
        or not re.search(r"[A-Za-z0-9]", selector)
    ):
        return None
    include = []
    exclude = []
    if domains_part.strip():
        for raw in domains_part.split(",")[:50]:
            item = raw.strip()
            if not item:
                continue
            negated = item.startswith("~")
            domain = item[1:].strip() if negated else item
            domain = domain.lstrip(".").rstrip(".").lower()
            if not _DOMAIN_RE.fullmatch(domain):
                return None
            (exclude if negated else include).append(domain)
        if not include and not exclude:
            return None
    return {"kind": kind, "domains": include, "exclude_domains": exclude, "selector": selector}


def _load_cosmetic_rules(path) -> list[dict]:
    """Parse bounded cosmetic filters from a filter file (empty on failure)."""
    rules: list[dict] = []
    if not path or not os.path.isfile(path):
        return rules
    try:
        if os.path.getsize(path) > MAX_FILTER_FILE_BYTES:
            return rules
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            for index, line in enumerate(handle):
                if index >= MAX_FILTER_LINES or len(rules) >= MAX_COSMETIC_RULES:
                    break
                if len(line) > MAX_FILTER_LINE_CHARS:
                    continue
                parsed = _parse_cosmetic_rule(line)
                if parsed:
                    rules.append(parsed)
    except OSError as exc:
        _log.warning("could not read cosmetic rules (%s)", type(exc).__name__)
    return rules


def cosmetic_css_for_url(rules, url_str: str) -> str:
    """Return the element-hiding CSS for one page URL, or ``""``.

    Domain-scoped rules match the host or its subdomains; ``~domain`` excludes
    them; ``#@#`` exceptions cancel a matching hide rule. The output is capped
    so a huge subscription cannot build an unbounded style sheet.
    """
    if not rules:
        return ""
    host = ""
    try:
        host = (QUrl(url_str).host() or "").lower().rstrip(".")
    except Exception:
        host = ""
    hidden = []
    allowed = set()
    for rule in rules:
        domains = rule.get("domains") or []
        excludes = rule.get("exclude_domains") or []
        if excludes and host and _matches_domain(host, excludes):
            continue
        if domains and not _matches_domain(host, domains):
            continue
        if rule.get("kind") == "allow":
            allowed.add(rule.get("selector") or "")
        else:
            hidden.append(rule.get("selector") or "")
    out = []
    total = 0
    seen = set()
    for selector in hidden:
        if not selector or selector in allowed or selector in seen:
            continue
        seen.add(selector)
        block = f"{selector}{{display:none !important;}}\n"
        total += len(block)
        if total > MAX_COSMETIC_CSS_CHARS:
            break
        out.append(block)
    return "".join(out)


def build_cosmetic_css_js(css: str) -> str:
    """JS that installs/removes the single cosmetic-filter style element."""
    import json as _json

    if not css:
        return (
            "var el=document.getElementById('mei-adblock-cosmetic');"
            " if(el&&el.parentNode) el.parentNode.removeChild(el);"
        )
    return (
        "(function(){try{var css=" + _json.dumps(css) + ";"
        "var el=document.getElementById('mei-adblock-cosmetic');"
        "if(!el){el=document.createElement('style');el.id='mei-adblock-cosmetic';"
        "(document.head||document.documentElement).appendChild(el);}"
        "if(el.textContent!==css) el.textContent=css;}catch(e){}})();"
    )


def load_domains_from_filter_file(path):
    """Block rules only (back-compat wrapper around :func:`load_filter_file`)."""
    return load_filter_file(path)[0]


def _cache_filename(name, url):
    """A safe, stable cache name: sanitized label + URL hash, never raw input."""
    digest = hashlib.sha256(str(url).encode("utf-8")).hexdigest()[:16]
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(name or "")).strip(".-")[:40]
    return f"{slug or 'subscription'}-{digest}.txt"


def _atomic_write_text(path, text):
    """Write beside the target and ``os.replace``: no partial cache file."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".adblock-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            try:
                os.remove(temporary)
            except OSError as exc:
                _log.debug("could not remove filter-cache temp %s: %s", temporary, exc)


def _bounded_rules(text):
    """Return ``(rules, error)``; an error means the list must not replace cache."""
    rules = []
    seen = set()
    for index, raw in enumerate(str(text or "").splitlines()):
        if index >= MAX_FILTER_LINES:
            return [], "the list has too many lines"
        if len(raw) > MAX_FILTER_LINE_CHARS:
            return [], "a filter line is too long"
        line = raw.strip()
        if not line or line.startswith(("!", "[")):
            continue
        if not _parse_filter_rule(line):
            # Unsupported syntax (cosmetic filters, unsafe regex, unsupported
            # options) is skipped by design; it is not silently treated as a
            # domain rule.
            continue
        if line in seen:
            continue
        if len(rules) >= MAX_MERGED_RULES:
            return [], "the list has too many rules"
        seen.add(line)
        rules.append(line)
    return rules, ""


def fetch_and_update_subscriptions(
    base_dir,
    should_cancel=None,
    *,
    timeout: float = safe_http.DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = MAX_FILTER_FILE_BYTES,
    fetcher=None,
):
    """Download filter lists and replace the merged cache only when it is safe.

    Guarantees:

    * each URL is validated (HTTPS only) before any request;
    * DNS is resolved and every answer validated by ``safe_http``; the socket
      connects to the validated IP, so a redirect cannot reach the local network;
    * a failed, truncated, oversized, malformed or empty download never replaces
      the last known-good cache for that subscription;
    * cache names are derived from a sanitized label + URL hash, so a
      subscription name cannot traverse paths;
    * one subscription failing does not disable the others;
    * status is returned per subscription instead of being swallowed.

    Returns a list of ``{name, status, error, rules}`` dictionaries. Statuses:
    ``updated``, ``unchanged``, ``cached``, ``failed``, ``rejected``,
    ``cancelled``, ``busy``.
    """
    if not _SUBSCRIPTION_LOCK.acquire(blocking=False):
        return [{"name": "", "status": "busy", "error": "Another refresh is already running.", "rules": 0}]
    try:
        from litebrowser.core import prefs

        try:
            configured = prefs.get_adblock_subscriptions(base_dir)
        except Exception:  # noqa: BLE001 - prefs failure must not crash refresh
            configured = []
        if not isinstance(configured, list):
            configured = []

        results = []
        cached_dir = os.path.join(base_dir, "adblock_cache")
        merged = []
        merged_seen = set()
        seen_urls = set()

        for raw in configured[:MAX_SUBSCRIPTIONS]:
            if not isinstance(raw, dict):
                continue
            if should_cancel is not None and should_cancel():
                results.append({"name": "", "status": "cancelled", "error": "Cancelled.", "rules": 0})
                break
            name = str(raw.get("name") or "subscription")[:80]
            raw_url = str(raw.get("url") or "").strip()
            try:
                url = safe_http.normalize_http_url(raw_url)
                scheme = url.split(":", 1)[0].lower()
                if scheme != "https":
                    raise ValueError("Filter lists must be downloaded over HTTPS.")
            except (safe_http.UnsafeUrl, ValueError) as exc:
                results.append(
                    {"name": name, "status": "rejected", "error": str(exc)[:200], "rules": 0}
                )
                _log.warning("subscription %r rejected: %s", name, type(exc).__name__)
                continue
            if url in seen_urls:
                results.append({"name": name, "status": "unchanged", "error": "", "rules": 0})
                continue
            seen_urls.add(url)

            cache_path = os.path.join(cached_dir, _cache_filename(name, url))
            rules = []
            status = "failed"
            error = ""
            try:
                call = fetcher or safe_http.fetch
                request = {
                    "timeout": timeout,
                    "max_bytes": max_bytes,
                    "headers": {
                        "User-Agent": f"Mei/{app_version.APP_VERSION}",
                        "Accept": "text/plain,text/*;q=0.9,*/*;q=0.1",
                    },
                }
                if fetcher is None:
                    # A subscription refresh must follow the same proxy policy
                    # as Page Monitor.  The explicit direct preference is the
                    # only way to bypass a configured app proxy.
                    request["proxy_config"] = prefs.get_proxy_config(base_dir)
                    request["proxy_mode"] = (
                        "direct" if prefs.get_page_monitor_direct(base_dir) else "auto"
                    )
                response = call(url, **request)
                if int(getattr(response, "status", 0) or 0) >= 400:
                    raise ValueError(f"The server returned HTTP {int(response.status)}.")
                text = bytes(getattr(response, "body", b"") or b"").decode("utf-8", errors="replace")
                rules, problem = _bounded_rules(text)
                if problem:
                    raise ValueError(problem)
                if not rules:
                    raise ValueError("The list contained no usable domain rules.")
                previous = ""
                if os.path.isfile(cache_path):
                    with open(cache_path, "r", encoding="utf-8", errors="replace") as handle:
                        previous = handle.read(MAX_FILTER_FILE_BYTES + 1)
                if previous == text:
                    status = "unchanged"
                else:
                    _atomic_write_text(cache_path, text)
                    status = "updated"
            except Exception as exc:  # noqa: BLE001 - per-subscription isolation
                error = str(exc)[:200]
                cached_text = ""
                if os.path.isfile(cache_path):
                    try:
                        with open(cache_path, "r", encoding="utf-8", errors="replace") as handle:
                            cached_text = handle.read(MAX_FILTER_FILE_BYTES + 1)
                    except OSError:
                        cached_text = ""
                rules, problem = _bounded_rules(cached_text) if cached_text else ([], "no cache")
                if rules and not problem:
                    status = "cached"
                    _log.warning("subscription %r failed; using last-known-good cache", name)
                else:
                    status = "failed"
                    _log.warning("subscription %r failed with no usable cache", name)

            for line in rules:
                if line in merged_seen:
                    continue
                if len(merged) >= MAX_MERGED_RULES:
                    break
                merged_seen.add(line)
                merged.append(line)
            results.append({"name": name, "status": status, "error": error, "rules": len(rules)})

        if merged:
            merged_path = os.path.join(cached_dir, "_merged.txt")
            body = chr(10).join(merged)
            previous = ""
            if os.path.isfile(merged_path):
                try:
                    with open(merged_path, "r", encoding="utf-8", errors="replace") as handle:
                        previous = handle.read(MAX_FILTER_FILE_BYTES + 1)
                except OSError:
                    previous = ""
            if previous != body:
                _atomic_write_text(merged_path, body)
            try:
                prefs.set_adblock_filter_file(base_dir, merged_path)
            except Exception:  # noqa: BLE001 - never lose the parsed result over a pref write
                _log.warning("could not point the filter setting at the merged cache")
        return results
    finally:
        _SUBSCRIPTION_LOCK.release()


_DNR_RESOURCE_MAP = {
    "main_frame": "document",
    "sub_frame": "subdocument",
    "stylesheet": "stylesheet",
    "script": "script",
    "image": "image",
    "font": "font",
    "object": "object",
    "xmlhttprequest": "xmlhttprequest",
    "ping": "ping",
    "csp_report": "other",
    "media": "media",
    "websocket": "websocket",
    "webtransport": "websocket",
    "webbundle": "other",
    "other": "other",
}


def _compile_dnr_url_filter(url_filter: str, flags: int):
    """Compile a declarativeNetRequest ``urlFilter``; returns regex or None.

    ``None`` is also returned for a match-all rule; callers distinguish that
    from a compile failure by checking the input before calling.
    """
    if not url_filter:
        return None
    body = url_filter
    prefix = ""
    trailing = False
    if body.startswith("||"):
        body = body[2:]
        prefix = r"^[A-Za-z][A-Za-z0-9+.-]*://(?:[^/?#]*\.)?"
    elif body.startswith("|"):
        body = body[1:]
        prefix = "^"
    if body.endswith("|"):
        trailing = True
        body = body[:-1]
    if not body:
        return None
    pattern = prefix + _translate_url_pattern(body)
    if trailing:
        pattern += "$"
    try:
        return re.compile(pattern, flags)
    except re.error:
        return None


def _compile_dnr_rule(rule: dict) -> dict | None:
    """Compile one normalised DNR rule for fast interceptor matching."""
    if not isinstance(rule, dict):
        return None
    action = str(rule.get("action") or "").lower()
    if action not in ("block", "allow"):
        return None
    flags = 0 if rule.get("case_sensitive") else re.IGNORECASE
    raw_filter = str(rule.get("url_filter") or "")
    raw_regex = str(rule.get("regex_filter") or "")
    regex = None
    if raw_regex:
        regex = _compile_safe_regex(raw_regex, flags)
        if regex is None:
            return None
    elif raw_filter:
        regex = _compile_dnr_url_filter(raw_filter, flags)
        if raw_filter != "*" and regex is None:
            # ``||``/``|`` with an empty body is malformed; a lone ``*`` is
            # match-all and stays regex=None.
            return None
    else:
        if not (
            rule.get("request_domains") or rule.get("excluded_request_domains")
            or rule.get("initiator_domains") or rule.get("excluded_initiator_domains")
            or rule.get("resource_types") or rule.get("excluded_resource_types")
            or rule.get("request_methods") or rule.get("excluded_request_methods")
        ):
            return None

    def _frozen(values):
        return frozenset(str(value).lower() for value in (values or []))

    mapped_types = {_DNR_RESOURCE_MAP.get(value, value) for value in _frozen(rule.get("resource_types"))}
    mapped_excluded = {_DNR_RESOURCE_MAP.get(value, value) for value in _frozen(rule.get("excluded_resource_types"))}
    try:
        priority = int(rule.get("priority", 1))
    except (TypeError, ValueError):
        priority = 1
    return {
        "extension_id": str(rule.get("extension_id") or ""),
        "id": str(rule.get("id") or ""),
        "priority": max(1, min(1000, priority)),
        "action": action,
        "regex": regex,
        "request_domains": _frozen(rule.get("request_domains")),
        "excluded_request_domains": _frozen(rule.get("excluded_request_domains")),
        "initiator_domains": _frozen(rule.get("initiator_domains")),
        "excluded_initiator_domains": _frozen(rule.get("excluded_initiator_domains")),
        "resource_types": frozenset(mapped_types),
        "excluded_resource_types": frozenset(mapped_excluded),
        "request_methods": _frozen(rule.get("request_methods")),
        "excluded_request_methods": _frozen(rule.get("excluded_request_methods")),
    }


def _dnr_rule_matches(rule: dict, url_str: str, host: str, page_host: str, resource_type: str, method: str) -> bool:
    """Match one compiled DNR rule against a request."""
    if rule["request_domains"] and not _matches_domain(host, rule["request_domains"]):
        return False
    if rule["excluded_request_domains"] and _matches_domain(host, rule["excluded_request_domains"]):
        return False
    if rule["initiator_domains"] and not _matches_domain(page_host, rule["initiator_domains"]):
        return False
    if rule["excluded_initiator_domains"] and _matches_domain(page_host, rule["excluded_initiator_domains"]):
        return False
    rtype = (resource_type or "").lower()
    if rule["resource_types"] and rtype not in rule["resource_types"]:
        return False
    if rule["excluded_resource_types"] and rtype in rule["excluded_resource_types"]:
        return False
    method_lower = (method or "").lower()
    if rule["request_methods"] and method_lower not in rule["request_methods"]:
        return False
    if rule["excluded_request_methods"] and method_lower in rule["excluded_request_methods"]:
        return False
    regex = rule.get("regex")
    if regex is not None and not regex.search(url_str):
        return False
    return True


class TrackingBlocker(QWebEngineUrlRequestInterceptor):
    def __init__(self, parent=None, base_dir=None):
        super().__init__(parent)
        self._base_dir = base_dir
        self.https_only = False
        self.strip_client_hints = True
        self._blocked_domains = frozenset(_default_blocked_domains())
        self._filter_file_domains = set()
        self._filter_file_allowed = set()
        self._filter_conditional = []
        self._filter_cosmetic = []
        self._extension_rules = []
        self._conditional_index = None
        self._all_blocked_domains = self._blocked_domains
        self.shield_always = False
        self.shield_active = False
        self._shield_custom = set()
        if base_dir:
            self.reload_filter_file()
            self._reload_privacy_prefs()
            self._reload_shield_state()

    def reload_filter_file(self):
        if not self._base_dir:
            return
        try:
            from litebrowser.core import prefs
            path = prefs.get_adblock_filter_file(self._base_dir)
            (
                self._filter_file_domains,
                self._filter_file_allowed,
                self._filter_conditional,
            ) = _load_filter_compiled(path)
            self._filter_cosmetic = _load_cosmetic_rules(path)
        except Exception:
            self._filter_file_domains = set()
            self._filter_file_allowed = set()
            self._filter_conditional = []
            self._filter_cosmetic = []
        self._conditional_index = None
        self._all_blocked_domains = self._blocked_domains | frozenset(self._filter_file_domains)

    def set_extension_rules(self, rules):
        """Install compiled static DNR rules from enabled MV3 extensions.

        Higher ``priority`` wins; at the same priority ``allow`` wins over
        ``block`` (Chrome's tie-break for extension rules).
        """
        compiled = []
        for rule in rules or []:
            item = _compile_dnr_rule(rule)
            if item is not None:
                compiled.append(item)
        compiled.sort(key=lambda item: (-item["priority"], 0 if item["action"] == "allow" else 1))
        self._extension_rules = compiled

    def _extension_decision(self, url_str: str, host: str, page_host: str, resource_type: str, method: str) -> str:
        for rule in getattr(self, "_extension_rules", ()):
            if _dnr_rule_matches(rule, url_str, host, page_host, resource_type, method):
                return rule["action"]
        return ""

    def cosmetic_css_for_url(self, url_str: str) -> str:
        """Element-hiding CSS for a page URL from the loaded filter file."""
        return cosmetic_css_for_url(getattr(self, "_filter_cosmetic", ()), url_str)

    def reload_privacy_prefs(self):
        """Re-read privacy preferences after the user toggles them in a dialog."""
        self._reload_privacy_prefs()

    def _reload_privacy_prefs(self):
        if not self._base_dir:
            return
        try:
            from litebrowser.core import prefs
            # ``strict_referrer`` is deliberately not read: the engine already
            # enforces strict-origin-when-cross-origin, and the old preference
            # never had an enforcement path (see .ai/security/SECURITY_FINDINGS).
            self.strip_client_hints = bool(prefs.get_strip_client_hints(self._base_dir))
            self.sign_in_compat = bool(prefs.get_chrome_compat_shim(self._base_dir))
            self.shield_always = bool(prefs.get_pref(self._base_dir, "shield_always_on", False))
            self._shield_custom = set(prefs.get_pref(self._base_dir, "shield_custom_hosts", []) or [])
        except Exception as exc:
            # Keeps whatever flags were loaded before the failure; says so instead
            # of quietly running with stale privacy settings.
            _log.warning("could not reload privacy prefs; keeping current settings: %s", exc)

    def _reload_shield_state(self):
        """Shield is on when 'always' is set OR a focus pour is running —
        the quiet café kicks distractions out while you work."""
        self.shield_active = bool(
            getattr(self, "shield_always", False) or focus_service.focus_status(self._base_dir).get("running")
        )

    def _is_shielded_host(self, host: str) -> bool:
        if not self.shield_active:
            return False
        if host in self._shield_custom:
            return True
        for domain in _DISTRACTION_HOSTS:
            if host == domain or host.endswith("." + domain):
                return True
        return False

    def _is_trusted_challenge_url(self, host: str) -> bool:
        host = (host or "").lower().rstrip(".")
        return any(host == domain or host.endswith("." + domain) for domain in _trusted_challenge_domains())

    def _is_blocked_host(self, host: str) -> bool:
        """O(labels) suffix lookup instead of a linear scan over the block list.

        An ``@@`` exception wins over every blocking rule, including the built-in
        list: that precedence is the only thing that makes an allowlist entry
        useful when a subscription blocks a whole CDN.
        """
        host = (host or "").lower().rstrip(".")
        if not host:
            return False
        if _matches_domain(host, getattr(self, "_filter_file_allowed", ())):
            return False
        return _matches_domain(host, self._all_blocked_domains)

    def _conditional_index_for(self, rules):
        index = getattr(self, "_conditional_index", None)
        if index is not None and index.get("rules") is rules:
            return index
        by_domain = {}
        generic = []
        for rule in rules:
            domain = rule.get("domain") or ""
            if domain:
                by_domain.setdefault(domain, []).append(rule)
            else:
                generic.append(rule)
        index = {"rules": rules, "by_domain": by_domain, "generic": generic}
        self._conditional_index = index
        return index

    def _conditional_candidates(self, rules, host: str) -> list[dict]:
        index = self._conditional_index_for(rules)
        candidates = list(index["generic"])
        labels = host.split(".") if host else []
        for position in range(len(labels)):
            bucket = index["by_domain"].get(".".join(labels[position:]))
            if bucket:
                candidates.extend(bucket)
        return candidates

    def _conditional_rule_matches(self, rule, url_str: str, host: str, page_host: str, rtype: str, lowered: str) -> bool:
        options = rule.get("options") or {}
        if not _domain_rule_allows_domain(
            options.get("domains"), options.get("exclude_domains"), page_host
        ):
            return False
        page_reg = _registrable_domain(page_host) if page_host else ""
        req_reg = _registrable_domain(host)
        party = options.get("party")
        if party == "third" and not (page_reg and req_reg and page_reg != req_reg):
            return False
        if party == "first" and page_reg and req_reg and page_reg != req_reg:
            return False
        types = options.get("types")
        if types and rtype not in types:
            return False
        token = rule.get("token") or ""
        if token:
            haystack = url_str if options.get("match_case") else lowered
            if token not in haystack:
                return False
        regex = rule.get("regex")
        if regex is not None and not regex.search(url_str):
            return False
        return True

    def _conditional_rule_blocks(self, url_str: str, host: str, page_host: str, resource_type: str) -> bool:
        """Evaluate option/path rules (``$third-party``, ``$domain=``, types,
        wildcard URL patterns, regex subset, ``@@`` exceptions).

        Domain-anchored rules are bucketed by host suffix; generic URL rules
        use a literal-token prefilter before their bounded regex. An ``@@``
        exception still wins over every blocking rule. ``$removeparam`` rules
        are applied as URL redirects, not blocks. ``page_host`` is the
        first-party host when known; empty page_host only satisfies rules with
        no domain restriction and treats party as first-party.
        """
        rules = getattr(self, "_filter_conditional", None)
        if not rules:
            return False
        if _matches_domain(host, getattr(self, "_filter_file_allowed", ())):
            return False
        candidates = self._conditional_candidates(rules, host)
        if not candidates:
            return False
        rtype = (resource_type or "").lower()
        matched_allow = False
        matched_block = False
        lowered = url_str.lower()
        for rule in candidates:
            options = rule.get("options") or {}
            if options.get("removeparam"):
                continue
            if not self._conditional_rule_matches(rule, url_str, host, page_host, rtype, lowered):
                continue
            if rule.get("kind") == "allow":
                matched_allow = True
            else:
                matched_block = True
        if matched_allow:
            return False
        return matched_block

    def _conditional_removeparam_url(self, url_str: str, host: str, page_host: str, resource_type: str) -> str:
        """Return a query-cleaned URL when a matching ``$removeparam`` rule applies."""
        rules = getattr(self, "_filter_conditional", None)
        if not rules:
            return ""
        if _matches_domain(host, getattr(self, "_filter_file_allowed", ())):
            return ""
        candidates = self._conditional_candidates(rules, host)
        if not candidates:
            return ""
        rtype = (resource_type or "").lower()
        lowered = url_str.lower()
        remove_names: set[str] = set()
        for rule in candidates:
            options = rule.get("options") or {}
            param = options.get("removeparam")
            if not param:
                continue
            if not self._conditional_rule_matches(rule, url_str, host, page_host, rtype, lowered):
                continue
            remove_names.add(param.lower())
        if not remove_names:
            return ""
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

        try:
            parts = urlsplit(url_str)
            pairs = parse_qsl(parts.query, keep_blank_values=True)
        except ValueError:
            return ""
        kept = [(key, value) for key, value in pairs if key.lower() not in remove_names]
        if len(kept) == len(pairs):
            return ""
        new_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept, doseq=True), parts.fragment))
        return new_url if new_url != url_str else ""

    def _apply_compat_headers(self, info, host):
        """Real Client Hints for an allowlisted sign-in origin.

        This is the only compatibility mechanism left. It is network-layer
        (the page's JavaScript is untouched), origin-scoped (see
        ``engine_identity.SIGN_IN_COMPAT_HOSTS``) and opt-in. Values come from
        the running Chromium build, so ``sec-ch-ua`` can never claim a version
        the engine is not, and the brand list names Chromium and Mei rather
        than impersonating Google Chrome.
        """
        from litebrowser.browser import engine_identity

        major, full = _detect_chrome_versions()
        if not major or not full:
            # No hints at all beats hints naming a version the engine is not.
            return
        for key, value in engine_identity.client_hint_headers(major, full).items():
            info.setHttpHeader(key, value)
        # A real platform version is Chromium-specific and not exposed to us;
        # omit it rather than assert a Windows build the machine may not run.
        info.setHttpHeader(b"sec-ch-ua-platform-version", b"")

    def _apply_https_upgrade(self, info, url_str):
        """Auto-upgrade http:// to https:// (localhost exempt). Returns True
        when the request was redirected (caller must stop processing)."""
        if not self.https_only or not url_str.startswith("http://"):
            return False
        from urllib.parse import urlparse

        try:
            hostname = (urlparse(url_str).hostname or "").lower()
        except Exception:
            hostname = ""
        if not hostname or hostname in ("localhost", "127.0.0.1", "::1"):
            return False
        # Chrome-style auto-upgrade keeps the page working when the site
        # supports TLS (v6.4 served a bare ERR page instead).
        info.redirect(QUrl("https://" + url_str[len("http://"):]))
        return True

    def interceptRequest(self, info):
        from litebrowser.browser import engine_identity

        url_str = info.requestUrl().toString()
        host = info.requestUrl().host().lower()
        # Sign-in origins only. A registrable-domain match here would exempt
        # ordinary pages on those domains from the device-info stripping.
        is_compat = engine_identity.is_sign_in_host(host)
        is_challenge = self._is_trusted_challenge_url(host)
        sign_in_compat = bool(getattr(self, "sign_in_compat", False))
        if is_compat and sign_in_compat:
            # Sign-in origins reject an embedded engine that sends no Client
            # Hints. Send the engine's real ones — never a fabricated Chrome
            # fingerprint, and never on ordinary browsing.
            self._apply_compat_headers(info, host)
        if not is_challenge:
            info.setHttpHeader(b"DNT", b"1")
            info.setHttpHeader(b"Sec-GPC", b"1")
            # Referrer-Policy is intentionally NOT set as a request header here.
            # Doing so would trigger CORS preflights on cross-origin requests
            # because referrer-policy is not CORS-safelisted and Google et al.
            # don't include it in Access-Control-Allow-Headers.
            # Qt WebEngine already enforces
            # strict-origin-when-cross-origin by default.
            if self.strip_client_hints and not is_compat:
                # These headers leak OS / CPU / GPU details to every site.
                # Compatibility hosts above already got their own values; for
                # everyone else we strip them entirely.
                for h in (
                    b"sec-ch-ua-platform-version",
                    b"sec-ch-ua-arch",
                    b"sec-ch-ua-bitness",
                    b"sec-ch-ua-model",
                    b"sec-ch-ua-full-version",
                    b"sec-ch-ua-full-version-list",
                    b"sec-ch-ua-wow64",
                ):
                    info.setHttpHeader(h, b"")

        if self._apply_https_upgrade(info, url_str):
            return

        if is_challenge:
            return
        try:
            page_host = (info.firstPartyUrl().host() or "").lower()
        except Exception:
            page_host = ""
        resource_type = _resource_type_from_info(info)
        method = ""
        try:
            raw_method = info.requestMethod()
            method = raw_method.decode("ascii", "ignore") if isinstance(raw_method, bytes) else str(raw_method)
        except Exception:
            method = ""
        extension_decision = self._extension_decision(
            url_str, host, page_host, resource_type, method
        )
        if extension_decision == "block":
            info.block(True)
            return
        if extension_decision != "allow":
            # Distraction Shield: silent-block social/autoplay while a pour runs
            # (or when 'always on'). Checked after compat hosts so test pages work.
            if self.shield_active and self._is_shielded_host(host):
                info.block(True)
                return
            if self._is_blocked_host(host):
                info.block(True)
                return
            if self._conditional_rule_blocks(url_str, host, page_host, resource_type):
                info.block(True)
                return
        redirected = self._conditional_removeparam_url(
            url_str, host, page_host, resource_type
        )
        if redirected:
            info.redirect(QUrl(redirected))
            return
