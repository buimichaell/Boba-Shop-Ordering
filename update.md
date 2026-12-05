# Boba Shop phases 6 and 7 update

Use this guide to bring the verified Boba Shop backend into your own GitHub repository. You need the source repo’s HTTPS URL and read access, plus write access to your own repository. Ask the source repo owner for access if GitHub returns 404. Use your own GitHub sign-in.

## Verified source

- Source repo: Use the HTTPS URL supplied with this guide.
- Branch: `phases-6-7`
- Snapshot to adopt: Use the fetched branch tip after the checks below confirm it includes the verified code and current docs.
- Verified code: `12ee33ae43853199bda5f19c245a322ced1ebfb1`
- Shared starting point: `2db34845e0890ef6aae396a127f0a5acdf463a66` (“Added menu system”), the commit immediately before the original repository’s unfinished order commit
- Verification: GitHub Actions run `47503162271` in the source repo recorded 104 passed on SQLite and 104 passed on MySQL 8.4, with zero failures and zero skips.

## Prompt to give your coding assistant

> Update my existing Boba Shop GitHub repository from the source repo URL I supply. Verify the fetched snapshot using this guide. Bring over the verified backend, `phase-seven.md`, and `update.md`. Keep both guides at the repository root and check that they’re included in the proposed changes. Confirm that `origin` points to my repository, confirm its default branch, and start from a clean working tree. Create a new branch from my default branch and merge the checked snapshot without committing until you inspect the result. Use the source repo’s implementation for overlapping unfinished Boba Shop code and preserve unrelated changes. Show me any conflicts that need a decision. Run the full Pytest suite on SQLite and a disposable MySQL 8.4 database. Record actual test counts and resolve in-scope failures. Push the update branch to my repository and open a pull request when I authorize those actions. Leave the pull request open for review. Keep local credentials out of Git and use your own authenticated GitHub session.

## Git steps

Run these commands from your own repository in a Linux or WSL shell. Check that `origin` points to the repository you intend to update and that `git status --short` produces no output before proceeding.

```sh
git remote -v
git status --short
git fetch origin
git remote set-head origin -a
read -r -p "Source repo HTTPS URL: " boba_source_url
git fetch --no-tags "$boba_source_url" refs/heads/phases-6-7
verified=12ee33ae43853199bda5f19c245a322ced1ebfb1
boba_snapshot=$(git rev-parse FETCH_HEAD)
git merge-base --is-ancestor "$verified" "$boba_snapshot"
git diff --exit-code "$verified" "$boba_snapshot" -- . \
  ':(exclude)README.md' ':(exclude)phase-seven.md' ':(exclude)update.md'
git cat-file -e "$boba_snapshot:phase-seven.md"
git cat-file -e "$boba_snapshot:update.md"
```

All checks should exit successfully. They confirm the snapshot includes the tested code and both guides, with only documentation changes since verification. Stop and inspect any differences the checks report.

```sh
git switch -c sync/boba-phases-6-7 origin/HEAD
git merge --no-ff --no-commit "$boba_snapshot"
git status --short
```

The original branch may have conflicting order code. Review conflicts file by file. For a file you’ve confirmed should match the verified version, such as the unfinished order route, explicitly restore its version from the verified commit and stage it:

```sh
git restore --source="$boba_snapshot" -- app/routes/orders.py
git add app/routes/orders.py
```

Review the rest of the staged changes and preserve any separate work your repository already contains. If there is no common Git history, stop and compare the files before applying them on a new branch. If the target should match the source repo’s exact snapshot, create a separate branch at `"$boba_snapshot"` and compare it with your default branch before deciding what to publish. Avoid force-pushing or resetting an existing branch.

## What should be present

- Customer registration and login under `/api/v1/auth`, plus role checks on protected requests.
- Staff menu and customization management, with the public menu showing available options by default.
- Plain or customized checkout, server-side pricing, saved order prices, account-scoped history, and staff status updates.
- A dedicated `tests/` directory, `requirements-dev.txt`, a GitHub Actions workflow, and the [API](docs/api.md) and [testing](docs/testing.md) guides.
- The consolidated [Phase 7 document](phase-seven.md) at the repository root, covering setup, the API, and both test modes.
- A `.env.example` template. Keep your actual `.env`, JWT signing key, and database password local.

## Verify and publish

Install the project’s developer dependencies in a virtual environment as shown in the [README](README.md). From the repository root, run:

```sh
python -m pytest -q
python -m pytest -q --mysql
git ls-files --error-unmatch phase-seven.md update.md
git diff --cached --check
```

Use the disposable server setup in the [testing guide](docs/testing.md) before running the MySQL command. The verified code passed 104 tests per engine. The adoption snapshot adds documentation on top of that code. If your repository has additional tests, record their results too. If you change files while fixing a failure, stage your changes before running the final staged diff check.

After both suites pass and you’ve reviewed the staged result, commit and push to **your own** repository.

```sh
git commit -m "Bring in verified Boba Shop phases 6 and 7"
git push -u origin sync/boba-phases-6-7
```

Open a pull request to your repository’s default branch and include the test results and any conflict resolutions in the description.
