# repo-overlays: features and usage

repo-overlays composes Markdown guidance that you or your team write into project worktrees. It never commits that guidance upstream. AI agents read these files, and humans read the same files.

## 1. Features

- **Per-project AI guidance**: repo-overlays materialises `CLAUDE.md`, `AGENTS.md`, `.claude/commands/*.md`, subagents and skills into any worktree. Git at the destination excludes them through `.git/info/exclude`. repo-overlays never writes `.gitignore`.
- **Fixed-target guidance**: repo-overlays materialises guidance into absolute paths, for example the global `~/.config/claude/CLAUDE.md` and `~/AGENTS.md`.
- **Shared snippets**: Mustache partials compose `_shared/*.md` into project overlays. Common guidance then lives in one place only.
- **Drift detection**: when an agent edits a live file, the next apply refuses to overwrite it. The apply saves a `.proposed` render and sends you a notification. An interactive promote step reconciles the edits.
- **Content-change detection**: repo-overlays makes sure that a `*.json.mo` render is parseable before it writes the render. It refuses an unparseable render and keeps the last good render live. `status` then reports `invalid-json`. A per-link render hash makes `apply <path>` (the cd hook and the editor hooks) re-render after a partial edit or a template edit, even though no path changed. `status` reports a render that nothing re-applied with the `stale:` prefix. A `stale:` line means that the watcher was down for that edit.
- **Data-driven templates**: a key that carries `data.toml` is *data-active*. The `.mo` templates of that key render Mustache variables and sections (chevron) against the parsed TOML. Every other key resolves partials and removes comments. It keeps every other tag byte-identical. `status` lints variable refs that resolve against no data key and prints `unknown-data-ref:`.
- **New-repo bootstrap**: `repo-overlay init` instantiates the `_template/` skeleton of each source into `<source>/<key>/` for a destination that no key covers yet, and then applies it. A repo setup therefore costs one command. `repo-overlay status --unmanaged` lists the git repos under the watched roots that no key covers at all (§5 `init`).
- **Multi-source composition**: you can stack several overlay repos, private ones and public ones. A collaborator can then contribute to one repo without sight of the others.

## 2. Concepts

- **Overlay source**: A directory, usually a Git repo, that holds overlays. Keys identify the overlays. You can have several source repos, and they stack in declared order. A source is not a destination. repo-overlays does not write an overlay into the tree of a source. This rule holds when the name of the source directory is the same as a key.

- **Overlay key**: A top-level directory in a source. There are two kinds:

  - *Fixed target*: The key starts with `_`. The `config.toml` file of the source binds the key to an absolute destination. The layout mirrors the destination 1:1.

  - *Project overlay*: The key does not start with `_`. repo-overlays binds the key to a worktree with three candidates, tested in this order:

    1. the git remote slug (`owner_repo`)
    2. the destination directory basename
    3. the bare remote repo name (`repo`)

    Each test asks whether the candidate is one of the key directories that exist across the sources. The first match wins. The third candidate resolves a linked worktree to the key of its repo, whatever the name of the worktree directory is. If no candidate matches, the key defaults to the slug, or else to the basename, and nothing materialises, because no source provides that key. Materialisation rewrites `dot_X` to `.X`.

- **Ignored key**: A top-level directory that its source declares NOT to be an overlay key. You declare it with `ignore_keys = ["dir", …]` in the `config.toml` file of the source, or with an `.overlay-ignore` file at the source root. The format of `.overlay-ignore` is one name per line, with `#` comments and an optional trailing `/`. An ignored key lets a source repo carry content that is not an overlay, for example documentation or staging directories. The name of that directory then cannot match a repo under a watched root by accident. The declaration is per-source, and another source can still provide the same key.

- **Partial**: `_shared/<name>.md` in any source. A template references it as `{{>_shared/<name>.md}}`.

- **Comment**: `{{! … }}` in a template renders to nothing in every key. This is also true in a partial that the template includes. A comment can span more than one line. A comment that is alone on its line removes the whole line and its newline. Any other comment removes only the tag. An author can use a comment to record where a passage comes from, for example `{{! rule: <id> }}`. The reader does not see it. A file that does not end in `.mo` is not a template, so the reader sees a comment in that file. Partials resolve before comments, so a `{{>…}}` inside a comment is still included.

  To keep a literal `{{!` in the output, put Mustache set-delimiter tags around it. These tags render to nothing, and they work the same in a data-active key:

  ```text
  Mark the passage with {{=<% %>=}}`{{! rule: <id> }}`<%={{ }}=%>.
  ```

  The output is `` Mark the passage with `{{! rule: <id> }}`. ``

- **Template**: Any file in a source that ends in `.mo`. repo-overlays renders it to `_rendered/<key>/<path>` and strips the extension. It symlinks every file that does not end in `.mo` verbatim. A template whose destination ends in `.json` must render to parseable JSON. repo-overlays refuses an unparseable render, and `status` reports `invalid-json`.

- **Data**: `<key>/data.toml` in any source. A key that carries one is *data-active*. The `.mo` templates of that key render with full Mustache against the parsed TOML:

  - variables `{{name}}`
  - sections `{{#list}}…{{/list}}`
  - inverted sections `{{^x}}`
  - raw values `{{{x}}}`

  A key without one resolves only `{{>partial}}`, comments, and set-delimiter tags. Every other `{{…}}` passes through verbatim. The file resolves like a partial. The first source in stack order wins, repo-overlays takes the whole file, it never merges the file, and it applies the privacy rules. repo-overlays never materialises `data.toml`. A list-of-table value gets `first` and `last` booleans, which are reserved keys, so a template can join the items with commas.

- **Skeleton**: `_template/` in any source. It is a key skeleton and not an overlay key. `repo-overlay init` instantiates it into `<source>/<key>/` for a destination. `init` substitutes `{{key}}`, `{{slug}}`, `{{dest}}` and `{{remote}}` in paths and bodies, and it leaves every other tag for `apply`. A skeleton belongs to one source, and `init` instantiates it for *every* key that it touches. A skeleton therefore holds only the files that the source owns for every repo (§5).

- **Live file**: The symlink at the destination that the agent reads and writes.

- **Drifted file**: A live file that no longer matches a fresh render of its source.

## 3. Overlay source layout

A source overlay repo can hold these files:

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

This example shows a minimal overlay.

```
beadpot_agent_overlay/
├── config.toml                   # `watched_roots=["~/Code"]` says where to find ...
└── beadpot/                      # ... the target for this dir → ~/Code/beadpot
    ├── AGENTS.md                 # literal global AGENTS file, git-tracked in overlay
    └── tests/
      └── AGENTS.md
```

### Finding key targets with `<overlay>/config.toml`

The file `config.toml` maps overlay directories to targets:

- A directory with the `_` prefix points to a "fixed" target that `[targets]` declares.
  - The names `_shared`, `_rendered` and `_template` are reserved for internal use, so they are never fixed targets.
- repo-overlays treats every other directory as a repo key or a worktree key. It resolves the key with a look into the listed `watched_roots`, in order.

```toml
watched_roots = ["~/Code", "~/work"]

[targets]
_home   = "~"
_claude = "~/.config/claude"
```

### Keeping a tree in the source: `.overlay-skip`

A source directory can carry an empty `.overlay-skip` file. Then nothing at or under that directory materialises. `apply` provides no file there, so a prune removes the links that an earlier apply placed. The watcher watches only the top level of the directory. When you add or remove the marker, the watcher re-applies. Writes deeper in the tree do not start an apply. The marker applies to the files of every source, and the marker itself never materialises. The `exp.local/` directory of an overlay set carries one. Experiments and their untracked `runs/` output therefore stay in the source.

## 4. Day-to-day workflow

The files in an overlay repo at `<source>/<key>` are the authoritative sources. Humans read and edit these files. A live destination is a symlink to `<overlay>/_rendered/<key>`. Agents read and edit the overlay through these symlinks, and they do not know the origin. The structure inside `_rendered` mirrors the source structure at `<source>/<key>`, one level lower, which makes inspection easier. This structure is machine-generated.

### 4.1 Human authoring guidance

To document your target project with local notes, for yourself or for an agent, do one of these three things:

1. Edit a regular source file or a template source file.

   ```sh
   $EDITOR <overlay>/<key>/AGENTS.md
   ```

2. Edit a partial, which is a snippet. Templates of several keys can include one snippet. Note: language-specific agent instructions and CONTRIBUTING.md rules in `_shared` give one source of truth for many target projects.

   ```sh
   $EDITOR <overlay>/_shared/python-style.md
   ```

3. Edit the template of one project, for example the key `beadpot`. Assemble that template from snippets in `_shared`.

   ```sh
   $EDITOR <overlay>/beadpot/CLAUDE.md.mo
   ```

After one of these edits, run `repo-overlay apply`. The command materialises the rendered overlay sources to the target of the `beadpot` key, for example `~/Code/beadpot`.

Three hooks also run `apply` automatically:

- the systemd user service `repo-overlay.service`, whenever files change under any overlay source or watched root
- a `mise enter` hook, when you `cd` into a watched project. The first entry prints a confirmation line. A second entry into an already-applied repo, or into any of its subdirectories, is silent.
- an Emacs `find-file-hook`, plus `:after` advice on `project-switch-project`. Emacs memoises this advice per root per session. Note: `project.el` has no `project-switch-hook`, in spite of what earlier revisions of the README stated.

The installation notes for systemd, mise and Emacs come later in this document.

§5 lists the `repo-overlay` subcommands other than `apply`.

### 4.2 LLM authoring guidance

An agent can edit a file in the target repo through the symlink there. This file is the live file. For example, an agent can edit its own instructions in `~/Code/beadpot/CLAUDE.md`. It can also update local project documentation after a change, for example `~/Code/beadpot/local/docs/pydantic_models.md`.

`apply` handles these external changes, whether a hook runs it or you run it by hand. It compares the live files with a current render of their sources.

If the live file differs from the fresh render, `apply` writes the fresh render to `<live>.proposed`. It sets a `.divergent` marker and fires a desktop notification. It does **not** erase the live file.

To reconcile the diverged live files with your template sources, run this command:

```sh
repo-overlay promote <key> 
```

This command is interactive. You can do a diff, edit the affected sources (literal, template or partial), accept the render that the agent proposed, or keep the current file.

### 4.3 Cross-referencing files

> [!WARNING] This section is longer than necessary and needs a trim.

A reader reads a Markdown link in an overlay file in three places. Each place resolves the link differently:

- source `<overlay>/<key>/…`: the human author in their editor
- target `<target>/…`: the agent that reads the live symlink
- web `<forge>/<user>/<overlay>/…/<key>/…`: the collaborator on the web, in the forge that holds the source repo

repo-overlays mirrors `<overlay>/<key>/<rel>` to `<target>/<rel>`, with the `dot_X` to `.X` rewrite. The *prefix* differs by context, but the *suffix inside the key* is identical. Most relative links therefore resolve to the correct file in all three views, with no extra work. There is no `{{base_path}}` template variable, because each destination needs a different value for it. repo-overlays renders a template one time only, and every destination of the key shares that render. Data-driven values have key scope through `data.toml` for exactly this reason: the key is the shared scope.

#### Pattern 1: same-key references, which always work

This link goes from `<overlay>/beadpot/CLAUDE.md.mo` to `<overlay>/beadpot/local/docs/architecture.md`:

```markdown
See [architecture](local/docs/architecture.md).
```

The link resolves to `<overlay>/beadpot/local/docs/architecture.md` in the source and to `<target>/local/docs/architecture.md` in the target. On the web, this link stays inside the source repo. If both endpoints are under the same key, this pattern works at any depth.

#### Pattern 2: include shared snippets, do not link them

For content that several keys reuse, use a partial inclusion and not a link:

```markdown
{{>_shared/python-style.md}}
```

The reader of the rendered file sees the content directly, and no link can break. If the human author wants a "see also" link to a partial, write `[python style](../_shared/python-style.md)`. This link works in the source and on the web. This link is broken in the target, because repo-overlays does not materialise a partial as a separate file.

#### Pattern 3: links to files that live only in the target

To link from an overlay file to a file that only the target holds (for example project source code outside the overlay), write a relative link:

```markdown
See [the page module](common/src/app/common/types/page.cljc).
```

This link resolves in the target. This link is broken in the source and on the web, because the overlay repo does not hold the file. This result is acceptable, because only the agent uses these links at run time.

#### Pattern 4: cross-source references with full URLs

To link from one overlay source to a file in a *different* overlay source, use a full URL to the web view of that source:

```markdown
[python style](https://<forge>/<user>/beadpot-docs/.../_shared/python-style.md)
```

These links open the browser in every context. They need a network connection, and they bind the link to one branch and to the URL format of one forge. Use them for a small number of links only.

#### Templates and web rendering

The source view of a forge renders `.md` files as Markdown, with working relative links. The source view shows `.mo` templates as plain text. If a file needs partial composition and also good rendering on the web, keep that file as plain `.md`. Then use a separate `.mo` template that includes the `.md` file with `{{>…}}`. The `.md` file reads cleanly in a browser. The `.mo` template produces the final composed output in the target.

## 5. Commands

To update the dependencies, run `uv sync`.

Put `repo-overlay` on your PATH. For example, symlink it from `~/.local/bin`:

```sh
ln -sf $PWD/.venv/bin/repo-overlay ~/.local/bin/`
```

These commands are available:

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

`status` without an argument sweeps every destination, which takes about 0.2 s on this machine. With a path, `status` examines only the destination that contains the path, and it skips the sweep of template partials. That form reads the manifest and does one stat per link, which takes tens of milliseconds. When the destination is clean, it stays silent. That form is for a directory-enter hook, next to `repo-overlay apply`, in the same way as `chezmoi status`.

### `init`: bootstrap the overlay of a new repo

A repo that you clone under a watched root gets no overlay coverage until a key directory exists for it. Nothing in the flow reminds you, so you forget this step almost every time. `init` instantiates the `_template/` skeleton of each source into `<source>/<key>/` for the resolved destination. Then it applies that destination.

```sh
repo-overlay init                # dry-run for the cwd's repo: lists what it would create
repo-overlay init <path> --write # create the missing files, then apply the destination
repo-overlay init --source memory-bus --slug my-repo --write
repo-overlay init <path> --key beadpot --write   # force the key name
```

- **`_template/`** is a reserved source directory, like `_shared` and `_rendered`, and it is never an overlay key. Its layout mirrors `<source>/<key>/` and uses the same `dot_` names. Each source owns its own skeleton: `memory-bus` owns the memory wiring, and `defaults` owns the guidance. `init` therefore walks the stack and writes the template of each source into the tree of that source only. `init` instantiates a skeleton for **every** key that it touches, and not only for the keys that the source already serves. A skeleton must therefore hold only the files that the source owns for every repo, and project text belongs in the key directory instead.

- **Variables.** `init` substitutes four variables in file paths and in file bodies:

  - `{{key}}`: the resolved overlay key.
  - `{{slug}}`: the value of `--slug`, or else the kebab-cased key. A worktree, or a clone with a different name, therefore does not seed its own directory name.
  - `{{dest}}`: the absolute destination.
  - `{{remote}}`: the origin as `owner_repo`, or else an empty value.

  `init` touches these four variables only. It leaves `{{>_shared/…}}` partials and every other `{{…}}` tag for `apply` to render, so a `.mo` file in the skeleton stays a live template. The four names are **reserved inside `_template/`**. `init` substitutes them before `apply` sees the file. A data-active key, which is a key that carries `data.toml` (§ 2 *Concepts*), therefore cannot receive these four names from the renderer.

- **Key naming.** `init` names the key with these rules, in order:

  - An explicit `--key NAME` wins verbatim.
  - A fixed-target destination, which is a destination that matched `[targets]` such as the `_claude` key, keeps its key unchanged. `init` never rewrites it.
  - If the resolved key already exists as a key directory in some source, `init` uses that key as it is.
  - If no source has the resolved key, the key is **new**. A new key defaults to the bare remote repo name, the `repo` part of `owner/repo`. If the repo has no remote, the new key defaults to the basename of the destination directory.

  A run that creates a new key prints one extra line with the name of the new key. The dry-run is therefore the place to catch a wrong guess: `new key: NLP-beta (no source has this key yet; override with --key)`.

- **Why `init` does not use the default of the resolver.** When no candidate matches, `resolve_key_dest` returns the owner-qualified slug (`owner_repo`). That result is correct for *lookup* and wrong for *creation*, because on a normal setup every existing key is a bare name. The first key directory with an `owner_repo` name is therefore a silent and permanent naming divergence. The divergence appears much later, as a key that no other clone of the repo resolves to. The basename of a worktree directory is wrong for the same reason (`beadpot-userlibs` for a worktree of `beadpot`). Use `--key` one time, at creation, to separate two repos that share a bare name.

- **Lookup order.** The lookup order for an *existing* key is unchanged: the remote slug (`owner_repo`), then the destination basename, then the bare remote repo name. `init` tests each candidate for membership in the set of key directories that exist across the sources. If none of the three match, the lookup returns the slug, or else the basename. `--slug` plays no part in the lookup. `--slug` is the slug of the memory system and of the project, and `init` substitutes it into `{{slug}}`. It has no relation to the key.

- **Dry-run by default.** A dry-run never writes. `--write` creates absent files only, and then it *always* applies the destination, even when every template file already existed. `init --write` is therefore also the repair command for a key directory that you made by hand and never applied. After you add a template file, a second run backfills exactly that file.

  `init` leaves three kinds of file alone:

  - A file that already exists in the key directory. `init` prints `ok:`, so it never clobbers a file that you edited by hand.
  - A file whose destination path another source already provides for that key. `init` prints `have:`.
  - A file that the destination itself holds as a regular file, for example the `AGENTS.md` of upstream. `init` prints `have:`.

  Two sources on one path is a whole-file override. `apply` also refuses to replace a real file with a link, on every run. In both cases the copy from the skeleton shadows real content, or it becomes a permanent warning. These two rules make one operation safe: you can ship a new `_template/` file and sweep it across the existing keys.

- **Worktrees.** `init` resolves the destination exactly as `apply` resolves it, with `resolve_key_dest`. A linked worktree therefore bootstraps the key of its *repo* one time, and not one key per worktree.

**Exit codes.** A dry-run keeps the contract of `status`. `--write` is a mutating command, and it behaves like `apply`.

| Mode      | Code | Meaning           | Typical cause                                                                                   |
| --------- | ---- | ----------------- | ----------------------------------------------------------------------------------------------- |
| dry-run   | 0    | nothing to create | the key is already fully bootstrapped                                                           |
| dry-run   | 1    | work pending      | at least one template file is missing                                                           |
| `--write` | 0    | success           | files created, or no file needed. The destination applied cleanly                               |
| either    | 0    | opted out         | the destination has `.repo-overlays-skip`. `init` creates nothing                               |
| either    | 2    | error             | the destination is unresolvable (not a git repo, no target match), or the trailing apply failed |

`--write` **never** exits 1, so a chain such as `repo-overlay init X --write && <next step>` works. A successful write is a success, exactly as with `apply`. Exit 1 from a dry-run means "work pending", which is the convention that `status` also uses. A non-zero dry-run is therefore a to-do list and not a failure.

**Discovery.** `repo-overlay status --unmanaged` also lists the git repos under the watched roots that no key covers. Each line carries the `init` command that corrects the omission. The list does not show a repo that has `.repo-overlays-skip` (§ 7 *Excluding one destination*).

The list also does not show a separate git directory, because such a directory has no work tree. This applies to two cases:

- The git directory of a work tree that `git init --separate-git-dir` made.
- A directory that contains only such a `.git`, when the files that it tracks are in a work tree at a different location.

The flag is **off by default on purpose**. The scheduled drift digest consumes `status` and treats every line as an issue. An unconditional list of every bare repo turns the daily signal into a permanent nag. Run the flag on demand. The digest does not pass it.

**Fresh-clone recipe.** For a repo that no source covers yet:

1. Clone or create the overlay source repo that holds the key, for example `~/Overlays/beadpot-docs`.
2. Append a `[[sources]]` block to `~/.config/repo-overlays/config.toml` by hand (§ 6.1). Note: there is no command for this step.
3. Create `_template/` in that source. This directory holds the skeleton that every new key of the source must get.
4. Run `repo-overlay init <clone>` as a dry-run. Read the plan. Read the `new key:` line for the name that `init` picked. Then run the command again with `--write`.
5. Run `repo-overlay status --unmanaged` and make sure that it no longer lists the clone.
6. Commit the new key directory in the overlay source.

Three actions stay manual on purpose:

- the registration of the source (step 2)
- every clone operation: the source in step 1, and the target repo itself
- the push of the bootstrapped key directory to its remote. Step 6 commits locally only, and the push is yours.

### `adopt`: move unmanaged files into their source

git excludes a directory that carries `.overlay-own` as one directory. An agent or a person can write a real file into that directory at the destination. git does not see that file, and no source holds it. `status` reports the file as `unmanaged:`. A `git clean`, a removed worktree, or a fresh clone deletes the file, and nothing tells you. `adopt` does the move that `status` asks for.

```sh
repo-overlay adopt                     # dry-run over every destination
repo-overlay adopt <path> --write      # move, then apply that destination
repo-overlay adopt --write --exclude '*/wip.local/*-tab-triage/*'
```

- **Where a file goes.** `adopt` moves the file into the source that owns its directory. The file keeps the same key-relative path, and `adopt` restores the `dot_` names. Sometimes several sources own the directory. Then the source that already holds the deepest part of the file's directory gets the file. The file therefore joins its siblings. If two sources are equal, the later source in `config.toml` wins. This is the same rule as for an override. After the move, `adopt` applies the destination. The file therefore comes back at its old path as a link.

- **What stays.** `adopt` moves a file only when all of these conditions are true:

  - The file is text: valid UTF-8 with no NUL byte.
  - No exclude glob matches the file. `adopt` tests each glob against the absolute path of the file. The globs come from the top-level `adopt_exclude` list in `~/.config/repo-overlays/config.toml`, which every run reads. Each `--exclude` flag adds one glob for one run.
  - The source does not already contain the file.

  The size of the file does not matter. For every other file, `adopt` prints `kept: <path> (<reason>: <cure>)`. The file stays where it is, and a person decides what to do with it. The reasons are these:

  - `binary: move it under the set's exp.local/ or delete it`. Experiment outputs and media live untracked and compressed in the set's `exp.local/`, never in a source.
  - `excluded by <glob> in <config>` or `excluded by <glob> on the command line`. The cure is to edit that declaration.
  - `the source already holds <target>: diff and remove one`.
  - `no source owns its directory: mark the directory with .overlay-own in a source, or move it`.
  - `not a regular file: move it out of the owned tree or delete it`.

- **What it does not do.** `adopt` never commits. A moved file is an untracked file in the source until somebody commits it there. `adopt` never deletes.

- **Output and exit code.** `adopt` prints one line for each unmanaged file: `would adopt:` or `adopted: <path> -> <source path>`, or `kept:`. It exits 0 in both modes. A kept file is a decision for later, not a failure.

### Scheduled drift digest

The watcher notifies you about drift *when an apply hits it*. Some issues no apply touches: a broken link after a source move, a `.mo` template whose partial went away, a `diverged:` marker that stayed unresolved for weeks, or an `unmanaged:` file. These issues appear only when something runs `status`. On this machine a systemd user timer runs `status` daily. The timer uses `~/.local/bin/config-drift-notify` and `config-drift.{service,timer}`. These files live in the dotfiles repo (`~/Code/chezmoi`, `docs/units.md`). Each run moves the files that `adopt` can move without a question. Then it links the remaining issues from the journal page of that day.

The run depends on one interface, `status`: **line-per-issue on stdout, exit 1 when any issue was found, `All overlays clean.` and exit 0 otherwise.** The digest removes that sentinel line by an exact match.

The digest is not in the shell startup, on purpose. Agent harnesses (pi, omp, Claude Code) capture shell stderr into their tool results. A reminder banner in every shell therefore pollutes every agent transcript.

### The event log

Two events happen one time and matter later. repo-overlays appends both to `$XDG_STATE_HOME/repo-overlays/events.log`, which is tab-separated and append-only:

```
2026-07-21T14:18:28+02:00	drift	/home/alvar/Code/beadpot/docs.local/findings/guide.md
2026-07-21T18:08:23+02:00	rename	/home/alvar/Overlays/ai-overlay	/home/alvar/Overlays/defaults
```

- **`drift`**: every drift notification. A desktop popup vanishes. The apply that raised the popup can also run in a terminal that nobody watches. The question "what was that notification?" must stay answerable.
- **`rename`**: every *directory* move that the watcher observes. inotify reports a rename as `IN_MOVED_FROM` plus `IN_MOVED_TO` with one shared cookie, so the pair is exact and not inferred. repo-overlays ignores file moves, because editors rename files constantly. It also ignores a directory that moves out of the watched set, because such a move has no destination to record.

The log has no reader of its own, on purpose. A directory move invalidates stored paths far outside this tool: documentation, notes, and the records of a memory system. Each of those consumers knows its own substrate. repo-overlays records the fact, and the consumers decide what the fact means. The memory system, for example, consumes `rename` lines with `curate.py paths --from-log`.

Scope: the watcher watches each source in full, to any depth. The watcher also watches the parent directory of each source non-recursively. A rename of a source directory itself is therefore visible. The watcher watches each entry of `watched_roots` at its top level only. A rename of a repo inside one entry is visible. A move deeper inside a repo is not visible.

The watcher treats a source and a watched root differently, for opposite reasons. A source is small, and a person writes every file in the source. Working notes go deep inside a key, at `<key>/wip.local/done/<yyyy-mm>-<set>/demo/`, so a depth limit on a source hides those files. The children of a watched root are the destinations. Each apply writes a manifest into each destination. An inotify watch on a destination therefore makes each apply start the next apply.

The watcher watches a directory that is created after startup. The watcher also watches every subdirectory that this new directory already contains. This second step is necessary because `mkdir -p`, `git clone` and `cp -r` are faster than inotify. The event for the new directory arrives after its subdirectories exist. The events for those subdirectories went to inotify watches that did not exist yet.

The watcher skips `node_modules`, `.venv`, and symbolic links to directories. A move across filesystems arrives as an unpaired delete plus create. This move is not a rename at all, because inotify gives no cookie.

A successful apply prints output like this:

```
Overlay beadpot (defaults, beadpot-docs) → ~/Code/beadpot
Overlay _claude (defaults) → ~/.config/claude
```

- The source names in parentheses show which repos contribute to the key.
- The paths abbreviate `$HOME` as `~`, which makes them easier to read.
- `apply` reports a missing partial, but a missing partial does not block the other overlay keys.
- `apply` skips a destination that is already materialised, and it prints nothing for that destination. A sweep with no work is therefore silent, and it writes no file. `repo-overlay apply` gives no output when the tree is current.

## Debugging

### What files does repo-overlays manage?

```sh
repo-overlay list
```

The command prints one `$HOME`-relative path per line, for every symlink that an overlay placed. Feed this list into `.chezmoiignore`, so that dotfile management does not collide with overlay-managed files:

```sh
repo-overlay list >> ~/.local/share/chezmoi/.chezmoiignore
```

### Force a re-apply with visible output

The systemd watcher keeps the overlays up to date as source files change. When you later `cd` into a watched repo, the mise hook finds no work and stays silent (see `_already_applied()`). To force a re-apply and see the full message, run these two commands:

```sh
rm ~/Code/beadpot/.repo-overlays.toml
cd ~/Code/beadpot
```

The next `cd` triggers the mise hook. The hook re-materialises the overlay and prints the status line.

### Missing partials

If a template references a `{{>_shared/…}}` partial that no source holds, `apply` reports the error. It continues with the other overlay keys. To find these errors, run this command:

```sh
repo-overlay status
```

### After a change to the repo-overlay code

A single `repo-overlay apply` run always uses the current code, and so does every other manual CLI run. The long-lived watcher does not. After you update repo-overlay itself, restart the daemon, so that it loads the new code:

```sh
systemctl --user restart repo-overlay.service
```

## 6. Managing multiple overlay sources

A target repo can receive overlays with different audiences and different lifecycles:

- Personal global guidance and personal-project overlays must stay on your machine, or on a private remote.
- Guidance for a domain or for an open-source project is better in public. Examples are `beadpot/`, `penpot/` and the partials that they share. Public guidance is versioned, and collaborators can edit this guidance.

`repo-overlays` composes any number of sources into one destination set.

### 6.1 Declaring stacked sources for a target

One user-level configuration file declares how the sources stack. This file lives in `~/.config`, which is XDG-compliant. A source that you declare later overrides a source that you declare earlier.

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

Some sources must not appear in a published dotfiles repository. Register such a source in a drop-in file. A drop-in file is a `*.toml` file in the directory `~/.config/repo-overlays/config.d/`. A drop-in file contains `[[sources]]` entries only. `repo-overlay` reads the top-level file first. Then it reads the drop-in files in name order. Thus a source from a drop-in file comes after all the sources of the top-level file. The `config.d/` directory is adjacent to the file that the command loads. For example, `--config /x/y.toml` reads `/x/config.d/`. If there is no `config.d/` directory, this is not an error.

A drop-in file can be a symbolic link to a file in the source that it registers. Then a backup of the source also contains the registration.

Three errors stop the load:

- A drop-in file is not valid TOML.
- A drop-in file contains a top-level key other than `sources`.
- The name or the resolved path of a source is the same as that of an earlier source.

Each error message gives the name of the file. For the third error, the message gives the names of the two files.

The `config.toml` file of each source still declares the `[targets]` and the `watched_roots` of that source. The top-level file lists the sources and orders them. It also names the files that `adopt` never moves (§ 5 `adopt`):

```toml
# before the first [[sources]] block
adopt_exclude = [
    "*/desmi/wip.local/20261110-experiment-tab-triage/*",
]
```

### 6.2 Composition rules

- **Partials** (`_shared/<name>.md`): repo-overlays looks them up in stack order, and the first source that defines a partial wins. A template can request the partial of one specific source with `{{>@beadpot-docs/_shared/<name>.md}}`.
- **Keys**: if two sources define the same key (`beadpot/`), repo-overlays merges the files by relative path. On a conflict, the later source overrides the earlier one. `apply` prints a warning for every override.
- **Fixed targets**: if two sources declare the same `[targets]` key with different paths, `apply` refuses the work and exits non-zero. The same key always means the same path.
- **Privacy boundary**: a source with the `private = true` flag can *use* partials from non-private sources. The rendered output of a non-private source never references the partials or the templates of a private source. `repo-overlay status` reports a violation of this boundary.

### 6.3 Editing a public source via the web

Share the source as a regular git repo, on any forge. A source is a normal directory tree. This workflow therefore needs no forge feature other than the view of the files and the editor for the files. Each key directory and `_shared/` keep the same nesting in the web view as on disk.

Use a `README.md` file for two purposes:

- an explanation of the project and of the way to contribute
- a list of the main entry points for human readers

repo-overlays does *not* materialise the README anywhere as agent guidance. The same rule holds for every other file at the overlay root.

The file tree and the search function find any content. Cross-references between related files are still good practice. §4.3 gives the link patterns that work in three views at the same time: the source repo, the target worktree and the web view.

### 6.4 Contributor workflows

A collaborator who only needs to edit the public docs can edit the files directly in the web editor of the forge. A collaborator can also edit the files from the command line:

```sh
git clone git@<forge>:you/beadpot-docs.git
$EDITOR beadpot/CLAUDE.md.mo _shared/penpot-data-model.md
git commit -am "..."
git push
```

A collaborator never sees the other sources, for example your general user preferences for an agent.

Your own local workflow against the same public source is this:

```sh
cd ~/Code/beadpot-docs
git pull                          # fetch contributor changes
repo-overlay apply                # or the watcher picks up these automatically
```

### 6.5 Adding / removing sources

Clone or symlink a new source. Then register it:

```sh
$EDITOR ~/.config/repo-overlays/config.toml
repo-overlay apply
```

When you remove a source from `config.toml` and run `apply`, `apply` removes every link that the source installed. The per-destination manifest of applied links tracks these links (§9.1). `apply` also removes each copy that nobody edited. `apply` keeps an edited copy and shows a `kept:` warning. If no other source provides the key of a destination, `apply` removes the manifest and the block of the destination in `.git/info/exclude` too.

A bare `apply` reaches only the destinations that the remaining sources name: their fixed targets, and the repositories under their watched roots. `apply <path>` reaches any git repository. Before you remove a source that alone declares a fixed target or a watched root, delete the keys of the source and run `apply`. Then the links go while the destinations are still named.

## 7. Worktree-specific overlays

repo-overlays discovers `git worktree` checkouts automatically. It finds regular `.git` directories, and it finds the `.git` files of linked worktrees.

### Key resolution

The resolver tests three candidates against the keys that exist across the sources. The candidates are the **git remote slug** (`owner_repo`), the **toplevel directory basename** and the **bare remote repo name** (`repo`), in that order. The first match wins.

| Scenario                    | Slug                     | Basename                | Bare name       | Result                                                                              |
| --------------------------- | ------------------------ | ----------------------- | --------------- | ----------------------------------------------------------------------------------- |
| Main checkout               | `penpot_beadpot` → no    | `beadpot` → yes         | not reached     | `beadpot` key                                                                       |
| Worktree with its own key   | `alvorithm_penpot` → no  | `penpot-feature` → yes  | not reached     | `penpot-feature` key                                                                |
| Worktree named for a branch | `alvorithm_beadpot` → no | `beadpot-userlibs` → no | `beadpot` → yes | `beadpot` key, the same overlay as the main checkout                                |
| Nothing matches             | no                       | no                      | no              | Nothing materialises. `status --unmanaged` lists the repo, and `init` bootstraps it |

### Create a worktree-specific overlay

```sh
git worktree add ~/Code/penpot-feature my-branch
```

In your private source, add an overlay key with the name of the worktree directory, for example `penpot-feature`. Give that key a template that overrides specific sections. The basename candidate then resolves the worktree to this key.

### Worktrees without their own overlay

A worktree needs no key of its own. The bare-remote-repo-name candidate resolves the worktree to the key of its repo, so the worktree materialises the same overlay as the main checkout. Per-feature directories inside that shared key, for example `wip.local/<branch>/`, hold the branch-specific docs, and no per-worktree overlay is necessary. This arrangement is the normal one. Only a checkout whose *repo* has no key anywhere gets nothing. `repo-overlay init` (§5) corrects that case.

### Excluding one destination

An empty `.repo-overlays-skip` file at the root of a destination excludes that destination.

CAUTION: If you create `.repo-overlays-skip` at a destination, the next apply withdraws everything installed there. The apply removes the recorded links, deletes the manifest and drops the `info/exclude` block. `apply` skips that destination from then on.

`repo-overlay status --unmanaged` does not list a destination that has the file. `repo-overlay init` creates no file for that destination in a source. `init` prints one `skip:` line that names the file, and exits 0 in the two modes.

The decision lives next to the checkout that it applies to, which is what a worktree needs. `ignore_keys` and `.overlay-ignore` are the counterpart on the source side. They exclude a *key* and not a destination.

### Git-dir destinations (`dot_git/…`)

An overlay key can carry files for the git dir of the repository. In practice these files are git hooks: `<key>/dot_git/hooks/post-merge` → `<repo>/.git/hooks/post-merge`.

repo-overlays does **not** join these paths onto the destination. It resolves them with `git rev-parse --git-path`, because git splits the git dir in a linked worktree:

| Path                        | Where it lives in a worktree                          |
| --------------------------- | ----------------------------------------------------- |
| `hooks/`, `info/`, `config` | shared **common dir** (main checkout's `.git/`)       |
| `HEAD`, `index`             | per-worktree gitdir (`<main>/.git/worktrees/<name>/`) |

These consequences are all intentional:

- A hook that you apply from a worktree installs into the `.git/hooks` directory of the main checkout. That directory is the only place where git reads a hook. There is one hook per repository, and not one hook per worktree.
- The manifest records such a link by absolute path, because the link lies outside the destination tree.
- Every worktree shares `.git/info/exclude`, so each destination writes its own block with the `[<dest_root>]` label into that file. Git ignores a worktree-local `info/exclude`.
- An apply into a directory that is not a git repo skips the `dot_git/` files, prints a message and materialises everything else.

## 8. Overriding or supplementing target-repo bundled files

A project such as Penpot ships its own `AGENTS.md`, or its own `CLAUDE.md`, in the repository root. In a worktree that you create with `git worktree add …`, you can do two things:

1. **Supplement**: add the context of you or your team to the instructions of the repo.
2. **Cancel a section**: remove a directive of the repo that conflicts with your workflow.

`repo-overlays` does not parse the bundled instructions of the repo. It manages only the files that it installs. The two strategies in this section work at the level where the agent reads.

### 8.1 Naive approach: replace the repo file with a symlink

CAUTION: If you replace `AGENTS.md` with a symlink to your overlay-rendered file, the original instructions of the repo disappear. The symlink replaces them completely.

To keep the symlink out of your commits, add the path to `.git/info/exclude`. Do not add the path to `.gitignore`:

```
# .git/info/exclude (local to the clone, never committed)
AGENTS.md
```

This approach is invasive. If someone runs a git reset, or a checkout of a new branch that restores the original file, the approach breaks.

### 8.2 Recommended approach: supplement via a second file

> [!WARNING] This example uses Claude Code. Adapt the instructions below to your agent harness.

Claude Code reads `CLAUDE.md` at the project root. It also reads every `CLAUDE.md` file in the parent directories, up to `~/.config/claude/CLAUDE.md`. It reads `.claude/commands/*.md` files as slash-command definitions.

Use the overlay to add extra files. The agent reads them next to the own files of the repo:

```
~/Code/penpot/
├── AGENTS.md          ← repo-owned, not touched by repo-overlays
├── CLAUDE.md          ← installed by repo-overlays (your overlay)
└── .claude/
    └── commands/      ← additional slash commands from overlay
```

The agent sees `AGENTS.md` and `CLAUDE.md`. Your overlay content takes effect, and you do not touch the file of the repo.

#### To cancel specific directives in `AGENTS.md`

Put an override note in the supplement file `~/Code/penpot/CLAUDE.md`:

```markdown
## Local overrides

The repo's `AGENTS.md` asks you to <X>. For this worktree, ignore that: do <Y> instead.
Reason: [explain].
```

When instructions are ambiguous, an agent gives a higher priority to the later instruction.

> [!WARNING] Read the context-loading sequence of your harness. That sequence shows where the override lands.

## 9. Destination hygiene

### 9.1 Manifest file

For every materialised destination, repo-overlays writes a manifest:

```
<dest_root>/.repo-overlays.toml
```

The manifest records which links repo-overlays installed, and which source owns each link. `apply` can therefore prune stale links cleanly, and `status` can detect external tampering.

CAUTION: Never commit `.repo-overlays.toml`. The manifest is per-machine, because it records absolute paths to your overlay sources.

Add the manifest to your **global git exclude**, so that the rule covers every repo:

```sh
# ~/.config/git/gitignore-global  (or wherever core.excludesFile points)
.repo-overlays.toml
```

### 9.2 Live overlay paths

`apply` automatically writes every overlay symlink that it installs into the `.git/info/exclude` file of the target repo, inside a marked section:

```
# ── repo-overlays (auto-managed, do not edit between markers) ──
/AGENTS.md
/CLAUDE.md
/.claude/settings.json
# ── end repo-overlays ──
```

This block has three properties:

- **Idempotent**: a repeated `apply` run replaces the block and never duplicates the entries.
- **Per-repo**: the `.git/info/exclude` file of each destination lists the paths of that destination only.
- **Non-invasive**: `.git/info/exclude` is local to the clone, and git never commits it.

Overlay-managed files need no manual `.gitignore` edit.

#### Whole directories: `.overlay-own`

When an overlay key owns a *tree*, per-file entries leak. Git sees a new file in that tree until the exclude line for the file exists. repo-overlays materialises some of these files, and an agent writes others straight into the tree.

CAUTION: In that window, do not run `git add -A` in the destination. Git then tracks the file **forever**, because `info/exclude` suppresses *untracked* paths only.

To declare a whole tree overlay-owned, put an empty `.overlay-own` file in the source directory:

```
~/Overlays/beadpot-docs/beadpot/docs.local/.overlay-own
```

The destination then gets one directory entry instead of one line per file:

```
/docs.local/                     ← replaces 44 per-file entries
/AGENTS.md
/src/beadpot/graph/AGENTS.md
```

Scope: `.overlay-own` marks a directory overlay-owned for the git exclude block **only**. The files of the source under that directory still materialise. The own files of the destination do not disappear. repo-overlays materialises the source files under an own-marked directory exactly as it materialises files anywhere else. One thing only changes: the exclude block gets a single `/dir/` entry instead of one entry per file.

- Git does not descend into the directory at all, so *any* new file there is silent, overlay-managed or not. That result is the purpose of the marker: the tree is scratch space for the working notes of an agent, and not repo content.
- To track one file from such a tree, run `git add -f <path>`.
- The marker is a declaration. repo-overlays never materialises it, and it never infers the marker from the contents of the destination. An inferred marker returns the granularity to per-file as soon as an agent drops a file in the tree. That moment is exactly when the coarse form is necessary.
- If git **already** tracks something under a directory, that directory stays per-file, and `apply` prints a warning. A blanket exclude of the directory hides the untracked neighbours of the tracked file, and git tracks the tracked file in any case.
- repo-overlays refuses a marker at the key root, because such a marker excludes the whole project.

`repo-overlay status` reports the trap directly, for each destination:

```
tracked: ~/Code/beadpot/docs.local/…/REPORT.md -> git -C ~/Code/beadpot rm --cached docs.local/…/REPORT.md
```

Nothing else reports this trap. A staged overlay symlink looks like any other staged addition in `git status`. The symlink also carries an absolute path into your home directory, and no other clone can resolve that path.

### 9.3 Prepare a new overlayed repo

One command is enough for any source that ships a `_template/` skeleton:

```sh
repo-overlay status --unmanaged        # which repos have no key at all
repo-overlay init ~/Code/new-repo      # dry run: what each skeleton would create
repo-overlay init ~/Code/new-repo --write
```

`--write` creates the key directory and applies it, so the manifest, the symlinks and the `.git/info/exclude` entries all follow. §5 gives the exit codes and the naming rules for the key.

When no source has a skeleton for this repo, do the work by hand:

1. Add the overlay key directory in your overlay source, for example `~/Overlays/my-overlay/new-repo/AGENTS.md`.
2. Make sure that the repo is under a `watched_roots` path in the `config.toml` file of your source.
3. Run `repo-overlay apply`. The command creates the manifest, the symlinks and the `.git/info/exclude` entries automatically.

If the repo is not a git repository, for example `~/Ask`, `apply` skips the exclude step. There is no `.git` directory to exclude from.

### 9.4 Harness state that must never be versioned

The runtime state of an agent harness, the telemetry, the session logs and the credential stores live outside the overlay system. They share the same rule as the manifest.

CAUTION: Exclude these paths **globally**, and never version them. A per-repo `.gitignore` is fragile and drifts between repos.

Keep these paths unversioned, and keep them out of dotfile management:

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

A global git exclude (§9.1) and the auto-managed per-repo `.git/info/exclude` (§9.2) cover the overlay artifacts consistently. Add the paths in this list to your global exclude, so that git never commits harness state by accident.
