# repo-overlays: features and usage

repo-overlays composes personal or team-authored Markdown guidance into project worktrees, without committing the guidance upstream. The readers are AI agents, and the humans who read the same files.

## 1. Features

- **Per-project AI guidance** (`CLAUDE.md`, `AGENTS.md`, `.claude/commands/*.md`, subagents, skills) materialised into any worktree and excluded from git at the destination through `.git/info/exclude`, never through `.gitignore`.
- **Fixed-target guidance**, for example a global `~/.config/claude/CLAUDE.md` or `~/AGENTS.md`, materialised into absolute paths.
- **Shared snippets** (`_shared/*.md`) composed into project overlays as Mustache partials, so common guidance lives in one place.
- **Drift detection**: when an agent edits a live file, the next apply refuses to overwrite the live file, saves a `.proposed` render, and notifies you. An interactive promote step reconciles the edit.
- **Content-change detection**: a `*.json.mo` render is validated before apply writes the render. An unparseable render is refused, the last good render stays live, and `status` reports the render as `invalid-json`. A per-link render hash makes `apply <path>` (the cd and editor hooks) re-render after a partial or template edit even though no path changed. `status` also reports a render that nothing re-applied (`stale:`, meaning the watcher was down for that edit).
- **Data-driven templates**: a key carrying `data.toml` is *data-active*, so its `.mo` templates render Mustache variables and sections (chevron) against the parsed TOML. Every other key resolves partials and drops comments, and leaves every other tag byte-identical. `status` lints variable refs that resolve against no data key (`unknown-data-ref:`).
- **New-repo bootstrap**: `repo-overlay init` instantiates each source's `_template/` skeleton into `<source>/<key>/` for a destination no key covers yet, then applies the destination, so setting a repo up costs one command. `repo-overlay status --unmanaged` lists the git repos under the watched roots that no key covers at all (§5 `init`).
- **Multi-source composition**: stack several overlay repos, a private one plus a public one, so collaborators can contribute to one source without seeing the others.

## 2. Concepts

- **Overlay source**: a directory, typically a git repo, holding overlays identified by keys. You may have several source repos, and repo-overlays stacks the sources in declared order. A source is not a destination. repo-overlays does not materialise an overlay into a source's own tree, even when the directory name matches a key the source provides.
- **Overlay key**: a top-level directory in a source. Keys come in two kinds:
  - *Fixed target*: the key name starts with `_`. The source's `config.toml` binds the key to an absolute destination. The layout mirrors the destination 1:1.
  - *Project overlay*: the key name does not start with `_`. repo-overlays binds the key to a worktree by testing three candidates for membership in the set of key directories that exist across the sources, in order: the git remote slug (`owner_repo`), the destination directory basename, then the bare remote repo name (`repo`). The first match wins. The third candidate is what makes a linked worktree resolve to its repo's key whatever the worktree's own directory is called. When no candidate matches, the key falls back to the slug, else to the basename, and nothing materialises, because no source provides that key. Materialisation rewrites `dot_X` to `.X`.
- **Ignored key**: a top-level directory declared as NOT an overlay key for its source, either through `ignore_keys = ["dir", …]` in the source's `config.toml` or through an `.overlay-ignore` file at the source root (one name per line, `#` comments, a trailing `/` allowed). An ignored key lets a source repo carry non-overlay content, such as documentation and staging directories, without the directory name accidentally matching a repo under a watched root. Ignoring is per source: another source may still provide the same key.
- **Partial**: `_shared/<name>.md` in any source. A template references a partial as `{{>_shared/<name>.md}}`.
- **Comment**: `{{! … }}` in a template, or in a partial the template includes, renders to nothing in every key, and a comment may span lines. A comment alone on its line removes the whole line with its newline; any other comment removes only the tag. An author can use a comment to record where a passage comes from, such as `{{! rule: <id> }}`, at no cost to the reader. A file that does not end in `.mo` is not a template, so a comment in that file reaches the reader. Partials resolve before comments, so a `{{>…}}` written inside a comment is still included. To keep a literal `{{!` in the output, switch the delimiters around it with Mustache's set-delimiter tags. The set-delimiter tags render to nothing, and they read the same in a data-active key: `` Mark the passage with {{=<% %>=}}`{{! rule: <id> }}`<%={{ }}=%>. `` renders as `` Mark the passage with `{{! rule: <id> }}`. ``
- **Template**: any file in a source ending in `.mo`. repo-overlays renders a template to `_rendered/<key>/<path>`, with the `.mo` extension stripped, and symlinks non-`.mo` files verbatim. A template whose destination ends in `.json` must render to parseable JSON; an unparseable render is refused (status: `invalid-json`).
- **Data**: `<key>/data.toml` in any source. A key carrying `data.toml` is *data-active*: its `.mo` templates render with full Mustache (variables `{{name}}`, sections `{{#list}}…{{/list}}`, inverted sections `{{^x}}`, raw values `{{{x}}}`) against the parsed TOML. A key without `data.toml` resolves only `{{>partial}}`, comments, and set-delimiter tags, and every other `{{…}}` passes through verbatim. The file resolves like a partial: first source in stack order wins, whole file, never merged, privacy-checked. The data file is never materialised. List-of-table values get `first` and `last` booleans injected (reserved keys) so templates can join items with commas.
- **Skeleton**: `_template/` in any source. The skeleton is a key skeleton rather than an overlay key: `repo-overlay init` instantiates the skeleton into `<source>/<key>/` for a destination, substituting `{{key}}`, `{{slug}}`, `{{dest}}` and `{{remote}}` in paths and bodies, and leaving every other tag for `apply`. Each source has its own skeleton, and `init` instantiates that skeleton for *every* key it touches, so the skeleton holds only what its source would own for any repo (§5).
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

A minimal overlay has the following layout:

```
beadpot_agent_overlay/
├── config.toml                   # `watched_roots=["~/Code"]` says where to find ...
└── beadpot/                      # ... the target for this dir → ~/Code/beadpot
    ├── AGENTS.md                 # literal global AGENTS file, git-tracked in overlay
    └── tests/
      └── AGENTS.md
```

### Finding key targets with `<overlay>/config.toml`

The file `config.toml` specifies how repo-overlays maps overlay directories to targets:

- a directory prefixed with `_` points to a “fixed” target declared in `[targets]`
  - (except for `_shared`, `_rendered` and `_template`, which are reserved for internal use)
- any other directory is treated as a repo or worktree key, to be resolved by looking into the listed `watched_roots` in order.

```toml
watched_roots = ["~/Code", "~/work"]

[targets]
_home   = "~"
_claude = "~/.config/claude"
```

### Keeping a tree in the source: `.overlay-skip`

Nothing at or under a source directory that carries an empty `.overlay-skip` file materialises. `apply` provides no file there, so a prune removes any link an earlier apply placed. The watcher watches the directory at its top level only, so adding or removing the marker re-applies, and writes deeper in the tree never wake it. The marker applies whichever source provides the file, and the marker itself never materialises. An overlay set's `exp.local/` carries one, so experiments and their untracked `runs/` output stay in the source.

## 4. Day-to-day workflow

The files in an overlay repo `<source>/<key>` are the authoritative sources for human reading and editing. Live destinations are symlinks pointing to `<overlay>/_rendered/<key>`. Agents read and edit the overlay through those symlinks, unaware of their origin. To make inspection easy, the structure inside `_rendered/<key>` mirrors the source structure one level lower at `<source>/<key>`, but `_rendered` is machine-generated.

### 4.1 Human authoring guidance

To document your target project with local notes, for yourself or for an agent, edit any of three kinds of file:

1. A regular or template source file:

   ```sh
   $EDITOR <overlay>/<key>/AGENTS.md
   ```

2. A partial (snippet). Several `<key>` templates (`.mo`) can include one snippet, so language-specific agent instructions or CONTRIBUTING.md rules placed in `_shared` give every target project a single source of truth.

   ```sh
   $EDITOR <overlay>/_shared/python-style.md
   ```

3. A project-specific template, for example under `<key>=beadpot`, typically to assemble the template from snippets in `_shared`:

   ```sh
   $EDITOR <overlay>/beadpot/CLAUDE.md.mo
   ```

After any of these edits, run `repo-overlay apply` to materialise the rendered overlay sources to the `beadpot` key target, for example `~/Code/beadpot`.

Three hooks also trigger `apply` automatically:

- a systemd user service (`repo-overlay.service`), whenever files change under any overlay source or watched root;
- a `mise enter` hook when you `cd` into a watched project (the first entry prints a confirmation line; re-entering an already-applied repo or any of its subdirectories is silent);
- an Emacs `find-file-hook`, plus `:after` advice on `project-switch-project`, memoised per root per session. Note that `project.el` has no `project-switch-hook`, despite what earlier revisions of the README suggested.

Installation notes for systemd, mise and Emacs are below, as are the `repo-overlay` subcommands other than `apply`.

### 4.2 LLM authoring guidance

An agent may edit a file in the target repo through the symlink there (the "live file"). The agent may edit its own instructions, `~/Code/beadpot/CLAUDE.md`, or update local project documentation after some changes, for example `~/Code/beadpot/local/docs/pydantic_models.md`.

`apply` handles those external changes, whether you trigger the apply by hand or a hook triggers the apply, by comparing the live files with a current render of their sources.

If the live file differs from the fresh render, `apply` writes the fresh render to `<live>.proposed`, sets a `.divergent` marker, and fires a desktop notification. The live file is **not** erased.

To reconcile diverged live files with your template sources, run:

```sh
repo-overlay promote <key> 
```

`promote` is an interactive command. You can diff, edit the affected sources (literal, template or partial), accept the version the agent proposed, or keep the current one.

### 4.3 Cross-referencing files

A Markdown link in an overlay file is read in up to three places, and each place resolves the link from a different prefix:

- source `<overlay>/<key>/…`: the human author in their editor
- target `<target>/…`: the agent reading the live symlink in the target repo
- web `<forge>/<user>/<overlay>/…/<key>/…`: the collaborator reading the source repo on whatever forge hosts it

repo-overlays mirrors `<overlay>/<key>/<rel>` to `<target>/<rel>`, modulo the `dot_X` to `.X` rewrite. The *prefix* differs by context, but the *suffix inside the key* is identical, so most relative links resolve to the right file in all three views with no extra effort. There is no `{{base_path}}` template variable, because the value would have to differ per destination and a template is rendered only once, shared by every destination of the key. Data-driven values are key-scoped in `data.toml` for exactly that reason: the key is the shared scope.

#### Pattern 1: same-key references resolve everywhere

From `<overlay>/beadpot/CLAUDE.md.mo` linking to `<overlay>/beadpot/local/docs/architecture.md`:

```markdown
See [architecture](local/docs/architecture.md).
```

The link resolves to `<overlay>/beadpot/local/docs/architecture.md` in the source, to `<target>/local/docs/architecture.md` in the target, and to a path inside the source repo on the web, at any depth, as long as both endpoints live under the same key.

#### Pattern 2: shared snippets are inlined, not linked

For content reused across keys, include the partial instead of linking to it:

```markdown
{{>_shared/python-style.md}}
```

The reader of the rendered file sees the content directly, so no link can break. A navigational "see also" link to a partial, `[python style](../_shared/python-style.md)`, is useful to the human author but works in the source and on the web only: the link is broken in the target, because partials are not materialised as separate files.

#### Pattern 3: links to target-only files

For a file that lives only in the target, such as project source code outside the overlay, link by the target-relative path:

```markdown
See [the page module](common/src/app/common/types/page.cljc).
```

The link resolves in the target and is broken in the source and on the web. The breakage is acceptable, because only the agent navigates such a link at runtime.

#### Pattern 4: cross-source references use full URLs

To link from one overlay source to a file in a *different* overlay source, write a full URL to that source's web view:

```markdown
[python style](https://<forge>/<user>/beadpot-docs/.../_shared/python-style.md)
```

A full URL opens the browser in every context. Use full URLs sparingly, because a full URL needs network access, binds the link to a particular branch, and binds the link to one forge's URL shape.

#### Templates and web rendering

A forge's source view renders `.md` files as Markdown, with working relative links, but shows `.mo` templates as plain text. When a file needs both partial composition *and* readable rendering on the web, keep the file as plain `.md` and add a separate orchestrating `.mo` template that includes the `.md` through `{{>…}}`. The `.md` file then reads cleanly in the browser, and the `.mo` template produces the final composed output in the target.

## 5. Commands

Update dependencies via `uv sync`.

Make `repo-overlay` available in PATH, for example by symlinking the executable from `~/.local/bin`:

```sh
ln -sf $PWD/.venv/bin/repo-overlay ~/.local/bin/`
```

The following commands are available:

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

`status` without an argument sweeps every destination in about 0.2 s on this machine. Given a path, `status` checks only the destination containing that path and skips the template partial sweep: a manifest read plus one stat per link, tens of milliseconds, and silent when clean. The path form is meant for a directory-enter hook, next to `repo-overlay apply`, the way `chezmoi status` is used.

### `init`: bootstrap a new repo's overlay

A repo cloned under a watched root gets no overlay coverage until a key directory exists for the repo, and nothing in the flow reminds you, so the step is forgotten essentially every time. `init` instantiates each source's `_template/` skeleton into `<source>/<key>/` for the resolved destination, then applies the destination.

```sh
repo-overlay init                # dry-run for the cwd's repo: lists what it would create
repo-overlay init <path> --write # create the missing files, then apply the destination
repo-overlay init --source memory-bus --slug my-repo --write
repo-overlay init <path> --key beadpot --write   # force the key name
```

- **`_template/`** is a reserved source directory, like `_shared` and `_rendered`, and never an overlay key. Its layout mirrors `<source>/<key>/`, using the same `dot_` names. Each source owns its own skeleton, `memory-bus` the memory wiring and `defaults` the guidance, so `init` walks the stack and writes each source's template into that source's tree only. A skeleton is instantiated for **every** key `init` touches, not only the keys that source already serves, so the skeleton must hold what its source would own for any repo; project text belongs in the key directory instead.
- **Variables**, substituted in file paths and bodies: `{{key}}` (the resolved overlay key), `{{slug}}` (`--slug`, else the kebab-cased key, so a worktree or a differently named clone does not seed its directory name), `{{dest}}` (the absolute destination), and `{{remote}}` (the origin `owner_repo`, else empty). `init` touches only those four variables; `{{>_shared/…}}` partials and any other `{{…}}` are left for `apply` to render, so a `.mo` in the skeleton stays a live template. Those four names are **reserved inside `_template/`**: `init` substitutes them before `apply` ever sees the file, so a data-active key (one carrying `data.toml`, § 2 *Concepts*) cannot receive the four names from the renderer.
- **Key naming.** An explicit `--key NAME` wins verbatim. A fixed-target destination, one that matched `[targets]` such as the `_claude` key, keeps its key unchanged and is never rewritten. Otherwise, if the resolved key already exists as a key directory in some source, `init` uses the key as is. If no source has the key, the key is **new** and defaults to the bare remote repo name (`repo` out of `owner/repo`), falling back to the destination directory's basename when the repo has no remote. A run that will create a new key prints one extra line naming the key, so the dry-run is the place to catch a wrong guess: `new key: NLP-beta (no source has this key yet; override with --key)`.
- **Why not the resolver's own fallback.** `resolve_key_dest` falls back to the owner-qualified slug (`owner_repo`) when nothing matches. The slug fallback is right for *lookup* and wrong for *creation*: on a normal setup every existing key is a bare name, so writing the first `owner_repo`-named key directory would be a silent, permanent naming divergence, and the divergence would show up only later, as a key that no other clone of the repo resolves to. A worktree's directory basename is wrong for the same reason (`beadpot-userlibs` for a worktree of `beadpot`). Disambiguate two repos that share a bare name with `--key`, once, at creation.
- **Lookup order**, unchanged, used to find an *existing* key: the remote slug (`owner_repo`), then the destination basename, then the bare remote repo name, each tested for membership in the set of key directories that exist across the sources. When none of the three match, the resolver returns the slug, else the basename. `--slug` plays no part in the lookup: `--slug` carries the memory or project slug substituted into `{{slug}}`, unrelated to the key.
- **Dry-run by default**, and a dry-run never writes. `--write` creates only absent files and then *always* applies the destination, even when every template file already existed. So `init --write` is also the repair command for a key directory that was hand-made and never applied, and re-running `init --write` after adding a template file backfills exactly that file. Three kinds of file are left alone: one that already exists in the key directory (`ok:`, so a hand-edited file is never clobbered), one whose destination path another source already provides for that key, and one the destination itself holds as a regular file, upstream's own `AGENTS.md` for instance (the last two both report `have:`). Two sources on one path is a whole-file override, and `apply` refuses to replace a real file with a link on every run, so in either case the skeleton's copy would shadow real content or become a permanent warning. The two `have:` rules are what make it safe to ship a new `_template/` file and sweep the file across existing keys.
- **Worktrees.** `init` resolves the destination exactly as `apply` resolves the destination, through `resolve_key_dest`, so a linked worktree bootstraps its *repo's* key once, not one key per worktree.

**Exit codes.** A dry-run keeps the `status` contract; `--write` is a mutating command and behaves like `apply`.

| Mode      | Code | Meaning           | Typical cause                                                                            |
| --------- | ---- | ----------------- | ---------------------------------------------------------------------------------------- |
| dry-run   | 0    | nothing to create | the key is already fully bootstrapped                                                    |
| dry-run   | 1    | work pending      | at least one template file is missing                                                    |
| `--write` | 0    | success           | files created, or none needed; the destination applied cleanly                           |
| either    | 0    | opted out         | the destination carries `.repo-overlays-skip`, so nothing is created                     |
| either    | 2    | error             | destination unresolvable (not a git repo, no target match), or the trailing apply failed |

`--write` **never** exits 1, so the chain `repo-overlay init X --write && <next step>` works: a successful write is a success, exactly as with `apply`. Dry-run exit 1 means "work pending", the same convention `status` uses, so a non-zero dry-run is a to-do list rather than a failure.

**Discovery.** `repo-overlay status --unmanaged` additionally lists git repos under the watched roots that no key covers, each with the `init` command to fix the repo. The flag is **off by default on purpose**: the scheduled drift digest consumes `status` and treats any line as an issue, so surfacing every bare repo unconditionally would turn the daily signal into a permanent nag. Run the flag on demand; the digest never passes the flag. The list leaves out a repo that carries `.repo-overlays-skip` (§ 7 *Excluding one destination*). The list also never names a separate git directory, because a separate git directory holds no work tree. Two kinds are left out: the git directory of a work tree made with `git init --separate-git-dir`, and a directory that holds nothing but such a `.git` while the tracked files live in a work tree elsewhere.

**Fresh-clone recipe.** For a repo that no source covers yet:

1. Clone (or create) the overlay source repo that will hold the key, for example `~/Overlays/beadpot-docs`.
2. Register the new source by hand: append a `[[sources]]` block to `~/.config/repo-overlays/config.toml` (§ 6.1). There is no command for the registration.
3. Create `_template/` in that source, holding the skeleton every new key of that source should get.
4. Run `repo-overlay init <clone>` as a dry-run. Read the plan, check the `new key:` line for the name `init` picked, then re-run with `--write`.
5. Confirm that `repo-overlay status --unmanaged` no longer lists the clone.
6. Commit the new key directory in the overlay source.

Three steps are deliberately not automated: registering the source (step 2), cloning anything (the source in step 1, and the target repo itself), and pushing the bootstrapped key directory back to its remote (step 6 commits locally, and the push is yours).

### `adopt`: move unmanaged files into their source

git excludes a directory carrying `.overlay-own` as one whole directory. So when an agent or a person writes a real file into that directory at the destination, git cannot see the file and no source holds it. `status` reports the file as `unmanaged:`, and a `git clean`, a removed worktree, or a fresh clone deletes the file without a word. `adopt` makes the move that `status` asks for.

```sh
repo-overlay adopt                     # dry-run over every destination
repo-overlay adopt <path> --write      # move, then apply that destination
repo-overlay adopt --write --exclude '*/wip.local/*-tab-triage/*'
```

- **Where a file goes.** The file goes into the source that owns its directory, at the same key-relative path, with the `dot_` names restored. When several sources own the directory, the source that already holds the deepest part of the file's directory receives the file, so the file joins its siblings. Among equals, the later source in `config.toml` wins, just as it wins an override. After the move, `adopt` applies the destination, so the file comes back at its old path as a link.
- **What stays.** `adopt` moves a file of any size when the file is text (valid UTF-8 with no NUL byte), matched by no exclude glob, and absent from the source. `adopt` tests each exclude glob against the absolute path of the file. The globs come from the top-level `adopt_exclude` list in `~/.config/repo-overlays/config.toml` (§ 6.1), which every run reads, and from `--exclude`, which adds to that list for one run. Any other file prints `kept: <path> (<reason>: <cure>)` and stays where it is, for a person to decide:
  - `binary: move it under the set's exp.local/ or delete it`. Experiment outputs and media live untracked and compressed in the set's `exp.local/`, never in a source.
  - `excluded by <glob> in <config>` or `excluded by <glob> on the command line`. The cure is to edit that declaration.
  - `the source already holds <target>: diff and remove one`.
  - `no source owns its directory: mark the directory with .overlay-own in a source, or move it`.
  - `not a regular file: move it out of the owned tree or delete it`.
- **What it does not do.** `adopt` never commits: a moved file is an untracked file in the source until someone commits it there. `adopt` never deletes.
- **Output and exit code.** `adopt` prints one line per unmanaged file: `would adopt:` or `adopted: <path> -> <source path>`, or `kept:`. It exits 0 in both modes, because a kept file is a decision deferred, not a failure.

### Scheduled drift digest

The watcher notifies you about drift *when an apply hits the drift*. Issues that no apply touches surface only if something runs `status`: a broken link after a source move, a `.mo` whose partial went away, a `diverged:` marker left unresolved for weeks, or an `unmanaged:` file. On this machine a systemd user timer runs `status` daily, through `~/.local/bin/config-drift-notify` and `config-drift.{service,timer}`. All of these live in the dotfiles repo (`~/Code/chezmoi`, `docs/units.md`). The run moves whatever `adopt` can move without asking, then links whatever is left from the day's journal page.

The interface the run depends on is `status`: **line-per-issue on stdout, exit 1 when any issue was found, `All overlays clean.` and exit 0 otherwise.** The digest filters that sentinel line out by exact match.

The reminder is deliberately not in shell startup: agent harnesses (pi, omp, Claude Code) capture shell stderr into their tool results, so a per-shell reminder banner would pollute every agent transcript.

### The event log

Two things happen once and matter later, so repo-overlays appends both to `$XDG_STATE_HOME/repo-overlays/events.log` (tab-separated, append-only):

```
2026-07-21T14:18:28+02:00	drift	/home/alvar/Code/beadpot/docs.local/findings/guide.md
2026-07-21T18:08:23+02:00	rename	/home/alvar/Overlays/ai-overlay	/home/alvar/Overlays/defaults
```

- **`drift`**: every drift notification. A desktop popup vanishes, and the apply that raised the popup may have run in a terminal nobody was watching, so the question "what was that notification?" has to stay answerable.
- **`rename`**: every *directory* move the watcher observes. inotify reports a rename as `IN_MOVED_FROM` plus `IN_MOVED_TO` sharing a cookie, so the pair is exact rather than inferred. File moves are ignored, because editors rename constantly. A directory moved out of the watched set is ignored too, having no destination to record.

The log has no reader of its own, deliberately. A directory move invalidates stored paths well outside this tool: paths in documentation, in notes, and in the records of a memory system. Each consumer knows its own substrate. The log records the fact, and the consumers decide what the fact means. The memory system, for instance, consumes `rename` lines with `curate.py paths --from-log`.

Scope: a source is watched whole, to any depth, and the source's parent directory is watched non-recursively, so a rename of the source directory itself is caught. The entries of `watched_roots` are watched at their top level only, so a rename of a repo inside a root is caught, but a move deeper inside a repo is not. The asymmetry between a source and a watched root is deliberate, and that difference is the whole bound on the watch set. A source is small and hand-authored, and working notes are filed deep inside a key, at `<key>/wip.local/done/<yyyy-mm>-<set>/demo/`, so a depth cap on a source would be a silent hole: a new file there fires no event and never materialises. The children of a watched root are the destinations instead, and a watched destination would make each apply's own manifest write the trigger for the next apply.

A directory created after the watcher starts is watched together with every subdirectory that the new directory already contains, because `mkdir -p`, `git clone` and `cp -r` all outrun inotify: the event for the new directory arrives once its subdirectories already exist, and the events for those subdirectories went to watches that did not exist yet. Directories named `node_modules` or `.venv` are never watched, and a symlinked directory is never followed. A move across filesystems arrives as an unpaired delete plus create and is not a rename at all, because inotify gives no cookie.

On a successful apply you will see output in the following form:

```
Overlay beadpot (defaults, beadpot-docs) → ~/Code/beadpot
Overlay _claude (defaults) → ~/.config/claude
```

- Source names in parentheses show which repos contribute to the key.
- Paths abbreviate `$HOME` as `~` for readability.
- Missing partials are reported but do not block other overlay keys.
- A destination that is already materialised is skipped, and the skip prints nothing, so a sweep with no work to do is silent and writes nothing at all. `repo-overlay apply` over a current tree therefore produces no output, in the same way that re-entering an already-applied repo produces none.

## Debugging

### What files does repo-overlays manage?

```sh
repo-overlay list
```

`list` outputs one `$HOME`-relative path per line for every symlink that an overlay has placed. Feed that output into `.chezmoiignore` so that dotfile management does not collide with overlay-managed files:

```sh
repo-overlay list >> ~/.local/share/chezmoi/.chezmoiignore
```

### Re-applying an overlay with visible output

The systemd watcher keeps overlays up to date as source files change. When you later `cd` into a watched repo, the mise hook finds nothing to do and stays silent (see `_already_applied()`). To force a re-apply and see the full message, delete the manifest and re-enter the directory:

```sh
rm ~/Code/beadpot/.repo-overlays.toml
cd ~/Code/beadpot
```

The next `cd` triggers the mise hook, which re-materialises the overlay and prints the status line.

### Missing partials

If a template references a `{{>_shared/…}}` that exists in no source, `apply` reports the error but continues with the other overlay keys. Check with:

```sh
repo-overlay status
```

### After changing repo-overlay code

A one-shot `repo-overlay apply`, or any manual CLI invocation, always runs the current code. The long-lived watcher does not, so after updating repo-overlay itself, restart the daemon to make it pick up the new code:

```sh
systemctl --user restart repo-overlay.service
```

## 6. Managing multiple overlay sources

A target repo may receive overlays with different audiences and lifecycles:

- Personal global guidance and personal-project overlays should stay on your machine, or on a private remote.
- Domain guidance and open-source-project guidance, for example `beadpot/`, `penpot/` and the partials they share, benefit from being public, versioned and editable by collaborators.

`repo-overlays` composes any number of sources into one destination set.

### 6.1 Declaring stacked sources for a target

A single user-level config declares how sources stack, and that config lives in XDG-compliant `~/.config`. Sources declared later override earlier ones.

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

A source that must not appear in a published dotfiles repository belongs in a drop-in. A drop-in is a `*.toml` file in `~/.config/repo-overlays/config.d/`, and it holds `[[sources]]` entries only. `repo-overlay` reads the top-level file first and then reads the drop-ins in name order, so a drop-in source stacks after every source that the top-level file declares. The directory sits beside whichever file the command loads, so `--config /x/y.toml` reads `/x/config.d/`. A missing `config.d/` is not an error.

A drop-in may be a symlink into the source that it registers. The registration then travels with the source, and a backup of the source carries the registration.

Three errors stop the load:

- a drop-in that is not valid TOML,
- a top-level key other than `sources`,
- a source whose name or resolved path repeats an earlier source.

Each error names the file, and the repeated-source error names both files.

Each source's own `config.toml` still declares that source's `[targets]` and `watched_roots`. The top-level file only enumerates and orders the sources, and names the files that `adopt` never moves (§ 5 `adopt`):

```toml
# before the first [[sources]] block
adopt_exclude = [
    "*/desmi/wip.local/20261110-experiment-tab-triage/*",
]
```

### 6.2 Composition rules

- **Partials** (`_shared/<name>.md`): looked up in stack order, and the first source that defines a partial wins. A template can request a specific source's partial with `{{>@beadpot-docs/_shared/<name>.md}}`.
- **Keys**: when two sources define the same key (`beadpot/`), files are merged by relative path, and later sources override earlier ones on conflict. A warning is printed for every override.
- **Fixed targets**: when two sources declare the same `[targets]` key with different paths, apply refuses and exits non-zero. Same key, same path, always.
- **Privacy boundary**: a source flagged `private = true` may *use* partials from non-private sources, but the private source's own partials and templates are never referenced from a non-private source's rendered output. `repo-overlay status` flags violations.

### 6.3 Editing a public source via the web

Share the source as a regular git repo on any forge. A source is an ordinary directory tree, so nothing in this workflow depends on a forge feature beyond browsing and editing files. Every key directory and `_shared/` keep their nesting in the web view exactly as they have it on disk.

Use a `README.md` file to:

- explain what the project is, how to contribute,
- list main entry points for human readers

Like any other file at the overlay root, the README is *not* materialised anywhere as agent guidance.

The file tree and the search box find any content, but cross-referencing related files is good practice. See §4.3 for link patterns that work simultaneously in the source repo, the target worktree, and the web view.

### 6.4 Contributor workflows

A collaborator who only needs to edit the public documentation may edit files directly in the forge's web editor. A collaborator may also edit from the command line:

```sh
git clone git@<forge>:you/beadpot-docs.git
$EDITOR beadpot/CLAUDE.md.mo _shared/penpot-data-model.md
git commit -am "..."
git push
```

Such a collaborator never sees the other sources, your general agent user preferences for instance.

Your local workflow against the same public source:

```sh
cd ~/Code/beadpot-docs
git pull                          # fetch contributor changes
repo-overlay apply                # or the watcher picks up these automatically
```

### 6.5 Adding and removing sources

Clone or symlink a new source, then register the source:

```sh
$EDITOR ~/.config/repo-overlays/config.toml
repo-overlay apply
```

Removing a source from `config.toml` and running `apply` removes every link that source installed, tracked through the per-destination applied-links manifest (§9.1). An unedited copy goes with the links. An edited copy stays, with a `kept:` warning. When the removed source was the only source providing a destination's key, `apply` withdraws the whole destination, and the manifest and the destination's block in `.git/info/exclude` go too.

A bare `apply` reaches only the destinations that the remaining sources still name: their fixed targets, and the repositories under their watched roots. `apply <path>` reaches any git repository. Before you remove a source that alone declares a fixed target or a watched root, delete the source's keys and run `apply`, so the links go while the destinations are still named.

## 7. Worktree-specific overlays

repo-overlays discovers `git worktree` checkouts automatically, finding both regular `.git` directories and linked-worktree `.git` files.

### Key resolution

The resolver tests three candidates against the keys that exist across the sources: the **git remote slug** (`owner_repo`), the **toplevel directory basename**, then the **bare remote repo name** (`repo`). The first match wins.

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

Add a worktree-specific overlay key named after the worktree directory, `penpot-feature` for instance, in your private source, with a template that overrides specific sections. The basename candidate picks that key up.

### Worktrees without their own overlay

A worktree needs no key of its own: the bare-remote-repo-name candidate resolves the worktree to its repo's key, so the worktree materialises the same overlay as the main checkout. Per-feature folders inside that shared key, for example `wip.local/<branch>/`, cover branch-specific documentation without per-worktree overlays, and per-feature folders are the normal arrangement. Only a checkout whose *repo* has no key anywhere gets nothing, and `repo-overlay init` (§5) is for exactly that case.

### Excluding one destination

An empty `.repo-overlays-skip` file at a destination's root opts that destination out. On the next apply, anything already installed there is withdrawn: recorded links removed, manifest deleted, `info/exclude` block dropped. repo-overlays skips the destination from then on. The decision lives next to the checkout the decision applies to, and per-checkout placement is what a worktree needs. `ignore_keys` and `.overlay-ignore` are the source-side counterpart, and they exclude a *key*, not a destination.

`repo-overlay status --unmanaged` does not list a destination that opted out, and `repo-overlay init` creates nothing for that destination in any source. `init` prints one `skip:` line that names the marker, and exits 0 in both modes.

### Git-dir destinations (`dot_git/…`)

An overlay key may carry files destined for the repository's git dir, in practice git hooks: `<key>/dot_git/hooks/post-merge` → `<repo>/.git/hooks/post-merge`.

Such paths are **not** joined onto the destination; the paths are resolved with `git rev-parse --git-path`, because git splits the git dir in a linked worktree:

| Path                        | Where it lives in a worktree                          |
| --------------------------- | ----------------------------------------------------- |
| `hooks/`, `info/`, `config` | shared **common dir** (main checkout's `.git/`)       |
| `HEAD`, `index`             | per-worktree gitdir (`<main>/.git/worktrees/<name>/`) |

The consequences are all intentional:

- a hook applied from a worktree installs into the main checkout's `.git/hooks`, which is the only place git looks for a hook, so a repository has one hook, not one hook per worktree;
- the manifest records such a link by absolute path, since the link lies outside the destination tree;
- `.git/info/exclude` is shared too, so every destination writes its own `[<dest_root>]`-labelled block into the shared file (git ignores a worktree-local `info/exclude`);
- applying into a directory that is not a git repo skips the `dot_git/` files with a message and materialises everything else.

## 8. Overriding or supplementing target-repo bundled files

A project like Penpot ships its own `AGENTS.md`, or `CLAUDE.md`, in the repository root. In a worktree (`git worktree add …`) you may want one of two things:

1. **Supplement**: add personal or team context on top of the repo's instructions.
2. **Cancel a section**: remove a directive the repo ships that conflicts with your workflow.

`repo-overlays` does not parse the repo's bundled instructions, and manages only the files of its own installation. The two strategies below work at the agent-reading level.

### 8.1 Naive approach: replace the repo file with a symlink

If you *replace* `AGENTS.md` with a symlink to your overlay-rendered file, the repo's original instructions are completely replaced. Keep the symlink out of commits with the clone-local exclude file, not with `.gitignore`:

```
# .git/info/exclude (local to the clone, never committed)
AGENTS.md
```

The naive approach is invasive, and the symlink breaks if someone git-resets or checks out a new branch that restores the original file.

### 8.2 Recommended approach: supplement via a second file

> [!WARNING] The example below is Claude-specific. Adapt the instructions to your own agent harness.

Claude Code reads `CLAUDE.md` at the project root AND any `CLAUDE.md` files found in parent directories up to `~/.config/claude/CLAUDE.md`. Claude Code also reads `.claude/commands/*.md` as slash-command definitions.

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

> [!WARNING] Consult the context-loading sequence for your harness to work out where the override will land.

## 9. Destination hygiene

### 9.1 Manifest file

For every materialised destination, repo-overlays writes a manifest:

```
<dest_root>/.repo-overlays.toml
```

The manifest records which links were installed and which source owns each link, so `apply` can prune stale links cleanly and `status` can detect external tampering.

The manifest is per-machine, because the manifest records absolute paths to your overlay sources, and the manifest must never be committed. Add the manifest to your **global git exclude** so every repo is covered:

```sh
# ~/.config/git/gitignore-global  (or wherever core.excludesFile points)
.repo-overlays.toml
```

### 9.2 Live overlay paths

Every overlay symlink that `apply` installs also goes automatically into the target repo's `.git/info/exclude`, inside a marked section:

```
# ── repo-overlays (auto-managed, do not edit between markers) ──
/AGENTS.md
/CLAUDE.md
/.claude/settings.json
# ── end repo-overlays ──
```

The marked section has three properties:

- **Idempotent**: repeated `apply` runs replace the block, never duplicate entries.
- **Per-repo**: each destination's `.git/info/exclude` only lists its own paths.
- **Non-invasive**: `.git/info/exclude` is local to the clone, never committed.

Overlay-managed files need no manual `.gitignore` edits.

#### Whole directories: `.overlay-own`

Per-file entries leak when an overlay key owns a *tree*. A file materialised into the tree, or written straight into the tree by an agent, is visible to git until the file's exclude line exists, and a single `git add -A` in that window could track the file **forever**, because `info/exclude` only suppresses *untracked* paths.

Drop an empty `.overlay-own` file in a source directory to declare that tree wholly overlay-owned:

```
~/Overlays/beadpot-docs/beadpot/docs.local/.overlay-own
```

The destination then gets one directory entry instead of one line per file:

```
/docs.local/                     ← replaces 44 per-file entries
/AGENTS.md
/src/beadpot/graph/AGENTS.md
```

Scope: `.overlay-own` marks a directory overlay-owned for the purposes of the git exclude block **only**. The marker does not stop the source's files under that directory from materialising, and the marker does not make the destination's own files disappear. The source files under an own-marked directory are materialised exactly as anywhere else. The one thing that changes is the exclude block, which gets a single `/dir/` entry instead of one entry per file.

- Git does not descend into the own-marked directory at all, so *anything* appearing there is silent, whether overlay-managed or not. Silence is the point: the tree is scratch space for agent working notes, not repo content.
- To track one file from such a tree anyway, run `git add -f <path>`.
- The marker is a declaration, never materialised, and never inferred from the destination's contents. Inference would flip the granularity back to per-file the moment an agent dropped a file in, and that moment is exactly when the coarse form is needed.
- A directory git **already** tracks something under is left per-file, with a warning: blanket-excluding the directory would hide the tracked file's untracked neighbours, while the tracked file stays tracked regardless.
- A marker at the key root is refused, because a key-root marker would exclude the whole project.

`repo-overlay status` reports the trap directly, per destination:

```
tracked: ~/Code/beadpot/docs.local/…/REPORT.md -> git -C ~/Code/beadpot rm --cached docs.local/…/REPORT.md
```

Nothing else surfaces the trap: a staged overlay symlink looks like any other staged addition in `git status`, and the symlink carries an absolute path into your home directory that no other clone can resolve.

### 9.3 Setting up a new overlayed repo

One command does the job, for any source that ships a `_template/` skeleton:

```sh
repo-overlay status --unmanaged        # which repos have no key at all
repo-overlay init ~/Code/new-repo      # dry run: what each skeleton would create
repo-overlay init ~/Code/new-repo --write
```

`--write` creates the key directory and applies it, so the manifest, symlinks and `.git/info/exclude` entries all follow. See §5 for the exit codes and for how the key is named.

By hand, when no source has a skeleton for what this repo needs:

1. Add the overlay key directory in your overlay source, for example `~/Overlays/my-overlay/new-repo/AGENTS.md`.
2. Make sure that the repo is under a `watched_roots` path in your source's `config.toml`.
3. Run `repo-overlay apply`. The manifest, symlinks, and `.git/info/exclude` entries are all created automatically.

If the repo is not a git repository, `~/Ask` for instance, the exclude step is skipped, because there is no `.git` to exclude from.

### 9.4 Harness state that must never be versioned

Agent-harness runtime state, telemetry, session logs, and credential stores live outside the overlay system, but the manifest's rule covers harness state too: exclude these paths **globally**, and never rely on a per-repo `.gitignore`, which is fragile and drifts between repos. Keep the following paths unversioned and out of dotfile management:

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

A global git exclude (§9.1) plus the auto-managed per-repo `.git/info/exclude` (§9.2) covers overlay artifacts consistently. Extend the global exclude with the harness-state paths listed above, so harness state is never accidentally committed.
