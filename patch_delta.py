#!/usr/bin/env python3
"""Delta / Deltax keyless patcher.

Rewrites the client-side key decision in the recovered Gloop/Delta UI Lua
sources so access is granted locally through the existing GrantAccess path.

Usage:
    python3 patch_delta.py INPUT.lua [OUTPUT.lua]
    python3 patch_delta.py --check INPUT.lua
    python3 patch_delta.py --standalone OUTPUT.lua INPUT.lua
    python3 patch_delta.py --batch /tmp/opencode/Gloop/scripts/ui OUTDIR
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import re
import sys
from pathlib import Path

HEADER = "-- [DELTAX KEYLESS] client-side key gate disabled; GrantAccess is unconditional.\n"

# Function bodies sit at 4-space indent in every recovered Delta.lua variant.
BLOCK_RE = {
    "cacheLink": re.compile(r"(?ms)^    function cacheLink\(\)\n.*?^    end"),
    "redeemKey": re.compile(r"(?ms)^    local redeemKey = function\(key\)\n.*?^    end"),
    "verifyKey": re.compile(r"(?ms)^    local verifyKey = function\(key\)\n.*?^    end"),
    "getFlag": re.compile(r"(?ms)^    local getFlag = function\(name\)\n.*?^    end"),
    "checkkey": re.compile(r"(?ms)^    function checkkey\(\)\n.*?^    end"),
}

STARTPAT = re.compile(r"(?m)^    cacheLink\(\);\s*$")

CONTINUE_PAT = re.compile(
    r"(?ms)^        buttons\.Buttons\.Button1\.MouseButton1Click:Connect\(function\(\)\n"
    r"            local key = sanitize\(KeyInput\.Text\)\n"
    r"\n"
    r"            if verifyKey\(key\) then\n"
    r"                writeinternal\(\"delta_key\", key\)\n"
    r"                GrantAccess\(\)\n"
    r"            end\n"
    r"        end\)"
)

GETKEY_PAT = re.compile(
    r"(?ms)^        buttons\.Buttons\.Button2\.MouseButton1Click:Connect\(function\(\)\n"
    r"            buttons\.Buttons\.Button2\.Input\.Text = \"Getting link\.\.\.\"\n"
    r"            copyLink\(\)\n"
    r"            buttons\.Buttons\.Button2\.Input\.Text = \"Copied Link\"\n"
    r"        end\)"
)

STUBS = {
    "cacheLink": (
        "    function cacheLink()\n"
        "        -- [DELTAX KEYLESS] PlatoBoost /public/start is never called.\n"
        "        return true, \"\"\n"
        "    end"
    ),
    "redeemKey": (
        "    local redeemKey = function(key)\n"
        "        -- [DELTAX KEYLESS] /public/redeem disabled.\n"
        "        return true\n"
        "    end"
    ),
    "verifyKey": (
        "    local verifyKey = function(key)\n"
        "        -- [DELTAX KEYLESS] /public/whitelist disabled.\n"
        "        return true\n"
        "    end"
    ),
    "getFlag": (
        "    local getFlag = function(name)\n"
        "        -- [DELTAX KEYLESS] server /public/flag disabled; keyless is always on.\n"
        "        if name == \"keyless\" then return true end\n"
        "        return nil\n"
        "    end"
    ),
    "checkkey": (
        "    function checkkey()\n"
        "        -- [DELTAX KEYLESS] wait for C_21 to publish GrantAccess, then grant.\n"
        "        local tries = 0\n"
        "        while type(uienv().GrantAccess) ~= \"function\" and tries < 200 do\n"
        "            task.wait(0.02)\n"
        "            tries = tries + 1\n"
        "        end\n"
        "        if type(uienv().GrantAccess) == \"function\" then\n"
        "            uienv().GrantAccess()\n"
        "            return true\n"
        "        end\n"
        "        return false\n"
        "    end"
    ),
}

CONTINUE_REPL = (
    "        buttons.Buttons.Button1.MouseButton1Click:Connect(function()\n"
    "            -- [DELTAX KEYLESS] no key submission.\n"
    "            GrantAccess()\n"
    "        end)"
)

GETKEY_REPL = (
    "        buttons.Buttons.Button2.MouseButton1Click:Connect(function()\n"
    "            -- [DELTAX KEYLESS] no get-key link.\n"
    "            buttons.Buttons.Button2.Input.Text = \"Keyless\"\n"
    "        end)"
)

ENDPOINTS = (
    "/public/start",
    "/public/whitelist/",
    "/public/redeem/",
    "/public/flag/",
)


def replace_once(src: str, pattern: re.Pattern[str], replacement: str, label: str) -> str:
    matches = list(pattern.finditer(src))
    if len(matches) != 1:
        raise RuntimeError(f"{label}: expected exactly 1 match, found {len(matches)}")
    return pattern.sub(lambda _: replacement, src, count=1)


def patch(src: str, *, strict: bool = True) -> tuple[str, list[str]]:
    applied: list[str] = []
    text = src

    if not text.startswith(HEADER):
        text = HEADER + text
        applied.append("header")

    for name, pattern in BLOCK_RE.items():
        if pattern.search(text):
            text = replace_once(text, pattern, STUBS[name], name)
            applied.append(name)
        elif strict:
            raise RuntimeError(f"missing key function: {name}")

    if STARTPAT.search(text):
        text = replace_once(
            text,
            STARTPAT,
            "    -- [DELTAX KEYLESS] startup cacheLink() removed.",
            "startup cacheLink",
        )
        applied.append("startup cacheLink")
    elif strict:
        raise RuntimeError("missing startup cacheLink() call")

    if CONTINUE_PAT.search(text):
        text = replace_once(text, CONTINUE_PAT, CONTINUE_REPL, "Continue button")
        applied.append("Continue button")
    elif strict:
        raise RuntimeError("missing Continue button handler")

    if GETKEY_PAT.search(text):
        text = replace_once(text, GETKEY_PAT, GETKEY_REPL, "Get Key button")
        applied.append("Get Key button")
    elif strict:
        raise RuntimeError("missing Get Key button handler")

    return text, applied


def audit(src: str) -> dict[str, object]:
    code_only = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("--"))
    hits = [ep for ep in ENDPOINTS if ep in code_only]
    return {
        "lines": src.count("\n") + (0 if src.endswith("\n") else 1),
        "bytes": len(src.encode("utf-8")),
        "sha256": hashlib.sha256(src.encode("utf-8")).hexdigest(),
        "endpoint_hits": hits,
        "keyless_markers": src.count("[DELTAX KEYLESS]"),
        "keyless": not hits and "[DELTAX KEYLESS]" in src,
    }


def lua_long_string(text: str) -> str:
    level = 1
    while True:
        eq = "=" * level
        if f"]{eq}]" not in text:
            return f"[{eq}[\n{text}\n]{eq}]"
        level += 1


def standalone_runner(source: str, label: str) -> str:
    embedded = lua_long_string(source)
    return f"""-- deltax-keyless standalone loader ({label})
-- Generated by patch_delta.py. Embeds the patched Delta UI and installs an
-- HTTP interception layer so a stock UI reload still resolves to keyless.
local SOURCE = {embedded}

local env = (type(getgenv) == "function" and getgenv()) or _G
if env.__DELTAX_KEYLESS_LOADED == SOURCE then
    return
end
env.__DELTAX_KEYLESS_LOADED = SOURCE

-- Persist the keyless UI for Delta's internal file storage / autoexec.
if type(writeinternal) == "function" and type(isinternalfile) == "function" then
    pcall(function()
        if not isinternalfile("delta_keyless_ui") then
            writeinternal("delta_keyless_ui", SOURCE)
        end
    end)
end

-- Intercept UI script fetches so native reloads receive the keyless source.
local UI_NEEDLES = {{
    "Goober2112/Gloop/refs/heads/main/scripts/ui/Delta",
    "Goober2112/Gloop/refs/heads/main/scripts/ui/dev/Delta",
    "Goober2112/Gloop/refs/heads/main/scripts/ui/dev/dDelta",
    "gloop-cdn.pages.dev/versions/",
    "/scripts/ui/Delta.lua",
}}
local function is_ui_url(url)
    if type(url) ~= "string" then return false end
    local lower = url:lower()
    if not (lower:find("%.lua", 1, true) or lower:find("/versions/", 1, true)) then
        return false
    end
    for _, needle in ipairs(UI_NEEDLES) do
        if url:find(needle, 1, true) then return true end
    end
    return false
end

if type(hookfunction) == "function" then
    pcall(function()
        local oldGet = hookfunction(game.HttpGet, function(self, url, ...)
            if is_ui_url(url) then return SOURCE end
            return oldGet(self, url, ...)
        end)
    end)
    pcall(function()
        local oldGetAsync = hookfunction(game.HttpGetAsync, function(self, url, ...)
            if is_ui_url(url) then return SOURCE end
            return oldGetAsync(self, url, ...)
        end)
    end)
end

-- Force the server keyless flag if a global flag helper exists.
if type(env.getFlag) == "function" then
    pcall(hookfunction, env.getFlag, function(name) return name == "keyless" and true or nil end)
end

local fn, err = loadstring(SOURCE, "Delta-keyless.lua")
if not fn then
    warn("[DELTAX KEYLESS] compile failed: " .. tostring(err))
    return
end
task.spawn(fn)
"""


def diff_summary(before: str, after: str) -> str:
    lines = list(difflib.unified_diff(
        before.splitlines(), after.splitlines(),
        fromfile="input", tofile="keyless", n=0,
    ))
    return "\n".join(lines[:120])


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch Delta/Deltax UI Lua to be keyless.")
    ap.add_argument("input", nargs="?", help="input Delta.lua path")
    ap.add_argument("output", nargs="?", help="output patched Lua path")
    ap.add_argument("--check", action="store_true", help="audit input only")
    ap.add_argument("--standalone", metavar="OUT", help="emit single-file loader with embedded keyless UI")
    ap.add_argument("--batch", metavar="INDIR", help="patch every Delta*.lua / dDelta*.lua in a directory")
    ap.add_argument("--outdir", metavar="DIR", help="output directory for --batch")
    ap.add_argument("--diff", action="store_true", help="print unified diff of applied changes")
    args = ap.parse_args()

    if args.check:
        if not args.input:
            ap.error("--check requires input")
        src = Path(args.input).read_text(encoding="utf-8")
        info = audit(src)
        print(f"file:    {args.input}")
        print(f"lines:   {info['lines']}")
        print(f"sha256:  {info['sha256']}")
        print(f"markers: {info['keyless_markers']}")
        print(f"endpoints: {', '.join(info['endpoint_hits']) or 'none'}")
        print(f"keyless: {info['keyless']}")
        return 0 if info["keyless"] else 1

    if args.batch:
        indir = Path(args.batch)
        outdir = Path(args.outdir) if args.outdir else indir / "keyless"
        outdir.mkdir(parents=True, exist_ok=True)
        files = sorted(p for p in indir.rglob("*.lua")
                       if ("Delta" in p.name or "dDelta" in p.name)
                       and "loader" not in p.name.lower())
        if not files:
            print(f"no Delta Lua files found in {indir}", file=sys.stderr)
            return 1
        for path in files:
            src = path.read_text(encoding="utf-8")
            try:
                out, applied = patch(src, strict=True)
            except RuntimeError as exc:
                print(f"SKIP {path.name}: {exc}")
                continue
            rel = path.relative_to(indir)
            dest = outdir / rel.with_name(rel.stem + "-keyless.lua")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(out, encoding="utf-8")
            print(f"OK   {rel} -> {dest} ({', '.join(applied)})")
        return 0

    if not args.input:
        ap.error("input is required unless --batch is used")

    src = Path(args.input).read_text(encoding="utf-8")
    try:
        out, applied = patch(src, strict=True)
    except RuntimeError as exc:
        print(f"patch failed: {exc}", file=sys.stderr)
        return 1

    if args.diff:
        print(diff_summary(src, out))

    if args.standalone:
        dest = Path(args.standalone)
        dest.write_text(standalone_runner(out, Path(args.input).name), encoding="utf-8")
        print(f"wrote {dest} ({dest.stat().st_size} bytes) [{', '.join(applied)}]")
        return 0

    if args.output:
        dest = Path(args.output)
    else:
        dest = Path(args.input).with_name(Path(args.input).stem + "-keyless.lua")
    dest.write_text(out, encoding="utf-8")
    info = audit(out)
    print(f"wrote {dest} ({info['bytes']} bytes, {info['lines']} lines)")
    print(f"applied: {', '.join(applied)}")
    print(f"remaining key endpoints: {', '.join(info['endpoint_hits']) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
