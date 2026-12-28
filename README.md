# xcwt

`xcwt` prepares each new git worktree of an iOS app, and builds all worktrees with one shared compile cache.

A new worktree has no ignored files, no Swift packages, and no build data, so Xcode compiles everything again. `xcwt` corrects this in a few seconds, for people and for coding agents. When you remove the worktree, its build data goes with it.

`xcwt` does only the setup and the build. Use git, your agent, or [Worktrunk](https://worktrunk.dev) to make, list, and remove the worktrees. Homebrew installs Worktrunk with `xcwt`.

## Install

```bash
brew tap yyjim/xcwt https://github.com/yyjim/xcwt
brew install yyjim/xcwt/xcwt
```

You need Xcode 27 or later. `xcwt` always uses the Python of Xcode (`/usr/bin/python3`), so the Python version of a project has no effect.

## Add it to an app

1. Run `xcwt init` in the repo.
2. In `.worktreeinclude`, remove the `#` of each ignored file that the app needs.
3. Examine the changes with `git status` and `git diff`, then commit them.

If the repo has more than one project or scheme, `init` shows them. Select one with `--container` or `--scheme`.

`init` adds these files. It keeps the hooks that you have, and you can run it again to update them.

| File | Use |
|---|---|
| `.xcwt.json` | The project and the scheme |
| `.worktreeinclude` | The ignored files that each worktree gets |
| `bin/setup-worktree` | Starts `xcwt setup`, or shows how to install `xcwt` |
| `post-checkout` in the git hooks folder | Prepares a worktree when a tool makes it |
| `.claude/settings.json`, `.codex/hooks.json` | Prepare the worktree when an agent session starts. `--no-agent-hooks` does not change them. |
| `.gitignore` | Ignores `DerivedData`, `xcuserdata`, and the worktrees that Claude Code makes |

Git does not copy `core.hooksPath` to other clones. If your repo does not have a setup script that sets it, each person must run `git config core.hooksPath <folder>` one time.

## Use it

```bash
git worktree add ../App-timer -b feat/timer   # the git hook prepares it
cd ../App-timer
xcwt build                                    # builds with the shared cache
git worktree remove ../App-timer              # also deletes the build data
```

| Command | Use |
|---|---|
| `xcwt init` | Add `xcwt` to a repo. |
| `xcwt setup` | Prepare the current worktree. The hooks do this for you. |
| `xcwt build` | Prepare the worktree, then build the app for the iOS Simulator. More arguments go to `xcodebuild`. |
| `xcwt clean` | Delete the simulators and the Xcode data of removed worktrees. `setup` also does this. |

`-C <folder>` selects a different worktree.

`xcwt build` waits while a different `xcodebuild` runs on the Mac. It stops if free memory is below 35%. To change this limit, set `XCWT_MIN_FREE_MEMORY`.

## What setup does

| Step | Reason |
|---|---|
| Copies the ignored files that `.worktreeinclude` names from the main clone | Git does not copy ignored files. |
| Trusts the copied `mise.local.toml`, if the main clone trusts it | `mise` stops each command in a folder with a config that is not trusted. |
| Puts `DerivedData` inside the worktree | Removal of the worktree also deletes the build data. |
| Links the compile cache to the default Xcode cache | All worktrees share one cache. |
| Clones the Swift packages from the main clone | Xcode does not download them again. APFS clones use almost no disk space. |
| Makes `core.hooksPath` relative again | `claude --worktree` changes it to an absolute path. |

In the main clone, `setup` repairs only `core.hooksPath`.

## What build adds

Xcode puts the folder path in the cache keys, so a second worktree compiles everything again. `xcwt build` gives `xcodebuild` the settings that remove the path. Swift packages ignore the project settings, so only a command can give them these settings. A build from the Xcode app does not get them, and its debug data keeps the normal paths.

The debug data of an `xcwt` build has `/^root` in place of the worktree path. Before you debug such an app with LLDB, run this command in LLDB with the full path of the worktree:

```
settings set target.source-map "/^root" "/path/to/worktree"
```

## How each tool starts setup

| Tool | Start |
|---|---|
| `git worktree add`, and tools that use it | The `post-checkout` git hook |
| Claude Code, Codex | The `SessionStart` hook, because these tools do not always run the git hook |
| All others | `xcwt build` |

In Codex, run `/hooks` one time to trust the hook.

## Configuration

```json
{
  "container": "App.xcodeproj",
  "scheme": "App",
  "simulators": "my-tests {name}-{hash} "
}
```

| Key | Use |
|---|---|
| `container` | The `.xcworkspace` or the `.xcodeproj` that you open in Xcode |
| `scheme` | The scheme that `xcwt build` builds |
| `simulators` | Optional. The start of the names of the simulators that your scripts make for a worktree. `xcwt clean` deletes them after the removal of the worktree. |

`{name}` is the folder name of the worktree. `{hash}` is the first 4 characters of the SHA-256 hash of its full path. The pattern must contain `{hash}`.

A branch without `.xcwt.json` uses the file of the main clone. To prepare a worktree of such a branch, run `xcwt setup` in it.

## Limits

- `xcwt build` builds only for the iOS Simulator, on Apple silicon.
- The shared cache has no size limit. It is in `~/Library/Developer/Xcode/DerivedData/CompilationCache.noindex`, and it stays when you remove a worktree.
- `.worktreeinclude` uses the pattern rules of `.gitignore`. `xcwt` searches in an ignored folder only if a pattern starts with the path of that folder, for example `secrets/dev.json`. This keeps the setup fast when `DerivedData` is large.
- `xcwt` can clean only a worktree that it saw before the removal. It records all worktrees of the repo at each setup.
- If `ENABLE_USER_SCRIPT_SANDBOXING` is `YES`, a build script that reads `DerivedData`, such as Crashlytics, can fail in a worktree.

## Develop

```bash
python3 -m unittest discover -s test
```

The tests use a temporary home folder and fake Xcode tools.

To release a version:

1. Change `VERSION` in `bin/xcwt`. Commit and push it.
2. Push a tag, for example `0.3.0`.
3. Change `url`, `sha256`, and the test version in `Formula/xcwt.rb`. Commit and push it.
