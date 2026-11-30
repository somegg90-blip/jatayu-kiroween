---
inclusion: auto
name: nodejs-migration
description: Rules for resurrecting a dead Node.js repository - Express 3 to 4 and 5, dependency audit order, test runner migration, CI checks. Use when writing or executing a resurrection spec for a Node.js project. Not for JATAYU's own React frontend.
---

# Node.js Migration Steering

## Agent Rules

- One task = one commit, message prefix `[T-XXX]` (matches `docs/RESURRECTION_SPEC_TEMPLATE.md`).
- Run the baseline first: `npm ci && npm test && npm run build`. Record pass/fail counts before any change.
- Change one dependency group per task. Never mix runtime, framework and test-runner changes in one commit.
- Never run `npm audit fix --force`. It applies semver-major bumps without review.
- Cite evidence (timeline event IDs) for every claim about why the project died. Say "insufficient data" instead of guessing.
- Only touch files listed in the task's `files_affected`.
- If a task fails twice, stop and roll back with its `rollback_command`.

## Detect Before Changing

- Read `package.json`: `engines.node`, `dependencies`, `devDependencies`, `scripts`.
- Read the lockfile type: `package-lock.json` (npm), `yarn.lock` (yarn), `pnpm-lock.yaml` (pnpm). Keep the same package manager.
- Read `.nvmrc`, `.node-version`, `.travis.yml`, `.github/workflows/*.yml` for the pinned Node version.
- Find the Express version: `npm ls express`. Check for `app.configure(` and `express.bodyParser` in source.
- Find the test runner from `scripts.test`: mocha, jasmine, nodeunit, vows, tap, jest.
- Note native addons: `npm ls --all | grep -E "node-gyp|bindings|nan"` and any `binding.gyp`.

## Express 3 → 4 Breaking Changes

- Bundled middleware removed. Install the standalone package and `require` it.
  - `express.bodyParser` → `body-parser` (or `express.json()` / `express.urlencoded()` on 4.16+)
  - `express.cookieParser` → `cookie-parser`
  - `express.session` → `express-session`
  - `express.logger` → `morgan`
  - `express.methodOverride` → `method-override`
  - `express.compress` → `compression`
  - `express.csrf` → `csurf` (deprecated upstream, plan a replacement)
  - `express.errorHandler` → `errorhandler`
  - `express.favicon` → `serve-favicon`
  - `express.static` stays in core
- `app.configure()` removed. Use `if (app.get('env') === 'development')` or `process.env.NODE_ENV`.
- `app.router` removed. Routes run in the order they are defined. Delete `app.use(app.router)`.
- Middleware order now matters. Define body parsers and sessions before the routes that use them.
- `app.del()` → `app.delete()`.
- `req.param(name)` deprecated. Use `req.params`, `req.query`, or `req.body` explicitly.
- `res.send(status, body)`, `res.json(obj, status)`, `res.redirect(url, status)` deprecated. Use `res.status(n).send(body)`, `res.status(n).json(obj)`, `res.redirect(n, url)`.
- `res.sendfile()` → `res.sendFile()`. It needs an absolute path or a `root` option.
- `app.use(path, fn)` strips the mount path from `req.url` for `fn`. Check mounted sub-apps.
- Sub-apps: `app.locals` is an object, not a function. Replace `app.locals(obj)` with `Object.assign(app.locals, obj)`.
- `express.createServer()` is gone. Use `http.createServer(app)` or `app.listen()`.
- Use `express.Router()` and `app.route()` to group routes. Replaces ad-hoc route arrays.
- Run `npx express-generator` in a scratch dir to compare against a known-good Express 4 layout.

## Express 4 → 5 (Only If the Spec Asks For It)

- Requires Node 18 or higher.
- Run the official codemods first: `npx codemod@latest @expressjs/v5-migration-recipe`.
- Removed: `app.del()`, `req.param()`, `res.sendfile()`, `res.json(obj, status)`, `res.send(status)`, `res.redirect('back')`, `app.param(fn)`.
- Path syntax changed (path-to-regexp). Wildcard must be named: `/*` → `/*splat`. Optional `?` → braces: `/:file.:ext?` → `/:file{.:ext}`.
- Regex characters in path strings are not supported. Use an array of paths or a RegExp object.
- `req.body` is `undefined` when no parser ran (it was `{}` in 4).
- `req.query` is a read-only getter. Default query parser is `simple`.
- `express.urlencoded` defaults to `extended: false`. Set `extended: true` if nested objects were used.
- `express.static` dotfiles default to `ignore`. `.well-known` returns 404 unless `dotfiles: 'allow'`.
- Rejected promises in async handlers now go to the error handler. Remove manual `.catch(next)` wrappers only after tests pass.
- Source: https://expressjs.com/en/guide/migrating-5.html

## Dependency Audit Strategy

- Run in this order and save the output as the baseline artifact:
  - `npm ls --all > baseline/npm-ls.txt`
  - `npm outdated --json > baseline/outdated.json`
  - `npm audit --json > baseline/audit.json`
  - `npm audit --omit=dev --json > baseline/audit-prod.json`
- Triage `npm audit` results:
  - Critical/High in production deps: fix first.
  - Dev-only findings: fix after runtime is stable. Lower priority.
  - No fix available: record in the spec's "Known hazards". Do not hide it.
- Read `npm outdated` columns: `Current`, `Wanted` (in semver range), `Latest`. Wanted ≠ Latest means a major bump.
- Find deprecated packages: `npm ls --all 2>&1 | grep -i deprecated`, or `npm install` output (`npm warn deprecated`).
- Deprecated and abandoned packages need a replacement task. Common swaps:
  - `request` → `undici`, `axios`, or native `fetch` (Node 18+)
  - `node-uuid` → `uuid`
  - `jade` → `pug`
  - `csurf` → a maintained CSRF approach (e.g. `csrf-csrf`)
  - `moment` → `date-fns` or `dayjs` (optional, low priority)
- Check for unmaintained transitive deps with `npm ls <pkg>` before replacing a direct one.
- Use overrides only as a stopgap: `overrides` (npm), `resolutions` (yarn). Add a task to remove it.
- CVE lookup via the OSV MCP server when available. Cite the advisory ID in the task.

## Safe Upgrade Order

- Step 0: Pin the Node version CI uses today. Get green or record the exact failures.
- Step 1: Add characterization tests for routes that have none. Do not change app code here.
- Step 2: devDependencies (linters, formatters, build tools, type packages). Run lint + tests after each group.
- Step 3: Test runner and assertion libraries (see Test Framework Migration).
- Step 4: Runtime dependencies, patch and minor bumps only: `npm update`. Run tests.
- Step 5: Runtime dependencies, major bumps, one package per commit. Read the changelog first.
- Step 6: Replace deprecated or abandoned packages.
- Step 7: Framework (Express 3 → 4, then 4 → 5 only if required). Do not skip versions.
- Step 8: Node runtime version bump in `engines`, `.nvmrc`, CI, Dockerfile. Bump one LTS step at a time.
- After each step: `npm ci && npm test && npm run build`. If red, revert that step only.
- Native addons: rebuild after each Node bump (`npm rebuild`). Prefer prebuilt or pure-JS replacements.
- Commit the lockfile with every dependency change.

## Test Framework Migration

- Do not migrate the test runner and app code in the same task.
- Keep the old runner passing until the new one runs the same tests green.
- Mocha → Jest:
  - Mocha `describe`/`it`/`before`/`after` → Jest `describe`/`it`/`beforeAll`/`afterAll`.
  - `beforeEach`/`afterEach` are the same.
  - `chai` `expect` → Jest `expect`. Map: `.to.equal` → `.toBe`, `.to.eql` → `.toEqual`, `.to.be.true` → `.toBe(true)`, `.to.throw` → `.toThrow`.
  - `sinon` stubs → `jest.fn()` / `jest.spyOn()`. Keep `sinon` if the rewrite is large.
  - `this.timeout(n)` → `jest.setTimeout(n)` or the third argument to `it`.
  - `supertest` works unchanged with both.
  - `done` callbacks still work. Prefer `async`/`await`.
  - Arrow functions are fine in Jest. Mocha forbids them when using `this`.
  - Config: `.mocharc` / `test/mocha.opts` → `jest.config.js`. Set `testEnvironment: 'node'`.
- Jasmine / nodeunit / vows → Mocha or Jest. Same pattern: port one file, run both, compare.
- Alternative: keep Mocha and only upgrade it. Choose this when the suite is large and green.
- Coverage: `nyc`/`istanbul` → Jest `--coverage` or `c8`.
- Update `scripts.test` last. Keep the old script as `test:legacy` until the migration is accepted.
- Acceptance: same number of tests discovered (±0), same pass count, no new `skip`.

## CI Compatibility Checks

- Make a Node version matrix: current pinned version, target version. Fail the build on the target.
- GitHub Actions: `actions/setup-node@v4` with `node-version: [x, y]` and `cache: npm`.
- Replace `npm install` with `npm ci` in CI.
- Check `engines.node` matches the CI matrix and the Dockerfile base image.
- Check Travis/CircleCI/AppVeyor config for dead images or removed Node versions. Migrate to GitHub Actions if the service is gone.
- Look for OS-specific assumptions: path separators, `rm -rf`, shell scripts in `scripts`. Use `rimraf`, `cross-env`.
- Check `postinstall` and `prepare` scripts. They run in CI and can fail on new Node versions.
- Run `npm audit --omit=dev --audit-level=high` as a non-blocking CI step first. Make it blocking once clean.
- Verify before and after in CI: build status, test count, `npm audit` count, `npm outdated` count. These feed the Proof of Life report.

## Common Failure Signatures

- `Error: Cannot find module 'body-parser'` → Express 4 middleware not installed.
- `app.configure is not a function` → Express 3 code on Express 4.
- `Cannot read properties of undefined (reading 'name')` on `req.body` → body parser missing or placed after the route.
- `ERR_OSSL_EVP_UNSUPPORTED` → old webpack/crypto on Node 17+. Upgrade webpack or set `NODE_OPTIONS=--openssl-legacy-provider` as a temporary workaround.
- `gyp ERR!` → native addon needs a newer version or a pure-JS replacement.
- `ERR_REQUIRE_ESM` → a dependency went ESM-only. Pin the last CJS version or migrate the import.
- `Unexpected token '?'` / `'??='` → syntax too new for the running Node. Check CI Node version.

## Out Of Scope

- Rewriting to TypeScript or ESM unless the spec lists it.
- Switching frameworks (Express → Fastify/Nest).
- New features or API changes visible to clients.

## Rollback

- Per task: `git log --grep='^\[T-XXX\]' --format=%H | xargs git revert --no-edit`.
- Always restore the lockfile together with `package.json`.
- If `node_modules` looks inconsistent after rollback: `rm -rf node_modules && npm ci`.
