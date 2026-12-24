# SPDX-License-Identifier: GPL-3.0-only
"""Read Marketplace metadata, pin downloads, and stage untrusted packages."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import __version__, themes
from .core import Error, digest, identifier

MAX_FILE = 4 * 1024 * 1024
REPO = r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}"
API = "https://api.github.com"
SUPPORTED = {
    "Player",
    "LocalStorage",
    "showNotification",
    "Menu",
    "Playbar",
    "Topbar",
    "Keyboard",
    "PopupModal",
    "URI",
    "SVGIcons",
    "Config",
    "Mousetrap",
    "Platform",
    "ContextMenu",
    "Locale",
    "React",
    "ReactDOM",
    "ReactDOMServer",
    "ReactJSX",
    "CosmosAsync",
    "Events",
    "Snackbar",
    "Tippy",
    "TippyProps",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download(url):
    req = Request(url, headers={"User-Agent": f"AquaTune/{__version__}"})
    try:
        with build_opener(NoRedirect).open(req, timeout=15) as response:
            data = response.read(MAX_FILE + 1)
    except HTTPError as exc:
        tip = " (possible GitHub rate limit)" if exc.code in (403, 429) else ""
        raise Error(f"GitHub HTTP {exc.code}{tip} for {url}") from None
    except URLError as exc:
        raise Error(f"GitHub unavailable: {exc.reason}") from None
    if len(data) > MAX_FILE:
        raise Error("Download exceeds 4 MiB")
    return data


def repo_id(value):
    if not isinstance(value, str) or not re.fullmatch(REPO, value):
        raise Error("Use a GitHub repository in owner/repo format")
    return value


def search(query="", kind="extension", page=1):
    if kind not in ("theme", "extension") or not 1 <= page <= 50 or len(query) > 120:
        raise Error("Invalid search parameters")
    params = urlencode(
        {"q": f"topic:spicetify-{kind}s {query}".strip(), "per_page": 20, "page": page, "sort": "stars"}
    )
    results = json.loads(download(f"{API}/search/repositories?{params}"))
    return [
        {
            "repo": repo_id(r["full_name"]),
            "description": r.get("description") or "",
            "stars": r["stargazers_count"],
        }
        for r in results["items"]
    ]


def check_ref(ref):
    if not isinstance(ref, str) or not re.fullmatch(r"[\w./+-]{1,200}", ref):
        raise Error("Invalid GitHub ref")
    if (
        ".." in ref
        or ref.endswith(".")
        or any(not part or part.startswith(".") or part.endswith(".lock") for part in ref.split("/"))
    ):
        raise Error("Invalid GitHub ref")


def pin(repo, ref):
    repo_id(repo)
    check_ref(ref)
    if re.fullmatch("[0-9a-f]{40}", ref):
        return ref
    params = urlencode({"sha": ref, "per_page": 1})
    commits = json.loads(download(f"{API}/repos/{repo}/commits?{params}"))
    if not commits or not re.fullmatch("[0-9a-f]{40}", commits[0]["sha"]):
        raise Error(f"Cannot resolve {repo}@{ref}")
    return commits[0]["sha"]


def relative(value):
    if not isinstance(value, str):
        raise Error("Invalid file name in manifest")
    path = value.removeprefix("./")
    if (
        not path
        or len(path) > 512
        or re.search(r"[\\:%?#\x00-\x1f]", path)
        or any(part in ("", ".", "..") for part in path.split("/"))
    ):
        raise Error("Expected a repository-relative file name")
    return path


def raw(repo, revision, path):
    return download(
        f"https://raw.githubusercontent.com/{repo_id(repo)}/{revision}/{quote(relative(path))}"
    )


def local(root, path):
    target = (root / relative(path)).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise Error(f"Missing or external file: {path}")
    if target.stat().st_size > MAX_FILE:
        raise Error("Local file exceeds 4 MiB")
    return target.read_bytes()


def parse(data, kind=None, *, strict=False):
    try:
        entries = json.loads(data.decode("utf-8-sig"))
    except ValueError:
        raise Error("Invalid manifest.json") from None
    if isinstance(entries, dict):
        entries = [entries]
    if not isinstance(entries, list) or len(entries) > 512:
        raise Error("Expected one manifest or an array of up to 512 items")
    valid = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            continue
        if "schemes" in entry:
            entry_kind = "theme"
        elif str(entry.get("main", "")).lower().endswith((".js", ".mjs")):
            entry_kind = "extension"
        else:
            continue
        if kind is None or entry_kind == kind:
            valid.append({**entry, "kind": entry_kind})
    if strict and len(valid) != len(entries):
        raise Error("Every manifest entry needs a name and a JavaScript main or theme schemes file")
    if not valid:
        if kind is not None:
            raise Error(f"No {kind} found in manifest.json")
        raise Error("No extension or color.ini theme found in manifest.json")
    if len({(entry["kind"], entry["name"].casefold()) for entry in valid}) != len(valid):
        raise Error("Duplicate package names in manifest.json")
    return valid


def listing(repo, ref=None, kind=None):
    sha = pin(repo, "HEAD" if ref is None else ref)
    return sha, parse(raw(repo, sha, "manifest.json"), kind)


def choose(entries, name):
    matches = [e for e in entries if name is None or e["name"].casefold() == name.casefold()]
    if len({e["kind"] for e in matches}) > 1:
        raise Error("Select a package with --type extension or --type theme and optionally --name")
    if len(matches) != 1:
        raise Error("Select one --name from " + ", ".join(e["name"] for e in entries))
    return matches[0]


def scan(code):
    """Hints only. Dynamic lookups are not reliably detectable."""
    literals = re.compile(
        r"""(?:^|(?<=[=(:,!&|?;{}\[])|(?<==>)|\breturn\b)\s*/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\r\n])*\]|[^/\\\[\r\n])+/[dgimsuvy]*|//[^\r\n\u2028\u2029]*|/\*.*?\*/|'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`""",
        flags=re.S,
    )

    def expressions(match):
        if not match[0].startswith("`"):
            return " "
        parts = re.findall(r"(?<!\\)\$\{(.*?)\}", match[0], re.S)
        return " ".join(literals.sub(" ", part) for part in parts)

    code = literals.sub(expressions, code)
    names = set(re.findall(r"\bSpicetify\s*\.\s*([A-Za-z_$][\w$]*)", code))
    imports = re.search(r"\bimport\s*\(", code)
    notes = []
    if "Platform" in names:
        notes.append("Some Platform APIs including session access are unavailable.")
    if imports:
        notes.append("Loads external code at runtime. Checksums cover the downloaded loader only.")
    if names - SUPPORTED:
        notes.append("Requires additional APIs: " + ", ".join(sorted(names - SUPPORTED)))
    if re.search(r"querySelector|getElements?By|MutationObserver", code):
        notes.append("Uses DOM selectors. Native Spotifast controls may be unavailable.")
    if re.search(r"\b(fetch|XMLHttpRequest|WebSocket)\b", code):
        notes.append("Requests network access. The lightweight engine runs offline.")
    return notes, bool(imports or names & {"React", "ReactDOM", "CosmosAsync"})


def installed_id(name):
    key = identifier(name)
    return "custom-" + key if key in themes.BUILTINS else key


@dataclass
class Package:
    meta: dict
    files: dict

    def save(self, store, *, replace=False, enable=False):
        if enable and self.meta["kind"] != "extension":
            raise Error(
                "--enable is for extensions only. Select an installed theme with aquatune theme."
            )
        key = installed_id(self.meta["name"])
        with store.edit() as profile:
            if key in profile["items"] and not replace:
                raise Error(f"{key} already installed. Use --replace to re-install.")
            for data in self.files.values():
                store.put(data)
            item = {**self.meta, "enabled": enable}
            profile["items"][key] = item
            if profile["theme"] == key:
                if item["kind"] != "theme":
                    raise Error("Cannot replace the active theme with an extension")
                profile["scheme"] = None
        return key


def collect(entry, source, revision, read):
    notes = []
    web = False
    if "aquatune" in entry:
        spec = entry["aquatune"]
        version = spec.get("api") if isinstance(spec, dict) else None
        if type(version) is not int or version != 1:
            raise Error("Unsupported AquaTune API. This build supports aquatune.api = 1")
    if entry["kind"] == "extension":
        paths = {"main": entry["main"]}
    else:
        paths = {key: entry[key] for key in ("schemes", "usercss") if entry.get(key)}
        if entry.get("include"):
            notes.append("Theme companion scripts require separate manual installation.")
    blobs = {}
    for field, path in paths.items():
        suffix = {"main": (".js", ".mjs"), "schemes": ".ini", "usercss": ".css"}[field]
        if not relative(path).lower().endswith(suffix):
            raise Error(f"Expected {suffix} for {field}")
        data = read(path)
        text = data.decode("utf-8-sig")
        if text.lstrip().lower().startswith(("<!doctype html", "<html")):
            raise Error(f"Unexpected file content in {path}")
        blobs[field] = data
        if field == "main":
            notes, web = scan(text)
    meta = {
        "name": entry["name"],
        "kind": entry["kind"],
        "source": source,
        "revision": revision,
        "notes": notes,
        "files": {k: digest(v) for k, v in blobs.items()},
    }
    if "aquatune" in entry:
        meta["aquatune"] = {"api": 1}
    if entry["kind"] == "extension" and entry["main"].lower().endswith(".mjs"):
        meta["module"] = True
        notes.append("ES module. Requires a browser environment.")
    if meta.get("module") or web:
        meta["web"] = True
    if source.lower() == "spikerko/spicy-lyrics":
        notes.append(
            "Spicy Lyrics support is unverified. AquaTune does not provide a Spotify session token."
        )
    if entry["kind"] == "theme":
        if "schemes" not in blobs:
            raise Error("Missing color.ini")
        meta["schemes"] = list(themes.schemes(blobs["schemes"]))
    return Package(meta, blobs)


def direct(path):
    return {"name": Path(path).stem, "main": path, "kind": "extension"}


def check_direct_options(name, kind):
    if name is not None or kind is not None:
        raise Error("--name and --type require a manifest.json")


def remote(repo, name=None, ref=None, direct_path=None, manifest_sha=None, kind=None):
    repo_id(repo)
    if direct_path is not None:
        check_direct_options(name, kind)
        revision = pin(repo, ref)
        entry = direct(direct_path)
    else:
        revision, entries = listing(repo, manifest_sha or ref, kind)
        entry = choose(entries, name)
        if "branch" in entry and ref is None:
            revision = pin(repo, entry["branch"])
    return collect(entry, repo, revision, lambda path: raw(repo, revision, path))


def file_ref(repo, parts):
    if re.fullmatch("[0-9a-f]{40}", parts[0]):
        return parts[0], "/".join(parts[1:])
    namespaces = ("heads", "tags")
    if parts[0] == "refs":
        if len(parts) < 4 or parts[1] not in namespaces:
            raise Error("Expected a refs/heads or refs/tags file URL")
        namespaces = (parts[1],)
        parts = parts[2:]
    path = relative("/".join(parts))
    matches = []
    for namespace in namespaces:
        prefix = namespace + "/" + parts[0]
        refs = json.loads(download(f"{API}/repos/{repo}/git/matching-refs/{quote(prefix)}"))
        qualified = f"refs/{namespace}/{path}"
        for item in refs:
            ref = item["ref"]
            if qualified.startswith(ref + "/"):
                matches.append((ref, qualified[len(ref) + 1 :]))
    if len(matches) != 1:
        raise Error("Missing or ambiguous GitHub ref. Use a full commit in the file URL.")
    return matches[0]


def install_source(source, name=None, ref=None, *, kind=None):
    if source.startswith("https://"):
        url = urlsplit(source)
        parts = unquote(url.path).strip("/").split("/")
        if url.netloc == "github.com" and len(parts) == 2:
            return remote("/".join(parts), name, ref, kind=kind)
        if url.netloc == "github.com" and parts[2:3] == ["blob"]:
            del parts[2]
        elif url.netloc != "raw.githubusercontent.com":
            raise Error("Use a GitHub repository, blob link or raw file link")
        if len(parts) < 4:
            raise Error("Expected a full GitHub file URL")
        repo = repo_id("/".join(parts[:2]))
        revision, path = file_ref(repo, parts[2:])
        if ref is not None and ref != revision:
            raise Error("--ref conflicts with the GitHub file URL")
        return remote(repo, name, revision, None if path == "manifest.json" else path, kind=kind)
    path = Path(source).expanduser()
    if ref is not None or not path.exists():
        if re.fullmatch(REPO, source):
            return remote(source, name, ref, kind=kind)
        if ref is not None:
            raise Error("--ref requires a GitHub repository")
        raise Error(f"File not found: {source}")
    if path.is_dir():
        root = path.resolve()
        filename = "manifest.json" if (root / "manifest.json").exists() else "color.ini"
    else:
        root, filename = path.parent.resolve(), path.name
    if filename == "manifest.json":
        entry = choose(parse(local(root, "manifest.json"), kind), name)
    else:
        check_direct_options(name, kind)
        if filename.lower().endswith((".js", ".mjs")):
            entry = direct(filename)
        elif filename == "color.ini":
            entry = {"name": root.name, "kind": "theme", "schemes": "color.ini"}
            if (root / "user.css").exists():
                entry["usercss"] = "user.css"
        else:
            raise Error("Expected a project directory, manifest.json, JavaScript file or color.ini")
    return collect(entry, str(path.resolve()), None, lambda file: local(root, file))


def stage(store, package):
    """Persist an inert download. No package code runs before explicit activation."""
    with store.edit() as p:
        for data in package.files.values():
            store.put(data)
        ticket = digest(json.dumps(package.meta, sort_keys=True).encode())
        p.setdefault("downloads", {})[ticket] = package.meta
    return {"ticket": ticket, **package.meta}


def finish(store, ticket, *, apply_theme=None):
    changes = {}
    with store.edit(changes) as p:
        meta = p.get("downloads", {}).pop(ticket, None)
        if not meta:
            raise Error("Download unavailable. Download the package again.")
        key = installed_id(meta["name"])
        if key in p["items"]:
            raise Error(f"{key} is already installed")
        for sha in meta["files"].values():
            store.get(sha)
        p["items"][key] = {**meta, "enabled": meta["kind"] == "extension"}
        if meta["kind"] == "theme":
            p.update(theme=key, scheme=meta["schemes"][0])
            if apply_theme:
                changes.update(apply_theme(p))
    return key
