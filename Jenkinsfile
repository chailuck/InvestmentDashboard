// ============================================================================
// InvestmentDashboard — CI/CD Pipeline (Jenkins declarative)
//
// Runs on the isolated `jenkins-ci` container defined in
// ci/docker-compose.jenkins.yml, talking to the HOST's Docker daemon over
// the mounted /var/run/docker.sock (Docker-outside-of-Docker — no dockerd
// runs inside the Jenkins container itself).
//
// CANONICAL-PATH MOUNT (read before editing `dir()`/`sh cd` usage below):
// The Jenkins container's own checkout (this pipeline's $WORKSPACE) lives
// under the WSL2 Docker Desktop host-mount path:
//   /run/desktop/mnt/host/d/Documents/Pop/AI Agents/InvestmentDashboard/ci/_workspace
// This was empirically proven required for `docker compose run` (used by
// the test stages below): compose resolves the *app* compose file's own
// relative bind mounts (`./backend:/app`, `./tracking-backend:/app`) against
// the Docker daemon's real view of the host filesystem, and that only
// lines up when the path the Jenkins container sees is identical to the
// real host path. Any other mount path (e.g. an arbitrary `/workspace`)
// silently created empty phantom directories and silently lost writes —
// verified failure mode on this machine, do not "simplify" this away.
//
// Per-stage note on where this alignment actually matters:
//   - Stage 3 (Backend tests) and Stage 4 (Frontend tests + typecheck)
//     would both matter too if Stage 4 used `docker compose run`, but it
//     deliberately doesn't (see that stage's comment) — so canonical-path
//     alignment is load-bearing for Stage 3 only among the test stages.
//   - Stage 2 (Snapshot pre-build image state) and Stage 5 (Build images)
//     use `docker compose images -q` / `docker compose build` — an image-ID
//     lookup and a build CONTEXT respectively, not a bind mount — so
//     alignment isn't strictly required for either, but we still run both
//     from the same canonical-path checkout for consistency.
//   - Stages 6/7/9/10's `docker exec` / `docker compose restart` / `pg_dump`
//     calls target the already-running LIVE containers (inv_postgres,
//     inv_backend, inv_tracking_backend) directly by name — these don't
//     need the canonical path either (no fresh bind-mounted container is
//     created), but the workspace is mounted at the canonical path
//     uniformly anyway, per the architect's explicit
//     simplicity/maintainability call.
//
// This pipeline intentionally checks out a FRESH copy of the repository
// into ci/_workspace (see Checkout stage) rather than operating on the
// live, already-running dev checkout at applications/dashboard — so a CI
// run never mutates the files the developer/live containers currently have
// open.
//
// Why Stage 10 (Deploy)'s `docker compose up`/`restart`, run from THIS
// fresh checkout, still correctly targets the REAL running inv_frontend /
// inv_backend / inv_tracking_backend containers instead of spinning up a
// second, parallel set (Gate 3 Finding 9): every service in
// docker-compose.yml has an explicit `container_name:` (inv_postgres,
// inv_redis, inv_backend, inv_tracking_backend, inv_frontend, inv_adminer —
// verified by reading docker-compose.yml directly). `container_name:` pins
// the actual container Compose attaches to, independent of which checkout
// directory invoked the command or what Compose project name that checkout
// happens to resolve to — THIS is the real, load-bearing mechanism.
//
// Secondary, incidental consistency point — not what makes targeting
// correct, just a nice-to-have that avoids a confusing project-name
// mismatch in `docker compose ps` / log output: because both the CI
// checkout and the live dev checkout happen to end in the same final path
// segment ("dashboard"), `docker compose` also resolves both to the SAME
// default project name ("dashboard"). If that weren't true, Compose would
// pick a different implicit project name for the CI checkout, but the
// explicit `container_name:` pins above mean Deploy targeting would still
// work correctly either way.
//
// ── Future GitHub credential (placeholder — nothing consumes it yet) ───────
// This pipeline is manual-trigger-only (no webhook). The Checkout stage
// below clones https://github.com/chailuck/InvestmentDashboard.git with NO
// credential. If that remote is (or becomes) private, or a future stage
// needs to push commit statuses/tags, create a credential first:
//   Manage Jenkins -> Credentials -> System -> Global credentials
//   -> Add Credentials -> Kind: "Username with password" (a GitHub PAT,
//      scope: repo) or "SSH Username with private key"
//   -> ID: github-investmentdashboard  (suggested — then add
//      `credentialsId: 'github-investmentdashboard'` to the `git` step below)
//
// ── First-time Jenkins setup this pipeline assumes ──────────────────────────
//   1. NodeJS plugin installed (Manage Jenkins -> Plugins) and a tool named
//      "Node20" configured (Manage Jenkins -> Tools -> NodeJS installations)
//      pointing at Node 20.x — matching docker/Dockerfile.frontend's
//      `FROM node:20-alpine` (confirmed by reading that Dockerfile directly,
//      2026-09-26 — both the `deps` and `builder`/`runtime` stages pin
//      `node:20-alpine`; no version drift between stages). Stage 4 below
//      will fail with a "tool type nodejs does not have an install of
//      Node20" error until this exists.
//   2. The `ci/docker-compose.jenkins.yml` stack must already be up (see
//      devops runbook) — this Jenkinsfile assumes inv_postgres, inv_backend,
//      inv_tracking_backend, inv_frontend, inv_redis are the live app
//      stack's already-running containers, reachable from inside the
//      Jenkins container via the shared Docker socket (by name) and via
//      host.docker.internal:<published-port> (by HTTP).
// ============================================================================

// ============================================================================
// Shared helper: getAlembicVersion(container, target)
//
// Returns the sorted, whitespace-normalized revision id(s) that
// `alembic -c alembic.ini <target>` (target: 'current' or 'heads') reports
// for an already-running app container (e.g. 'inv_backend').
//
// Added for Gate 3 review Finding 1 (HIGH) and Finding 6 (MEDIUM, DRY):
// the original inline pattern, repeated ~4x across Stage 7 and Stage 9, was:
//   sh(script: "docker exec <c> alembic -c alembic.ini <t> 2>/dev/null | awk 'NF {print \$1}' | sort", returnStdout: true).trim()
// In a plain POSIX pipe (Jenkins `sh` defaults to /bin/sh, no pipefail
// active here), the overall exit status is the LAST command's (`sort`,
// which exits 0 even on empty input) — so if `docker exec ... alembic`
// itself failed (container down, alembic crash, transient DB issue), the
// captured value silently became '' instead of the step erroring. That
// false-empty value could make Stage 7 wrongly conclude "no migration
// pending" (masking a real pending migration) or make Stage 9's
// post-upgrade verification wrongly pass (cur == heads == '').
//
// Fix: run the alembic command alone first and capture ITS OWN exit status
// via `returnStatus: true` (output redirected to a temp file), and hard-fail
// the build with `error()` if that status is non-zero — BEFORE ever handing
// output to awk/sort for parsing. Only a successful alembic invocation's
// output is parsed; a real command failure now surfaces as a real Jenkins
// stage failure, never a silently-empty string.
//
// (Considered wrapping in `bash -o pipefail -c '...'` instead, per the
// review's suggested alternative — went with the explicit
// check-exit-code-before-parsing approach instead so this doesn't depend on
// `bash` being present in the Jenkins container's shell, only POSIX `sh` +
// `mktemp`, both safe assumptions here.)
def getAlembicVersion(String container, String target) {
    def tmpOut = sh(script: 'mktemp', returnStdout: true).trim()
    def tmpErr = sh(script: 'mktemp', returnStdout: true).trim()
    try {
        // stdout and stderr are captured SEPARATELY, not merged (2>&1) —
        // alembic logs its INFO-level connection/environment banner to
        // stderr on `current` (which connects to the DB) but not on
        // `heads` (which only reads the script directory). Merging them
        // would leak those INFO lines into the parsed value for `current`
        // only, permanently desyncing it from `heads` and making every run
        // falsely report a pending migration — verified live while testing
        // this fix (see verification notes). Only stdout is parsed, exactly
        // matching the original call sites' `2>/dev/null` behavior on the
        // success path; stderr is kept only to enrich the error message on
        // failure.
        def status = sh(
            script: "docker exec ${container} alembic -c alembic.ini ${target} > '${tmpOut}' 2> '${tmpErr}'",
            returnStatus: true
        )
        if (status != 0) {
            def errOutput = readFile(tmpErr).trim()
            def stdOutput = readFile(tmpOut).trim()
            error "alembic ${target} failed for container '${container}' (exit code ${status}) — treating as a hard pipeline failure, not an empty result. stderr: ${errOutput} | stdout: ${stdOutput}"
        }
        return sh(
            script: "awk 'NF {print \$1}' '${tmpOut}' | sort",
            returnStdout: true
        ).trim()
    } finally {
        sh(script: "rm -f '${tmpOut}' '${tmpErr}'", returnStatus: true)
    }
}

pipeline {
    // Gate 4 (QA-confirmed real Jenkins compiler error, build-blocking):
    // `customWorkspace(...)` is NOT a valid declarative `options` directive
    // (Jenkins error: "Invalid option type \"customWorkspace\"" — valid
    // option types are buildDiscarder, catchError, checkoutToSubdirectory,
    // disableConcurrentBuilds, ... ; customWorkspace is not among them).
    // `customWorkspace` is a property of the declarative `agent` directive,
    // not of `options{}`. Moved below into `agent { node { ... } }`
    // (replacing the previous `agent any`) — this is the only place a
    // custom workspace path can be declared in declarative pipeline syntax.
    // Verified live against the real jenkins-ci instance (see
    // InvestmentDashboard-CI-Verify build history) that the pipeline now
    // parses AND that the `tools { nodejs 'Node20' }` block (Stage 4) still
    // resolves correctly under `agent { node {...} }` — some older Jenkins
    // versions only auto-inject tool-provided PATH entries for `agent any`/
    // `agent { label ... }`, not `agent { node {...} }`, so this was tested
    // for real rather than assumed.
    agent {
        node {
            label ''
            customWorkspace '/run/desktop/mnt/host/d/Documents/Pop/AI Agents/InvestmentDashboard/ci/_workspace'
        }
    }

    parameters {
        string(name: 'BRANCH', defaultValue: 'main', description: 'Git branch to checkout, test, build and deploy')
    }

    options {
        // ── WARNING (Gate 3 Finding 4) — DO NOT point a second Jenkins job
        // at this same workspace path. `disableConcurrentBuilds()` below
        // only prevents two concurrent BUILDS OF THIS SAME job — it gives
        // NO protection against a second, differently-named job configured
        // with this identical `customWorkspace(...)` path (now declared in
        // `agent { node { customWorkspace ... } }` above — see Gate 4 note
        // there). Two such jobs running at the same time would race on the
        // same checkout files, the same `docker exec`/migration calls
        // against the same live containers, and the same pg_dump backup
        // target, with zero isolation between them. If you ever need a
        // second pipeline job for this repo (e.g. a PR-validation job),
        // give it its OWN `customWorkspace` path — never reuse this one.
        //
        // Real concurrency protection considered and deferred: wrapping the
        // DB/deploy-touching stages (6-9) in a Lockable Resources
        // `lock('investmentdashboard-ci-workspace') { ... }` block would
        // close this gap properly. NOT added here — checked this Jenkins
        // instance directly (`/var/jenkins_home/plugins` is empty; this is
        // a fresh install still at the first-run setup wizard, see the
        // "First-time Jenkins setup" note above) and the Lockable Resources
        // plugin is not installed. Adding a `lock` step against a
        // not-yet-installed plugin would break this pipeline on its very
        // first run. Documenting as a required follow-up instead: install
        // the Lockable Resources plugin during first-time setup, then wrap
        // stages 6-9 (or the whole `stages` block) in a
        // `lock('investmentdashboard-ci-workspace')`. Until that follow-up
        // lands, the only protection against the scenario above is
        // operator discipline — never create a second job on this
        // workspace path.
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '30'))
    }

    tools {
        // Requires the NodeJS plugin + a "Node20" tool installation — see
        // "First-time Jenkins setup" note above.
        nodejs 'Node20'
    }

    environment {
        APP_DIR = 'applications/dashboard'
    }

    stages {

        // ── Stage 1: Checkout ───────────────────────────────────────────
        stage('Checkout') {
            steps {
                git branch: params.BRANCH, url: 'https://github.com/chailuck/InvestmentDashboard.git'
            }
        }

        // ── Stage 2: Snapshot pre-build image state ──────────────────────
        // Gate 3 Finding 5: this bookkeeping used to be two lines quietly
        // tucked inside "Backend tests" — a stage whose name gave no hint
        // it was doing image-ID bookkeeping for a LATER stage (Build
        // images). That was correct today, but fragile: it only worked
        // because this pipeline's stages run strictly in declared order, so
        // "Backend tests" was guaranteed to run (and capture this snapshot)
        // before Stage 5 (Build images) needed it, and before Stage 3's own
        // `docker compose run --build` retagged the backend/
        // tracking-backend images. A very plausible future refactor —
        // e.g. someone wrapping stages 3/4/5 in `parallel{}` because tests,
        // typecheck, and build superficially *look* independent — would
        // silently break this: the snapshot could run concurrently with,
        // or after, the very rebuild it's supposed to precede, corrupting
        // Stage 5's before/after image diff and causing Stage 10 (Deploy)
        // to wrongly skip restarting a container whose code actually
        // changed.
        //
        // Fix: pull the snapshot out into this dedicated, explicitly-named
        // stage that runs immediately after Checkout — its name states
        // exactly what it does and why it must run first, so it can't be
        // mistaken for parallelizable work by a future reader or refactor.
        // It intentionally does nothing else (no test execution, no build)
        // so its own runtime cost is negligible.
        //
        // Must run before ANY step that could retag the backend/
        // tracking-backend compose images — today that means before Stage 3
        // (Backend tests)'s `docker compose run --build` and before Stage 5
        // (Build images)'s `docker compose build`. See Stage 3's comment for
        // why `--build` is used there, and Stage 5's comment for how these
        // env vars are consumed.
        stage('Snapshot pre-build image state') {
            steps {
                dir("${env.APP_DIR}") {
                    script {
                        env.BACKEND_IMAGE_BEFORE_BUILD  = sh(script: 'docker compose images -q backend 2>/dev/null || true', returnStdout: true).trim()
                        env.TRACKING_IMAGE_BEFORE_BUILD = sh(script: 'docker compose images -q tracking-backend 2>/dev/null || true', returnStdout: true).trim()
                    }
                }
            }
        }

        // ── Stage 3: Backend tests ──────────────────────────────────────
        // Runs both Python services' pytest suites against the throwaway
        // `investment_test_db` database on the SAME shared postgres
        // instance the live app uses — NEVER against `investment_db`.
        //
        // Deliberately uses `docker compose run --rm` (fresh, disposable
        // containers) rather than `docker exec` into the live inv_backend /
        // inv_tracking_backend containers. This matters: both services'
        // tests/conftest.py hardcode TEST_DATABASE_URL specifically because
        // an earlier version of tracking-backend/tests/conftest.py derived
        // it from the ambient DATABASE_URL — and running
        // `docker exec inv_tracking_backend python -m pytest` (that
        // suite's own once-documented invocation) actually dropped every
        // ft_* table in the live investment_db. `docker compose run`
        // sidesteps that whole class of mistake by never touching the
        // live containers' processes at all.
        //
        // Sequential, not parallel: both suites' engine fixtures do
        // Base.metadata.drop_all()/create_all() against the SAME
        // investment_test_db (each against its own service's tables), so
        // running them concurrently risks racing on the shared
        // `CREATE EXTENSION "uuid-ossp"` / DDL statements. Left for
        // backend-engineer to revisit if per-service test schemas are
        // introduced later.
        //
        // `--build` is added to each `docker compose run` below (not in
        // the approved stage list, called out here explicitly): this stage
        // runs BEFORE "Build images" (stage 5), and the backend/
        // tracking-backend images' baked-in `pip install -r
        // requirements.txt` layer would otherwise be whatever was last
        // built — possibly stale relative to this checkout's
        // requirements.txt. Confirmed this risk is real, not theoretical:
        // both docker/Dockerfile.backend and Dockerfile.tracking-backend
        // COPY requirements.txt and `pip install --user` it as its own
        // cached layer BEFORE `COPY <service>/ .`, and the dev compose
        // service bind-mounts `./backend:/app` / `./tracking-backend:/app`
        // over the image's source but NOT over the installed-packages
        // directory — so a stale image really would run current test code
        // against an old dependency set. `--build` costs nothing extra
        // when the Dockerfile/requirements layer is unchanged (cache hit)
        // and avoids a real "tests pass locally, fail after real deploy
        // installs new deps" gap. Backend-engineer review: confirmed correct.
        //
        // Note: the pre-build image-ID snapshot that Stage 5 (Build images)
        // diffs against is captured in Stage 2 ("Snapshot pre-build image
        // state"), which runs immediately after Checkout — i.e. BEFORE this
        // stage's `--build` ever has a chance to retag the backend/
        // tracking-backend images. See Stage 2's comment (Gate 3 Finding 5)
        // for why that ordering matters and why the snapshot was moved out
        // of this stage.
        stage('Backend tests') {
            steps {
                dir("${env.APP_DIR}") {
                    // This is the ONLY thing that actually creates investment_test_db
                    // in this pipeline: verified `run_tests.sh`'s own internal
                    // psql-based create-if-missing check (backend/run_tests.sh
                    // lines 14-28) is a guaranteed no-op inside these containers —
                    // `docker exec inv_backend sh -c 'command -v psql'` and the
                    // same for inv_tracking_backend both resolve to NOT_FOUND
                    // (docker/Dockerfile.backend and .tracking-backend only
                    // install `libpq5`, the client *library*, not the
                    // `postgresql-client` package that provides the `psql`
                    // binary). run_tests.sh detects that and prints "psql not
                    // found — skipping auto-create", relying entirely on this
                    // step having already run first. No double-creation, no gap.
                    sh '''
                        set -e
                        echo "Ensuring investment_test_db exists on the shared inv_postgres instance (never touches investment_db) ..."
                        docker exec inv_postgres psql -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='investment_test_db'" | grep -q 1 \
                            || docker exec inv_postgres createdb -U postgres -O postgres investment_test_db
                    '''

                    // Gate 4 (QA-confirmed via real console output + `docker
                    // inspect inv_postgres`, build-blocking): plain
                    // `docker compose run` re-resolves EVERY service's
                    // config as part of its dependency-freshness check —
                    // including `postgres` and `redis`, which `backend`/
                    // `tracking-backend` declare via `depends_on`, even
                    // though this stage only touches `investment_test_db`
                    // on the already-running instance and never needs
                    // Compose to (re)create either dependency. inv_postgres's
                    // compose service has a RELATIVE bind mount
                    // (`./scripts/init_db.sql:/docker-entrypoint-initdb.d/init.sql:ro`);
                    // resolved from inside the canonically-mounted Jenkins
                    // container that relative path produces a different
                    // absolute string than when the live stack was started
                    // via the native Windows client, so Compose concluded
                    // postgres's config had "changed" and recreated the
                    // LIVE inv_postgres container as a side effect of this
                    // supposedly-isolated test stage — verified via
                    // `Container inv_postgres Recreate/Recreated/Started` in
                    // real console output and confirmed via
                    // `docker inspect inv_postgres --format '{{.State.StartedAt}}'`
                    // changing across a run. inv_redis (named volume only,
                    // no relative bind mount) was correctly left alone —
                    // consistent with this root cause.
                    //
                    // Fix: `--no-deps` stops `docker compose run` from
                    // evaluating/touching dependency services' config at
                    // all — it only creates/runs the throwaway `backend`/
                    // `tracking-backend` container itself. postgres and
                    // redis are already running and reachable by service
                    // name over the shared compose network regardless
                    // (`--no-deps` only skips Compose's own
                    // create-if-missing/recreate-if-changed logic for
                    // those services, not container-to-container
                    // networking), so the throwaway containers can still
                    // reach them — verified live: inv_postgres's StartedAt
                    // is UNCHANGED across a Stage 3 run with this flag, and
                    // both pytest suites still connect to
                    // investment_test_db on inv_postgres and pass.
                    echo 'Running backend pytest suite (backend/run_tests.sh) in a throwaway container...'
                    sh 'docker compose run --rm --build --no-deps backend bash ./run_tests.sh'

                    echo 'Running tracking-backend pytest suite (no run_tests.sh in this service — pytest.ini already sets the right addopts) in a throwaway container...'
                    sh 'docker compose run --rm --build --no-deps tracking-backend pytest'
                }
            }
        }

        // ── Stage 4: Frontend tests + typecheck ─────────────────────────
        // Runs directly via the Jenkins NodeJS tool, NOT inside Docker —
        // this stage has no bind-mount-into-a-fresh-container step to
        // align with the canonical path anyway (npm/vitest/tsc just read
        // the already-checked-out workspace files directly), so a
        // container here would only add DooD complexity for no benefit.
        //
        // `npm ci` requires frontend/package-lock.json — confirmed present
        // in the checkout.
        //
        // `npx vitest run --reporter=verbose` matches this project's own
        // manual test entrypoint (run-tests.sh's run_frontend(), which runs
        // `npx vitest run --reporter=verbose`) — verbose reporting gives
        // per-test names in the Jenkins console log, which matters here
        // since there's no interactive terminal to re-run failures against.
        // vitest.config.ts adds no other CLI flags this invocation would be
        // missing (jsdom env, setupFiles, coverage include-globs are all
        // config-file-driven, not CLI flags).
        //
        // `npx tsc --noEmit` matches package.json's own `type-check` script
        // verbatim (`"type-check": "tsc --noEmit"`) — tsconfig.json already
        // sets `"noEmit": true` and is picked up automatically with no
        // `--project` flag needed, so the bare CLI call is equivalent.
        //
        // No `environment {}` additions needed here (checked deliberately,
        // not an oversight): grepped frontend/src for `process.env` —
        // BACKEND_URL / TRACKING_BACKEND_URL (api/proxy/[...path]/route.ts)
        // and NEXT_PUBLIC_WS_URL (websocket/client.ts) are the only
        // runtime-config reads, all three already have safe local-dev
        // fallback defaults (`?? 'http://backend:8000'` etc.), and no
        // vitest test file imports/exercises either module to assert on the
        // resolved value. `tsc --noEmit` never executes code, so an unset
        // env var can't fail typecheck either (`process.env.X` types as
        // `string | undefined` regardless of what's actually set). The
        // docker-compose.yml values for these vars only matter at container
        // runtime, which this stage doesn't invoke.
        stage('Frontend tests + typecheck') {
            steps {
                dir("${env.APP_DIR}/frontend") {
                    sh 'npm ci'
                    sh 'npx vitest run --reporter=verbose'
                    sh 'npx tsc --noEmit'
                }
            }
        }

        // ── Stage 5: Build images ───────────────────────────────────────
        // Always runs, unconditionally — even if stage 3/4 revealed no
        // source changes worth rebuilding for. Trade-off: simplicity and a
        // guaranteed-fresh image every run, at the cost of a (cache-hit,
        // therefore cheap) rebuild on every single pipeline execution
        // rather than skipping it when nothing changed. Also records each
        // service's image ID before/after the build so Stage 10 (Deploy)
        // can restart only the services whose image actually changed.
        //
        // "Before" is NOT re-queried here — it is read from
        // BACKEND_IMAGE_BEFORE_BUILD / TRACKING_IMAGE_BEFORE_BUILD, captured
        // in Stage 2 (Snapshot pre-build image state) — which runs
        // immediately after Checkout, BEFORE Stage 3 (Backend tests)'s
        // `docker compose run --build` ever has a chance to retag those
        // images. See Stage 2's comment (Gate 3 Finding 5): querying
        // "before" any later than that would already see Stage 3's rebuild
        // and always report "unchanged", making Stage 10 wrongly skip
        // restarting a live container whose code changed. The `!= null`
        // fallback below only matters if Stage 2 is ever skipped/reordered.
        stage('Build images') {
            steps {
                dir("${env.APP_DIR}") {
                    script {
                        // NOTE: use `!= null`, not Elvis (`?:`) — Groovy Truth
                        // treats '' as falsy, and '' is a legitimate captured
                        // value here (no image existed yet before Stage 3's
                        // build). Elvis would wrongly re-query in that case,
                        // which by now (after Stage 3) would see the
                        // just-built image instead of "none" — reintroducing
                        // the exact bug this snapshot exists to avoid.
                        // Gate 3 Finding 8: the `sh(...)` branch below on
                        // each line is CURRENTLY UNREACHABLE given this
                        // pipeline's linear stage order — Stage 2 ("Snapshot
                        // pre-build image state") always runs before this
                        // stage and always sets BACKEND_IMAGE_BEFORE_BUILD /
                        // TRACKING_IMAGE_BEFORE_BUILD (even to '' if no
                        // image existed yet), so the `!= null` check above
                        // always takes the true branch in practice today.
                        // This is intentional defensive dead code, not a
                        // bug/oversight: it exists solely so that if Stage 2
                        // is ever skipped (e.g. a future `when` condition) or
                        // the stages are reordered, this stage still
                        // degrades safely to re-querying the image ID
                        // in-place instead of crashing on a null comparison.
                        def beforeBackend  = (env.BACKEND_IMAGE_BEFORE_BUILD  != null) ? env.BACKEND_IMAGE_BEFORE_BUILD  : sh(script: 'docker compose images -q backend 2>/dev/null || true', returnStdout: true).trim()
                        def beforeTracking = (env.TRACKING_IMAGE_BEFORE_BUILD != null) ? env.TRACKING_IMAGE_BEFORE_BUILD : sh(script: 'docker compose images -q tracking-backend 2>/dev/null || true', returnStdout: true).trim()

                        sh 'docker compose build frontend backend tracking-backend'

                        def afterBackend  = sh(script: 'docker compose images -q backend', returnStdout: true).trim()
                        def afterTracking = sh(script: 'docker compose images -q tracking-backend', returnStdout: true).trim()

                        // If "before" couldn't be determined (e.g. no
                        // container had been created for that service in
                        // this compose project yet), fail safe: treat it as
                        // changed so Stage 10 restarts it rather than
                        // silently skipping a real update.
                        env.BACKEND_IMAGE_CHANGED   = (beforeBackend == '' || beforeBackend != afterBackend) ? 'true' : 'false'
                        env.TRACKING_IMAGE_CHANGED  = (beforeTracking == '' || beforeTracking != afterTracking) ? 'true' : 'false'
                        env.IMAGES_BUILT = "frontend (always); backend (changed=${env.BACKEND_IMAGE_CHANGED}); tracking-backend (changed=${env.TRACKING_IMAGE_CHANGED})"
                    }
                }
            }
        }

        // ── Stage 6: Backup database ─────────────────────────────────────
        // Always runs, independent of every other stage. Writes to
        // Jenkins' OWN /backups mount (-> D:\...\db-backups on the host —
        // see ci/docker-compose.jenkins.yml), matching the existing manual
        // backup naming convention (investment_db_FULL_<stamp>.dump).
        stage('Backup database') {
            steps {
                script {
                    def ts = sh(script: 'date +%Y%m%d_%H%M%S', returnStdout: true).trim()
                    def backupPath = "/backups/investment_db_FULL_${ts}.dump"
                    sh "docker exec inv_postgres pg_dump -U postgres -Fc --no-owner investment_db > '${backupPath}'"
                    // Fail the stage if the dump is missing or empty.
                    sh "test -s '${backupPath}'"
                    // Gate 3 Finding 3: env.BACKUP_FILE is only assigned
                    // HERE, after `test -s` has confirmed a non-empty dump —
                    // not before pg_dump runs. Previously it was set to the
                    // target path up front, so a failed/truncated pg_dump
                    // still correctly failed the BUILD, but the
                    // post{always{}} Report block (which always runs, even
                    // on failure) would print a "Backup file: <path>" line
                    // that looks like a valid backup exists to anyone
                    // skimming the summary mid-incident. Now BACKUP_FILE
                    // (and BACKUP_VERIFIED) stay unset unless verification
                    // actually succeeded — see the Report block below.
                    env.BACKUP_FILE = backupPath
                    env.BACKUP_VERIFIED = 'true'
                    echo "Backup written and verified: ${env.BACKUP_FILE}"
                }
            }
        }

        // ── Stage 7: Detect pending migrations ──────────────────────────
        // Verified the relative `-c alembic.ini` path below resolves
        // correctly given `docker exec`'s default cwd: both
        // docker/Dockerfile.backend and .tracking-backend set `WORKDIR /app`
        // in their runtime stage (nothing overrides it in docker-compose.yml,
        // no `working_dir:` key on either service) and `COPY <service>/ .`
        // places each service's alembic.ini at /app/alembic.ini. Confirmed
        // live: `docker exec inv_backend pwd` -> `/app`, and
        // `docker exec inv_backend alembic -c alembic.ini current` /
        // `docker exec inv_tracking_backend alembic -c alembic.ini current`
        // both ran successfully against the real containers (read-only —
        // `current` only reads the alembic_version / ft_alembic_version
        // table, no migration applied) and returned each service's head
        // revision. No path fix needed; left as-is.
        stage('Detect pending migrations') {
            steps {
                script {
                    // See getAlembicVersion() defined above the `pipeline`
                    // block (Gate 3 Finding 1 / Finding 6): a real alembic
                    // failure here now hard-fails the build instead of
                    // silently comparing '' == '' and reporting "no
                    // migration pending".
                    def backendCurrent   = getAlembicVersion('inv_backend', 'current')
                    def backendHeads     = getAlembicVersion('inv_backend', 'heads')
                    def trackingCurrent  = getAlembicVersion('inv_tracking_backend', 'current')
                    def trackingHeads    = getAlembicVersion('inv_tracking_backend', 'heads')

                    env.BACKEND_MIGRATION_PENDING   = (backendCurrent != backendHeads) ? 'true' : 'false'
                    env.TRACKING_MIGRATION_PENDING  = (trackingCurrent != trackingHeads) ? 'true' : 'false'
                    env.MIGRATION_PENDING = (env.BACKEND_MIGRATION_PENDING == 'true' || env.TRACKING_MIGRATION_PENDING == 'true') ? 'true' : 'false'

                    if (env.MIGRATION_PENDING == 'false') {
                        env.MIGRATION_OUTCOME = 'skipped (no pending migrations)'
                    }

                    echo "backend: current=[${backendCurrent}] heads=[${backendHeads}] pending=${env.BACKEND_MIGRATION_PENDING}"
                    echo "tracking-backend: current=[${trackingCurrent}] heads=[${trackingHeads}] pending=${env.TRACKING_MIGRATION_PENDING}"
                }
            }
        }

        // ── Stage 8: Migration approval gate ────────────────────────────
        // Materializes (shows as a real, non-skipped stage awaiting input)
        // only when a migration is actually pending for either service.
        // When nothing is pending, the declarative `when` causes Jenkins
        // to show this stage as explicitly SKIPPED, not silently absent.
        stage('Migration approval gate') {
            when {
                expression { return env.MIGRATION_PENDING == 'true' }
            }
            steps {
                script {
                    try {
                        timeout(time: 60, unit: 'MINUTES') {
                            input message: "Backup complete (${env.BACKUP_FILE}). Pending migrations — backend=${env.BACKEND_MIGRATION_PENDING}, tracking-backend=${env.TRACKING_MIGRATION_PENDING}. Approve to run migration?",
                                  ok: 'Approve migration'
                        }
                    } catch (err) {
                        // Gate 3 Finding 11: without this, a human clicking
                        // "Abort"/"Reject" on the input prompt, or letting
                        // the 60-minute timeout above elapse, and an earlier
                        // unrelated stage failure that meant this gate was
                        // NEVER REACHED both left MIGRATION_OUTCOME unset —
                        // so the Report block's `?: 'not reached'` fallback
                        // printed the exact same text for both cases,
                        // leaving an on-call engineer unable to tell "nobody
                        // got a chance to approve this" apart from "someone
                        // actively said no / ignored it for an hour". Set a
                        // distinct outcome here, before rethrowing, so this
                        // specific case (reached the gate, then rejected or
                        // timed out) reads unambiguously in the summary.
                        env.MIGRATION_OUTCOME = 'rejected/timed out by approver'
                        throw err
                    }
                }
            }
        }

        // ── Stage 9: Run migration ───────────────────────────────────────
        // Only reachable if Stage 7 found a pending migration AND Stage 8's
        // input was approved (a rejected/timed-out input aborts the build
        // before this stage runs). Same `-c alembic.ini` relative-path
        // invocation as Stage 7, verified correct there (WORKDIR /app,
        // confirmed live against both containers) — unchanged here.
        stage('Run migration') {
            when {
                expression { return env.MIGRATION_PENDING == 'true' }
            }
            steps {
                script {
                    try {
                        if (env.BACKEND_MIGRATION_PENDING == 'true') {
                            echo 'Applying backend migration (alembic upgrade head)...'
                            sh 'docker exec inv_backend alembic -c alembic.ini upgrade head'
                            // See getAlembicVersion() (Gate 3 Finding 1): a
                            // real post-upgrade alembic failure here now
                            // hard-fails immediately instead of silently
                            // comparing '' == '' and wrongly reporting the
                            // verification as passed.
                            def cur = getAlembicVersion('inv_backend', 'current')
                            def heads = getAlembicVersion('inv_backend', 'heads')
                            if (cur != heads) {
                                error "backend migration verification FAILED: current=[${cur}] != heads=[${heads}]"
                            }
                        }
                        if (env.TRACKING_MIGRATION_PENDING == 'true') {
                            echo 'Applying tracking-backend migration (alembic upgrade head)...'
                            sh 'docker exec inv_tracking_backend alembic -c alembic.ini upgrade head'
                            def cur = getAlembicVersion('inv_tracking_backend', 'current')
                            def heads = getAlembicVersion('inv_tracking_backend', 'heads')
                            if (cur != heads) {
                                error "tracking-backend migration verification FAILED: current=[${cur}] != heads=[${heads}]"
                            }
                        }
                        env.MIGRATION_OUTCOME = 'applied'
                    } catch (err) {
                        env.MIGRATION_OUTCOME = 'failed'
                        throw err
                    }
                }
            }
        }

        // ── Stage 10: Deploy ─────────────────────────────────────────────
        stage('Deploy') {
            steps {
                dir("${env.APP_DIR}") {
                    // Gate 3 Finding 10: frontend is restarted
                    // unconditionally here, while backend/tracking-backend
                    // below are gated behind the Stage 5 image-diff check.
                    // This asymmetry is intentional, not an inconsistency:
                    // the frontend service has NO bind mount over its
                    // running code (docker-compose.yml's `frontend` service
                    // ships a fully-baked image, nothing bind-mounted in at
                    // runtime), so `docker compose up -d --no-deps frontend`
                    // against an UNCHANGED image is a safe no-op — Compose
                    // sees the container's config/image hash hasn't changed
                    // and does nothing, no restart/blip occurs. backend and
                    // tracking-backend, by contrast, DO have bind mounts in
                    // their dev compose definitions, and a live `restart`
                    // briefly drops their bind-mounted process regardless of
                    // whether the image actually changed — so gating those
                    // two behind the image-diff check avoids an unnecessary,
                    // restart-caused availability blip when nothing about
                    // those services actually changed.
                    sh 'docker compose up -d --no-deps frontend'
                    script {
                        if (env.BACKEND_IMAGE_CHANGED == 'true') {
                            echo 'backend image changed — restarting inv_backend'
                            sh 'docker compose restart backend'
                        } else {
                            echo 'backend image unchanged — skipping restart'
                        }
                        if (env.TRACKING_IMAGE_CHANGED == 'true') {
                            echo 'tracking-backend image changed — restarting inv_tracking_backend'
                            sh 'docker compose restart tracking-backend'
                        } else {
                            echo 'tracking-backend image unchanged — skipping restart'
                        }
                    }
                }
            }
        }

        // ── Stage 11: Smoke test ─────────────────────────────────────────
        // DEVIATION FROM THE ORIGINAL BRIEF (documented, not silently
        // substituted): the brief asked to hit `/tracking/dashboard` and
        // `/tracking/analysis`. Neither exists as a literal route:
        //   - There is NO `/analysis` endpoint anywhere in tracking-backend
        //     (confirmed by reading tracking-backend/app/api/v1/router.py
        //     and every endpoints/*.py file).
        //   - The dashboard endpoints that DO exist
        //     (`/api/v1/tracking/sets/{set_id}/dashboard/balance-grid` and
        //     `/api/v1/tracking/sets/{set_id}/dashboard/original-investment`,
        //     see tracking-backend/app/api/v1/endpoints/dashboard.py)
        //     require both a real tracking-set UUID and a valid JWT
        //     (`get_current_user_id` dependency) — there is no seeded,
        //     stable, unauthenticated "just check it responds" target.
        //
        // backend-engineer re-verified this deviation independently (read
        // dashboard.py, app/auth/dependencies.py) and CONFIRMS the
        // health-endpoint-only scope for THIS delivery, as an explicit,
        // reviewed limitation rather than a gap:
        //   - get_current_user_id() only decodes/verifies the JWT signature
        //     + Redis-blacklist check; it does no DB lookup. Minting a valid
        //     token is possible in principle, but only with the real
        //     APP_SECRET_KEY (from .env.shared) — piping a production
        //     signing secret into a Jenkins shell step is a secrets-handling
        //     change that needs its own security review, not something to
        //     add inline here.
        //   - Even with a valid token, both dashboard routes 404 on any
        //     set_id that doesn't exist AND belong to that token's user
        //     (_get_set_or_404) — there is no seeded "smoke fixture"
        //     tracking-set in investment_db, and seeding one would mean this
        //     stage writing to the LIVE database, which is out of bounds.
        // Substituted with the health endpoints actually confirmed via
        // `docker compose config` (see stage 11 verification), plus the
        // tracking-backend's deeper `/health/ready` (DB + Redis check) as a
        // stand-in for "something more than a bare liveness ping".
        //
        // Follow-up recommendation (not implemented here — needs its own
        // design + security review): EITHER (a) provision a Jenkins
        // credential holding a dedicated, clearly-labeled CI service-account
        // JWT/secret plus a permanently-seeded "CI Smoke Test" user +
        // tracking-set reserved solely for this purpose (via a proper seed
        // migration, not an ad-hoc Jenkinsfile write), OR (b) add a
        // dedicated unauthenticated diagnostic endpoint that exercises a
        // representative read path without a real tracking-set. Flagged for
        // backend-engineer + security-engineer to scope as separate work.
        // Frontend check note (frontend-engineer, 2026-09-26): the original
        // target here was `/` (frontend root). Read frontend/src/app/page.tsx
        // — the root route is a Server Component that unconditionally calls
        // next/navigation's `redirect('/dashboard')`. Next.js App Router
        // turns that into a REAL HTTP redirect response for a plain GET
        // (not a 2xx page render), and confirmed this live against the
        // running, healthy inv_frontend container:
        //   curl -s -o /dev/null -w '%{http_code}' http://localhost:3000/
        //   -> 307
        // The old check's `codeNum >= 200 && codeNum < 300` would treat
        // that 307 as FAIL and abort every single deploy at the smoke-test
        // gate even when the frontend is completely healthy — verified
        // failure mode, not theoretical.
        // Substituted `/api/health` instead: it's the SAME endpoint
        // docker/Dockerfile.frontend's own HEALTHCHECK already polls
        // (`wget ... http://127.0.0.1:3000/api/health | grep -q ok`), it's
        // an explicit `NextResponse.json({ status: 'ok' })` handler with
        // `export const dynamic = 'force-dynamic'` (frontend/src/app/api/
        // health/route.ts) — no auth, no redirect, always 200 when the
        // Next.js server is up — and confirmed live:
        //   curl -s http://localhost:3000/api/health -> 200 {"status":"ok"}
        // (see stage 11 verification)
        stage('Smoke test') {
            steps {
                script {
                    def checks = [
                        ['Backend liveness',            'http://host.docker.internal:8000/api/v1/health/live'],
                        ['Tracking-backend liveness',   'http://host.docker.internal:8001/api/v1/tracking/health/live'],
                        ['Tracking-backend readiness',  'http://host.docker.internal:8001/api/v1/tracking/health/ready'],
                        ['Frontend health',              'http://host.docker.internal:3000/api/health'],
                    ]
                    def results = []
                    checks.each { pair ->
                        def name = pair[0]
                        def url  = pair[1]

                        // Gate 3 Finding 2: the original single `sh(...,
                        // returnStdout: true)` call below had no `-f` flag
                        // on curl and no `returnStatus`/try-catch, so it
                        // returned exit 0 for ANY completed HTTP response
                        // (including a real 4xx/5xx, correctly caught by the
                        // ok-check below) but threw a raw, UNHANDLED
                        // exception straight out of this `.each{}` closure
                        // on a network-level failure — connection refused,
                        // timeout, DNS failure — which is exactly the case a
                        // smoke test most needs to catch (container failed
                        // to come up after deploy). That exception bypassed
                        // the results-accumulation below entirely, so the
                        // Report block would show "Smoke test: not reached"
                        // even if earlier checks in this same loop had
                        // already passed.
                        //
                        // Fix: capture curl's OWN exit status via
                        // `returnStatus: true` (http_code written to a temp
                        // file instead of returned via returnStdout, since a
                        // single `sh` step can't give both stdout and
                        // status), and treat any non-zero curl exit as
                        // ok=false with a synthetic '000 (unreachable)' code
                        // — routing it through the exact same
                        // results<<.../error() path a real non-2xx HTTP
                        // status already takes below, rather than bypassing
                        // it.
                        def tmpOut = sh(script: 'mktemp', returnStdout: true).trim()
                        def curlStatus
                        def code
                        try {
                            curlStatus = sh(
                                script: "curl -s -o /dev/null -w '%{http_code}' --max-time 10 '${url}' > '${tmpOut}' 2>/dev/null",
                                returnStatus: true
                            )
                            code = readFile(tmpOut).trim()
                        } finally {
                            sh(script: "rm -f '${tmpOut}'", returnStatus: true)
                        }

                        def ok
                        if (curlStatus != 0) {
                            code = '000 (unreachable)'
                            ok = false
                        } else {
                            def codeNum = code.isInteger() ? code.toInteger() : 0
                            ok = (codeNum >= 200 && codeNum < 300)
                        }

                        results << "${name}: HTTP ${code} (${ok ? 'PASS' : 'FAIL'})"
                        if (!ok) {
                            env.SMOKE_TEST_RESULT = results.join('; ')
                            error "Smoke test failed: ${name} returned HTTP ${code} for ${url}"
                        }
                    }
                    env.SMOKE_TEST_RESULT = results.join('; ')
                }
            }
        }
    }

    // ── Stage 12: Report ─────────────────────────────────────────────────
    post {
        always {
            script {
                echo """
================= BUILD SUMMARY =================
Branch:                  ${params.BRANCH}
Backend + tracking tests: ${currentBuild.currentResult == 'FAILURE' ? 'see stage log for failure' : 'see Backend tests stage log'}
Frontend tests/typecheck: see 'Frontend tests + typecheck' stage log
Images built:             ${env.IMAGES_BUILT ?: 'not reached'}
Backup file:              ${env.BACKUP_VERIFIED == 'true' ? env.BACKUP_FILE : 'not reached / not verified'}
Migration pending:        backend=${env.BACKEND_MIGRATION_PENDING ?: 'n/a'}, tracking-backend=${env.TRACKING_MIGRATION_PENDING ?: 'n/a'}
Migration outcome:        ${env.MIGRATION_OUTCOME ?: 'not reached'}
Smoke test:               ${env.SMOKE_TEST_RESULT ?: 'not reached'}
Overall build status:     ${currentBuild.currentResult}
===================================================
"""
            }
        }
        success {
            echo 'Pipeline completed successfully.'
        }
        failure {
            echo 'Pipeline FAILED — check the stage summary above for which gate failed and why before re-approving.'
        }
    }
}
