# SPDX-License-Identifier: GPL-3.0-only
import argparse
import configparser
import json
import os
import shutil
import sys
from pathlib import Path

from . import __version__, clients, market, themes
from .core import Error, Store, config_dir


def parser():
    p = argparse.ArgumentParser(prog="aquatune", description="Customize Spotify and Spotifast")
    p.add_argument("--version", action="version", version=f"AquaTune {__version__} (GPL-3.0-only)")
    p.add_argument("--home", type=Path, default=os.getenv("AQUATUNE_HOME") or config_dir() / "aquatune")
    p.add_argument("--spotify-path", default=os.getenv("AQUATUNE_SPOTIFY_PATH"))
    p.add_argument("--spotifast-config", default=os.getenv("AQUATUNE_SPOTIFAST_CONFIG"))
    p.add_argument(
        "--spotifast-bin", default=os.getenv("AQUATUNE_SPOTIFAST_BIN") or clients.fast_binary()
    )
    commands = p.add_subparsers(dest="command")
    create = commands.add_parser("create", help="scaffold a new plugin or theme")
    create.add_argument("kind", choices=["extension", "theme"])
    create.add_argument("directory", type=Path)
    create.add_argument("--api", choices=["aquatune", "spicetify"], help="extension template")
    test = commands.add_parser("test", help="run a trusted local plugin with a simulated player")
    test.add_argument("directory", type=Path, nargs="?", default=Path("."))
    test.add_argument("--press", type=int, metavar="N", help="press action N (starting at 1)")
    commands.add_parser("tutorial", help="read the offline plugin tutorial for both players")
    for task in ("check", "pack"):
        command = commands.add_parser(task, help=task + " a local Marketplace project")
        command.add_argument("directory", type=Path, nargs="?", default=Path("."))
    desktop = commands.add_parser("open", help="open Marketplace inside Spotifast")
    desktop.add_argument("url", nargs="?", choices=["aquatune://marketplace", "aquatune://marketplace/"])
    web = commands.add_parser("web", help="open an enabled web extension with Spotifast")
    web.add_argument("id")
    web.add_argument("--identity", help=argparse.SUPPRESS)
    web.add_argument("--owner", type=int, help=argparse.SUPPRESS)
    commands.add_parser("engine", help="run native Spotifast extensions")
    commands.add_parser("ui", help="native client JSON request on stdin")
    companion = commands.add_parser(
        "companion", help="run enabled plugins with any Linux player that supports MPRIS"
    )
    companion.add_argument("--player", help="player name, such as swiftify or spotify")
    companion.add_argument("--list", action="store_true", help="show the players that are running")
    commands.add_parser("status", help="show discovered clients and current profile")
    commands.add_parser("setup", help="connect the built-in Marketplace to Spotify Desktop")
    commands.add_parser("list", help="list packages, hashes and compatibility hints")
    market_cmd = commands.add_parser(
        "marketplace", aliases=["market"], help="find Marketplace repositories and packages"
    )
    sub = market_cmd.add_subparsers(dest="operation", required=True)
    search = sub.add_parser("search")
    search.add_argument("query", nargs="?", default="")
    search.add_argument("--type", choices=["extension", "theme"], default="extension")
    search.add_argument("--page", type=int, default=1)
    show = sub.add_parser("show")
    show.add_argument("repo")
    show.add_argument("--ref")
    install = commands.add_parser(
        "install", help="stage a GitHub repo, .js, theme, URL or manifest.json"
    )
    install.add_argument("source")
    install.add_argument("--name", help="entry name for a multi-item manifest")
    install.add_argument(
        "--type", choices=["extension", "theme"], help="select a manifest entry by kind"
    )
    install.add_argument("--ref", help="pin a GitHub commit or branch")
    install.add_argument("--sha256", help="check an extension's expected digest")
    install.add_argument(
        "--enable", action="store_true", help="trust and enable this extension immediately"
    )
    install.add_argument("--replace", action="store_true", help="replace an existing ID")
    migrate = commands.add_parser(
        "import", help="import configured local Spicetify JS extensions and current theme"
    )
    migrate.add_argument("directory", type=Path, nargs="?", default=config_dir() / "spicetify")
    for action in ("enable", "disable", "remove"):
        cmd = commands.add_parser(action, help=action + " an installed package by ID")
        cmd.add_argument("id")
    theme = commands.add_parser("theme", help="select theme ID and optional color.ini scheme")
    theme.add_argument("id", nargs="?")
    theme.add_argument("--scheme")
    for action in ("backup", "apply", "restore"):
        cmd = commands.add_parser(action, help=action + " client files (quit the client first)")
        cmd.add_argument("client", choices=["spotify", "spotifast", "both"])
        if action == "backup":
            cmd.add_argument(
                "--refresh", action="store_true", help="accept a new clean Spotify build after upgrade"
            )
    return p


def migrate(store, root):
    root = root.expanduser().resolve()
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    if not ini.read(root / "config-xpui.ini", encoding="utf-8-sig"):
        raise Error("Missing config-xpui.ini. Individual extensions can be installed by file.")
    paths = [
        "Extensions/" + market.relative(s.strip())
        for s in ini.get("AdditionalOptions", "extensions", fallback="").split("|")
        if s.strip()
    ]
    theme = ini.get("Setting", "current_theme", fallback="").strip()
    if theme:
        paths.append("Themes/" + market.relative(theme))
    if not paths:
        raise Error("No configured local extensions or theme")
    failures = []
    for path in paths:
        try:
            target = (root / path).resolve()
            if not target.is_relative_to(root) or not target.exists():
                raise Error("Missing local file or points outside the configuration directory")
            key = market.install_source(str(target)).save(store)
            print(f"Imported {key} from {path}")
        except (Error, OSError, ValueError) as exc:
            failures.append(f"{path}: {exc}")
    print("Review with list. Imported extensions stay disabled until enabled.")
    if failures:
        raise Error("\n".join(failures))


def execute(args):
    store = Store(args.home)
    cmd = args.command
    if cmd in ("create", "check", "pack", "test", "tutorial"):
        from . import develop

        if cmd == "tutorial":
            return develop.tutorial()
        if cmd == "create":
            return develop.create(args.kind, args.directory, args.api)
        if cmd == "test":
            return develop.test_plugin(args.directory, args.press)
        return develop.check(args.directory, cmd == "pack")
    if cmd == "web":
        from . import webhost

        return webhost.run(store, args)
    if cmd == "engine":
        from . import engine

        return engine.run(store, args)
    if cmd == "companion":
        from . import companion

        return companion.run(store, args)
    if cmd == "ui":
        from .native import respond

        return respond(store, args)
    if cmd in ("open", None):
        return clients.desktop(store, args)
    if cmd == "setup":
        print(clients.setup(store, args.spotify_path))
        return
    if cmd == "status":
        print("AquaTune", __version__, "•", store.root)
        print("Spotify UI", clients.spotify_root(args.spotify_path) or "not found")
        print("Spotifast CLI", shutil.which(args.spotifast_bin) or "not found")
        path = clients.fast_config(args.spotifast_config)
        print("Spotifast config", path, "ready" if (path / "settings.json").is_file() else "missing")
        print("Theme", store.read()["theme"])
    elif cmd == "list":
        print(json.dumps(store.read(), ensure_ascii=False, indent=2))
    elif cmd in ("marketplace", "market"):
        if args.operation == "search":
            for item in market.search(args.query, args.type, args.page):
                print(f"{item['repo']}\t★ {item['stars']}\t{item['description']}")
        else:
            revision, entries = market.listing(args.repo, args.ref)
            print(args.repo, revision)
            for entry in entries:
                print(f"{entry['kind']}\t{entry['name']}\t{entry.get('description', '')}")
    elif cmd == "install":
        pkg = market.install_source(args.source, args.name, args.ref, kind=args.type)
        if args.sha256 is not None and pkg.meta["files"].get("main") != args.sha256.lower():
            raise Error("SHA-256 mismatch. No changes made.")
        key = pkg.save(store, replace=args.replace, enable=args.enable)
        print(json.dumps({"id": key, **pkg.meta}, ensure_ascii=False, indent=2))
        if pkg.meta["kind"] == "extension" and not args.enable:
            print(f"Disabled. If you trust this script: aquatune enable {key}")
    elif cmd == "import":
        migrate(store, args.directory)
    elif cmd in ("enable", "disable", "remove"):
        store.change(
            args.id,
            cmd,
            apply_theme=lambda profile: clients.reset_palette(
                store, clients.fast_config(args.spotifast_config), profile
            ),
        )
        print(f"{args.id}: {cmd} done. Reapply to share changes with Spotify.")
    elif cmd == "theme":
        if args.id:
            themes.select(store, args.id, args.scheme)
        elif args.scheme is not None:
            raise Error("--scheme requires a theme ID")
        profile = store.read()
        print("Built-in:", ", ".join(themes.BUILTINS))
        for key, item in profile["items"].items():
            if item["kind"] == "theme":
                print(key, ", ".join(item["schemes"]))
        print("Selected:", profile["theme"], profile["scheme"] or "")
    elif cmd in ("backup", "apply", "restore"):
        if cmd == "backup" and args.refresh and args.client == "spotifast":
            raise Error("--refresh requires a Spotify or both-client backup")
        if args.client in ("spotify", "both"):
            print(
                "Spotify",
                cmd,
                clients.spotify(
                    store,
                    clients.spotify_root(args.spotify_path),
                    cmd,
                    refresh=getattr(args, "refresh", False),
                ),
            )
        if args.client in ("spotifast", "both"):
            print("Spotifast", cmd, clients.fast(store, clients.fast_config(args.spotifast_config), cmd))
            if cmd == "apply":
                print("Open Marketplace → Installed in Spotifast for extension controls.")


def main():
    if sys.platform == "win32" and sys.argv[1:2] == ["_integrate"]:
        from .windows import deploy, remove

        if Path(sys.executable).name.lower() != "aquatune.exe":
            return 1
        if len(sys.argv) == 6 and sys.argv[2] == "deploy":
            deploy(Path(sys.executable).parent, Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[5] == "1")
        elif len(sys.argv) == 5 and sys.argv[2] == "remove":
            remove(Path(sys.argv[3]), Path(sys.argv[4]))
        else:
            return 1
        return 0
    if len(sys.argv) in (4, 7) and sys.argv[1] == "_restart":
        import time

        pid, binary = sys.argv[2:4]
        if (
            not pid.isdecimal()
            or Path(binary).name.lower() != clients.fast_name()
            or not Path(binary).is_absolute()
        ):
            return 1
        for _ in range(200):
            if clients.process_image(int(pid)) != Path(binary):
                time.sleep(0.8)
                if len(sys.argv) == 7:
                    home, config, ticket = sys.argv[4:]
                    store = Store(Path(home))
                    try:
                        market.finish(
                            store,
                            ticket,
                            apply_theme=lambda profile: clients.fast_changes(
                                store, Path(config), profile
                            ),
                        )
                    except (Error, OSError, ValueError) as exc:
                        print(f"Theme still in Downloads: {exc}", file=sys.stderr)
                if sys.platform == "win32":
                    import subprocess

                    subprocess.Popen([binary], creationflags=subprocess.CREATE_NO_WINDOW)
                    return 0
                os.execl(binary, binary)
            time.sleep(0.1)
        return 1
    try:
        execute(parser().parse_args())
    except (Error, OSError, ValueError, configparser.Error) as exc:
        print(f"aquatune: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
