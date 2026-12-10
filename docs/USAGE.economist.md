# repo-overlays: functionalities and usage

repo-overlays composes personal or team-authored Markdown guidance for AI agents (and for the humans reading the same files) into project worktrees, without committing it upstream.

## 1. Functionalities

- **Per-project AI guidance** (`CLAUDE.md`, `AGENTS.md`, `.claude/commands/*.md`, subagents, skills) materialised into any worktree and excluded from git at the destination through `.git/info/exclude`, never through `.gitignore`.
- **Fixed-target guidance** (e.g. global `~/.config/claude/CLAUDE.md`, `~/AGENTS.md`) materialised into absolute paths.
- **Shared snippets** (`_shared/*.md`) composed into project overlays through Mustache partials, so common guidance lives once.
- **Drift detection**: when an agent edits a live file, the next apply refuses to overwrite it, saves a `.proposed` render and notifies you. An interactive promote step reconciles the edit.
- **Content-change detection**: a `*.json.mo` render is validated before it is written. Unparseable JSON is refused, the last good render stays live and `status` reports it as `invalid-json`. A per-link render hash makes `apply <path>` (the cd and editor hooks) re-render after a partial or template edit even though no path changed, and `status` reports a render that nothing re-applied (`stale:`, meaning the watcher was down for that edit).
- **Data-driven templates**: a key carrying `data.toml` is *data-active*, so its `.mo` templates render Mustache variables and sections (chevron) against the parsed TOML. Every other key resolves partials and drops comments, and leaves every other tag byte-identical. `status` lints variable refs that resolve against no data key (`unknown-data-ref:`).
- **New-repo bootstrap**: `repo-overlay init` instantiates each source's `_template/` skeleton into `<source>/<key>/` for a destination no key covers yet and applies it, so setting a repo up costs one command. `repo-overlay status --unmanaged` lists the git repos under the watched roots that no key covers at all (§5 `init`).
- **Multi-source composition**: stack several overlay repos (a private one plus a public one) so collaborators can contribute to one without seeing the others.

## 2. Concepts

- **Overlay source**: a directory, usually a git repo, holding overlays identified by keys. There may be several source repos, stacked in declared order. A source is not a destination: no apply materialises an overlay into a source's own tree, however the directory is named.
- **Overlay key**: a top-level directory in a source. Two kinds:
  - *Fixed target*: the key starts with `_` and binds to an absolute destination declared in the source's `config.toml`. Its layout mirrors the destination 1:1.
  - *Project overlay*: the key does not start with `_` and binds to a worktree by testing three candidates for membership in the set of key directories that exist across the sources, in order: the git remote slug (`owner_repo`), the destination directory basename, then the bare remote repo name (`repo`). First match wins. The third candidate is what makes a linked worktree resolve to its repo's key whatever its own directory is called. When none match, the key falls back to the slug (else the basename) and nothing materialises, since no source provides that key. Materialisation rewrites `dot_X` to `.X`.
- **Ignored key**: a top-level directory declared NOT to be an overlay key for its source, either through `ignore_keys = ["dir", …]` in the source's `config.toml` or through an `.overlay-ignore` file at the source root (one name per line, `#` comments, trailing `/` allowed). It lets a source repo carry non-overlay content, docs or staging directories say, without the name accidentally matching a repo under a watched root. The declaration is per source: another source may still provide the same key.
- **Partial**: `_shared/<name>.md` in any source. Templates reference it as `{{>_shared/<name>.md}}`.
- **Comment**: `{{! … }}` in a template, or in a partial it includes, renders to nothing in every key and may span lines. Alone on its line it takes the line and its newline; inline it takes only itself. It lets an author record a passage's origin, such as `{{! rule: <id> }}`, at no cost to the reader. A non-`.mo` file is no template, so a comment there reaches the reader. Partials resolve first, so a `{{>…}}` inside a comment is still included. A literal `{{!` survives between Mustache set-delimiter tags, which render to nothing and read the same in a data-active key: `` Mark the passage with {{=<% %>=}}`{{! rule: <id> }}`<%={{ }}=%>. `` renders as `` Mark the passage with `{{! rule: <id> }}`. ``
- **Template**: any file in a source ending in `.mo`. It renders to `_rendered/<key>/<path>`, extension stripped; non-`.mo` files are symlinked verbatim. A template whose destination ends in `.json` must render to parseable JSON, and an unparseable render is refused (status: `invalid-json`).
- **Data**: `<key>/data.toml` in any source. A key carrying one is *data-active*: its `.mo` templates render with full Mustache (variables `{{name}}`, sections `{{#list}}…{{/list}}`, inverted `{{^x}}`, raw `{{{x}}}`) against the parsed TOML. A key without one resolves only `{{>partial}}`, comments and set-delimiter tags; every other `{{…}}` passes through verbatim. The file resolves like a partial: first source in stack order wins, whole file, never merged, privacy-checked. It is never materialised. List-of-table values get `first` and `last` booleans injected (reserved keys) so templates can join items with commas.
- **Skeleton**: `_template/` in any source. It is a key skeleton rather than an overlay key: `repo-overlay init` instantiates it into `<source>/<key>/` for a destination, substituting `{{key}}`, `{{slug}}`, `{{dest}}` and `{{remote}}` in paths and bodies and leaving every other tag for `apply`. Each source has its own, instantiated for *every* key `init` touches, so it holds only what that source would own for any repo (§5).
- **Live file**: the symlink at the destination that the agent reads and writes.
- **Drifted file**: a live file that no longer matches a fresh render of its source.

## 3. Overlay source layout

A source overlay repo may hold these files:

```
<overlay>/
├── config.toml                   # how to resolve fixed & project (see below)
├── README.md                     # (optional) entry point for human readers
├── _shared/                      # (optional) re-usable snippets for templates
│   └── python-style.md           
├── _rendered/                    # (optional) rendered .mo templates; in the source's own .gitignore
├── _template/                    # (optional) skeleton `repo-overlay init` copies into <key>/
├── _claude/                      # fixed target → ~/.config/claude
│   ├── CLAUDE.md.mo
│   └── commands/commit-msg.md
└── beadpot/                      # project overlay target → repo/worktree "beadpot"
    ├── CLAUDE.md.mo
    └── dot_claude/commands/release.md
```

### Overlaying your first project

A minimal overlay:

```
beadpot_agent_overlay/
├── config.toml                   # `watched_roots=["~/Code"]` says where to find ...
└── beadpot/                      # ... the target for this dir → ~/Code/beadpot
    ├── AGENTS.md                 # literal global AGENTS file, git-tracked in overlay
    └── tests/
      └── AGENTS.md
```

### Finding key targets with `<overlay>/config.toml`

`config.toml` maps overlay directories to targets.

- Directories prefixed `_` point to "fixed" targets declared in `[targets]`, except `_shared`, `_rendered` and `_template`, which are reserved for internal use.
- Every other directory is a repo or worktree key, resolved by searching the listed `watched_roots` in order.

```toml
watched_roots = ["~/Code", "~/work"]

[targets]
_home   = "~"
_claude = "~/.config/claude"
```

### Keeping a tree in the source: `.overlay-skip`

Nothing at or under a source directory carrying an empty `.overlay-skip` file materialises: `apply` provides no file there, a prune removes links already placed, and the watcher watches only the directory's top level. The marker applies whichever source provides the file and never materialises. An overlay set's `exp.local/` carries one, so experiments and their untracked `runs/` output stay in the source.

## 4. Day-to-day workflow

The files in an overlay repo, `<source>/<key>`, are the authoritative copy for humans to read and edit. Live destinations are symlinks pointing at `<overlay>/_rendered/<key>`, and agents read and edit the overlay through them, unaware of their origin. The rendered tree mirrors the source structure one level lower, at `<source>/<key>`, which eases inspection, but it is machine-generated.

### 4.1 Human authoring guidance

Local notes on a target project, whether for yourself or for an agent, come from one of three edits.

1. Edit a regular or template source file:

   ```sh
   $EDITOR <overlay>/<key>/AGENTS.md
   ```

2. Edit a partial (snippet). Several `<key>` templates (`.mo`) can include the same snippet, so language-specific agent instructions or CONTRIBUTING.md rules placed in `_shared` give every target project a single source of truth.

   ```sh
   $EDITOR <overlay>/_shared/python-style.md
   ```

3. Edit a project-specific template (say `<key>=beadpot`), typically to assemble it from snippets in `_shared`:

   ```sh
   $EDITOR <overlay>/beadpot/CLAUDE.md.mo
   ```

After any of these edits, `repo-overlay apply` materialises the rendered overlay sources to the `beadpot` key target (`~/Code/beadpot`, say).

Three triggers also run `apply` automatically:

- a systemd user service (`repo-overlay.service`), whenever files change under any overlay source or watched root, with a 200 ms debounce that coalesces bursts;
- a `mise enter` hook when you `cd` into a watched project (the first entry prints a confirmation line; re-entering an already-applied repo, or any of its subdirectories, is silent);
- an Emacs `find-file-hook`, plus `:after` advice on `project-switch-project`, memoised per root per session. `project.el` has no `project-switch-hook`, whatever earlier revisions of the README suggested.

Installation notes for systemd, mise and Emacs follow below, as do the `repo-overlay` subcommands other than `apply`.

### 4.2 LLM authoring guidance

An agent's edit to a live file is never overwritten. The agent reaches the file through the symlink in the target repo: its own instructions at `~/Code/beadpot/CLAUDE.md`, for instance, or local project documentation such as `~/Code/beadpot/local/docs/pydantic_models.md`.

Every `apply`, automatic or manual, compares the live files with a current render of their sources. Where a live file differs from the fresh render, the fresh render goes to `<live>.proposed`, a `.divergent` marker is set and a desktop notification fires. The live file is **not** erased.

To reconcile diverged live files with your template sources, run:

```sh
repo-overlay promote <key> 
```

The command is interactive. You can diff, edit the affected source (literal, template or partial), accept the agent's proposal, or keep the current file.

### 4.3 Cross-referencing files

A Markdown link in an overlay file is read in up to three places: the source repo (`<overlay>/<key>/…`, by the human author in an editor), the target repo (`<target>/…`, by the agent reading the live symlink) and the web view of the source repo on whatever forge hosts it (`<forge>/<user>/<overlay>/…/<key>/…`, by a collaborator). Because repo-overlays mirrors `<overlay>/<key>/<rel>` onto `<target>/<rel>` (modulo `dot_X` → `.X`), only the prefix differs and the suffix inside the key stays identical, so most relative links resolve correctly in all three views. There is no `{{base_path}}` template variable: a template is rendered once and shared by every destination of the key, so the value could not differ per destination. Data-driven values are key-scoped (`data.toml`) for that reason: the key is the shared scope.

#### Pattern 1: same-key references

From `<overlay>/beadpot/CLAUDE.md.mo` to `<overlay>/beadpot/local/docs/architecture.md`:

```markdown
See [architecture](local/docs/architecture.md).
```

It resolves in all three views at any depth, because both endpoints live under the same key.

#### Pattern 2: shared snippets are inlined, not linked

For content reused across keys, include the partial rather than link to it:

```markdown
{{>_shared/python-style.md}}
```

The reader of the rendered file sees the content itself, so no link can break; a navigational `[python style](../_shared/python-style.md)` works in source and on the web but breaks in the target, where partials are not materialised as separate files.

#### Pattern 3: links to target-only files

For a file that lives only in the target, such as project source code outside the overlay:

```markdown
See [the page module](common/src/app/common/types/page.cljc).
```

It resolves in the target and breaks in source and on the web, which is acceptable because only the agent follows these links at runtime.

#### Pattern 4: cross-source references (full URLs)

To reach a file in a *different* overlay source, use a full URL to that source's web view:

```markdown
[python style](https://<forge>/<user>/beadpot-docs/.../_shared/python-style.md)
```

These open the browser in every context, but they need the network and bind the link to one branch and one forge's URL shape, so use them sparingly.

#### Templates and web rendering

A forge's source view renders `.md` files as Markdown with working relative links and shows `.mo` templates as plain text, so a file needing both partial composition and readable rendering on the web should stay plain `.md`, with a separate orchestrating `.mo` template that includes it through `{{>…}}`.

## 5. Commands

Update dependencies via `uv sync`

Make `repo-overlay` available in PATH, e.g. by symlinking it from `~/.local/bin`:

```sh
ln -sf $PWD/.venv/bin/repo-overlay ~/.local/bin/`
```

These commands are available

```
repo-overlay init [<path>]       # bootstrap a repo's key from _template/ (dry-run; --write, --key)
repo-overlay adopt [<path>]      # move unmanaged files in owned trees into their source (dry-run; --write, --exclude)
repo-overlay apply [<path>]      # materialise; default = apply everything
repo-overlay promote <key>       # reconcile drift interactively
repo-overlay render <src> <dst>  # (internal) render one template
repo-overlay watch [--once]      # inotify daemon; --once runs apply_all and exits
repo-overlay list                # list every live symlink ($HOME-relative), one per line
repo-overlay config              # print effective sources, targets, watched_roots
repo-overlay status [<path>]     # reports drifts / broken links / missing partials / stale renders / invalid JSON
repo-overlay status --unmanaged  # ...and git repos under the watched roots that no key covers
```

`status` without an argument sweeps every destination in about 0.2 s on this machine: the fixed targets, every git repo up to four directories below a watched root and every linked worktree of those repos. Given a path it checks only the destination containing it and skips the template partial sweep, which costs a manifest read plus one stat per link, tens of milliseconds, and stays silent when clean. That form is meant for a directory-enter hook, next to `repo-overlay apply`, the way `chezmoi status` is used.

### `init`: bootstrap a new repo's overlay

`init` instantiates each source's `_template/` skeleton into `<source>/<key>/` for the resolved destination, then applies it. A repo cloned under a watched root gets no overlay coverage until a key directory exists for it, and nothing in the flow prompts for one, so the step is routinely forgotten.

```sh
repo-overlay init                # dry-run for the cwd's repo: lists what it would create
repo-overlay init <path> --write # create the missing files, then apply the destination
repo-overlay init --source memory-bus --slug my-repo --write
repo-overlay init <path> --key beadpot --write   # force the key name
```

- **`_template/`** is a reserved source directory (like `_shared` and `_rendered`), never an overlay key. Its layout mirrors `<source>/<key>/`, using the same `dot_` names. Each source owns its own skeleton (`memory-bus` the memory wiring, `defaults` the guidance), so `init` walks the stack and writes each source's template into that source's tree only. A skeleton is instantiated for **every** key `init` touches, not only the keys that source already serves, so it must hold what that source would own for any repo; project text belongs in the key directory instead.
- **Variables**, substituted in file paths and bodies: `{{key}}` (the resolved overlay key), `{{slug}}` (`--slug`, else the kebab-cased key, so a worktree or a differently named clone does not seed its directory name), `{{dest}}` (the absolute destination) and `{{remote}}` (origin `owner_repo`, else empty). Only these four are touched: `{{>_shared/…}}` partials and any other `{{…}}` are left for `apply` to render, so a `.mo` in the skeleton stays a live template. Those four names are **reserved inside `_template/`**, because `init` substitutes them before `apply` ever sees the file, so a data-active key (one carrying `data.toml`, §2 *Concepts*) cannot receive them from the renderer.
- **Key naming.** An explicit `--key NAME` wins verbatim. A fixed-target destination (one that matched `[targets]`, the `_claude` key for instance) keeps its key unchanged, never rewritten. Otherwise, if the resolved key already exists as a key directory in some source, it is used as is; if no source has it, the key is **new** and defaults to the bare remote repo name (`repo` out of `owner/repo`), falling back to the destination directory's basename when the repo has no remote. A run that will create a new key prints one extra line naming it, so the dry run is the place to catch a wrong guess: `new key: NLP-beta (no source has this key yet; override with --key)`.
- **Why not the resolver's own fallback.** `resolve_key_dest` falls back to the owner-qualified slug (`owner_repo`) when nothing matches. That is right for *lookup* and wrong for *creation*: on a normal setup every existing key is a bare name, so writing the first `owner_repo`-named key directory is a silent, permanent naming divergence that shows up only later, as a key that no other clone of the repo resolves to. A worktree's directory basename is wrong for the same reason (`beadpot-userlibs` for a worktree of `beadpot`). Two repos that share a bare name are disambiguated with `--key`, once, at creation.
- **Lookup order**, unchanged, used to find an *existing* key: remote slug (`owner_repo`), then destination basename, then bare remote repo name, each tested for membership in the set of key directories that exist across the sources. When none of the three match, the slug (else the basename) is returned. `--slug` plays no part in this: it is the memory or project slug substituted into `{{slug}}`, unrelated to the key.
- **Dry run by default**, and a dry run never writes. `--write` creates only absent files and then *always* applies the destination, even when every template file already existed. So `init --write` is also the repair command for a key directory that was hand-made and never applied, and re-running after adding a template file backfills exactly that file. Three kinds of file are left alone: one that already exists in the key directory (`ok:`, so a hand-edited file is never clobbered), one whose destination path another source already provides for that key, and one the destination itself holds as a regular file, upstream's own `AGENTS.md` for instance (both `have:`). Two sources on one path is a whole-file override, and `apply` refuses on every run to replace a real file with a link, so in either case the skeleton's copy would shadow real content or become a permanent warning. Those two rules are what make it safe to ship a new `_template/` file and sweep it across existing keys.
- **Worktrees.** The destination is resolved exactly as `apply` resolves it (`resolve_key_dest`), so a linked worktree bootstraps its *repo's* key once, not one per worktree.

**Exit codes.** A dry run keeps the `status` contract; `--write` is a mutating command and behaves like `apply`.

| Mode      | Code | Meaning           | Typical cause                                                                            |
| --------- | ---- | ----------------- | ---------------------------------------------------------------------------------------- |
| dry-run   | 0    | nothing to create | the key is already fully bootstrapped                                                    |
| dry-run   | 1    | work pending      | at least one template file is missing                                                    |
| `--write` | 0    | success           | files created, or none needed, and the destination applied cleanly                       |
| either    | 0    | opted out         | the destination carries `.repo-overlays-skip`, so nothing is created                     |
| either    | 2    | error             | destination unresolvable (not a git repo, no target match), or the trailing apply failed |

`--write` **never** exits 1, so `repo-overlay init X --write && <next step>` chains work: a successful write is a success, exactly as with `apply`. A dry-run exit 1 means "work pending", the same convention `status` uses, so a non-zero dry run is a to-do list rather than a failure.

**Discovery.** `repo-overlay status --unmanaged` additionally lists git repos under the watched roots that no key covers, each with the `init` command to fix it. It is **off by default on purpose**: the scheduled drift digest consumes `status` and treats any line as an issue, so surfacing every bare repo unconditionally would turn the daily signal into a permanent nag. Run it on demand; the digest does not pass the flag. The list omits a repo carrying `.repo-overlays-skip` (§ 7 *Excluding one destination*). It never names a separate git directory, which holds no work tree: neither the git directory of a work tree made with `git init --separate-git-dir`, nor a directory holding only such a `.git` while its tracked files live in a work tree elsewhere.

**Fresh-clone recipe.** For a repo that no source covers yet:

1. Clone (or create) the overlay source repo that will hold the key, e.g. `~/Overlays/beadpot-docs`.
2. Register it by hand: append a `[[sources]]` block to `~/.config/repo-overlays/config.toml` (§6.1). There is no command for this.
3. Create `_template/` in that source, holding the skeleton every new key of that source should get.
4. Run `repo-overlay init <clone>` as a dry run. Read the plan, check the `new key:` line for the name it picked, then re-run with `--write`.
5. Confirm: `repo-overlay status --unmanaged` no longer lists the clone.
6. Commit the new key directory in the overlay source.

Three things stay deliberately manual: registering the source (step 2), cloning anything (the source in step 1 and the target repo itself) and pushing the bootstrapped key directory back to its remote (step 6 commits locally; the push is yours).

### `adopt`: move unmanaged files into their source

git excludes a directory carrying `.overlay-own` as one directory. A real file written into it at the destination, by an agent or by hand, is therefore invisible to git and held by no source. `status` reports it as `unmanaged:`, and a `git clean`, a removed worktree, or a fresh clone deletes it silently. `adopt` makes the move `status` asks for.

```sh
repo-overlay adopt                     # dry-run over every destination
repo-overlay adopt <path> --write      # move, then apply that destination
repo-overlay adopt --write --exclude '*/wip.local/*-tab-triage/*'
```

- **Where a file goes.** Into the source that owns its directory, at the same key-relative path, with the `dot_` names restored. When several sources own the directory, the one already holding the deepest part of the file's directory receives it, so a file joins its siblings. Among equals the later source in `config.toml` wins, as it wins an override. The destination is applied after a move, so the file returns to its old path as a link.
- **What stays.** A file of any size moves if it is text (valid UTF-8 with no NUL byte), matched by no exclude glob, and absent from the source. Exclude globs are tested against the absolute path. They come from the top-level `adopt_exclude` list in `~/.config/repo-overlays/config.toml` (§ 6.1), read on every run, and from `--exclude`, which adds to that list for one run. Anything else prints `kept: <path> (<reason>: <cure>)` and stays put for a person to decide:
  - `binary: move it under the set's exp.local/ or delete it`. Experiment outputs and media live untracked and compressed in the set's `exp.local/`, never in a source.
  - `excluded by <glob> in <config>` or `excluded by <glob> on the command line`. The cure is to edit that declaration.
  - `the source already holds <target>: diff and remove one`.
  - `no source owns its directory: mark the directory with .overlay-own in a source, or move it`.
  - `not a regular file: move it out of the owned tree or delete it`.
- **What it does not do.** It never commits: a moved file stays untracked in the source until someone commits it there. It never deletes.
- **Output and exit code.** One line per unmanaged file: `would adopt:` or `adopted: <path> -> <source path>`, or `kept:`. It exits 0 in both modes, because a kept file is a decision deferred, not a failure.

### Scheduled drift digest

A systemd user timer runs `status` daily, because the watcher notifies about drift only *when an apply hits it*. Issues that no apply touches, such as a broken link after a source move, a `.mo` whose partial went away, a `diverged:` marker left unresolved for weeks, or an `unmanaged:` file, surface only when something runs `status`. The timer works through `~/.local/bin/config-drift-notify` and `config-drift.{service,timer}`, all kept in the dotfiles repo (`~/Code/chezmoi`, `docs/units.md`). Each run moves what `adopt` can move unasked, then links what is left from the day's journal page.

The interface it depends on is `status`: **line-per-issue on stdout, exit 1 when any issue was found, `All overlays clean.` and exit 0 otherwise.** The digest filters that sentinel line out by exact match.

Deliberately not in shell startup: agent harnesses (pi, omp, Claude Code) capture shell stderr into their tool results, so a per-shell reminder banner pollutes every agent transcript.

### The event log

Two things happen once and matter later, so both are appended to `$XDG_STATE_HOME/repo-overlays/events.log`, tab-separated and append-only:

```
2026-07-21T14:18:28+02:00	drift	/home/alvar/Code/beadpot/docs.local/findings/guide.md
2026-07-21T18:08:23+02:00	rename	/home/alvar/Overlays/ai-overlay	/home/alvar/Overlays/defaults
```

- **`drift`**: every drift notification. A desktop popup vanishes, and the apply that raised it may have run in a terminal nobody was watching, so "what was that notification?" has to stay answerable.
- **`rename`**: every *directory* move the watcher observes. inotify reports a rename as `IN_MOVED_FROM` plus `IN_MOVED_TO` sharing a cookie, so the pair is exact rather than inferred. File moves are ignored, since editors rename constantly, and a directory moved out of the watched set is ignored too, having no destination to record.

The log has no reader of its own, deliberately. A directory move invalidates stored paths well outside this tool, in documentation, notes and a memory system's records, and each of those consumers knows its own substrate. Ours records the fact; they decide what it means. The memory system, for instance, consumes `rename` lines with `curate.py paths --from-log`.

Scope: a source is watched whole, to any depth, plus its parent directory non-recursively, so renaming a source directory itself is caught; `watched_roots` are watched at their top level, so renaming a repo inside one is caught, but moves deeper inside a repo are not. That asymmetry is deliberate, and it is the whole bound on the watch set. A source is small and hand-authored, and its working notes sit at `<key>/wip.local/done/<yyyy-mm>-<set>/demo/`, so a depth cap there would be a silent hole: a new file fires no event and never materialises. The children of a watched root, by contrast, are the destinations, and a watched destination turns each apply's own manifest write into the trigger for the next apply. A directory created after startup is watched together with every subdirectory it already contains, because `mkdir -p`, `git clone` and `cp -r` all outrun inotify. `node_modules`, `.venv` and symlinked directories are skipped. A move across filesystems arrives as an unpaired delete plus create and is not a rename at all, because inotify gives no cookie.

On a successful apply you'll see output like:

```
Overlay beadpot (defaults, beadpot-docs) → ~/Code/beadpot
Overlay _claude (defaults) → ~/.config/claude
```

- Source names in parentheses show which repos contribute to the key.
- Paths abbreviate `$HOME` as `~` for readability.
- Missing partials are reported but don't block other overlay keys.
- A destination already materialised is skipped and prints nothing, so a sweep with no work to do is silent and writes nothing. `repo-overlay apply` over a current tree produces no output, as re-entering an applied repo does not.

## Debugging

### What files does repo-overlays manage?

```sh
repo-overlay list
```

It prints one `$HOME`-relative path per line for every symlink an overlay has placed. Feed that into `.chezmoiignore` so dotfile management does not collide with overlay-managed files:

```sh
repo-overlay list >> ~/.local/share/chezmoi/.chezmoiignore
```

### Re-applying an overlay with visible output

Deleting the manifest and re-entering the directory forces a visible re-apply:

```sh
rm ~/Code/beadpot/.repo-overlays.toml
cd ~/Code/beadpot
```

The systemd watcher keeps overlays up to date as source files change, so when you later `cd` into a watched repo the mise hook finds nothing to do and stays silent (see `_already_applied()`). Without the manifest, the next `cd` triggers the hook, which re-materialises the overlay and prints the status line.

### Missing partials

If a template references a `{{>_shared/…}}` that exists in no source, `apply` reports the error and continues with the other overlay keys. Check with:

```sh
repo-overlay status
```

### After changing repo-overlay code

Restart the daemon after updating repo-overlay itself, so it picks up the new code:

```sh
systemctl --user restart repo-overlay.service
```

A one-shot `repo-overlay apply`, or any manual CLI invocation, always runs the current code. The long-lived watcher does not.

## 6. Managing multiple overlay sources

`repo-overlays` composes any number of sources into one destination set, because a target repo may receive overlays with different audiences and lifecycles:

- Personal global guidance and personal-project overlays should stay on your machine, or on a private remote.
- Domain or open-source-project guidance (`beadpot/`, `penpot/` and the partials they share, say) gains from being public, versioned and editable by collaborators.

### 6.1 Declaring stacked sources for a target

A single user-level config, living in XDG-compliant `~/.config`, declares how sources stack. Sources declared later override earlier ones.

```toml
# ~/.config/repo-overlays/config.toml
[[sources]]
name = "personal"
path = "~/Code/repo-overlays"
private = true                       # never referenced from public output

[[sources]]
name = "beadpot-docs"
path = "~/Overlays/beadpot-docs"    # local clone of a public docs repo
remote = "git@<forge>:<user>/beadpot-docs.git"
```

A source that must stay out of a published dotfiles repository goes in a drop-in: a `*.toml` file in `~/.config/repo-overlays/config.d/` that holds `[[sources]]` entries and nothing else. `repo-overlay` reads the top-level file, then the drop-ins in name order, so a drop-in source stacks last. The directory sits beside whichever file the command loads: `--config /x/y.toml` reads `/x/config.d/`. A missing `config.d/` is no error. A drop-in may be a symlink into the source it registers, so the registration travels with the source.

Three errors stop the load, and each names the file: a drop-in that is not valid TOML, a top-level key other than `sources`, and a source whose name or resolved path repeats an earlier one (the error names both files).

Each source's own `config.toml` still declares its `[targets]` and `watched_roots`; the top-level file only enumerates and orders sources, and names the files `adopt` never moves (§ 5 `adopt`):

```toml
# before the first [[sources]] block
adopt_exclude = [
    "*/desmi/wip.local/20261110-experiment-tab-triage/*",
]
```

### 6.2 Composition rules

- **Partials** (`_shared/<name>.md`): looked up in stack order, and the first source that defines a partial wins. A template can request a specific source's partial with `{{>@beadpot-docs/_shared/<name>.md}}`.
- **Keys**: when two sources define the same key (`beadpot/`), files merge by relative path and later sources override earlier ones on conflict. Every override prints a warning.
- **Fixed targets**: when two sources declare the same `[targets]` key with different paths, apply refuses and exits non-zero. Same key, same path, always.
- **Privacy boundary**: a source flagged `private = true` may *use* partials from non-private sources, but its own partials and templates are never referenced from a non-private source's rendered output. `repo-overlay status` flags violations.

### 6.3 Editing a public source via the web

Share the source as an ordinary git repo on any forge. A source is an ordinary directory tree, so nothing here needs a forge feature beyond browsing and editing files: `_shared/` and every key directory keep their nesting on the web exactly as on disk.

Use a `README.md` file to:

- explain what the project is and how to contribute,
- list the main entry points for human readers.

Like any other file at the overlay root, the README is *not* materialised anywhere as agent guidance.

The file tree and search find any content, but cross-referencing related files remains good practice. See §4.3 for link patterns that work simultaneously in the source repo, the target worktree and the web view.

### 6.4 Contributor workflows

A collaborator who only needs to edit the public docs may edit files directly in the forge's web editor, or from the command line:

```sh
git clone git@<forge>:you/beadpot-docs.git
$EDITOR beadpot/CLAUDE.md.mo _shared/penpot-data-model.md
git commit -am "..."
git push
```

They never see the other sources, such as general agent user preferences.

Your local workflow against the same public source:

```sh
cd ~/Code/beadpot-docs
git pull                          # fetch contributor changes
repo-overlay apply                # or the watcher picks up these automatically
```

### 6.5 Adding / removing sources

Clone or symlink a new source, then register it:

```sh
$EDITOR ~/.config/repo-overlays/config.toml
repo-overlay apply
```

Removing a source from `config.toml` and running `apply` removes every link that source installed, tracked through the per-destination applied-links manifest (§9.1). An unedited copy goes with the links; an edited copy stays, with a `kept:` warning. Where the removed source was the only provider of a destination's key, `apply` withdraws the destination entirely, manifest and `.git/info/exclude` block included.

A bare `apply` reaches only destinations the remaining sources still name: their fixed targets and the repositories under their watched roots. `apply <path>` reaches any git repository. Before removing a source that alone declares a fixed target or a watched root, delete its keys and run `apply`.

## 7. Worktree-specific overlays

A worktree needs no overlay key of its own, though it may have one. `git worktree` checkouts are discovered automatically: the tool finds both regular `.git` directories and linked-worktree `.git` files.

### Key resolution

The resolver tests three candidates against the keys that exist across the sources: the **git remote slug** (`owner_repo`), the **toplevel directory basename**, then the **bare remote repo name** (`repo`). First match wins.

| Scenario                    | Slug                     | Basename                | Bare name       | Result                                                                          |
| --------------------------- | ------------------------ | ----------------------- | --------------- | ------------------------------------------------------------------------------- |
| Main checkout               | `penpot_beadpot` → no    | `beadpot` → yes         | not reached     | `beadpot` key                                                                   |
| Worktree with its own key   | `alvorithm_penpot` → no  | `penpot-feature` → yes  | not reached     | `penpot-feature` key                                                            |
| Worktree named for a branch | `alvorithm_beadpot` → no | `beadpot-userlibs` → no | `beadpot` → yes | `beadpot` key, same overlay as the main checkout                                |
| Nothing matches             | no                       | no                      | no              | Nothing materialised; `status --unmanaged` lists the repo, `init` bootstraps it |

### Creating a worktree-specific overlay

```sh
git worktree add ~/Code/penpot-feature my-branch
```

Add a worktree-specific overlay key named after the worktree directory (`penpot-feature`, say) in your private source, with a template that overrides specific sections. The basename fallback picks it up.

### Worktrees without their own overlay

A worktree needs no key of its own: the bare-remote-repo-name candidate resolves it to its repo's key, so it materialises the same overlay as the main checkout. Per-feature folders inside that shared key (`wip.local/<branch>/`, for example) cover branch-specific docs without per-worktree overlays, which is the normal arrangement. Only a checkout whose *repo* has no key anywhere gets nothing, and that is what `repo-overlay init` (§5) is for.

### Excluding one destination

An empty `.repo-overlays-skip` file at a destination's root opts it out. On the next apply, anything already installed there is withdrawn (recorded links removed, manifest deleted, `info/exclude` block dropped) and the destination is skipped from then on. The decision lives next to the checkout it applies to, which is what a worktree needs. `ignore_keys` and `.overlay-ignore` are the source-side counterpart, and they exclude a *key*, not a destination.

`repo-overlay status --unmanaged` does not list an opted-out destination, and `repo-overlay init` creates nothing for it in any source. `init` prints one `skip:` line naming the marker, and exits 0 in both modes.

### Git-dir destinations (`dot_git/…`)

Paths under `<key>/dot_git/` are **not** joined onto the destination. They are resolved with `git rev-parse --git-path`, because git splits the git dir in a linked worktree. In practice these files are git hooks: `<key>/dot_git/hooks/post-merge` becomes `<repo>/.git/hooks/post-merge`.

| Path                        | Where it lives in a worktree                          |
| --------------------------- | ----------------------------------------------------- |
| `hooks/`, `info/`, `config` | shared **common dir** (main checkout's `.git/`)       |
| `HEAD`, `index`             | per-worktree gitdir (`<main>/.git/worktrees/<name>/`) |

Consequences, all intentional:

- a hook applied from a worktree installs into the main checkout's `.git/hooks`, the only place git looks for it, so there is one hook per repository, not per worktree;
- the manifest records such a link by absolute path, since it lies outside the destination tree;
- `.git/info/exclude` is shared too, so every destination writes its own `[<dest_root>]`-labelled block into it (git ignores a worktree-local `info/exclude`);
- applying into a directory that is not a git repo skips the `dot_git/` files with a message and materialises everything else.

## 8. Overriding or supplementing target-repo bundled files

A project like Penpot ships its own `AGENTS.md` (or `CLAUDE.md`) in the repository root. In a worktree (`git worktree add …`) you may want to:

1. **Supplement**: add personal or team context on top of the repo's instructions.
2. **Cancel a section**: remove a directive the repo ships that conflicts with your workflow.

`repo-overlays` does not parse the repo's bundled instructions; it manages only the files it installs. The strategies below work at the agent-reading level.

### 8.1 Naive approach: replace the repo file with a symlink

Replacing `AGENTS.md` with a symlink to your overlay-rendered file discards the repo's original instructions entirely. Keep the symlink out of commits with the clone-local exclude file, not with `.gitignore`:

```
# .git/info/exclude (local to the clone, never committed)
AGENTS.md
```

The approach is invasive, and it breaks if someone runs a git reset or checks out a new branch that restores the original file.

### 8.2 Recommended approach: supplement via a second file

> [!WARNING] Claude-based example. Adapt the instructions below to your agent harness

Claude Code reads `CLAUDE.md` at the project root AND any `CLAUDE.md` files found in parent directories up to `~/.config/claude/CLAUDE.md`. It also reads `.claude/commands/*.md` as slash-command definitions.

Use the overlay to add extra files the agent reads alongside the repo's own:

```
~/Code/penpot/
├── AGENTS.md          ← repo-owned, not touched by repo-overlays
├── CLAUDE.md          ← installed by repo-overlays (your overlay)
└── .claude/
    └── commands/      ← additional slash commands from overlay
```

The agent sees both `AGENTS.md` and `CLAUDE.md`, so your overlay content takes effect without touching the repo's file.

#### To cancel specific directives in `AGENTS.md`

Place an override note in the supplement, `~/Code/penpot/CLAUDE.md`:

```markdown
## Local overrides

The repo's `AGENTS.md` asks you to <X>. For this worktree, ignore that: do <Y> instead.
Reason: [explain].
```

Agents treat later instructions as higher-priority when there is ambiguity.

> [!WARNING] Consult the context-loading sequence for your harness to understand where the override will land.

## 9. Destination hygiene

### 9.1 Manifest file

For every materialised destination, repo-overlays writes a manifest:

```
<dest_root>/.repo-overlays.toml
```

It records which links were installed and which source owns them, so `apply` can prune stale links cleanly and `status` can detect external tampering.

The manifest is per-machine, since it records absolute paths to your overlay sources, and must never be committed. Add it to your **global git exclude** so every repo is covered:

```sh
# ~/.config/git/gitignore-global  (or wherever core.excludesFile points)
.repo-overlays.toml
```

### 9.2 Live overlay paths

`apply` automatically writes every overlay symlink it installs into the target repo's `.git/info/exclude`, inside a marked section:

```
# ── repo-overlays (auto-managed, do not edit between markers) ──
/AGENTS.md
/CLAUDE.md
/.claude/settings.json
# ── end repo-overlays ──
```

This is:

- **Idempotent**: repeated `apply` runs replace the block, never duplicate entries.
- **Per-repo**: each destination's `.git/info/exclude` lists only its own paths.
- **Non-invasive**: `.git/info/exclude` is local to the clone, never committed.

Overlay-managed files therefore need no manual `.gitignore` edits.

#### Whole directories: `.overlay-own`

Drop an empty `.overlay-own` file in a source directory to declare that tree wholly overlay-owned:

```
~/Overlays/beadpot-docs/beadpot/docs.local/.overlay-own
```

The destination then gets one directory entry instead of one line per file, 44 of them in this case:

```
/docs.local/                     ← replaces 44 per-file entries
/AGENTS.md
/src/beadpot/graph/AGENTS.md
```

Per-file entries leak when an overlay key owns a *tree*. A file that materialises, or that an agent writes straight into the tree, is visible to git until its exclude line exists, and a single `git add -A` in that window tracks it **forever**, because `info/exclude` suppresses only *untracked* paths.

Scope: `.overlay-own` marks a directory overlay-owned for the purposes of the git exclude block **only**. Source files under an own-marked directory materialise exactly as anywhere else, and the destination's own files do not disappear; the one thing that changes is the exclude block, which gets a single `/dir/` entry instead of one entry per file.

- Git does not descend into the directory at all, so *anything* appearing there is silent, overlay-managed or not. That is the point: the tree is scratch space for agent working notes, not repo content.
- To track one file from such a tree anyway, `git add -f <path>`.
- The marker is a declaration, never materialised, and never inferred from the destination's contents. Inference would flip the granularity back to per-file the moment an agent dropped a file in, which is exactly when the coarse form is needed.
- A directory git **already** tracks something under is left per-file, with a warning: blanket-excluding it would hide the tracked file's untracked neighbours while the tracked file stayed tracked regardless.
- A marker at the key root is refused, because it would exclude the whole project.

`repo-overlay status` reports the trap directly, per destination:

```
tracked: ~/Code/beadpot/docs.local/…/REPORT.md -> git -C ~/Code/beadpot rm --cached docs.local/…/REPORT.md
```

Nothing else surfaces this: a staged overlay symlink looks like any other staged addition in `git status`, and it carries an absolute path into your home directory that no other clone can resolve.

### 9.3 Setting up a new overlayed repo

One command, for any source that ships a `_template/` skeleton:

```sh
repo-overlay status --unmanaged        # which repos have no key at all
repo-overlay init ~/Code/new-repo      # dry run: what each skeleton would create
repo-overlay init ~/Code/new-repo --write
```

`--write` creates the key directory and applies it, so the manifest, symlinks and `.git/info/exclude` entries all follow. See §5 for the exit codes and how the key is named.

By hand, when no source has a skeleton for what this repo needs:

1. Add the overlay key directory in your overlay source (e.g. `~/Overlays/my-overlay/new-repo/AGENTS.md`).
2. Ensure the repo is under a `watched_roots` path in your source's `config.toml`.
3. Run `repo-overlay apply`. The manifest, symlinks and `.git/info/exclude` entries are all created automatically.

If the repo is not a git repository (e.g. `~/Ask`), the exclude step is skipped, there being no `.git` to exclude from.

### 9.4 Harness state that must never be versioned

Agent-harness runtime state, telemetry, session logs and credential stores live outside the overlay system, but they share the same rule as the manifest: exclude them **globally**, never through a per-repo `.gitignore`, which is fragile and drifts between repos. Keep these unversioned and out of dotfile management:

```
~/.claude.json            # runtime config / MCP state
~/.claude/projects/       # session state
~/.claude/todos/          # session state
~/.claude/history.json    # session history
~/.claude/statsig/        # telemetry
~/.codex/auth.json        # credential store
~/.codex/threads/         # session state
~/.codex/history.json     # session history
```

A global git exclude (§9.1) plus the auto-managed per-repo `.git/info/exclude` (§9.2) covers overlay artifacts consistently. Extend the global exclude with the paths above so harness state is never accidentally committed.
