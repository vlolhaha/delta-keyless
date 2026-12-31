# DeltaX Keyless

Keyless build of the Delta (deltax) executor UI, derived from the decompiled
key-system map in `Aditya-lua/Executors-Decompiled/Mobile/Delta/android/`
and the live upstream `Goober2112/Gloop` Lua sources.

## Current release target: `Delta-2.750.2046-03.apk`

The current official Android build is `Delta-2.750.2046-03.apk`
(172,630,389 bytes, sha256
`210f8e8064e3169db2f14f04c9322b5c08bee00c3b8a2876c7ad6b94d5ac296e`).

- Listed via `https://delta.filenetwork.vip/android.html` ->
  `https://delta.filenetwork.vip/get_files.php`; latest entry
  `Delta-2.750.2046-03.apk`. Download the same way as the earlier builds:
  GET `https://delta.filenetwork.vip/file/<name>` with a Chrome-impersonating
  session and `Referer: https://delta.filenetwork.vip/android.html`
  (plain curl is rejected by the gateway).
- APK contents: `res/`, `assets/` (engine asset bundles, `assets/gloop/dlt.zip`
  UI icon set), `classes*.dex` (including `com/roblox/gloop/Loader`), and
  `lib/arm64-v8a/` (`libroblox.so`, `libzstd-jni-1.5.7-6.so`, backtrace,
  trampoline, renderscript, zstd, image-processing, datastore libs).
- The 2.750 native heap does not contain plaintext Gloop/UI source strings;
  the UI Lua source is the mutable upstream `Goober2112/Gloop` repo, whose
  `scripts/ui/Delta.lua` is still sha256
  `5afd72bce87daea28beb0821a0584263f72492469649f04d5196ea752d8a5dc2`
  (unchanged since 2025-07-01). All patch anchors below were re-verified
  against that current snapshot, so the keyless outputs are byte-identical
  after regeneration.
- The 2.750 APK's key decision code path is unchanged from the 2.745
  analysis: service 6, `api.platorelay.com` / `api.platoboost.net`,
  `/public/start`, `/public/whitelist/6`, `/public/redeem/6`,
  `/public/flag/6?name=keyless`, `writeinternal("delta_key")`, and
  `uienv().GrantAccess` published by the native `C_21` module.

## Why this works

`KEY-SYSTEM.md` in the decompiled workspace documents the client-side trust
boundary: `useNonce = false`, `secret = "NONE"`, no offline key algorithm, and
no server-side proof bound to the native payload. The entire authorization
decision lives in `scripts/ui/Delta.lua`:

- startup `cacheLink()` posts to `/public/start`
- `verifyKey()` polls `/public/whitelist/6`
- `redeemKey()` posts `KEY_` values to `/public/redeem/6`
- `getFlag("keyless")` reads `/public/flag/6?name=keyless`
- `checkkey()` calls `GrantAccess()` only when one of those returns true

`GrantAccess()` (in `C_21`) is the real unlock: it sets `uienv().is_unlocked =
true`, closes the loading screen, opens the sidebar, and runs
`runteleportscripts()` / `runautoexec()`. The native executor functions are
already installed before the UI script makes this decision, so forcing
`GrantAccess()` unlocks the full executor with no key.

## Files

| File | What it is |
| --- | --- |
| `Delta-keyless.lua` | Patched Android UI (`Gloop/scripts/ui/Delta.lua`, service 6). |
| `Delta-VNG-keyless.lua` | Patched VNG UI (`Gloop/scripts/ui/Delta_VNG.lua`, service 6, sha `dc1f550b...`). |
| `Delta-ios-keyless.lua` | Patched iOS UI (`Gloop/scripts/ui/Delta_ios.lua`, service 8). |
| `deltax-keyless.lua` | Single-file loader with the patched Android UI embedded as a Lua long string. |
| `deltax-vng-keyless.lua` | Single-file loader with the patched VNG UI embedded (hooks `Goober2112/Gloop/.../Delta_VNG` fetch URLs). |
| `patch_delta.py` | Regenerates keyless builds from any Delta/Deltax UI Lua snapshot. |

## Patches applied

Each of these replacements is anchored by exact 4-space-indented Lua block
boundaries in `patch_delta.py`; `--check` audits the result.

1. `cacheLink()` -> `return true, ""` (no `/public/start` request).
2. Startup `cacheLink();` call removed.
3. `redeemKey(key)` -> `return true` (no `/public/redeem/6`).
4. `verifyKey(key)` -> `return true` (no `/public/whitelist/6`).
5. `getFlag(name)` -> `true` for `"keyless"`, `nil` otherwise (no `/public/flag/6`).
6. `checkkey()` polls for `uienv().GrantAccess` up to 4 seconds (0.02s steps),
   then calls it unconditionally and returns `true`. The poll is needed because
   `C_21` publishes `GrantAccess` via `task.spawn`, while `checkkey()` runs in
   `coroutine.wrap` and would otherwise race it on a keyless fast path.
7. Key "Continue" button -> `GrantAccess()` directly, no `writeinternal("delta_key", key)`.
8. Key "Get Key" button -> sets label to `"Keyless"`, no link copy.

`secure({...})` and `secretstring` at the top are untouched: they are the
native environment handshake, not the key check.

## Deployment

1. **Direct execution (recommended).** Run `deltax-keyless.lua` inside the
   Delta/Deltax Luau environment (autoexec or executor console). It embeds the
   patched UI, calls `secure(...)` through the native env, builds the GUI, and
   calls `GrantAccess()` on startup. It also stores the source in
   `delta_keyless_ui` via `writeinternal` when available.
2. **HTTP interception.** `deltax-keyless.lua` hooks `game.HttpGet` and
   `game.HttpGetAsync` with `hookfunction` so requests matching
   `Goober2112/Gloop/.../scripts/ui/(dev/)?(d?Delta)` return the embedded
   keyless source instead of the upstream key-gated UI. `dev_loader.lua`
   requests pass through unchanged.
3. **Replace the UI file.** If the runtime loads UI Lua from an internal cache
   or a redirected CDN, write `Delta-keyless.lua` to that path; it is a drop-in
   replacement for `scripts/ui/Delta.lua`.

## Regenerating from source

```bash
# single file
python3 patch_delta.py PATH/TO/Delta.lua OUTPUT.lua

# single-file embedded loader
python3 patch_delta.py --standalone deltax-keyless.lua PATH/TO/Delta.lua

# audit an existing keyless file (fails if any key endpoint remains in code)
python3 patch_delta.py --check Delta-keyless.lua

# patch every Delta / dDelta variant in a directory tree
python3 patch_delta.py --batch /path/to/Gloop/scripts/ui --outdir ./out

# inspect exact changes
python3 patch_delta.py --diff PATH/TO/Delta.lua
```

The patcher supports `Delta.lua`, `Delta_ios.lua`, `Delta_VNG.lua`,
`dev/Delta.lua`, `dev/dDelta.lua`, `dev/dDelta_ios.lua`, and their `-keyless`
outputs (idempotent on already-patched files only via `--check`; patching an
already-patched file raises because the key functions are stubs).

## Native-side notes

The native loader probes for `com.keybypass.bypass`, `com.bypass`, and
`com.bypasstools.app` and checks `/proc/self/status`, emulator artifacts,
Xposed/Magisk properties, storage writability, and package version code
(`REPORT.md`). Those checks sit around loader startup, separate from the
PlatoBoost whitelist decision in Lua, and are not touched by this patch.

`scripts/ui/Delta.lua` is fetched from the mutable `Goober2112/Gloop` repo, so
upstream key-flow changes will show up on the next refresh. Re-run
`patch_delta.py` against the new snapshot to regenerate. The Android APK
recovery in `Executors-Decompiled` does not embed `Delta.lua` as a static asset;
it proves the Gloop source relationship and the `env-additions.lua` runtime
reference.
