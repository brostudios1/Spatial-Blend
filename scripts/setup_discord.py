#!/usr/bin/env python3
"""
SpatialBlend Alpha Discord Server Provisioning Script (Official Bot REST API v10).

Idempotently provisions roles, categories, read-only info channels, voice/lobby
rooms, forum bug-report tags + template post, and a permanent invite link using
only Python's standard library and the official Discord Bot REST API.

Requirements:
  - DISCORD_BOT_TOKEN and DISCORD_GUILD_ID set in `.env` or environment variables.
  - Bot invited to your server with Manage Roles, Manage Channels, View Channel,
    Send Messages, Manage Messages (pin), Create Public Threads, and Create Instant Invite.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import Any
import urllib.error
import urllib.request

DISCORD_API_BASE = "https://discord.com/api/v10"
USER_AGENT = "SpatialBlendDiscordSetup/1.0 (https://github.com/brostudios1/Spatial-Blend)"

PERM_ADMINISTRATOR = 1 << 3
PERM_CREATE_INVITE = 1 << 0
PERM_ADD_REACTIONS = 1 << 6
PERM_VIEW_CHANNEL = 1 << 10
PERM_SEND_MESSAGES = 1 << 11
PERM_EMBED_LINKS = 1 << 14
PERM_ATTACH_FILES = 1 << 15
PERM_READ_HISTORY = 1 << 16
PERM_CONNECT = 1 << 20
PERM_SPEAK = 1 << 21
PERM_STREAM = 1 << 9
PERM_USE_VAD = 1 << 25
PERM_SEND_MESSAGES_IN_THREADS = 1 << 38
PERM_CREATE_PUBLIC_THREADS = 1 << 35

ALPHA_TESTER_PERMS = (
    PERM_VIEW_CHANNEL
    | PERM_SEND_MESSAGES
    | PERM_SEND_MESSAGES_IN_THREADS
    | PERM_CREATE_PUBLIC_THREADS
    | PERM_EMBED_LINKS
    | PERM_ATTACH_FILES
    | PERM_READ_HISTORY
    | PERM_ADD_REACTIONS
    | PERM_CONNECT
    | PERM_SPEAK
    | PERM_STREAM
    | PERM_USE_VAD
)

READONLY_DENY = PERM_SEND_MESSAGES | PERM_SEND_MESSAGES_IN_THREADS | PERM_CREATE_PUBLIC_THREADS
READONLY_ALLOW = PERM_VIEW_CHANNEL | PERM_READ_HISTORY | PERM_ADD_REACTIONS

WELCOME_MARKER = "SpatialBlend Alpha Quick-Start"
WELCOME_MESSAGE = (
    "# SpatialBlend Alpha Quick-Start\n\n"
    "Welcome to the **SpatialBlend** alpha testing server! SpatialBlend is a lightweight VR & Desktop "
    "spatial studio built over **Blender 5.3+** using **Godot 4.7+ (OpenXR)** and a Python WebSocket relay.\n\n"
    "### Download & Source\n"
    "- **GitHub Repository:** https://github.com/brostudios1/Spatial-Blend\n"
    "- **Latest Alpha Builds (Windows / Linux):** https://github.com/brostudios1/Spatial-Blend/releases\n\n"
    "### Alpha Expectations\n"
    "- SpatialBlend is early **alpha** software — expect rough edges, UI layout tweaks, and occasional sync quirks.\n"
    "- Please stress-test real Blender workflows (Edit Mode, modifiers, Sculpt, Rigging, Geometry/Shader Nodes, Animation, Texture/Weight Paint).\n\n"
    "### Core Controls\n"
    "- **`F9`** (or header button): Toggle seamlessly between **OpenXR VR** and **Desktop** modes.\n"
    "- **VR Menus:** Dominant **`A`** opens the Mode × Selection **Context Radial Menu**; Support **`Y`** / Dominant **`B`** toggles the **Workspace Palette** (hold for `F9` Radial Puppet).\n"
    "- **Avatar Scale & Roster:** Adjust your **Avatar Scale (`0.25x` – `5.0x`)**, toggle built-in voice chat mic, or mute/hide peers in **Network & Collaboration**.\n\n"
    "### How to Submit Feedback\n"
    "- Post reproducible bugs in **#bug-reports** with your environment (`VR` / `Desktop`), exact steps, and Expected vs. Actual behavior.\n"
    "- Share favorite modifier stacks, node setups, or modeling workflows to stress-test in **#blender-workflows**."
)

BUG_TEMPLATE_TITLE = "Bug Report Template (Read First)"
BUG_TEMPLATE_BODY = (
    "Use this format when filing a new bug thread:\n\n"
    "**Environment:** `[VR / Desktop]` • OS & Blender version • Release tag (e.g. `v0.1.0-alpha.7`)\n"
    "**Tags Applied:** Pick matching forum tags (`VR`, `Desktop`, `Blender Sync`, `Avatars/Networking`, `UI`, `Crash`)\n"
    "**Steps to Reproduce:**\n"
    "1. ...\n"
    "2. ...\n"
    "3. ...\n\n"
    "**Expected:** What should happen.\n"
    "**Actual:** What happened instead (include screenshots or Godot/Blender logs if available)."
)

FORUM_TAGS = [
    {"name": "VR"},
    {"name": "Desktop"},
    {"name": "Blender Sync"},
    {"name": "Avatars/Networking"},
    {"name": "UI"},
    {"name": "Crash"},
]

RULES_MARKER = "SpatialBlend Alpha Server Rules"
RULES_LIST = [
    "Be respectful & constructive: keep feedback helpful and focused on improving SpatialBlend.",
    "Alpha expectations & backups: expect crashes, rough edges, and breaking changes — always back up important .blend files before live testing.",
    "Respect shared multiplayer scenes: never grief, delete, or intentionally overwrite another collaborator's work. Session hosts may kick disruptive peers.",
    "Voice & recording etiquette: Alpha Session Voice may be recorded for debugging and development recaps; stay muted if you prefer not to be recorded.",
    "Keep room credentials private: do not share room passwords or private session invites outside #session-lobby.",
    "Actionable bug reports: file issues in #bug-reports with Environment [VR/Desktop], Steps to Reproduce, and Expected vs. Actual.",
]
RULES_MESSAGE = (
    "# SpatialBlend Alpha Server Rules\n\n"
    "Please review these rules before joining live multiplayer testing sessions:\n\n"
    + "\n".join(f"{idx}. **{rule.split(':', 1)[0]}:**{rule.split(':', 1)[1]}" for idx, rule in enumerate(RULES_LIST, start=1))
    + "\n\n*By participating in SpatialBlend alpha channels and sessions, you agree to follow these guidelines.*"
)


def load_env_file(env_path: Path) -> dict[str, str]:
    loaded: dict[str, str] = {}
    if not env_path.is_file():
        return loaded
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v
        loaded[k] = v
    return loaded


def _api_request(
    token: str,
    method: str,
    path: str,
    payload: dict[str, Any] | list[Any] | None = None,
    max_retries: int = 4,
) -> Any:
    url = f"{DISCORD_API_BASE}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bot {token}",
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"

    for attempt in range(max_retries):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 429 and attempt + 1 < max_retries:
                try:
                    retry_after = float(json.loads(err_body).get("retry_after", 1.5))
                except Exception:
                    retry_after = 1.5
                time.sleep(max(0.2, min(15.0, retry_after)) + 0.1)
                continue
            raise RuntimeError(f"Discord API {method} {path} -> HTTP {exc.code}: {err_body}") from exc


def _ensure_role(
    token: str,
    guild_id: str,
    existing_roles: dict[str, dict[str, Any]],
    name: str,
    permissions: int,
    color: int,
    hoist: bool = True,
) -> dict[str, Any]:
    body = {
        "name": name,
        "permissions": str(permissions),
        "color": color,
        "hoist": hoist,
        "mentionable": True,
    }
    role = existing_roles.get(name)
    if role is not None:
        updated = _api_request(token, "PATCH", f"/guilds/{guild_id}/roles/{role['id']}", body)
        existing_roles[name] = updated or role
        return existing_roles[name]
    created = _api_request(token, "POST", f"/guilds/{guild_id}/roles", body)
    existing_roles[name] = created
    return created


def _ensure_channel(
    token: str,
    guild_id: str,
    existing_channels: list[dict[str, Any]],
    *,
    name: str,
    ch_type: int,
    parent_id: str | None = None,
    topic: str | None = None,
    permission_overwrites: list[dict[str, Any]] | None = None,
    available_tags: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    norm_target = name.lower()
    for ch in existing_channels:
        if (
            str(ch.get("name", "")).lower() == norm_target
            and int(ch.get("type", -1)) == ch_type
            and (parent_id is None or ch.get("parent_id") == parent_id)
        ):
            patch_body: dict[str, Any] = {}
            if topic is not None and ch.get("topic") != topic:
                patch_body["topic"] = topic
            if permission_overwrites is not None:
                patch_body["permission_overwrites"] = permission_overwrites
            if available_tags is not None and ch_type == 15:
                have = {t.get("name", "") for t in (ch.get("available_tags") or [])}
                want = {t["name"] for t in available_tags}
                if not want.issubset(have):
                    merged = list(ch.get("available_tags") or [])
                    for t in available_tags:
                        if t["name"] not in have:
                            merged.append(t)
                    patch_body["available_tags"] = merged
            if patch_body:
                patched = _api_request(token, "PATCH", f"/channels/{ch['id']}", patch_body)
                if patched:
                    ch.update(patched)
            return ch

    create_body: dict[str, Any] = {"name": name, "type": ch_type}
    if parent_id is not None:
        create_body["parent_id"] = parent_id
    if topic is not None:
        create_body["topic"] = topic
    if permission_overwrites is not None:
        create_body["permission_overwrites"] = permission_overwrites
    if available_tags is not None and ch_type == 15:
        create_body["available_tags"] = available_tags

    created = _api_request(token, "POST", f"/guilds/{guild_id}/channels", create_body)
    existing_channels.append(created)
    return created


def _ensure_rules_channel(
    token: str,
    guild_id: str,
    guild: dict[str, Any],
    existing_channels: list[dict[str, Any]],
    parent_id: str,
    permission_overwrites: list[dict[str, Any]],
) -> dict[str, Any]:
    rules_id = str(guild.get("rules_channel_id") or "").strip()
    topic = "SpatialBlend Alpha testing rules and acknowledgement guidelines."
    if rules_id:
        for ch in existing_channels:
            if str(ch.get("id", "")) == rules_id:
                patch_body: dict[str, Any] = {}
                if ch.get("parent_id") != parent_id:
                    patch_body["parent_id"] = parent_id
                if ch.get("topic") != topic:
                    patch_body["topic"] = topic
                if patch_body or permission_overwrites is not None:
                    patch_body["permission_overwrites"] = permission_overwrites
                    patched = _api_request(token, "PATCH", f"/channels/{rules_id}", patch_body)
                    if patched:
                        ch.update(patched)
                return ch

    ch_rules = _ensure_channel(
        token, guild_id, existing_channels,
        name="rules", ch_type=0, parent_id=parent_id,
        topic=topic, permission_overwrites=permission_overwrites,
    )
    if str(guild.get("rules_channel_id") or "") != str(ch_rules.get("id", "")):
        try:
            _api_request(token, "PATCH", f"/guilds/{guild_id}", {"rules_channel_id": ch_rules["id"]})
        except RuntimeError:
            pass
    return ch_rules


def _ensure_welcome_post(token: str, channel_id: str) -> bool:
    msgs = _api_request(token, "GET", f"/channels/{channel_id}/messages?limit=25") or []
    for m in msgs:
        if WELCOME_MARKER in str(m.get("content", "")):
            if str(m.get("content", "")) != WELCOME_MESSAGE and m.get("id"):
                _api_request(
                    token,
                    "PATCH",
                    f"/channels/{channel_id}/messages/{m['id']}",
                    {"content": WELCOME_MESSAGE},
                )
                return True
            return False
    posted = _api_request(token, "POST", f"/channels/{channel_id}/messages", {"content": WELCOME_MESSAGE})
    if posted and posted.get("id"):
        _api_request(token, "PUT", f"/channels/{channel_id}/pins/{posted['id']}")
    return True


def _ensure_rules_post(token: str, channel_id: str) -> bool:
    msgs = _api_request(token, "GET", f"/channels/{channel_id}/messages?limit=25") or []
    for m in msgs:
        if RULES_MARKER in str(m.get("content", "")):
            if str(m.get("content", "")) != RULES_MESSAGE and m.get("id"):
                _api_request(
                    token,
                    "PATCH",
                    f"/channels/{channel_id}/messages/{m['id']}",
                    {"content": RULES_MESSAGE},
                )
                return True
            return False
    posted = _api_request(token, "POST", f"/channels/{channel_id}/messages", {"content": RULES_MESSAGE})
    if posted and posted.get("id"):
        _api_request(token, "PUT", f"/channels/{channel_id}/pins/{posted['id']}")
    return True


def _ensure_member_verification(token: str, guild_id: str) -> tuple[bool, str]:
    payload = {
        "enabled": True,
        "description": "Agree to the SpatialBlend Alpha testing rules to participate in text, forum, and voice channels.",
        "form_fields": [
            {
                "field_type": "TERMS",
                "label": "Read and agree to the SpatialBlend Alpha Rules",
                "values": RULES_LIST,
                "required": True,
            }
        ],
    }
    try:
        res = _api_request(token, "PATCH", f"/guilds/{guild_id}/member-verification", payload)
        return (bool(isinstance(res, dict) and res.get("enabled", True)), "")
    except RuntimeError as exc:
        return (False, str(exc))


def _ensure_onboarding(
    token: str,
    guild_id: str,
    tester_role_id: str,
    default_channel_ids: list[str],
    lobby_channel_id: str,
    workflows_channel_id: str,
) -> tuple[bool, str]:
    try:
        existing = _api_request(token, "GET", f"/guilds/{guild_id}/onboarding") or {}
    except RuntimeError as exc:
        return (False, str(exc))

    existing_prompts = {
        str(p.get("title", "")): p
        for p in (existing.get("prompts") or [])
        if isinstance(p, dict)
    }

    def _build_prompt(
        title: str,
        options_spec: list[dict[str, Any]],
        *,
        single_select: bool,
        required: bool,
        in_onboarding: bool,
    ) -> dict[str, Any]:
        prev_p = existing_prompts.get(title) or {}
        prev_opts = {
            str(o.get("title", "")): o
            for o in (prev_p.get("options") or [])
            if isinstance(o, dict)
        }
        opts_out: list[dict[str, Any]] = []
        for spec in options_spec:
            opt_obj: dict[str, Any] = {
                "title": spec["title"],
                "description": spec["description"],
                "channel_ids": spec.get("channel_ids", []),
                "role_ids": spec.get("role_ids", []),
                "emoji": {"id": None, "name": spec["emoji"]},
            }
            if prev_opts.get(spec["title"], {}).get("id"):
                opt_obj["id"] = str(prev_opts[spec["title"]]["id"])
            opts_out.append(opt_obj)

        p_obj: dict[str, Any] = {
            "id": str(prev_p.get("id") or "1"),
            "type": 0,
            "title": title,
            "options": opts_out,
            "single_select": single_select,
            "required": required,
            "in_onboarding": in_onboarding,
        }
        return p_obj

    prompts = [
        _build_prompt(
            "Do you read and agree to the SpatialBlend Alpha Rules?",
            [
                {
                    "title": "I Agree — Grant @Alpha Tester Access",
                    "description": "Acknowledge #rules, backup advice, multiplayer etiquette, and voice recording notice.",
                    "channel_ids": [lobby_channel_id, workflows_channel_id],
                    "role_ids": [tester_role_id],
                    "emoji": "✅",
                }
            ],
            single_select=True,
            required=True,
            in_onboarding=True,
        ),
    ]

    merged_defaults: list[str] = []
    for cid in list(existing.get("default_channel_ids") or []) + default_channel_ids:
        scid = str(cid)
        if scid and scid not in merged_defaults:
            merged_defaults.append(scid)

    payload = {
        "enabled": True,
        "mode": int(existing.get("mode", 0)),
        "default_channel_ids": merged_defaults,
        "prompts": prompts,
    }
    try:
        res = _api_request(token, "PUT", f"/guilds/{guild_id}/onboarding", payload)
        return (bool(isinstance(res, dict) and res.get("enabled", True)), "")
    except RuntimeError as exc:
        return (False, str(exc))


def _ensure_forum_template_thread(token: str, guild_id: str, forum_id: str) -> bool:
    active = _api_request(token, "GET", f"/guilds/{guild_id}/threads/active") or {}
    threads = [
        th for th in (active.get("threads") or [])
        if isinstance(th, dict) and str(th.get("parent_id", "")) == str(forum_id)
    ]
    try:
        archived = _api_request(token, "GET", f"/channels/{forum_id}/threads/archived/public") or {}
        threads.extend(archived.get("threads") or [])
    except RuntimeError:
        pass
    for th in threads:
        if str(th.get("name", "")) == BUG_TEMPLATE_TITLE:
            return False
    created = _api_request(
        token,
        "POST",
        f"/channels/{forum_id}/threads",
        {
            "name": BUG_TEMPLATE_TITLE,
            "message": {"content": BUG_TEMPLATE_BODY},
        },
    )
    if isinstance(created, dict) and created.get("id"):
        try:
            # Pin thread at top of the #bug-reports Forum (PINNED channel flag = 1 << 1).
            _api_request(token, "PATCH", f"/channels/{created['id']}", {"flags": 1 << 1})
        except RuntimeError:
            pass
    return True


def _ensure_permanent_invite(token: str, channel_id: str) -> str:
    invites = _api_request(token, "GET", f"/channels/{channel_id}/invites") or []
    for inv in invites:
        if int(inv.get("max_age", -1)) == 0 and int(inv.get("max_uses", -1)) == 0 and inv.get("code"):
            return f"https://discord.gg/{inv['code']}"
    created = _api_request(
        token,
        "POST",
        f"/channels/{channel_id}/invites",
        {"max_age": 0, "max_uses": 0, "unique": False},
    )
    return f"https://discord.gg/{created['code']}"


def provision_discord_server(token: str, guild_id: str) -> dict[str, Any]:
    guild = _api_request(token, "GET", f"/guilds/{guild_id}")
    roles_list = _api_request(token, "GET", f"/guilds/{guild_id}/roles") or []
    roles_by_name = {r["name"]: r for r in roles_list if isinstance(r, dict)}
    everyone_id = next((r["id"] for r in roles_list if r.get("id") == guild_id or r.get("name") == "@everyone"), guild_id)

    admin_role = _ensure_role(token, guild_id, roles_by_name, "Admin", PERM_ADMINISTRATOR, 0xE63946)
    tester_role = _ensure_role(token, guild_id, roles_by_name, "Alpha Tester", ALPHA_TESTER_PERMS, 0x4CC9F0)

    readonly_overwrites = [
        {"id": everyone_id, "type": 0, "allow": str(READONLY_ALLOW), "deny": str(READONLY_DENY)},
        {"id": tester_role["id"], "type": 0, "allow": str(READONLY_ALLOW), "deny": str(READONLY_DENY)},
        {"id": admin_role["id"], "type": 0, "allow": str(PERM_VIEW_CHANNEL | PERM_SEND_MESSAGES | PERM_READ_HISTORY), "deny": "0"},
    ]

    channels = _api_request(token, "GET", f"/guilds/{guild_id}/channels") or []

    cat_info = _ensure_channel(token, guild_id, channels, name="INFO", ch_type=4)
    ch_rules = _ensure_rules_channel(
        token, guild_id, guild, channels,
        parent_id=cat_info["id"],
        permission_overwrites=readonly_overwrites,
    )
    ch_welcome = _ensure_channel(
        token, guild_id, channels,
        name="welcome-and-setup", ch_type=0, parent_id=cat_info["id"],
        topic="SpatialBlend alpha quick-start, OpenXR VR / Desktop controls, and feedback rules.",
        permission_overwrites=readonly_overwrites,
    )
    ch_announcements = _ensure_channel(
        token, guild_id, channels,
        name="announcements", ch_type=0, parent_id=cat_info["id"],
        topic="Alpha build releases and scheduled multiplayer test sessions.",
        permission_overwrites=readonly_overwrites,
    )

    cat_live = _ensure_channel(token, guild_id, channels, name="LIVE TESTING", ch_type=4)
    ch_lobby = _ensure_channel(
        token, guild_id, channels,
        name="session-lobby", ch_type=0, parent_id=cat_live["id"],
        topic="Host session URLs/rooms, troubleshooting, and live text coordination.",
    )
    ch_voice = _ensure_channel(
        token, guild_id, channels,
        name="Alpha Session Voice", ch_type=2, parent_id=cat_live["id"],
    )

    cat_feedback = _ensure_channel(token, guild_id, channels, name="FEEDBACK & WORKFLOWS", ch_type=4)
    forum_warning = ""
    ch_bugs: dict[str, Any] | None = None
    template_posted = False
    try:
        ch_bugs = _ensure_channel(
            token, guild_id, channels,
            name="bug-reports", ch_type=15, parent_id=cat_feedback["id"],
            topic="File bugs with Environment [VR/Desktop], Steps to Reproduce, and Expected vs. Actual.",
            available_tags=FORUM_TAGS,
        )
        template_posted = _ensure_forum_template_thread(token, guild_id, ch_bugs["id"])
    except RuntimeError as exc:
        if "HTTP 400" in str(exc) or "COMMUNITY" in str(exc).upper():
            forum_warning = (
                "Forum channel #bug-reports requires Discord Community mode enabled on the server "
                "(Server Settings -> Enable Community), then re-run setup_discord.py."
            )
        else:
            raise

    ch_workflows = _ensure_channel(
        token, guild_id, channels,
        name="blender-workflows", ch_type=0, parent_id=cat_feedback["id"],
        topic="Share favorite Blender modeling, modifier, sculpt, rig, and node workflows to stress-test.",
    )

    rules_posted = _ensure_rules_post(token, ch_rules["id"])
    welcome_posted = _ensure_welcome_post(token, ch_welcome["id"])
    invite_url = _ensure_permanent_invite(token, ch_welcome["id"])

    screening_enabled, screening_warning = _ensure_member_verification(token, guild_id)
    default_ch_ids = [
        ch_rules["id"],
        ch_welcome["id"],
        ch_announcements["id"],
        ch_lobby["id"],
        ch_voice["id"],
        ch_workflows["id"],
    ]
    if ch_bugs is not None:
        default_ch_ids.append(ch_bugs["id"])
    onboarding_enabled, onboarding_warning = _ensure_onboarding(
        token,
        guild_id,
        tester_role["id"],
        default_ch_ids,
        ch_lobby["id"],
        ch_workflows["id"],
    )

    return {
        "guild_name": guild.get("name", guild_id) if isinstance(guild, dict) else guild_id,
        "roles": [admin_role["name"], tester_role["name"]],
        "channels": {
            "rules": ch_rules["id"],
            "welcome": ch_welcome["id"],
            "announcements": ch_announcements["id"],
            "lobby": ch_lobby["id"],
            "voice": ch_voice["id"],
            "bug_reports": ch_bugs["id"] if ch_bugs else None,
            "blender_workflows": ch_workflows["id"],
        },
        "rules_posted": rules_posted,
        "welcome_posted": welcome_posted,
        "bug_template_posted": template_posted,
        "screening_enabled": screening_enabled,
        "screening_warning": screening_warning,
        "onboarding_enabled": onboarding_enabled,
        "onboarding_warning": onboarding_warning,
        "forum_warning": forum_warning,
        "invite_url": invite_url,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision the SpatialBlend Alpha Discord server via Official Bot API.")
    parser.add_argument("--env-file", default=".env", help="Path to .env file containing DISCORD_BOT_TOKEN & DISCORD_GUILD_ID")
    parser.add_argument("--check-env", action="store_true", help="Verify env vars are present without calling Discord")
    args = parser.parse_args()

    load_env_file(Path(args.env_file))
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    guild_id = os.environ.get("DISCORD_GUILD_ID", "").strip()

    if not token or not guild_id:
        missing = [k for k, v in (("DISCORD_BOT_TOKEN", token), ("DISCORD_GUILD_ID", guild_id)) if not v]
        print(
            f"[setup_discord] Missing required configuration: {', '.join(missing)}.\n"
            "Set them in your environment or in a local `.env` file (gitignored), after inviting your bot with\n"
            "`Manage Roles`, `Manage Channels`, and `Create Instant Invite` permissions:\n"
            "  DISCORD_BOT_TOKEN=<your bot token>\n"
            "  DISCORD_GUILD_ID=<your server id>",
            file=sys.stderr,
        )
        return 2

    if args.check_env:
        print(f"[setup_discord] Env OK (guild_id={guild_id}, token_len={len(token)})")
        return 0

    summary = provision_discord_server(token, guild_id)
    print(json.dumps(summary, indent=2))
    print(f"\nPermanent Invite Link: {summary['invite_url']}")
    if summary.get("forum_warning"):
        print(f"WARNING: {summary['forum_warning']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
