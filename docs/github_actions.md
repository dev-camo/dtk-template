# GitHub Actions

This repository includes two example CI workflows in [.github.example/workflows](/.github.example/workflows):

- [build.yml](/.github.example/workflows/build.yml) builds every game version and uploads the progress report. It needs a private build container holding the game files.
- [lint.yml](/.github.example/workflows/lint.yml) checks C/C++ formatting and runs cppcheck. It needs no game files.

To use them for your project, follow the setup instructions below.

- [Build Repository](#build-repository)
- [Workflow](#workflow)
- [Progress tracker](#progress-tracker)
- [Lint workflow](#lint-workflow)
- [When the workflows run](#when-the-workflows-run)

## Build Repository

This repository will be used to build and store the CI build container.

> [!CAUTION]
> This repository should be **private** to avoid exposing the game's assets.

1. [Create a **private** repository from `encounter/dtk-template-build`](https://github.com/new?template_name=dtk-template-build&template_owner=encounter). A common name is your project's repository name with `-build` appended. For example, `tww-build`.

2. Once the repository is created, add your game's assets to the `orig/GAMEID` directory. (Replace `GAMEID` with your game's ID, matching the `orig` layout in your main repository.)  
    **Only include game files necessary for the build**, such as `sys/main.dol` and any `.rel` or `.sel` files.

3. Once the build container action completes, visit the package settings:  
    ![GitHub repository packages](images/github_build_repo_packages.png)  
    ![GitHub package settings](images/github_package_settings.png)

4. Under "Manage Actions access", add your project's main repository with the "Read" role:  
    ![GitHub package Actions access](images/github_package_settings_access.png)

## Workflow

1. Rename `.github.example` to `.github`.

2. In `build.yml`, update the `container:` to point to the new [build image](#build-repository).

3. In `build.yml`, replace `GAMEID` with your game's ID. (Or list of IDs, for multi-version support.)

4. Commit and push the changes to your repository. Include `uv.lock`, because the workflow installs from it.

The workflow runs `uv sync --locked --no-default-groups`, which installs `ninja` and skips the linters, m2c and PyGhidra. The build container already has uv.

If everything is set up correctly, the workflow will build all versions on every pull request and on every push to `main` or `master`.

## Progress tracker

To publish progress to [decomp.camo.dev](https://decomp.camo.dev/admin), install the GitHub App on the game repository and add the project in Admin. Generate an upload token there and save it as `DECOMP_TOKEN` under **Settings → Secrets and variables → Actions** in the game repository. The build container needs `curl` 7.76 or newer.

On pushes to the default branch, each matrix job sends its `build/<version>/report.json` and commit SHA after saving the build artifacts. Pull requests, manual runs and projects without the secret skip the tracker upload. If an upload fails, the report artifact remains available for recovery.

## Lint workflow

`lint.yml` runs `uv run tools/lint.py` on GitHub's standard Ubuntu runner, so it works as soon as `.github.example` is renamed. It fails if a file isn't formatted to match `.clang-format` or if cppcheck reports a problem. See [Formatting and linting](formatting.md) for the style, the settings, and how to fix or suppress a failure.

It installs only the `dev` dependency group (`uv sync --locked --only-group dev`), so clang-format and cppcheck run at the versions in `uv.lock`, the same ones `uv sync` installs locally.

To stop pull requests from merging while the check fails, add the "C/C++ format and lint" job as a required status check in a branch protection rule for your main branch.

## When the workflows run

Both workflows run once for each push to a pull request, and once more when the pull request is merged into `main` or `master`. They can also be started by hand from the Actions tab.

Pushes to other branches don't start a run until a pull request is opened for them. If your default branch has a name other than `main` or `master`, change the `branches:` list in both files.

When a pull request gets a new push, the older run for it is cancelled. Runs on `main` and `master` are never cancelled, so each merge gets a complete build and progress report.
